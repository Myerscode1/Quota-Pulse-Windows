"""Shared, reloadable drawing parameters for the companion and art review."""
import json
from pathlib import Path
from types import SimpleNamespace

PATH = Path(__file__).with_name("art.json")
LIMITS = dict(sleep_scale=(.9, 1.22), sleep_base=(197,203), sleep_desaturate=(0,1),
              sleep_purple_trim=(0,.15),
              flight_base=(194,198), flight_offset=(0,4), flight_amplitude=(0,3),
              right_ink_lift=(0,.5), turn_ms=(60,400), landing_ms=(80,1200),
              wake_ms=(60,2400), work_ms=(60,400), cooldown_ms=(0,250),
              badge_dx=(30,76), badge_gap=(4,16), badge_entry_ms=(120,180),
              badge_breath_s=(3,12), thumbnail_size=(52,100))


def read():
    data = json.loads(PATH.read_text(encoding="utf-8"))
    if set(data) != set(LIMITS) or any(type(data[k]) not in (int,float) or not lo <= data[k] <= hi
                                        for k,(lo,hi) in LIMITS.items()):
        raise ValueError("Invalid companion art parameters")
    for k in ("sleep_base","flight_base","badge_dx","badge_gap","thumbnail_size"):
        if type(data[k]) is not int:
            raise ValueError(f"{k} must use integer pixels")
    return SimpleNamespace(**data)


def updated(current):
    try:
        return read()
    except (OSError, ValueError):
        return current
