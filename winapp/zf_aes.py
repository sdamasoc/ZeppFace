"""
zf_aes.py — AES-128 ECB (encryption only), without external dependencies.

Used for Huami authentication (service FEE1, characteristic 00000009): the
watch sends 16 random bytes, we answer AES-128-ECB(key, random bytes).
"""


def _gmul(a: int, b: int) -> int:
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return p


def _rotl8(x: int, n: int) -> int:
    return ((x << n) | (x >> (8 - n))) & 0xFF


def _build_sbox():
    inv = [0] * 256
    for x in range(1, 256):
        # x^254 = x^-1 in GF(2^8)
        r, b, e = 1, x, 254
        while e:
            if e & 1:
                r = _gmul(r, b)
            b = _gmul(b, b)
            e >>= 1
        inv[x] = r
    box = []
    for x in range(256):
        v = inv[x]
        box.append(v ^ _rotl8(v, 1) ^ _rotl8(v, 2) ^ _rotl8(v, 3) ^
                   _rotl8(v, 4) ^ 0x63)
    return box


SBOX = _build_sbox()
RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36]


def _expand_key(key: bytes):
    assert len(key) == 16
    w = [list(key[i:i + 4]) for i in range(0, 16, 4)]
    for i in range(4, 44):
        t = list(w[i - 1])
        if i % 4 == 0:
            t = t[1:] + t[:1]
            t = [SBOX[b] for b in t]
            t[0] ^= RCON[i // 4 - 1]
        w.append([w[i - 4][j] ^ t[j] for j in range(4)])
    return w


def _add_round_key(s, w, rnd):
    for c in range(4):
        for r in range(4):
            s[r][c] ^= w[rnd * 4 + c][r]


def _sub_bytes(s):
    for r in range(4):
        for c in range(4):
            s[r][c] = SBOX[s[r][c]]


def _shift_rows(s):
    for r in range(1, 4):
        s[r] = s[r][r:] + s[r][:r]


def _mix_columns(s):
    for c in range(4):
        a0, a1, a2, a3 = s[0][c], s[1][c], s[2][c], s[3][c]
        s[0][c] = _gmul(a0, 2) ^ _gmul(a1, 3) ^ a2 ^ a3
        s[1][c] = a0 ^ _gmul(a1, 2) ^ _gmul(a2, 3) ^ a3
        s[2][c] = a0 ^ a1 ^ _gmul(a2, 2) ^ _gmul(a3, 3)
        s[3][c] = _gmul(a0, 3) ^ a1 ^ a2 ^ _gmul(a3, 2)


def aes128_ecb_encrypt(key: bytes, block: bytes) -> bytes:
    """Encrypts one 16-byte block with AES-128-ECB (no padding)."""
    if len(key) != 16 or len(block) != 16:
        raise ValueError("AES-128: key and block must be 16 bytes long")
    w = _expand_key(key)
    s = [[block[c * 4 + r] for c in range(4)] for r in range(4)]
    _add_round_key(s, w, 0)
    for rnd in range(1, 10):
        _sub_bytes(s)
        _shift_rows(s)
        _mix_columns(s)
        _add_round_key(s, w, rnd)
    _sub_bytes(s)
    _shift_rows(s)
    _add_round_key(s, w, 10)
    return bytes(s[r][c] for c in range(4) for r in range(4))


if __name__ == "__main__":
    # FIPS-197 test vector
    k = bytes(range(16))
    p = bytes.fromhex("00112233445566778899aabbccddeeff")
    c = aes128_ecb_encrypt(k, p)
    print("FIPS-197:", c.hex())
    assert c.hex() == "69c4e0d86a7b0430d8cdb78070b4c55a", "AES check failed"
    print("OK")
