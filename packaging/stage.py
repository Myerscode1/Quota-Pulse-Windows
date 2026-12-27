"""Prepare a clean per-user Windows x64 installation tree from a stock CPython."""
from pathlib import Path
import shutil
import struct
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PY = Path(sys.base_prefix)
OUT = ROOT / ".build" / "payload"


def copy(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)


def prepare():
    if sys.platform != "win32" or sys.version_info[:3] != (3, 14, 8) or struct.calcsize("P") != 8:
        raise SystemExit("Use Windows CPython 3.14.8 x64 with Tcl/Tk to match NOTICE.txt")
    OUT.mkdir(parents=True, exist_ok=False)
    for item in ("desktop_pet.pyw", "pet_visuals.py", "pulse_runtime.py", "interaction_source.py",
                 "uia_attention.py", "start.cmd", "start-type-b.cmd",
                 "LICENSE", "NOTICE.txt", "ARTWORK.md", "PRIVACY.md",
                 "quota/CodexMeter.pyw", "quota/tray*.ps1", "assets/pet/*.gif",
                 "type_b/*.py", "type_b/*.pyw", "type_b/tray.ps1", "type_b/*.json",
                 "type_b/*.svg", "type_b/brand/*.png", "type_b/brand/*.json",
                 "type_b/dashboard/*.html", "type_b/dashboard/*.js", "type_b/dashboard/*.css",
                 "type_b/dashboard/runtime/*.txt", "type_b/dashboard/runtime/*.dll",
                 "type_b/dashboard/runtime/UsageHost.exe", "type_b/workspace_ui/bundle.js",
                 "type_b/workspace_ui/*.css", "type_b/workspace_ui/THIRD_PARTY.txt",
                 "type_b/workspace_ui/bklit/LICENSE", "motion/*.png",
                 "motion/pearl-dragon/*.png", "motion/pearl-dragon/*.json",
                 "motion/pearl-dragon/quota-poses.zip"):
        paths = list(ROOT.glob(item))
        if not paths:
            raise FileNotFoundError(item)
        for p in paths:
            copy(p, OUT / p.relative_to(ROOT))
    runtime = OUT / "runtime"
    for item in ("python.exe", "pythonw.exe", "python314.dll", "python3.dll",
                 "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"):
        copy(PY / item, runtime / item)
    for p in (PY / "DLLs").iterdir():
        if p.suffix in (".dll", ".pyd") and not p.name.startswith(("_test", "_ctypes_test")):
            copy(p, runtime / "DLLs" / p.name)
    for p in (PY / "Lib").rglob("*.py"):
        rel = p.relative_to(PY)
        if not set(rel.parts) & {"test", "tests", "__pycache__", "site-packages", "idlelib",
                                 "ensurepip", "turtledemo"}:
            copy(p, runtime / rel)
    for lib in ("tcl", "tk"):
        package, = (PY / "tcl").glob(f"lib{lib}9*.zip")
        copy(package, runtime / "tcl" / package.name)
        with zipfile.ZipFile(package) as z:
            (runtime / f"LICENSE-{lib}.txt").write_bytes(z.read(f"{lib}_library/license.terms"))
    # Ignore global PYTHONPATH, user site packages and registry Python paths.
    (runtime / "python314._pth").write_text("Lib\nDLLs\n.\n..\n", encoding="ascii")
    print("Staged", sum(p.is_file() for p in OUT.rglob("*")), "files")


if __name__ == "__main__":
    prepare()
