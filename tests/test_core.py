"""Logic and UI without Maya."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6 import QtCore, QtTest, QtWidgets
from PySide6.QtCore import Qt

from ddl_abc_exporter import window as window_module
from ddl_abc_exporter.host import StandaloneHost
from ddl_abc_exporter.options import (START_END, TIME_SLIDER, AbcOptions, OptionsError,
                                      build_job, pre_roll_end)
from ddl_abc_exporter.help_dialog import HelpDialog
from ddl_abc_exporter.maya_install import options_from_option_vars, read_option_vars
from ddl_abc_exporter.settings import (AbcSettings, ExportItem, item_name_for,
                                       load_options, prune_descendants, save_options)

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class FakeMaya(StandaloneHost):
    in_maya = True
    slider = (101.0, 391.0)
    picked = ["|char|hand_L", "|char|hand_R"]
    path = "D:/shot/a_v01.ma"

    def query_range(self, mode):
        return self.slider if mode == TIME_SLIDER else None

    def scene_path(self):
        return self.path

    def default_directory(self):
        return "D:/shot/cache"

    def native_options(self):
        return AbcOptions(uvWrite=True)

    def selection(self):
        return list(self.picked)

    def missing(self, objects):
        return [o for o in objects if "gone" in o]

    def add_scene_listener(self, callback):
        return [1]

    def remove_scene_listener(self, jobs):
        pass


class LogicTest(unittest.TestCase):
    def test_job(self):
        options = AbcOptions(uvWrite=True, attrs=["a.b"], preRoll=True, preRollFrames=11,
                             preRollStep=5, step=2, sampleEnabled=True)
        self.assertEqual(
            build_job(options, 101, 391, "C:\\x y\\a.abc", ["|a", "|b"]),
            "-frameRange 90 100 -step 5 -preRoll -frameRange 101 391 -step 2 "
            "-frameRelativeSample -0.2 -frameRelativeSample 0 -frameRelativeSample 0.2 "
            '-attr a_b -uvWrite -dataFormat ogawa -root |a -root |b -file "C:/x y/a.abc"')

    def test_invalid_job(self):
        for options, start, end, roots in (
                (AbcOptions(), 5, 1, ["|a"]), (AbcOptions(step=0), 1, 5, ["|a"]),
                (AbcOptions(sampleEnabled=True, sampleLow=-2), 1, 5, ["|a"]),
                (AbcOptions(preRoll=True, preRollFrames=0), 1, 5, ["|a"]),
                (AbcOptions(), 1, 5, [])):
            with self.assertRaises(OptionsError):
                build_job(options, start, end, "C:/a.abc", roots)

    def test_pre_roll_end(self):
        self.assertEqual(pre_roll_end(0, 101, 1), 100)
        self.assertEqual(pre_roll_end(0, 10, 3), 9)
        self.assertAlmostEqual(pre_roll_end(0, 1, 0.1), 0.9)

    def test_prune(self):
        self.assertEqual(prune_descendants(["|a|b", "|a", "|ab", "|a|b|c", "|a"]), ["|a", "|ab"])

    def test_names(self):
        self.assertEqual(item_name_for(["|g|ns:hand"], ["Hand", "hand2"]), "hand3")

    def test_validate(self):
        good = ExportItem("a", ["|a"])
        def settings(**changes):
            return AbcSettings(**{"folder": "D:/x", **changes})
        settings().validate([good])
        for doc, items in ((settings(folder="x"), [good]), (settings(), []),
                           (settings(), [good, ExportItem("A", ["|b"])]),
                           (settings(prefix="a/"), [good]), (settings(), [ExportItem("a")]),
                           (settings(), [ExportItem(" ", ["|a"])]),
                           (settings(), [ExportItem("a", ["|a"], START_END, 5, 1)])):
            with self.assertRaises(OptionsError):
                doc.validate(items)

    def test_file(self):
        doc = AbcSettings("s.ma", "D:/캐시", "v01_", "_x",
                          [ExportItem("a", ["|a"], TIME_SLIDER, 3, 9, False)],
                          AbcOptions(worldSpace=True))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "new", "x.json")
            doc.save(path)
            self.assertEqual(AbcSettings.load(path), doc)
            for bad in ("{", "[]", "{}", '{"version": 99}',
                        json.dumps({**doc.to_dict(), "items": [{"name": "a"}]})):
                path.write_text(bad, encoding="utf-8")
                with self.assertRaises(ValueError):
                    AbcSettings.load(path)


    def test_option_files(self):
        options = AbcOptions(step=2, attrs=["a"], worldSpace=True)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "o.json")
            save_options(path, options)
            self.assertEqual(load_options(path), options)
            AbcSettings(options=options).save(path)  # a whole settings file works too
            self.assertEqual(load_options(path), options)
            for bad in ("[]", "{}", '{"options": {"step": "x"}}', '{"options": {"attrs": [1]}}'):
                path.write_text(bad, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_options(path)

    def test_maya_prefs(self):
        text = """optionVar
 -sv "Alembic_exportAttr" "shop,vray"
 -fa "Alembic_exportEvaluateEverys"
 -fva "Alembic_exportEvaluateEverys" 0.5
 -fva "Alembic_exportEvaluateEverys" 2
 -iva "Alembic_exportEnableFrameRelativeSamples" 1
 -fva "Alembic_exportLowFrameRelativeSamples" -0.4
 -sv "Alembic_exportPostJobCallbackMel" "print \\"a\\\\n\\";"
 -iv "Alembic_exportUVWrite" 1
 -iv "Alembic_exportWriteUVSets" 0
 -iv "somethingElse" 1;"""
        self.assertEqual(options_from_option_vars(read_option_vars(text)), AbcOptions(
            step=0.5, sampleEnabled=True, sampleLow=-0.4, attrs=["shop", "vray"], uvWrite=True,
            postJobCallbackMel='print "a\\n";'))


class WindowTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.host = FakeMaya()
        self.window = self.make(self.host)
        self.warnings = []
        self.answer = True

    def make(self, host):
        window = window_module.ExporterWindow(host, prefs_file=self.folder / "prefs.json")
        window._warn = lambda text: self.warnings.append(text)
        window._ask = lambda text: self.answer
        return window

    def rows(self):
        t = self.window.table
        return [[t.item(y, x).text() for x in range(1, 6)] for y in range(t.rowCount())]

    def test_add_and_edit(self):
        w = self.window
        self.assertTrue(w.options.options().uvWrite)
        w._add_item()
        w.prefix.setText("v01_")
        self.assertEqual(self.rows(), [
            ["hand_L", "2", "101-391 (Time Slider)", "v01_hand_L.abc", "Ready"]])
        self.host.slider = (1.0, 50.0)
        w._sync_scene()
        self.assertEqual(w.start.value(), 1)
        self.assertFalse(w.start.isEnabled())
        w.mode.setCurrentIndex(0)
        w.mode.activated.emit(0)
        w.end.setValue(20)
        QtTest.QTest.keyClicks(w.name, "body")  # replaces the selected name
        self.assertEqual(self.rows()[0][:3], ["body", "2", "1-20"])
        self.host.slider = (7.0, 8.0)
        w._sync_scene()
        self.assertEqual(self.rows()[0][2], "1-20")

    def test_items(self):
        w = self.window
        for _ in range(3):
            w._add_item()
        w._duplicate()
        self.assertEqual([r[0] for r in self.rows()], ["hand_L", "hand_L2", "hand_L3", "hand_L32"])
        w._move(-1)
        w._delete()
        self.assertEqual([r[0] for r in self.rows()], ["hand_L", "hand_L2", "hand_L3"])
        w.table.selectRow(0)
        self.assertEqual(w.name.text(), "hand_L")
        self.host.picked = ["|char|gone"]
        w._take_selection(replace=False)
        self.assertEqual(w.objects.count(), 3)
        self.assertIn("not in scene", w.objects.item(2).text())
        w.objects.item(0).setSelected(True)
        w._remove_objects()
        self.assertEqual(w._item.objects, ["|char|hand_R", "|char|gone"])
        self.host.picked = []
        w._add_item()
        self.assertEqual(len(self.warnings), 1)

    def test_standalone_add(self):
        w = self.window = self.make(StandaloneHost())
        w._add_empty_item()
        w._add_empty_item()
        QtTest.QTest.keyClicks(w.name, "body")  # replaces the selected name
        self.assertEqual([r[:3] for r in self.rows()],
                         [["item", "0", "1-24 (Time Slider)"], ["body", "0", "1-24 (Time Slider)"]])
        self.assertTrue(w.detail.isEnabled())
        w.folder.setText("D:/x")
        w.export_all.click()
        self.assertIn("Object가 없습니다", self.warnings[0])

    def test_check_cell(self):
        w = self.window
        w._add_item()
        w.show()
        rect = w.table.visualItemRect(w.table.item(0, 0))
        item = w._settings.items[0]
        for x in range(1, rect.width(), 5):
            before = item.enabled
            QtTest.QTest.mouseClick(w.table.viewport(), Qt.LeftButton,
                                    pos=QtCore.QPoint(rect.x() + x, rect.center().y()))
            self.assertNotEqual(item.enabled, before)
        w._check_all(False)
        self.assertFalse(w.export_checked.isEnabled())
        self.assertTrue(w.export_all.isEnabled())
        self.assertEqual(w.table.item(0, 1).foreground().color().alpha(), 80)
        w.hide()

    def test_document(self):
        w = self.window
        w._add_item()
        self.assertEqual(w.settings_path.text(), "D:/shot/cache/abc_export.json")
        cache = (self.folder / "cache").as_posix()
        w.folder.setText(cache)
        self.assertEqual(w.settings_path.text(), cache + "/abc_export.json")
        w.prefix.setText("v01_")
        self.assertNotEqual(w._state(), w._saved_state)
        self.assertTrue(w._save())
        self.host.slider = (5.0, 6.0)  # scene changes are not unsaved work
        self.host.path = "D:/shot/b.ma"
        w._sync_scene()
        self.assertEqual(w._state(), w._saved_state)
        self.assertEqual(w.windowTitle(), "DDL Abc Exporter v0.1.0 - D:/shot/b.ma")

        other = self.make(StandaloneHost())
        other.open_file(cache + "/abc_export.json")
        self.assertEqual(other.scene.text(), "D:/shot/a_v01.ma")
        self.assertEqual(other.folder.text(), cache)
        self.assertTrue(other.options.options().uvWrite)
        self.assertEqual(other.table.item(0, 4).text(), "v01_hand_L.abc")
        self.assertEqual(other._state(), other._saved_state)
        other._own_file = None  # a foreign file is only replaced when confirmed
        self.answer = False
        self.assertFalse(other._save())
        other.open_file(cache + "/none.json")
        self.assertEqual(len(self.warnings), 1)

    def test_every_option_round_trips(self):
        panel = self.window.options
        options = AbcOptions(step=2, sampleEnabled=True, sampleLow=-0.5, sampleHigh=0.5,
                             preRoll=True, preRollFrames=7, preRollStep=3,
                             attrs=["a"], attrPrefixes=["p"])
        for name in (*panel.flags, *panel.callbacks):
            setattr(options, name, True if name in panel.flags else name)
        panel.set_options(options)
        self.assertEqual(panel.options(), options)

    def test_missing_plugin(self):
        w = self.window
        w._add_item()
        w.folder.setText(self.folder.as_posix())
        self.assertIn("AbcExport", w.plugin_button.text())
        self.host.plugin_status = lambda: (False, "nowhere")
        w.export_all.click()
        self.assertIsNone(w._run)
        self.assertIn("nowhere", self.warnings[0])
        self.assertIn("Not found", w.plugin_button.text())

    def test_progress(self):
        w = self.window
        w._add_item()
        w._add_item()
        w._run_items, w._began, w._stage, w._frame = w._settings.items, 0, "x", ""
        w._ranges, w._fraction = [(1, 90), (1, 10)], [0.0, 0.0]
        w._on_event({"event": "progress", "index": 0, "frame": 46})
        self.assertEqual(w.bar.value(), 450)
        self.assertIn("frame 46 / 90", w.bar.format())
        w._on_event({"event": "item", "index": 0, "status": "Done", "seconds": 1})
        self.assertEqual(w.bar.value(), 900)
        self.assertTrue(w.bar.format().startswith("90%   1 / 2"))

    def test_help(self):
        dialog = HelpDialog()
        self.assertEqual([dialog.topics.item(y).text() for y in range(dialog.topics.count())],
                         ["사용법", "Common Options", "AbcExport 플러그인"])
        dialog.topics.setCurrentRow(1)
        self.assertIn("Write Face Sets", dialog.view.toPlainText())

    def test_prefs(self):
        self.window.options.flags["worldSpace"].setChecked(True)
        self.window.local.setChecked(True)
        self.window.close()
        again = self.make(self.host)
        self.assertTrue(again.options.options().worldSpace)
        self.assertTrue(again.local.isChecked())


if __name__ == "__main__":
    unittest.main()
