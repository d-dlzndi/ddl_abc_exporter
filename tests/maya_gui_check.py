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
    from ddl_abc_exporter import window as module

    folder = Path(tempfile.mkdtemp(prefix="ddl_check_"))
    module.PREFS_FILE = folder / "prefs.json"
    module.ExporterWindow.__init__.__defaults__ = (None, module.PREFS_FILE)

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

    for mode in (window.local, window.background):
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
        say(kind, "OK")
    assert cmds.file(query=True, sceneName=True) == ""
    assert cmds.file(query=True, modified=True)
    assert cmds.currentTime(query=True) == 5
    assert warnings == [], warnings
    window.grab().save(os.environ["DDL_CHECK_LOG"] + ".png")
    window.close()
    assert not window.isVisible() and not window._listeners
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
