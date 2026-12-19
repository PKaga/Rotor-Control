<img width="1054" height="498" alt="image" src="https://github.com/user-attachments/assets/b5029dd4-8387-43e4-bc90-53add1d9b37f" />

# RotorControl

Antenna rotator control for amateur radio (Windows, Python 3, PyQt5).

## Start
1. Install Python 3 from python.org (tick "Add python.exe to PATH").
2. Double-click `run.bat`. The first start downloads PyQt5 and pyserial.
3. Controller type "Simulator", press Connect, and click the map to try it without hardware.

`build_exe.bat` makes a stand-alone `RotorControl.exe` (run `run.bat` once first).
`create_shortcut.bat` puts a RotorControl shortcut with the program icon on the desktop.
The icon is drawn by the program; `python tools/make_icon.py` rebuilds `rotorcontrol/data/icon.ico`.

## First use with a real rotator
Tested only against emulated controllers on Linux, not on real hardware or on Windows.
Be able to cut the controller's power during the first tests.

1. Install the USB-serial driver for your controller (FTDI, CH340, CP210x, Prolific).
2. Pick the port, then the controller type, or press Auto-detect. Auto-detect sends position
   queries in each protocol and no move commands, but a controller may misread another
   protocol's bytes, so choose the type by hand if you know it.
3. Set **Travel** to your rotator's real mechanical range. 0-450 only if it has overlap.
4. Compare the shown heading with the controller's display. Correct with **Az offset**.
5. Test STOP (button or Esc) during a short +45 degree move before using map clicks.

Untick "Click map to rotate" to look around the map without moving the antenna.

## Controllers
| Type | Default baud | Elevation |
|---|---|---|
| Yaesu GS-232A/B and compatibles (K3NG, ERC-M, RadioArtisan) | 9600 | yes |
| EasyComm II | 9600 | yes |
| SPID Rot2Prog / MD-01 / MD-02 | 600 | yes |
| SPID Rot1Prog | 1200 | no |
| Hy-Gain DCU-1 / Rotor-EZ / ERC | 4800 | no |
| Green Heron RT-21 | 4800 | no |
| Prosistel Control Box D, Combi-Track | 9600 | no (azimuth only here) |
| Hamlib `rotctld` (anything else), port = `host:4533` | - | yes |

The app needs position feedback. An original DCU-1 without an add-on that reports position
will not work.

## Using it
- Layout: Antenna, Controller, Station, Map overlays, Map and Log are dock widgets. Drag their title
  bars to rearrange, stack or float them; **View** shows hidden ones and has **Reset layout**.
  The layout is saved on exit.
- Themes: **Theme** menu - Midnight (blue), Night Red (keeps night vision), Graphite Amber.
  They are plain files in `rotorcontrol/themes/*.qss` that you can edit.
- Own themes (like qt-material's "create new themes"): **Theme > Theme editor** opens a panel where you
  start from any theme, change colours with live preview and **Save theme**. Themes are `.xml` files in
  `%APPDATA%\RotorControl\themes` using qt-material's colour format (`primaryColor`, `secondaryColor`, ...
  plus all of RotorControl's own colour names). **Import XML** also reads files made with the Material
  Color Tool or taken from qt-material's themes folder; missing colours are derived. Put extra style
  rules into `%APPDATA%\RotorControl\custom.qss` to apply them to every theme.
- Map: wheel zooms, drag pans, click selects the square and asks Rotate / Cancel before turning
  to its centre
  (4 characters; 6 characters when zoomed far in). Azimuthal view shows headings as straight lines.
- Turn box: degrees (`135`), locator (`PM95`) or callsign (`JA1XYZ`). "Long path" applies to
  map clicks, locators and callsigns.
- Compass: click near the rim to turn there.
- Log: time is stamped in UTC when you press Add; azimuth and distance are filled in.
  If Grid is empty, a 4-character locator for the callsign's country is filled in and the entry is
  marked `[grid est.]` (a country-centre guess; such grids are left out of the ADIF export).
  Export to CSV or ADIF.
- Desktop widget: small always-on-top compass with STOP; drag it anywhere. There is also a
  tray icon. Closing the main window quits the program and the widget.

Settings and log are stored in `%APPDATA%\RotorControl`.

## Timing and safety
- Position is polled every 200 ms (adjustable, 100-900). The status bar shows the controller's
  reply time. SPID at 600 baud needs about 0.4 s per reading.
- If the heading stops changing for 8 s before reaching the target, STOP is sent and a warning
  shown. After a lost link the app reconnects but does not resume the movement.
- Software STOP cannot work if the cable or PC fails. Your controller's own limits remain the
  real protection.

## Map data
Borders: Natural Earth via the world-atlas package (political borders, not exact DXCC
boundaries). Prefixes and callsign lookup: `cty.csv` by AD1C (country-files.com), copied from
the QLog project. Replace `rotorcontrol/data/cty.csv` with a newer one at any time.

## Tests
`pip install pytest`, then `python -m pytest tests`. The serial protocol tests need Linux/macOS.
