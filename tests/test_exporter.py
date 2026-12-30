"""Run with: python -m unittest discover tests"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6 import QtWidgets
from ddl_abc_exporter.host import StandaloneHost
from ddl_abc_exporter.options import (CURRENT_FRAME, START_END, TIME_SLIDER, AbcOptions,
                                      OptionsError, TimeRange, adjust_overlaps,
                                      build_job, pre_roll_end)
from ddl_abc_exporter.options_widget import OptionsWidget
from ddl_abc_exporter.window import ExporterWindow

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def span(start, end, step=1.0):
    return TimeRange(START_END, start, end, step)


class FakeScene(StandaloneHost):
    slider = (101.0, 391.0)

    def query_range(self, mode):
        return {TIME_SLIDER: self.slider, CURRENT_FRAME: (5.0, 5.0)}.get(mode)


class OptionsTest(unittest.TestCase):
    def test_job(self):
        options = AbcOptions(ranges=[span(101, 391)], uvWrite=True, attrs=["a.b"],
                             preRoll=True, preRollStart=90, preRollStep=5)
        self.assertEqual(
            build_job(options, "C:\\x y\\a.abc", ["|a", "|b"]),
            "-frameRange 90 100 -step 5 -preRoll -frameRange 101 391 -attr a_b -uvWrite "
            '-dataFormat ogawa -root |a -root |b -file "C:/x y/a.abc"')

    def test_invalid(self):
        bad_sample = span(1, 5)
        bad_sample.sampleEnabled, bad_sample.sampleLow = True, -2
        for options in (AbcOptions(ranges=[span(5, 1)]), AbcOptions(ranges=[span(1, 5, 0)]),
                        AbcOptions(ranges=[bad_sample]),
                        AbcOptions(ranges=[span(1, 5)], preRoll=True, preRollStart=1)):
            with self.assertRaises(OptionsError):
                build_job(options, "C:/a.abc", ["|a"])
        with self.assertRaises(OptionsError):
            build_job(AbcOptions(), "C:/a.abc", [])

    def test_pre_roll_end(self):
        self.assertEqual(pre_roll_end(0, 101, 1), 100)
        self.assertEqual(pre_roll_end(0, 10, 3), 9)
        self.assertAlmostEqual(pre_roll_end(0, 1, 0.1), 0.9)

    def test_adjust(self):
        ranges = [span(1, 10), span(11, 20), span(21, 30), span(31, 40, 4)]
        ranges[1] = span(5, 33)
        self.assertEqual([(r.start, r.end) for r in adjust_overlaps(ranges, 1)],
                         [(1, 4), (5, 33), (36, 40)])

    def test_round_trip(self):
        options = AbcOptions(ranges=[span(1, 2), span(3, 4)], attrs=["x"], worldSpace=True)
        self.assertEqual(AbcOptions.from_dict(options.to_dict()), options)


class WidgetTest(unittest.TestCase):
    def setUp(self):
        self.widget = OptionsWidget(FakeScene())
        self.messages = []
        self.widget.message.connect(self.messages.append)

    def table(self):
        t = self.widget.table
        return [[t.item(y, x).text() for x in range(4)] for y in range(t.rowCount())]

    def edit(self, row, column, text):
        self.widget.table.item(row, column).setText(text)
        app.processEvents()

    def add_range(self):
        w = self.widget
        w.table.cellClicked.emit(w.table.rowCount() - 1, 0)
        app.processEvents()

    def test_matches_dialog(self):
        self.assertEqual(self.table(), [["101-391", "", "1", "0"], ["Add Range+", "", "", ""]])
        self.assertFalse(self.widget.start.isEnabled())

    def test_every_option_round_trips(self):
        r = TimeRange(START_END, 1, 9, 2, True, -0.5, 0.5)
        options = AbcOptions(ranges=[r], preRoll=True, preRollStart=-5, preRollStep=2,
                             attrs=["a", "b"], attrPrefixes=["p_"])
        for name in self.widget.flags:
            setattr(options, name, True)
        for name in self.widget.callbacks:
            setattr(options, name, name)
        self.widget.set_options(options)
        self.assertEqual(self.widget.options(), options)

    def test_add_edit_delete(self):
        self.add_range()
        self.assertEqual(self.table()[1], ["392-393", "", "1", "0"])
        self.edit(1, 0, "400 - 450")
        self.edit(1, 2, "2")
        self.edit(1, 3, "-0.1; 0.3")
        self.assertEqual(self.table()[1], ["400-450", "", "2", "-0.1; 0; 0.3"])
        self.assertEqual(self.widget.start.value(), 400)
        self.assertEqual(self.widget.high.value(), 0.3)
        self.widget._delete_row()
        self.widget._delete_row()
        self.assertEqual(len(self.widget.options().ranges), 1)
        self.assertEqual(len(self.messages), 1)

    def test_rejected_edits(self):
        before = self.table()
        self.edit(0, 0, "1-5")  # follows the time slider
        self.edit(0, 2, "0")
        self.edit(0, 2, "abc")
        self.edit(0, 3, "1;2;3")
        self.assertEqual(self.table(), before)
        self.assertEqual(len(self.messages), 4)

    def test_pre_roll(self):
        self.widget.pre_roll.click()
        self.assertEqual(self.table()[0], ["0-100", "Yes", "1", ""])
        self.edit(0, 0, "50-60")
        self.edit(0, 2, "10")
        self.assertEqual(self.table()[0], ["50-100", "Yes", "10", ""])
        self.add_range()
        self.assertFalse(self.widget.pre_roll.isEnabled())
        self.widget.table.selectRow(1)
        self.assertTrue(self.widget.pre_roll.isEnabled())

    def test_modes(self):
        self.widget.modes.button(START_END).click()
        self.assertTrue(self.widget.start.isEnabled())
        self.widget.modes.button(CURRENT_FRAME).click()
        self.assertEqual(self.table()[0][0], "5-5")
        self.add_range()
        self.widget.modes.button(CURRENT_FRAME).click()
        self.assertEqual(self.widget.options().ranges[1].mode, START_END)
        self.assertEqual(len(self.messages), 1)

    def test_scene_change(self):
        self.add_range()
        self.widget._host.slider = (101.0, 380.0)
        self.widget.sync_scene_ranges()
        self.assertEqual(self.table()[0][0], "101-380")
        self.assertEqual(self.widget._active, 1)
        self.widget._host.slider = (101.0, 392.0)
        for accept, expected in ((False, ["101-380", "392-393"]), (True, ["101-392", "393-393"])):
            self.widget._opts.ranges[0].mode = TIME_SLIDER
            self.widget._confirm_overlap = lambda: accept
            self.widget.sync_scene_ranges()
            self.assertEqual([row[0] for row in self.table()[:-1]], expected)

    def test_attributes(self):
        attrs = self.widget.attrs
        attrs.add(["a", "b", "a"])
        attrs.remove(["a"])
        self.assertEqual(attrs.names(), ["b"])


class WindowTest(unittest.TestCase):
    def test_settings_persist(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sub" / "settings.json"
            window = ExporterWindow(StandaloneHost(), settings_file=path)
            window.options.flags["worldSpace"].setChecked(True)
            window.folder.setText("D:/캐시")
            window.close()
            window = ExporterWindow(StandaloneHost(), settings_file=path)
            self.assertTrue(window.options.options().worldSpace)
            self.assertEqual(window.folder.text(), "D:/캐시")
            path.write_text("{broken", encoding="utf-8")
            window = ExporterWindow(StandaloneHost(), settings_file=path)
            self.assertEqual(window.options.options(), AbcOptions())


if __name__ == "__main__":
    unittest.main()
