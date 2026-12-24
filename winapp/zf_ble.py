"""
zf_ble.py — sends a UIHH face to an Amazfit GTR 2e over Bluetooth LE.

Uses bleak (Windows WinRT). Follows the D0 -> D2 -> D3 -> blocks -> D4 -> D5
-> D6 sequence of the Huami 1530 service, as implemented in the iOS app and
described by the firmware protocol.
"""
from __future__ import annotations

import asyncio
import contextlib
import threading
import traceback
from typing import Callable, Optional

from bleak import BleakClient, BleakScanner
from bleak.backends.device import BLEDevice
from bleak.exc import BleakError

from zf_aes import aes128_ecb_encrypt

CTRL_UUID = "00001531-0000-3512-2118-0009af100700"
DATA_UUID = "00001532-0000-3512-2118-0009af100700"
CONFIG_UUID = "00000003-0000-3512-2118-0009af100700"
AUTH_UUID = "00000009-0000-3512-2118-0009af100700"
CHUNK_UUID = "00000020-0000-3512-2118-0009af100700"

DEFAULT_AUTH_KEY = b"0123456789@ABCDE"

CMD_REQUEST_PARAMETERS = 0xD0
CMD_SEND_INFO = 0xD2
CMD_START_TRANSFER = 0xD3
REP_UPDATE_PROGRESS = 0xD4
CMD_COMPLETE_TRANSFER = 0xD5
CMD_FINALIZE = 0xD6

RESPONSE_TIMEOUT = 30.0
MAX_RESENDS = 5                 # of one block
FINAL_TIMEOUT = 300.0           # measured on the GTR 2e: 102 s for a 1 MB face


class WatchError(Exception):
    """Failure explained in words the user can act on."""


def parse_auth_key(text: str):
    """Converts a typed key (hex '0x…' or 16-byte text) to 16 bytes.

    Returns None if the text is empty; raises ValueError if it is invalid.
    """
    t = (text or "").strip()
    if not t:
        return None
    if t.lower().startswith("0x"):
        t = t[2:].strip()
    if len(t) == 32:
        try:
            return bytes.fromhex(t)
        except ValueError:
            pass
    raw = t.encode("utf-8")
    if len(raw) != 16:
        raise ValueError(f"{len(t)} characters instead of 32, or a character that is not hexadecimal")
    return raw


# Zepp calls 0x56 "unzip failed": in practice the watch received the whole face but has no
# room left to unpack it. The same file is accepted once other faces have been deleted.
ERR_NO_SPACE, ERR_UNPACK = 0x47, 0x56
WATCH_FULL = ("The watch is full: there is not enough space left for this face.\n\n"
              "Delete a face in the Watch tab, or on the watch itself, then install this one again. "
              "Faces with a large gauge around the screen take the most space.")


class WatchTask:
    """One Bluetooth operation, run in its own thread: connection, authentication, work, disconnection.

    Every callback is called from that thread. `finished(error)` comes last, once and only
    after the disconnection: the next operation can then connect safely. `link(state)`
    receives "connecting", "connected" and "closed".
    """

    def __init__(self, log: Callable[[str], None], finished: Callable[[Optional[str]], None],
                 link: Callable[[str], None] = lambda _state: None, auth_key: Optional[bytes] = None):
        self.log, self.finished, self.link = log, finished, link
        self.auth_key = bytes(auth_key) if auth_key else DEFAULT_AUTH_KEY

    def start(self, device) -> threading.Thread:
        t = threading.Thread(target=self._thread_main, args=(device,), daemon=True)
        t.start()
        return t

    def _thread_main(self, device):
        error = None
        try:
            asyncio.run(self._run(device))
        except WatchError as exc:
            error = str(exc)
        except Exception as exc:  # noqa: BLE001 - anything else is reported too
            self.log(traceback.format_exc())
            error = f"Unexpected error: {exc}"
        self.finished(error)

    async def _run(self, device):
        async with self._connected(device) as client:
            await self._work(client)

    async def _work(self, client):
        raise NotImplementedError

    @contextlib.asynccontextmanager
    async def _connected(self, device):
        self.log(f"Connecting to {getattr(device, 'name', None) or 'the watch'}…")
        self.link("connecting")
        client = BleakClient(device, timeout=25.0)
        try:
            await client.connect()
        except (asyncio.TimeoutError, BleakError, OSError) as exc:
            self.link("closed")
            raise WatchError(
                "The watch does not answer the connection request.\n\n"
                "1. Bring it closer to the PC and turn off Bluetooth on the phone.\n"
                "2. If it is paired with Windows, remove that pairing: "
                "Settings › Bluetooth › Amazfit GTR 2e › Remove.\n"
                "3. Turn Bluetooth off and on again in Windows.\n\n"
                f"({type(exc).__name__})") from exc
        self.link("connected")
        try:
            yield client
        finally:
            try:
                await client.disconnect()
            except Exception as exc:  # noqa: BLE001 - the work itself is already done or already failed
                self.log(f"Disconnection: {exc}")
            self.link("closed")

    @staticmethod
    def _characteristics(client) -> dict:
        return {ch.uuid.lower(): ch for service in client.services for ch in service.characteristics}

    @staticmethod
    async def _write_char(client, char, buf: bytes):
        props = getattr(char, "properties", []) or []
        await client.write_gatt_char(char, buf, response="write" in props and "write-without-response" not in props)

    async def _authenticate(self, client, auth):
        """Huami AES-128 challenge: 02 08 -> 10 02 01 <random>; 03 08 <AES(key, random)> -> 10 03 01."""
        self.log("Huami authentication (AES-128)…")
        key = self.auth_key
        if key == DEFAULT_AUTH_KEY:
            self.log("Key: factory key (no Zepp key saved)")
        else:
            self.log("Key: the one saved for this watch")
        q: asyncio.Queue = asyncio.Queue()

        def on_auth(_sender, payload: bytearray):
            q.put_nowait(bytes(payload))

        await client.start_notify(auth, on_auth)

        async def wait_auth(pred, timeout: float):
            loop = asyncio.get_running_loop()
            deadline = loop.time() + timeout
            while True:
                left = deadline - loop.time()
                if left <= 0:
                    return None
                try:
                    v = await asyncio.wait_for(q.get(), timeout=left)
                except asyncio.TimeoutError:
                    return None
                if len(v) >= 2 and v[0] == 0x10:
                    if pred(v):
                        return v
                    self.log(f"← Auth (ignored): {v.hex(' ')}")

        challenge = None
        legacy = False
        # The GTR 2e (GTS/GTR2 family) uses the encrypted mode: cryptFlags 0x80,
        # authFlags 0x00 → 82 00 02 01 00, then 83 00 <AES>.
        for _attempt in range(3):
            await self._write_char(client, auth,
                                   bytes([0x82, 0x00, 0x02, 0x01, 0x00]))
            challenge = await wait_auth(
                lambda v: (v[1] & 0x0F) == 0x02 and len(v) >= 19, 4.0)
            if challenge is not None:
                break
        if challenge is None:
            # Older mode (authFlags 0x08) for other Huami models.
            legacy = True
            self.log("No encrypted challenge; trying the standard mode…")
            for _attempt in range(3):
                await self._write_char(client, auth, bytes([0x02, 0x08]))
                challenge = await wait_auth(
                    lambda v: (v[1] & 0x0F) == 0x02 and len(v) >= 19, 4.0)
                if challenge is not None:
                    break
        if challenge is None:
            raise WatchError(
                "The watch does not answer the authentication request "
                "(AES challenge). Bring the watch closer to the PC and try again.")
        if challenge[2] != 0x01:
            raise WatchError(
                f"Authentication request refused (code 0x{challenge[2]:02X})")
        self.log(f"← Auth: challenge received ({'0x02' if legacy else '0x82'})")

        rnd = challenge[3:19]
        enc = aes128_ecb_encrypt(key, rnd)
        cmd = 0x03 if legacy else 0x83
        flags = 0x08 if legacy else 0x00
        self.log("→ Auth: answer to the challenge (AES-128, mode "
                 + ("standard)" if legacy else "encrypted 0x80)"))
        reply = None
        for _attempt in range(2):
            await self._write_char(client, auth, bytes([cmd, flags]) + enc)
            reply = await wait_auth(lambda v: (v[1] & 0x0F) == 0x03 and len(v) >= 3, 6.0)
            if reply is not None:
                break
        if reply is None:
            raise WatchError(
                "The watch did not confirm the authentication (no reply to the "
                "challenge answer).")
        self.log(f"← Auth: {reply.hex(' ')}")
        if reply[2] != 0x01:
            code = reply[2]
            if code in (0x04, 0x07):
                raise WatchError(
                    f"The watch refused the authentication key (code "
                    f"0x{code:02X}). The watch is linked to a Zepp key: "
                    "get it with Tools › Get Key from Zepp Account.")
            raise WatchError(
                f"The watch refused the authentication (code 0x{code:02X})")
        self.log("Authentication successful ✔")
        try:
            await client.stop_notify(auth)
        except Exception:  # noqa: BLE001
            pass


class FaceUploader(WatchTask):
    """Uploads a face. `progress(percent, text)`: percent is None when the duration is unknown."""

    def __init__(self, payload: bytes, crc32: int, crc16: int, progress: Callable[[Optional[int], str], None],
                 **callbacks):
        super().__init__(**callbacks)
        self.payload = payload
        self.crc32 = crc32 & 0xFFFFFFFF
        self.crc16 = crc16 & 0xFFFF
        self.progress = progress
        self._answers: asyncio.Queue = asyncio.Queue()

    async def _work(self, client):
        chars = self._characteristics(client)
        self._client, self._ctrl, self._data = client, chars.get(CTRL_UUID), chars.get(DATA_UUID)
        if self._ctrl is None or self._data is None:
            raise WatchError("Amazfit service 1530 not found: this is not a GTR 2e "
                             "or the connection is incomplete. Try again.")
        await client.start_notify(self._ctrl, lambda _sender, v: self._answers.put_nowait(bytes(v)))
        if AUTH_UUID in chars:
            await self._authenticate(client, chars[AUTH_UUID])
        block = await self._ask_block_size()
        await self._announce(chars.get(CONFIG_UUID), block)
        await self._send_blocks(block)
        await self._finish()

    # ---------------------------------------------------------------- exchanges
    async def _command(self, buf: bytes, label: str):
        self.log(f"→ {label}: {buf.hex(' ')}")
        await self._client.write_gatt_char(self._ctrl, buf, response="write" in getattr(self._ctrl, "properties", []))

    async def _expect(self, cmd: int, timeout: float = RESPONSE_TIMEOUT) -> bytes:
        """Waits for 10 <cmd> xx; answers the CRC16 requests (0x03) on the way."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            try:
                v = await asyncio.wait_for(self._answers.get(), timeout=max(0.0, deadline - loop.time()))
            except asyncio.TimeoutError:
                raise WatchError(f"The watch stopped answering (0x{cmd:02X} expected)") from None
            if v[:3] == b"\x10\x03\x01":
                await self._command(bytes([0x04]) + self.crc16.to_bytes(2, "little"), "CRC16")
            elif v[:2] == bytes([0x10, cmd]):
                if cmd != REP_UPDATE_PROGRESS:  # one per block: too chatty
                    self.log(f"← 0x10 0x{cmd:02X}: {v.hex(' ')}")
                return v
            else:
                self.log(f"← (ignored) {v.hex(' ')}")

    async def _confirmed(self, cmd: int, what: str, reasons=(), timeout: float = RESPONSE_TIMEOUT):
        """Waits for the agreement of the watch. `reasons`: {error code: message}."""
        v = await self._expect(cmd, timeout)
        if len(v) >= 3 and v[2] != 0x01:
            raise WatchError(dict(reasons).get(v[2]) or f"{what} (code 0x{v[2]:02X}, answer {v.hex(' ')})")

    # -------------------------------------------------------------------- steps
    async def _ask_block_size(self) -> int:
        await self._command(bytes([CMD_REQUEST_PARAMETERS]), "D0 (parameters)")
        v = await self._expect(CMD_REQUEST_PARAMETERS)
        if len(v) < 6 or v[2] != 0x01:
            raise WatchError("The watch refused the parameter request")
        size = max(64, int.from_bytes(v[4:6], "little") or 4096)
        self.log(f"Announced block size: {size} bytes")
        return size

    async def _announce(self, config, block: int):
        size = len(self.payload).to_bytes(4, "little")
        if config is not None and self.payload[:4] == b"UIHH":
            buf = b"\x39\x00" + size + self.payload[18:22]
            self.log(f"→ Config 0x39: {buf.hex(' ')}")
            await self._client.write_gatt_char(config, buf, response="write" in getattr(config, "properties", []))
        await self._command(bytes([CMD_SEND_INFO, 0x08]) + size + self.crc32.to_bytes(4, "little")
                            + block.to_bytes(2, "little") + b"\0\0\1" + size, "D2 (info)")
        await self._confirmed(CMD_SEND_INFO, "Face information refused", {
            0x22: "Battery too low (below 25%): charge the watch",
            0x0B: "The watch refuses this face (code 0x0B). Most often it already has one with the same "
                  "number: read the face list again, then retry."})
        await self._command(bytes([CMD_START_TRANSFER, 0x01]), "D3 (start)")
        await self._confirmed(CMD_START_TRANSFER, "Transfer start refused", {
            ERR_NO_SPACE: WATCH_FULL})

    async def _send_blocks(self, block: int):
        """Sends the blocks the watch asks for, one after the other."""
        total, offset, last_percent, stuck = len(self.payload), 0, -1, 0
        packet = max(20, min(512, (getattr(self._client, "mtu_size", None) or 23) - 3))
        self.log(f"Packets of {packet} bytes")
        while offset < total:
            end = min(total, offset + block)
            for start in range(offset, end, packet):
                stop = min(end, start + packet)
                await self._send_packet(self.payload[start:stop])
                percent = stop * 100 // total
                if percent != last_percent:
                    last_percent = percent
                    self.progress(percent, f"Sending the face: {percent}%")
                await asyncio.sleep(0.002)
            v = await self._expect(REP_UPDATE_PROGRESS)
            asked = int.from_bytes(v[2:6], "little") if len(v) >= 6 else end
            stuck = stuck + 1 if asked <= offset else 0
            if stuck > MAX_RESENDS:
                raise WatchError("The watch keeps asking for the same part of the face. Bring it closer and try again.")
            offset = asked

    async def _send_packet(self, piece: bytes):
        for attempt in range(4):
            try:
                await self._client.write_gatt_char(self._data, piece, response=False)
                return
            except Exception as exc:  # noqa: BLE001 - the Bluetooth queue may be full for a moment
                if attempt == 3:
                    raise WatchError(f"The BLE write failed: {exc}") from exc
                await asyncio.sleep(0.02)

    async def _finish(self):
        self.progress(None, "The watch is checking the face (this can take 2 minutes or more)…")
        await self._command(bytes([CMD_COMPLETE_TRANSFER]), "D5 (end of transfer)")
        await self._confirmed(CMD_COMPLETE_TRANSFER, "The watch refused the end of the transfer", timeout=FINAL_TIMEOUT)
        await self._command(bytes([CMD_FINALIZE]), "D6 (finalize)")
        await self._confirmed(CMD_FINALIZE, "The watch refused to finish", {
            ERR_UNPACK: WATCH_FULL + "\n\nIf it still fails with more free space, the file itself is damaged."}, FINAL_TIMEOUT)


class FaceManager(WatchTask):
    """Lists, shows or deletes the faces on the watch.

    `action`: "list", "delete" or "activate". The list is always read again after the
    operation, so `result(numbers, active)` receives the real state.
    The numbers returned by the watch fit in 16 bits.
    """

    def __init__(self, action: str, ident: int, result, **callbacks):
        super().__init__(**callbacks)
        self.action, self.ident, self.result = action, int(ident), result

    async def _work(self, client):
        chars = self._characteristics(client)
        cfg, chunk = chars.get(CONFIG_UUID), chars.get(CHUNK_UUID)
        if cfg is None or (self.action == "delete" and chunk is None):
            raise WatchError("This device does not allow its faces to be managed.")
        if AUTH_UUID in chars:
            await self._authenticate(client, chars[AUTH_UUID])
        queue: asyncio.Queue = asyncio.Queue()
        await client.start_notify(cfg, lambda _s, v: queue.put_nowait(bytes(v)))

        async def answer(match, what):
            loop = asyncio.get_running_loop()
            deadline = loop.time() + 8.0
            while True:
                try:
                    v = await asyncio.wait_for(queue.get(), max(0.01, deadline - loop.time()))
                except asyncio.TimeoutError:
                    raise WatchError(f"The watch did not answer ({what}).") from None
                if match(v):
                    return v

        async def read_ids():
            await self._write_char(client, cfg, bytes([0xFF, 3, 0, 0, 0]))
            body, index = b"", 0
            while True:                     # 80 <version> <flag> <rank> <data>
                v = await answer(lambda v: len(v) > 4 and v[0] == 0x80, "face list")
                if v[3] != index:
                    raise WatchError("Incomplete face list, try again.")
                body, index = body + v[4:], index + 1
                if v[2] >> 6 in (2, 3):
                    break
            if len(body) < 6 or body[:4] != b"\x03\0\0\0" or body[4] not in (1, 2):
                raise WatchError("The watch refused to give the list of its faces.")
            raw = body[6:]
            return [int.from_bytes(raw[i:i + 4], "little") for i in range(0, len(raw) - 3, 4)]

        async def read_active():
            await self._write_char(client, cfg, bytes([0xFE, 0, 1]))
            v = await answer(lambda v: v[:4] == bytes([0x10, 0xFE, 0, 1]), "active face")
            return int.from_bytes(v[-4:], "little") if len(v) >= 9 else None

        target = self.ident.to_bytes(4, "little")
        if self.action == "activate":
            await self._write_char(client, cfg, bytes([0xFE, 0, 0]) + target)
            v = await answer(lambda v: v[:4] == bytes([0x10, 0xFE, 0, 0]), "activation")
            if len(v) < 5 or v[4] != 1:
                raise WatchError("The watch refused to show this face.")
            await asyncio.sleep(1.0)
        elif self.action == "delete":
            if await read_active() == self.ident:
                raise WatchError("This face is on display right now. Show another one "
                                  "before deleting it.")
            # a single packet, type 2: 00 C2 00, then 3F <count> <number>
            await client.write_gatt_char(
                chunk, bytes([0, 0xC2, 0, 0x3F, 1]) + target, response=False)
            await asyncio.sleep(2.0)

        ids, active = await read_ids(), await read_active()
        self.result(ids, active)
        if self.action == "delete" and self.ident in ids:
            raise WatchError("The watch did not delete this face.")
        if self.action == "activate" and active != self.ident:
            raise WatchError("The watch did not show this face.")


# --------------------------------------------------------------------- scan
class Found:
    """BLE device found. `rssi` is None if it is paired with Windows but does
    not advertise (normal for a watch that is already connected)."""

    def __init__(self, device, name: str, rssi: Optional[int]):
        self.device = device
        self.name = name
        self.rssi = rssi


async def _paired():
    """BLE devices paired with Windows: [(address, name)]."""
    from winrt.windows.devices.bluetooth import BluetoothLEDevice
    from winrt.windows.devices.enumeration import DeviceInformation
    selector = BluetoothLEDevice.get_device_selector_from_pairing_state(True)
    infos = await DeviceInformation.find_all_async_aqs_filter(selector)
    # identifier: BluetoothLE#BluetoothLE<adapter>-<device address>
    return [(i.id.rsplit("-", 1)[-1].upper(), i.name) for i in infos if i.name]


HUAMI = 0x0157                  # Bluetooth manufacturer code of Amazfit devices
UNNAMED = "Amazfit (name not received)"


def _is_watch(name: str) -> bool:
    return any(k in name.lower() for k in ("amazfit", "gtr", "ac1903"))


async def _scan(timeout: float = 6.0):
    """Returns (devices, number of devices heard, even without a name)."""
    found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    out = []
    for device, adv in found.values():
        name = (device.name or getattr(adv, "local_name", "") or "").strip()
        if not name and HUAMI in (getattr(adv, "manufacturer_data", None) or {}):
            name = UNNAMED                      # the watch sometimes advertises without its name
        if not name:
            continue
        rssi = int(adv.rssi) if adv.rssi is not None else -999
        out.append(Found(device, name, rssi))
    seen = {d.device.address.upper() for d in out}
    try:
        for address, name in await _paired():
            if address not in seen:
                out.append(Found(BLEDevice(address, name, None), name, None))
    except Exception:  # the list of advertisements is still usable
        traceback.print_exc()
    out.sort(key=lambda d: (not _is_watch(d.name), -(d.rssi if d.rssi is not None else -999),
                            d.name.lower()))
    return out, len(found)


def scan_devices(timeout: float = 6.0):
    return asyncio.run(_scan(timeout))
