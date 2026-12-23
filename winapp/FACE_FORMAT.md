# Amazfit GTR 2 / GTR 2e watch face format (UIHH v2)

Matching tool: `wf_format.py` (Python + Pillow).

## Customize a face

The easiest way is **File › Open…** in ZeppFace. On the command line:

```
python wf_format.py extract  my_face.bin  my_face
python wf_format.py preview  my_face  preview.png
python wf_format.py build    my_face  my_face_new.bin --watch gtr2e --id 900002
```

1. `extract` creates `my_face\face.json` and `my_face\images\0001.png…`.
2. Change the PNG files (keep the transparency) and/or the positions in the JSON file.
3. `build` compresses the file and draws the selection thumbnail again
   (`--keep-preview` keeps the one of the folder).
4. In ZeppFace: **Watch › Install .bin File As Is…**, or **File › Open Exported
   Folder…** to continue with the modified folder.

Useful rules:

- The screen is 454 × 454, origin at the top left. Images are numbered from 1, without
  gaps. To add some, continue the numbering.
- A digit set is 10 consecutive images (0 to 9): `ImageIndex` is the first one and
  `ImagesCount` is 10. Weekdays: 7 images; months as images: 12.
- `--watch` only changes the declared model: 59 = GTR 2, 64 = GTR 2e.
- To create a face, the simplest is to start from an extracted folder and to replace
  images and sections of the JSON file.
- Folders exported by earlier versions (`cadran.json`) can still be read.

## File structure

All integers are little-endian.

| Position | Content |
|---|---|
| 0–39 | header, **never compressed** |
| 40–end | body, compressed or not (not compressed if byte 40 is `FF`) |

Once the body is decompressed:

| Position | Type | Content |
|---|---|---|
| 0 | 6 bytes | `UIHH` `02 00` |
| 11 | u8 | 1 |
| 12 | u32 | depends on the face, purpose unknown (`Header12`) |
| 16 | u16 | watch model: 59 or 64 |
| 18 | u32 | face number (the one in the file name, e.g. 51929); the GTR 2e keeps only 16 bits of it (900001 → 48033) |
| 22 | u32 | varies, purpose unknown (`Header22`) |
| 32 | u32 | size of the decompressed body (raw size − 40) |
| 75 | u8 | 1 |
| 76 | u32 | size of the largest parameter section |
| 80 | u32 | size of the section table |
| 84 | u32 | `0x30` |
| 88 | | section table, then sections, then image table, then images |

Bytes that are not listed are `FF`.

### Compression

QuickLZ level 3, in independent blocks of 4096 bytes:

- 9-byte block header: `4F` (compressed) or `4E` (stored), size of the compressed block
  including the header (u32), decompressed size (u32);
- the final remainder (less than 4096 bytes) is appended **raw, without a header**. One
  of the faces studied (Medieval) compresses this remainder too; reading handles both.
- Constraints of the original encoder, respected here: match distance ≥ 3, and no match
  starting in the last 10 bytes of a block.

### Parameters

Encoded like Protocol Buffers: key = `number << 3 | type`, where type 0 = variable-length
integer (negative values on 64 bits), 2 = sub-element preceded by its length, 5 = 32-bit float.

The section table starts with entry 1: {1: total size of the sections, 2: number of
images + 1}. The next ones give {1: position, 2: length}.

| Section | JSON name | Purpose |
|---|---|---|
| 3 | `Background` | background and thumbnail |
| 4 | `DialFace` | time: digits, hands or bars |
| 5 | `System` | status icons, date, activities |
| 6 | `Widgets` | areas that can be changed on the watch |
| 7 | `Shortcuts` | tap zones |
| 10 | `ScreenIdle` | idle screen |

The complete list of fields is in `_SCHEMA_TEXT` (`wf_format.py`). The names are those of
AmazFit Watchface Editor. The main ones:

- **Hand**: `X`,`Y` = rotation center (0 = center of the screen); `Pointer.Coordinates` =
  pivot inside the image; `Cover` = image on top; `StartAngle`/`EndAngle` = travel.
- **Digits**: `Image.X/Y`, `Alignment` (Left, Center, Right), `Spacing` (can be negative),
  `PaddingZero`; `CombingMode: Follow` = right after the previous element.
- **Activity.Type**: Battery, Steps, Calories, HeartRate, PAI, Distance, StandUp, Weather,
  UVindex, AirQuality, Humidity, Sunrise, WindForce, Altitude, AirPressure, Stress,
  ActivityGoal, FatBurning.
- **ImageProgress**: one image per level (`Single`) or cumulative (`Continuous`).

### Images

The table gives one u32 offset per image, counted from the end of the table, including
1 to 4 bytes of `FF` padding (alignment on 4). Each image is:

`42 4D FF FF`, width u32, height u32, 32, 24, 1, then the BGRA pixels (4 bytes), from top
to bottom.

## Image order

The main background (`BackgroundImageIndex`) must be image no. 1, as in every official face
studied. With the background in second position, the GTR 2e showed a black screen for all the
test faces that contain a `System` section; a face without that section was still displayed.

## Validation

- Compressed Atlas face, once decompressed = raw version, byte for byte.
- 6 files out of 7 rebuilt (before compression) byte for byte; Medieval differs only by 4
  padding bytes, and by the related size and positions.
- An uncompressed modified face is read without error by AmazFit Watchface Editor.
- A face made with this tool (GTR 2e, number 900001) installs on a real GTR 2e.
- **Not tested**: a face made for the GTR 2 and declared again as GTR 2e.

Limits of the preview: sample values, system fonts, no drawn progress bars; status icons are
only shown in the editor.
