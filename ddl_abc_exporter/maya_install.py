"""Finding Maya, its AbcExport plug-in and its saved options without running it."""
import os
import re
from pathlib import Path

from .options import ADVANCED_FLAGS, CALLBACKS, AbcOptions

MAYA_VERSION = "2025"
PLUGIN = "AbcExport"


def find_mayapy():
    """Path of mayapy.exe, or None. DDL_MAYAPY overrides the search."""
    candidates = [os.environ.get("DDL_MAYAPY")]
    roots = [os.environ.get("MAYA_LOCATION")]
    try:
        import winreg
        key = rf"SOFTWARE\Autodesk\Maya\{MAYA_VERSION}\Setup\InstallPath"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:
            roots.append(winreg.QueryValueEx(handle, "MAYA_INSTALL_LOCATION")[0])
    except (ImportError, OSError):
        pass
    roots.append(rf"C:\Program Files\Autodesk\Maya{MAYA_VERSION}")
    candidates += [os.path.join(root, "bin", "mayapy.exe") for root in roots if root]
    return next((c for c in candidates if c and os.path.isfile(c)), None)


def find_plugin():
    """Path of the AbcExport plug-in file, or None."""
    folders = os.environ.get("MAYA_PLUG_IN_PATH", "").split(os.pathsep)
    mayapy = find_mayapy()
    if mayapy:
        folders.append(os.path.join(os.path.dirname(mayapy), "plug-ins"))
    files = (os.path.join(folder, PLUGIN + ".mll") for folder in folders if folder)
    return next((f.replace("\\", "/") for f in files if os.path.isfile(f)), None)


def user_prefs_file(documents):
    """Maya's userPrefs.mel, given the user's Documents folder."""
    root = os.environ.get("MAYA_APP_DIR") or os.path.join(documents, "maya")
    return Path(root, MAYA_VERSION, "prefs", "userPrefs.mel")


_OPTION_VAR = re.compile(
    r'-(iv|fv|sv|iva|fva|sva)\s+"Alembic_export(\w+)"\s+("(?:[^"\\]|\\.)*"|[-+.\deE]+)')
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r"}


def read_option_vars(text):
    """Alembic export optionVars in a userPrefs.mel, without their prefix.

    Array variables become lists. Maya leaves out variables at their default.
    """
    found = {}
    for kind, name, raw in _OPTION_VAR.findall(text):
        if raw.startswith('"'):
            value = re.sub(r"\\(.)", lambda m: _ESCAPES.get(m[1], m[1]), raw[1:-1])
        else:
            value = float(raw)
        if kind.endswith("a"):
            found.setdefault(name, []).append(value)
        else:
            found[name] = value
    return found


def options_from_option_vars(values):
    """AbcOptions equal to Maya's own Alembic export dialog.

    Pre-roll is left out: Maya stores an absolute frame, which has no meaning
    for items with their own ranges.
    """
    def get(name, default):
        value = values.get(name, default)
        if isinstance(value, (list, tuple)):  # one value per time range
            return value[0] if value else default
        return value

    options = AbcOptions(
        step=float(get("EvaluateEverys", 1.0)),
        sampleEnabled=bool(get("EnableFrameRelativeSamples", 0)),
        sampleLow=float(get("LowFrameRelativeSamples", -0.2)),
        sampleHigh=float(get("HighFrameRelativeSamples", 0.2)),
        attrs=[a for a in get("Attr", "").split(",") if a],
        attrPrefixes=[a for a in get("AttrPrefix", "").split(",") if a],
    )
    for name, _, _ in ADVANCED_FLAGS:
        # optionVars capitalise the field name: uvWrite -> UVWrite.
        var = "UVWrite" if name == "uvWrite" else name[0].upper() + name[1:]
        setattr(options, name, bool(get(var, 0)))
    for name, _, _ in CALLBACKS:
        setattr(options, name, get(name[0].upper() + name[1:], ""))
    return options
