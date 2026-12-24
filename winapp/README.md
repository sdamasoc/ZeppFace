# ZeppFace for Windows — custom watch faces for the Amazfit GTR 2e

Windows application that creates or edits faces in the **UIHH v2** format of the GTR 2e,
installs them over Bluetooth LE and manages those already on the watch.

## Start

| Method | Command |
|---|---|
| **Standalone program** (nothing to install) | double-click `ZeppFace.exe` (to build it, see the [main page](../README.md)) |
| From the sources | `pip install -r requirements.txt` then `python zeppface.py` |

`ZeppFace.exe` contains Python, Pillow, bleak and the interface: it runs on Windows 10/11
without Python (about 17 MB).

## Before connecting the watch

1. **Turn off Bluetooth on the phone**, otherwise the watch stays connected to the Zepp app.
2. **Do not pair the watch with Windows**: ZeppFace connects to it directly. If it is already
   paired and the connection fails, remove that pairing in **Settings › Bluetooth & devices**.
3. Watch battery above 25% and room for one more face.
4. **Authentication key**: the GTR 2e only accepts the installation service (1530) after an
   AES-128 authentication on service `FEE1` (`00000009`). Zepp creates the key during the first
   pairing and keeps it on its servers. In the **Tools** menu, or in the **Watch** tab:

   - **Get Key from Zepp Account…**: enter the e-mail and password of the Zepp account (created
     with e-mail + password, not Google/Apple/Facebook). ZeppFace queries the Zepp API, lists the
     devices of the account and saves the chosen key in `zeppface_key.txt`. The credentials are
     **neither saved nor sent elsewhere** and the session is closed right away.
   - **Enter Key…**: paste the key (32 hexadecimal characters, with or without `0x`, for example
     from a tool such as huami-token).

   Without a saved key, ZeppFace tries the factory key `0123456789@ABCDE` (only valid if the
   watch was never paired with Zepp, or after a factory reset).

## The window

- **Menu bar**: File, Edit, View, Watch, Tools, Help. Alt + the underlined letter opens a menu.
  Entries that make no sense at the moment are grayed out.
- **Preview** on the left; **Face** (elements and settings) and **Watch** tabs on the right.
- **Status bar**: state of the watch, last message, progress, state of the current face.
  ZeppFace connects to the watch only during an operation: *ready* means that it was found and
  will be contacted when needed, *connected* that an operation is running.

| Shortcut | Action | Shortcut | Action |
|---|---|---|---|
| Ctrl+N | New | Ctrl+E | Add element |
| Ctrl+O | Open | Del | Delete element |
| Ctrl+S | Save | Ctrl+1 / Ctrl+2 | Face / Watch tab |
| Ctrl+Shift+S | Save as | Ctrl+I | Idle screen |
| Ctrl+W | Close face | F5 / F6 | Find watch / read list |
| Ctrl+Z / Ctrl+Y | Undo / redo | F9 | Install current face |
| Arrows | Move the element | F1 | User guide |

## Create or edit a face

- **New** starts from a simple model (background, hands, day); **Open…** loads a `.bin` file,
  compressed or not. Everything is then edited in the same way.
- **Save** writes again the file chosen with **Save As…**. A face opened from another source is
  never overwritten silently: Save then asks for a file.
- Click an element in the preview or in the list, drag it, or move it with the arrow keys. A
  warning shows an element that goes beyond the round screen.
- **Background**: gradient, **Photo…**, **Reframe…**, darkening.
- **Hands**: style and color (applied to all the hands of the clock).
- **Digits**: font, weight, size, color, spacing, alignment, leading zeros, data shown. Changing
  the font of an official face draws its digits again; another element that shared them does not
  change.
- **Add…** sorts the elements by category and shows the result before adding.
- **Data** (steps, distance, battery, heart rate, weather…): unit (list or typed, 6 characters at
  most) and icon. The icon moves with the digits; choose it in the list to place it separately.
  “--” is shown when there is no measurement.
- **Date**: digits or words, in English or French, as one block or part by part.
- **Weather**: temperature and 29 weather icons, in the order of the official faces. The watch
  receives the weather from the phone.
- **Gauges**: bar, segments, arc, ring or needle; one per data and per screen.
- **GPX track**: outline read from a `.gpx` file. It is a fixed image drawn in the background: the
  watch has no “last outing” data. Neither the position nor the times are kept.
- **Digital time**: hours and minutes, with or without seconds. Separator from the list or typed
  (3 characters at most); `h` gives 10h09m30. It moves as a block, or part by part from the list.
- **Frame**: width, height, corners, color, opacity, border; drag the bottom right corner to resize
  it. A frame is always above the background and below the other elements. When moved, it carries
  what lies on it (unless the box is unticked).
- **Edit › Shift Hue of the Whole Face…** changes all the colors at once; click a thumbnail to
  replace one image.
- **Idle screen** edits that screen separately.
- **File** also exports the images and the structure (PNG + JSON), opens an exported folder again,
  or saves the preview.

The current face is kept automatically and comes back at the next start, unless it is closed with
**File › Close Face**. A photo can be reframed as long as the face stays open; afterwards it has to
be chosen again.

The watch has no “frame” element: frames are drawn in the background image of the `.bin` file. They
stay editable when a file saved by ZeppFace is opened again on this PC; elsewhere, or if the file was
changed, they are part of the background. Likewise, the separator and font of the whole time can only
be set at once for a time added by ZeppFace.

### Frame a photo

Drag to move, use the wheel or the slider to zoom, and the slider or the 90° button to rotate. The
photo always covers the whole round screen.

## Install and manage the faces of the watch

1. **Find Watch** (6 s), then choose it.
2. **Install on Watch** sends the current face. **Watch › Install .bin File As Is…** sends a file
   without changing it.
3. **Read List** shows the faces on the watch and the one on display. **Show on Watch** displays
   another one, **Delete from Watch…** removes one after confirmation. The face on display and the
   built-in faces (numbers up to 999) cannot be deleted.
4. **Edit Face…** (or a double-click) opens an added face in the editor. When it is installed,
   ZeppFace offers to replace the old version: the new one is installed and shown first, the old one
   deleted afterwards. **No** keeps both.

The watch never returns the file of a face. ZeppFace therefore keeps a copy of those it installs
(`zeppface_faces\<number>.bin`); for the others it asks once for the folder of the `.bin` file.
Built-in faces cannot be edited.

The watch only gives numbers. ZeppFace knows the name and picture of the faces it opened, saved or
installed; **Tools › Recognize Faces from My Files…** looks for the others in a folder of `.bin` files.

The watch keeps only 16 bits of the number: 900001 becomes 48033. ZeppFace therefore gives numbers from
60000 to 65400, different from those it knows.

## What is generated

- 88-byte UIHH v2 header (SHAKE128 hash on 7 bytes of the name `zeppface`, `deviceId` 64, sizes,
  offsets), TLV parameters 3 (background + thumbnail), 4 (analog dial: hours, minutes, seconds + cap),
  5 (date + activities), 10 (idle screen), offset table and BGRA resources aligned on 4 bytes.
- Images: 454 × 454 background **always first**, 2 × 2 transparent image (NoData), 306 × 306 thumbnail,
  hands 27 × 166 (hours) / 27 × 230 (minutes) / 7 × 217 (seconds) / 19 × 19 cap, then 10 digit images
  per element.
- CRC32 (zlib) of the whole file for `D2`, CRC16 CCITT-FALSE if the watch asks for it (`0x03`/`0x04`).

## New versions

At startup, ZeppFace reads the number of the latest release on GitHub. If it is newer, “Version … available” appears
in the status bar: click it to open the download page. **Help › Check for Updates…** does the same at any time.
Nothing is downloaded or installed automatically, and nothing about you or the watch is sent. To update, close
ZeppFace and replace `ZeppFace.exe` in its folder: faces and settings are kept.

## Files

| File | Purpose |
|---|---|
| `zeppface.py` | main window, menus, messages between threads |
| `zf_bars.py` | menu bar and status bar |
| `zf_watch.py` | Watch tab: search, face list, installation, log |
| `zf_account.py` | authentication key: storage, entry, Zepp dialog |
| `zf_help.py` | user guide, shortcuts, about |
| `zf_update.py` | looks for a newer version on GitHub |
| `zf_data.py` | data files, and renaming of those of earlier versions |
| `zf_ui.py` | look: colors, buttons, fields, dialogs |
| `wf_editor.py` | editor: selection, moves, changes, undo/redo |
| `wf_layout.py` | widgets of the editor |
| `wf_files.py` | open, save, export, work in progress |
| `wf_elements.py` | elements of a face, without interface |
| `wf_add.py` | “Add Element” dialog |
| `wf_parts.py` | units, icons, words, weather and gauges |
| `wf_glyphs.py` | drawing of the icons |
| `wf_gpx.py` | reading and drawing of GPX tracks |
| `wf_layers.py` | digital time, frames and tracks |
| `wf_crop.py` | round framing of photos |
| `wf_library.py` | names, thumbnails and numbers of the known faces |
| `wf_builder.py` | starting model, gradients, hands and digits |
| `wf_format.py` | reads and builds faces, compressed or not (see `FACE_FORMAT.md`) |
| `zf_ble.py` | Bluetooth LE (bleak): Huami authentication, service 1530, face management |
| `zf_aes.py` | AES-128-ECB in pure Python (answer to the challenge) |
| `zf_zepp.py` | key of the watch through the Zepp API (no external dependency) |
| `requirements.txt` | dependencies to run from the sources |

Data kept beside the program:

| File | Content |
|---|---|
| `zeppface_key.txt` | authentication key (private) |
| `zeppface_work.bin`, `.bin.json` | current face |
| `zeppface_faces.json`, `zeppface_faces\` | names, thumbnails, copies and settings of the known faces |
| `zeppface_design.json` | settings of the first version, used only if there is no current face |

The files named by the French versions (`zeppface_encours.bin`, `zeppface_cadrans`…) are renamed at the
first start.

## Huami authentication (service FEE1, characteristic `00000009`)

The GTR 2e belongs to the GTS/GTR2 family: it uses the **encrypted** authentication of Gadgetbridge
(`cryptFlags = 0x80`, `authFlags = 0x00`):

- `82 00 02 01 00` → `10 82 01 <16 random bytes>` (challenge);
- `83 00 <AES-128-ECB(key, random)>` → `10 83 01` (authenticated);
- wrong key → `10 83 04`/`10 83 07`.

ZeppFace falls back to the older mode (`02 08` / `03 08`) if the watch does not answer the encrypted one
(other Huami models). Without authentication the watch silently ignores `D0`.

## BLE protocol (service 1530)

- Service `00001530-0000-3512-2118-0009af100700`, control `…1531` (notify + write), data `…1532` (write
  without response), configuration `00000003-0000-3512-2118-0009af100700`.
- `D0` → `10 D0 01 00 <block size LE16>`, size read in `value[4..5]`.
- Configuration write `{39 00 size LE32 UIHH[18..21]}`, then `D2`:
  `[D2, 08, size LE32, crc32 LE32, block LE16, 0, 0, 1, size LE32]`.
- `10 D2 01` → `D3 01`; `10 D3 01` → blocks sent on 1532 in packets of `MTU − 3` bytes; the watch answers
  `10 D4 <offset LE32>` to ask for the next one; at the end: `D5` then `D6` → done.

- Errors: `10 D3 47` not enough space at the start; `10 D6 56` (“unzip failed” in the Zepp app) the watch received
  the whole face but has no room left to unpack it. The same file was accepted after deleting other faces.

## Face management (validated on a GTR 2e, firmware 1.7.3.1)

After authentication, on configuration `00000003`:

- list: `FF 03 00 00 00` → packets `80 01 <flag> <rank> …` (last one: flag `80` or `C0`), that is
  `03 00 00 00 <status> 00` then the numbers in LE32;
- face on display: `FE 00 01` → `10 FE 00 01 01 <number LE32>`;
- show a face: `FE 00 00 <number LE32>` → `10 FE 00 00 01`;
- delete, on `00000020`: `00 C2 00 3F 01 <number LE32>` → `10 00 C2 01 01 00 00`.

## Troubleshooting

A watch paired with Windows appears in the list (“paired”) even if it does not advertise, for example
because it is already connected.

| Symptom | Likely cause / action |
|---|---|
| “The watch does not answer the connection request” | Bring the watch closer, turn off Bluetooth on the phone, **remove the pairing of the watch in Windows**, then turn Bluetooth off and on. |
| “Amazfit service 1530 not found” | Not the right watch, or incomplete connection: try again. |
| Completely black face on the watch, visible thumbnail | File made by an earlier version (background as 2nd image): open it in ZeppFace and install it again. |
| “Battery too low (below 25%)” | Charge the watch. |
| “The watch is full” | Delete a face in the **Watch** tab or on the watch, then install again. Faces with a large gauge around the screen take the most space (about 11 MB once unpacked, against 2 to 3 MB). The watch gives no way to read its free space. |
| “The watch stopped answering (0xD0 expected)” | Most often the watch was not authenticated. Look in the log for `← Auth: 10 83 04`/`07` (wrong key) or a missing challenge. Set the Zepp key, check that Bluetooth is off on the phone, then try again. |
| “The watch refused the authentication key (code 0x07)” | The saved key is not the one of this watch (factory key although the watch was paired with Zepp, or key of another device). Use **Get Key from Zepp Account…** and choose the line with the MAC address of the watch, or enter the key again. |
| The Zepp account refuses the e-mail or password | It must be a Zepp account created with e-mail + password (not Google/Apple/Facebook) that has already been paired with the watch. |

## Validation notes

- The generated faces are read without error by AmazFit Watchface Editor (`main.exe --gtr2 47 --file`).
- On a real GTR 2e (2026-12-23): with the same content, a face whose background is the 2nd image stays black,
  and is displayed when the background is the 1st. Seen on screen: time, date in words, weather, battery, steps,
  heart rate, distance, sunrise and sunset, humidity, UV, pressure, wind, ring gauge (battery) and bar gauge
  (steps). Not seen yet: min/max temperatures, air quality, altitude, status icons (Bluetooth, alarm…), GPX track.
- Version 2.0 (English, menus, status bar, reorganized Bluetooth code): the messages sent to the watch are the
  same as before, byte for byte; used with a real GTR 2e.
