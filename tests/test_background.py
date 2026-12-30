"""The standalone window driving a real mayapy. Skipped without Maya 2025."""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6 import QtTest, QtWidgets

from ddl_abc_exporter import window as window_module
from ddl_abc_exporter.hierarchy_dialog import HierarchyDialog
from ddl_abc_exporter.host import StandaloneHost
from ddl_abc_exporter.options import START_END, TIME_SLIDER, AbcOptions
from ddl_abc_exporter.maya_install import find_mayapy
from ddl_abc_exporter.session import MayaSession
from ddl_abc_exporter.settings import AbcSettings, ExportItem

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

MAKE_SCENE = """
import os, maya.standalone; maya.standalone.initialize()
from maya import cmds
cmds.group(empty=True, name="char")
for i, name in enumerate(("hand", "body")):
    cmds.parent(cmds.polyCube(name=name)[0], "char")
    cmds.setKeyframe(name, attribute="tx", time=1, value=i); cmds.setKeyframe(name, attribute="tx", time=9, value=9)
cmds.playbackOptions(minTime=3, maxTime=8)
cmds.file(rename=os.environ["SCENE"]); cmds.file(save=True, type="mayaAscii")
maya.standalone.uninitialize()
"""


@unittest.skipUnless(find_mayapy(), "Maya 2025 is not installed")
class BackgroundTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.folder = Path(cls.temporary.name, "새 폴더")
        cls.folder.mkdir()
        cls.scene = (cls.folder / "샷 01.ma").as_posix()
        subprocess.run([find_mayapy(), "-c", MAKE_SCENE], check=True, capture_output=True,
                       env={**os.environ, "SCENE": cls.scene})
        tempfile.tempdir = str(cls.folder)  # requests must survive such a path too

    @classmethod
    def tearDownClass(cls):
        tempfile.tempdir = None
        cls.temporary.cleanup()

    def make(self, name, items, **options):
        window = window_module.ExporterWindow(StandaloneHost(),
                                              prefs_file=self.folder / name / "prefs.json")
        self.warnings = []
        window._warn = lambda text: self.warnings.append(text)
        window._ask = lambda text: True
        cache = self.folder / name
        path = cache / "abc_export.json"
        AbcSettings(self.scene, cache.as_posix(), "final_", "", items,
                    AbcOptions(**options)).save(path)
        window.open_file(str(path))
        return window, cache

    def wait(self, condition, seconds=50):
        end = time.time() + seconds
        while not condition() and time.time() < end:
            QtTest.QTest.qWait(20)
        self.assertTrue(condition())

    def states(self, window):
        return [window.table.item(y, 5).text() for y in range(window.table.rowCount())]

    def test_export_continues_after_failure(self):
        window, cache = self.make("run", [
            ExportItem("hand", ["|char|hand"], TIME_SLIDER, 1, 2),
            ExportItem("gone", ["|char|sword"]),
            ExportItem("off", ["|char|body"], enabled=False),
            ExportItem("몸", ["|char|body"], START_END, 1, 4)])
        (cache / "final_hand.abc").write_bytes(b"old")
        window.export_checked.click()
        self.assertFalse(window.export_all.isEnabled())
        self.wait(lambda: window._run is None)
        self.assertEqual(self.states(window), ["Done", "Failed", "Ready", "Done"],
                         window.log_view.toPlainText())
        self.assertEqual(sorted(p.name for p in cache.glob("*.abc")),
                         ["final_hand.abc", "final_몸.abc"])
        self.assertTrue((cache / "final_hand.abc").read_bytes().startswith(b"Ogawa"))
        self.assertEqual(window.table.item(0, 3).text(), "3-8 (Time Slider)")
        self.assertIn("|char|sword", window.log_view.toPlainText())
        self.assertEqual(self.warnings, [])

    def test_stop_and_kill(self):
        slow = "import time; time.sleep(0.5)"
        items = [ExportItem(n, ["|char|hand"], START_END, 1, 6) for n in "abc"]
        window, cache = self.make("stop", items, perFrameCallbackPython=slow)
        (cache / "final_a.abc").write_bytes(b"old")
        window.export_all.click()
        self.wait(lambda: "frame 3 / 6" in window.bar.format())
        self.assertIn("11%", window.bar.format())  # 2 of 18 frames
        window.stop_button.click()
        self.wait(lambda: window._run is None)
        self.assertEqual(self.states(window), ["Done", "Skipped", "Skipped"])

        (cache / "final_a.abc").write_bytes(b"old")
        window.export_all.click()
        self.wait(lambda: self.states(window)[0] == "Exporting" and list(cache.glob(".*.abc")))
        self.assertIn("Loaded", window.scene_status.text())
        window.stop_button.click()
        began = time.time()
        window.stop_button.click()
        self.assertLess(time.time() - began, 3)
        self.assertIsNone(window._run)
        self.assertIn("Not loaded", window.scene_status.text())
        self.assertEqual(self.states(window), ["Skipped"] * 3)
        self.assertEqual((cache / "final_a.abc").read_bytes(), b"old")
        self.assertEqual(list(cache.glob(".*.abc")), [])

    def test_unreadable_scene(self):
        window, cache = self.make("bad", [ExportItem("a", ["|a"])])
        bad = cache / "bad.mb"
        bad.write_bytes(b"not a scene")
        window.scene.setText(str(bad))
        window.export_all.click()
        self.wait(lambda: window._run is None)
        self.assertEqual(self.states(window), ["Failed"])
        self.assertIn("Failed", window.scene_status.text())

    def test_one_scene_for_everything(self):
        window, cache = self.make("shared", [
            ExportItem("x", ["|char|hand", "|char|sword"], START_END, 1, 4),
            ExportItem("y", ["|char|body"], START_END, 1, 4)])
        session = window._session
        opened = []
        session.event.connect(
            lambda e: opened.append(1) if e["event"] == "opening" else None)
        self.assertIn("Not loaded", window.scene_status.text())

        # cancelling the load from the card
        window.scene_button.click()
        self.assertEqual(window.scene_button.text(), "Cancel")
        self.assertIn("Loading", window.scene_status.text())
        window.scene_button.click()
        self.assertFalse(session.is_running())

        # cancelling it from the dialog
        item = window._settings.items[0]
        dialog = HierarchyDialog(session, self.scene, item, {})
        dialog.show()
        dialog.cancel.click()
        self.assertFalse(session.is_running())
        self.assertIn("Not loaded", window.scene_status.text())
        opened.clear()

        dialog = HierarchyDialog(session, self.scene, item, {"|char|body": ["몸"]})
        self.wait(lambda: dialog._nodes)
        self.assertEqual(list(dialog._nodes), ["|char", "|char|body", "|char|hand"])
        self.assertIn("|char|sword", dialog.missing.text())
        self.assertEqual(dialog._nodes["|char|body"].text(1), "몸")
        dialog.search.setText("BOD")
        self.assertTrue(dialog._nodes["|char|hand"].isHidden())
        self.assertFalse(dialog._nodes["|char"].isHidden())
        dialog.replace.click()
        self.assertEqual(dialog.objects, ["|char|hand"])
        self.assertIn("Loaded", window.scene_status.text())
        self.assertIn("not in scene", window.objects.item(1).text())
        window._edit(objects=dialog.objects)

        for _ in range(2):  # exports go on in the same scene
            window.export_all.click()
            self.wait(lambda: window._run is None)
            self.assertEqual(self.states(window), ["Done", "Done"])
        self.assertEqual(len(opened), 1)

        os.utime(self.scene, (1, 1))  # saved by someone else
        window._refresh_scene_status()
        self.assertIn("Changed on disk", window.scene_status.text())
        window.export_all.click()
        self.wait(lambda: window._run is None)
        self.assertEqual(self.states(window), ["Done", "Done"])
        self.assertEqual(len(opened), 2)

        folder = session.folder
        window.scene_button.click()
        self.assertFalse(session.is_running() or folder.exists())
        self.assertEqual(self.warnings, [])

    def test_worker_crash(self):
        session = MayaSession()
        events = []
        session.event.connect(events.append)
        session.open(self.scene)
        self.wait(lambda: session.nodes is not None)
        session._process.kill()
        self.wait(lambda: not session.is_running())
        self.assertEqual(events[-1]["event"], "fatal")
        self.assertTrue(session.error)
        session.open(self.scene)  # and it recovers
        self.wait(lambda: session.nodes is not None)
        session.close()


if __name__ == "__main__":
    unittest.main()
