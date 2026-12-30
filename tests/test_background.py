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
from ddl_abc_exporter.hierarchy_dialog import HierarchyDialog, cached_nodes
from ddl_abc_exporter.host import StandaloneHost
from ddl_abc_exporter.options import START_END, TIME_SLIDER, AbcOptions
from ddl_abc_exporter.runs import find_mayapy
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
        self.wait(lambda: self.states(window)[0] == "Exporting")
        window.stop_button.click()
        self.wait(lambda: window._run is None)
        self.assertEqual(self.states(window), ["Done", "Skipped", "Skipped"])

        (cache / "final_a.abc").write_bytes(b"old")
        window.export_all.click()
        self.wait(lambda: self.states(window)[0] == "Exporting" and list(cache.glob(".*.abc")))
        window.stop_button.click()
        began = time.time()
        window.stop_button.click()
        self.assertLess(time.time() - began, 3)
        self.assertIsNone(window._run)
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

    def test_hierarchy(self):
        item = ExportItem("x", ["|char|hand", "|char|sword"])
        dialog = HierarchyDialog(self.scene, item, {"|char|body": ["몸"]})
        run = dialog._run
        dialog.show()
        self.wait(run.is_running)
        dialog.cancel.click()
        self.assertFalse(run.is_running())
        self.assertFalse(run.folder.exists())
        self.assertIsNone(cached_nodes(self.scene))

        dialog = HierarchyDialog(self.scene, item, {"|char|body": ["몸"]})
        self.wait(lambda: dialog._nodes)
        self.assertEqual(list(dialog._nodes), ["|char", "|char|body", "|char|hand"])
        self.assertIn("|char|sword", dialog.missing.text())
        self.assertEqual(dialog._nodes["|char|body"].text(1), "몸")
        dialog.search.setText("BOD")
        self.assertTrue(dialog._nodes["|char|hand"].isHidden())
        self.assertFalse(dialog._nodes["|char"].isHidden())
        dialog._nodes["|char|body"].setCheckState(0, dialog._nodes["|char|hand"].checkState(0))
        dialog.replace.click()
        self.assertEqual(sorted(dialog.objects), ["|char|body", "|char|hand"])

        cached = HierarchyDialog(self.scene, item, {})
        self.assertIsNone(cached._run)
        cached.reject()


if __name__ == "__main__":
    unittest.main()
