"""Checks the window inside a real Maya GUI session, then quits Maya.

Opens its own Maya (see README). Results go to the file in DDL_CHECK_LOG.
"""
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

sys.path.insert(0, os.environ["DDL_CHECK_ROOT"])


def check(say):
    from maya import cmds
    from PySide6 import QtTest
    import ddl_abc_exporter

    folder = Path(tempfile.mkdtemp(prefix="ddl_check_"))
    os.environ["USERPROFILE"] = str(folder)  # keeps the user's own preferences out

    def wait(condition):
        end = time.time() + 50
        while not condition() and time.time() < end:
            QtTest.QTest.qWait(50)
        return condition()

    cmds.file(new=True, force=True)
    cube = cmds.polyCube(name="hand")[0]
    cmds.setKeyframe(cube, attribute="tx", time=1, value=0)
    cmds.setKeyframe(cube, attribute="tx", time=9, value=8)
    cmds.polySphere(name="body")
    cmds.playbackOptions(minTime=2, maxTime=6)

    loaded = lambda: cmds.pluginInfo("AbcExport", query=True, loaded=True)
    loaded_before = loaded()
    window = ddl_abc_exporter.show()
    warnings = []
    window._warn = warnings.append
    window._ask = lambda text: True
    assert ddl_abc_exporter.show() is window
    say("title", window.windowTitle())
    window.folder.setText((folder / "abc").as_posix())
    window.prefix.setText("v01_")
    cmds.select("hand.f[0]")
    window._add_item()
    cmds.select("bodyShape")
    window._add_item()
    assert [i.objects for i in window._settings.items] == [["|hand"], ["|body"]], window._settings
    cmds.playbackOptions(minTime=3)
    cmds.currentTime(5)
    assert wait(lambda: window._settings.items[0].start == 3), "scriptJob did not fire"
    window._select_in_scene()
    assert cmds.ls(selection=True) == ["body"]
    window._host.channel_box_attributes()

    usable, detail = window._host.plugin_status()
    assert usable, detail
    assert loaded() == loaded_before, "opening the window must not load the plug-in"
    say("plug-in loaded before:", loaded_before)
    if loaded_before:
        cmds.unloadPlugin("AbcExport")  # exporting has to load it
        assert window._host.plugin_status()[0]
    cmds.optionVar(intValue=("Alembic_exportWorldSpace", 1))
    window._load_maya_options()
    assert window.options.options().worldSpace
    window.options.callbacks["perFrameCallbackPython"].setText("import time; time.sleep(0.15)")

    for mode in (window.local, window.background):
        frames = set()
        listen = window._on_frame
        window._on_frame = lambda e, listen=listen: (frames.add(e["frame"]), listen(e))
        mode.setChecked(True)
        for old in (folder / "abc").glob("*.abc"):
            old.unlink()
        window.export_all.click()
        assert window._run is not None, warnings
        kind = type(window._run).__name__
        assert wait(lambda: window._run is None), window.log_view.toPlainText()
        states = [window.table.item(y, 5).text() for y in range(2)]
        assert states == ["Done", "Done"], window.log_view.toPlainText()
        files = sorted(p.name for p in (folder / "abc").glob("*"))
        assert files == ["abc_export.json", "v01_body.abc", "v01_hand.abc"], files
        assert len(frames) >= 3, frames
        window._on_frame = listen
        assert window.bar.value() == 1000, window.bar.format()
        say(kind, "OK", window.bar.format())
    assert cmds.file(query=True, sceneName=True) == ""
    assert cmds.file(query=True, modified=True)
    assert cmds.currentTime(query=True) == 5
    assert warnings == [], warnings
    window.grab().save(os.environ["DDL_CHECK_LOG"] + ".png")
    window.close()
    assert not window.isVisible() and not window._listeners
    assert (folder / ".ddl_abc_exporter" / "settings.json").is_file()

    old = {n: m for n, m in sys.modules.items() if n.startswith("ddl_abc_exporter.")}
    again = ddl_abc_exporter.show()
    assert again is not window and again.isVisible()
    stale = [n for n, m in old.items() if sys.modules.get(n) is m]
    assert not stale, stale
    current = sys.modules["ddl_abc_exporter.window"]
    assert type(again) is current.ExporterWindow
    assert current.maya_ops is sys.modules["ddl_abc_exporter.maya_ops"]
    again.close()
    say("MAYA GUI OK")


def main():
    from maya import cmds
    with open(os.environ["DDL_CHECK_LOG"], "w", encoding="utf-8") as log:
        def say(*text):
            print(*text, file=log, flush=True)
        try:
            check(say)
        except BaseException:
            say(traceback.format_exc())
    cmds.quit(force=True)


if __name__ == "__main__":
    main()
