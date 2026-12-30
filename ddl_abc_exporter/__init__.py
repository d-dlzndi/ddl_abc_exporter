"""DDL Abc Exporter: batch Alembic export for Maya 2025 and standalone."""
import importlib
import sys

__version__ = "0.1.0"


def show():
    """Open the exporter inside Maya, with the code that is on disk now.

    A window that is already open is only raised, so its work is not lost.
    """
    import shiboken6

    package = sys.modules[__name__]
    loaded = sys.modules.get(f"{__name__}.window")
    window = getattr(loaded, "_window", None)
    if window is not None and shiboken6.isValid(window):
        if window.isVisible():
            window.raise_()
            window.activateWindow()
            return window
        window.deleteLater()

    prefix = f"{__name__}."
    for name in [n for n in sys.modules if n.startswith(prefix)]:
        del sys.modules[name]
        # "from . import x" would otherwise still find the old module here.
        package.__dict__.pop(name[len(prefix):], None)
    importlib.reload(package)
    return importlib.import_module(f"{__name__}.window").show()
