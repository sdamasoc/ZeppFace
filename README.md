# ZeppFace

Create, edit and install custom watch faces for the **Amazfit GTR 2e**, from Windows.

![ZeppFace](docs/screenshot.png)

- Edit existing `.bin` faces (UIHH v2 format, compressed or not) or create new ones.
- Add time, date, activity, weather, gauges, icons, frames, photos and GPX tracks.
- Install, show, replace and delete the faces of the watch over Bluetooth LE, without the phone.
- Undo/redo, live round preview, separate idle screen, work in progress kept automatically.
- Tells you when a new version is available; nothing is downloaded automatically.

## Quick start

**[Download ZeppFace.exe](https://github.com/sdamasoc/ZeppFace/releases/latest)** (Windows 10 or 11, nothing to
install). Put it in its own folder: it keeps its data beside it. The program is not signed, so Windows may show a
warning the first time.

Or run it from the sources, with Python 3.10 or later:

```
cd winapp
pip install -r requirements.txt
python zeppface.py
```

To build a standalone `ZeppFace.exe` (in `winapp\dist`):

```
pip install pyinstaller
cd winapp\build
pyinstaller --distpath ..\dist ZeppFace.spec
```

Before connecting the watch, turn off Bluetooth on the phone and do not pair the watch with Windows.
The watch also needs its authentication key: see the [user guide](winapp/README.md).

## Documentation

- [User guide, Bluetooth protocol and troubleshooting](winapp/README.md)
- [Watch face file format](winapp/FACE_FORMAT.md)

## Good to know

- Tested on a real GTR 2e (firmware 1.7.3.1). Other models are not supported.
- `zeppface_key.txt` contains the private key of your watch: never share it.
- Watch faces made by other people belong to their authors: ask before you publish a modified one.
- Unofficial project, not affiliated with Amazfit, Zepp Health or Huami. Use it at your own risk.

## Credits

The authentication follows what [Gadgetbridge](https://codeberg.org/Freeyourgadget/Gadgetbridge) and
[huami-token](https://codeberg.org/argrento/huami-token) documented. Field names of the face format come from
AmazFit Watchface Editor.

## License

[MIT](LICENSE)
