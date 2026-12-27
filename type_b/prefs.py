"""Small, per-user preferences shared between desktop and panel processes."""
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

HOME = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "CodexMeter"
FILE = HOME / "type-b.json"
TRAY_FILES = {
    "tray_mode": ("tray-mode.txt", ("dual","short","weekly","auto","logo")),
    "tray_tip": ("tray-tip.txt", ("custom","native")),
}
DEFAULTS = dict(theme="dark", sleep=True, idle_minutes=10, reduced=False, quiet=False,
                focus=False, roam=False, pet_visible=True, unlimited_if_missing=False,
                daily_notice=True, short_notice=True, short_limit=20, daily_amounts={}, context_lead=20000)


def read():
    values = DEFAULTS.copy()
    try:
        obj = json.loads(FILE.read_text(encoding="utf-8"))
        for name, default in DEFAULTS.items():
            if type(obj.get(name)) is type(default):
                values[name] = obj[name]
    except (OSError, ValueError, AttributeError):
        pass
    try:
        values["language"] = (HOME / "language.txt").read_text(encoding="utf-8-sig").strip()
    except OSError:
        values["language"] = "zh"
    for key,(filename,choices) in TRAY_FILES.items():
        try:
            saved = (HOME / filename).read_text(encoding="utf-8-sig").strip()
        except (OSError,UnicodeError):
            saved = None
        values[key] = saved if saved in choices else choices[0]
    return values


def save(**changes):
    HOME.mkdir(parents=True, exist_ok=True)
    values = dict(read(), **changes)
    for key,(filename,choices) in TRAY_FILES.items():
        value = values.pop(key)
        if key in changes and value in choices:
            with NamedTemporaryFile("w",dir=HOME,encoding="ascii",delete=False) as f:
                f.write(value)
            Path(f.name).replace(HOME / filename)
    if changes.keys() <= TRAY_FILES.keys():
        return read()
    lang = values.pop("language")
    if "language" in changes:
        (HOME / "language.txt").write_text(lang, encoding="ascii")
    with NamedTemporaryFile("w", dir=HOME, encoding="utf-8", delete=False) as f:
        json.dump(values, f)
    Path(f.name).replace(FILE)
    return read()
