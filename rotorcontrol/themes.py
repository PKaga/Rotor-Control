"""Colour themes: Qt palette + a .qss style sheet per theme, plus the colours for map and compass."""
import os
import re
import xml.etree.ElementTree as ET
from string import Template

from PyQt5.QtGui import QColor, QPalette

DIR = os.path.join(os.path.dirname(__file__), "themes")

THEMES = {
    "Midnight": dict(
        file="midnight", bg="#161b22", panel="#1d242d", base="#0f141a", alt="#171e26", text="#d7dee7",
        dim="#8b97a6", border="#2d3743", accent="#1f6feb", on_accent="#ffffff", title="#8fb8e8",
        button="#222a34", hover="#2c3744", stop="#a4262c", stopb="#d9484f",
        mapbg="#0b0f14", sea="#142a40", land="#415a45", line="#9ab39d", field="#e0b04a",
        square="#7fa8c9", label="#f0cd7a", prefix="#ffffff", name="#b9c7bd", beam="#00dcff",
        target="#ffb02e", home="#ff5555", contact="#ff79c6", face="#0f151c", ring="#3a4654",
        tick="#8a97a6", dial="#c8d2dd"),
    "Night Red": dict(
        file="nightred", bg="#140606", panel="#1c0a0a", base="#0c0303", alt="#160707", text="#ff9a8f",
        dim="#b05a52", border="#4a1c1c", accent="#b3261e", on_accent="#ffe9e6", title="#ff6f61",
        button="#2a0e0e", hover="#3b1414", stop="#8c1a1a", stopb="#ff5252",
        mapbg="#080202", sea="#1a0808", land="#3d1514", line="#a54a42", field="#ff8a65",
        square="#c4554c", label="#ff9e80", prefix="#ffd0c8", name="#d9877e", beam="#ff3b30",
        target="#ffb199", home="#ffffff", contact="#ff8a80", face="#0c0303", ring="#5a2420",
        tick="#a8554c", dial="#ffa99f"),
    "Graphite Amber": dict(
        file="graphiteamber", bg="#1e1d1b", panel="#262522", base="#151412", alt="#1f1e1b",
        text="#e8dfcf", dim="#9b927f", border="#3a3832", accent="#d99a1e", on_accent="#151412",
        title="#f0b840", button="#2e2c28", hover="#3a3732", stop="#a33b1f", stopb="#e2603d",
        mapbg="#10100e", sea="#1c262b", land="#54503f", line="#b5ab8c", field="#f0b840",
        square="#8fa3a8", label="#ffd27a", prefix="#fff4dc", name="#cfc6ae", beam="#ffc247",
        target="#ff7043", home="#ff5252", contact="#7fd1b9", face="#151412", ring="#46433b",
        tick="#a39a85", dial="#e8dfcf"),
}
DEFAULT = "Midnight"
COLORS = dict(THEMES[DEFAULT])   # the active theme; map and compass read from here when painting
USER_DIR = None                  # folder with the user's own theme .xml files

UI_KEYS = [("bg", "Window background"), ("panel", "Panels, title bars"), ("base", "Input fields, table"),
           ("alt", "Alternate table rows"), ("text", "Text"), ("dim", "Dimmed text"), ("border", "Borders"),
           ("accent", "Accent"), ("on_accent", "Text on accent"), ("title", "Titles, highlights"),
           ("button", "Buttons"), ("hover", "Button hover"), ("stop", "STOP button"),
           ("stopb", "STOP button border")]
MAP_KEYS = [("mapbg", "Map background"), ("sea", "Sea"), ("land", "Land"), ("line", "Borders"),
            ("field", "Grid fields"), ("square", "Grid squares"), ("label", "Grid labels"),
            ("prefix", "DXCC prefixes"), ("name", "Country names"), ("beam", "Antenna beam, needle"),
            ("target", "Target"), ("home", "My QTH"), ("contact", "Logged contacts"),
            ("face", "Compass face"), ("ring", "Compass ring"), ("tick", "Compass ticks"),
            ("dial", "Compass letters")]
KEYS = [k for k, _ in UI_KEYS + MAP_KEYS]
# qt-material's seven colours (https://github.com/UN-GCPDS/qt-material) -> our names
QT_MATERIAL = {"primaryColor": "accent", "primaryLightColor": "title", "secondaryColor": "bg",
               "secondaryLightColor": "panel", "secondaryDarkColor": "base",
               "primaryTextColor": "on_accent", "secondaryTextColor": "text"}


def colour(value):
    """Validate a colour from a file: #rrggbb (or Android #aarrggbb). Nothing else reaches the style sheet."""
    v = str(value).strip()
    if re.fullmatch(r"#[0-9a-fA-F]{8}", v):
        v = "#" + v[3:]
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
        raise ValueError(f"Not a colour: {v[:30]!r}")
    return v.lower()


def mix(a, b, t):
    """Colour t of the way from a to b."""
    ca, cb = QColor(a), QColor(b)
    return QColor(*(round(x + (y - x) * t) for x, y in
                    ((ca.red(), cb.red()), (ca.green(), cb.green()), (ca.blue(), cb.blue())))).name()


def complete(partial):
    """Fill missing colours: first from qt-material's seven, then from the default theme."""
    c = {k: THEMES[DEFAULT][k] for k in KEYS}
    if all(k in partial for k in ("bg", "panel", "base", "text", "accent", "title", "on_accent")):
        bg, panel, base, text, acc, tit = (partial[k] for k in ("bg", "panel", "base", "text", "accent", "title"))
        c.update(alt=mix(bg, base, .5), dim=mix(text, bg, .45), border=mix(bg, text, .18), button=panel,
                 hover=mix(panel, text, .12), mapbg=base, sea=mix(base, acc, .12), land=mix(bg, text, .22),
                 line=mix(bg, text, .6), field=acc, square=tit, label=tit, prefix=text,
                 name=mix(text, bg, .45), beam=acc, face=base, ring=mix(bg, text, .18),
                 tick=mix(text, bg, .45), dial=text)
    c.update({k: v for k, v in partial.items() if k in KEYS})
    return c


def read_xml(path):
    """Read a theme: our own colour names and/or qt-material's seven. Raises ValueError."""
    if os.path.getsize(path) > 65536:
        raise ValueError("File is too large for a theme")
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        raise ValueError(f"Not valid XML: {exc}")
    found = {}
    for el in root.iter("color"):
        name = el.get("name")
        if name in QT_MATERIAL:
            found.setdefault(QT_MATERIAL[name], colour(el.text or ""))
        elif name in KEYS:
            found[name] = colour(el.text or "")
    mapped = dict(found)
    for el in root.iter("color"):               # our own names beat the qt-material ones
        if el.get("name") in KEYS:
            mapped[el.get("name")] = colour(el.text or "")
    if not mapped:
        raise ValueError("No theme colours found (expected <color name=\"primaryColor\"> and so on)")
    return complete(mapped)


def write_xml(path, colors):
    """Save a theme in qt-material's format, extended by all our colour names."""
    root = ET.Element("resources")
    for qt, ours in QT_MATERIAL.items():
        ET.SubElement(root, "color", name=qt).text = colors[ours]
    for k in KEYS:
        ET.SubElement(root, "color", name=k).text = colors[k]
    if hasattr(ET, "indent"):  # Python 3.9+
        ET.indent(root)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def set_user_dir(path):
    global USER_DIR
    USER_DIR = path
    os.makedirs(path, exist_ok=True)
    scan_user_themes()


def scan_user_themes():
    """Register every valid .xml in the user folder as a selectable theme."""
    for name in [n for n, t in THEMES.items() if t.get("custom")]:
        del THEMES[name]
    for f in sorted(os.listdir(USER_DIR or ".")) if USER_DIR else []:
        name = f[:-4]
        if f.lower().endswith(".xml") and name not in THEMES:
            try:
                THEMES[name] = dict(read_xml(os.path.join(USER_DIR, f)), custom=True)
            except (OSError, ValueError):
                pass


def _stylesheet(t, name):
    if t.get("file"):
        path = os.path.join(DIR, t["file"] + ".qss")
    else:                                   # custom colours: fill the template
        path = os.path.join(DIR, "template.qss")
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return ""
    if not t.get("file"):
        text = Template(text).safe_substitute({k: t[k] for k in KEYS}, name=name)
    if USER_DIR:                            # optional extra rules for any theme
        try:
            with open(os.path.join(os.path.dirname(USER_DIR), "custom.qss"), encoding="utf-8") as f:
                text += "\n" + f.read()
        except OSError:
            pass
    return text


def apply_colors(app, t, name):
    """Activate a colour set (a theme, or an unsaved preview from the theme editor)."""
    COLORS.clear()
    COLORS.update(t, name=name)
    app.setStyle("Fusion")
    pal = QPalette()
    for role, key in ((QPalette.Window, "bg"), (QPalette.WindowText, "text"), (QPalette.Base, "base"),
                      (QPalette.AlternateBase, "alt"), (QPalette.Text, "text"), (QPalette.Button, "button"),
                      (QPalette.ButtonText, "text"), (QPalette.Highlight, "accent"),
                      (QPalette.HighlightedText, "on_accent"), (QPalette.ToolTipBase, "panel"),
                      (QPalette.ToolTipText, "text"), (QPalette.PlaceholderText, "dim")):
        pal.setColor(role, QColor(t[key]))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        pal.setColor(QPalette.Disabled, role, QColor(t["dim"]))
    app.setPalette(pal)
    app.setStyleSheet(_stylesheet(t, name))


def apply_theme(app, name=DEFAULT):
    """Activate a theme by name. Unknown names fall back to the default."""
    name = name if name in THEMES else DEFAULT
    apply_colors(app, THEMES[name], name)
    return name
