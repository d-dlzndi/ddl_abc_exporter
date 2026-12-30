"""Alembic export options: data model, validation, and AbcExport job string.

Pure Python (no Maya, no Qt), so saved options can be reused by a headless
mayapy process. Behaviour mirrors Maya 2025's performAlembicExport.mel and
doAlembicExportArgList.mel.
"""
import math
import re
from dataclasses import asdict, dataclass, field, fields
from typing import List

# Cache time range modes. Values match the Alembic_exportCacheTimeRanges optionVar.
RENDER_SETTINGS = 1
TIME_SLIDER = 2
START_END = 3
CURRENT_FRAME = 4

# (field name, UI label, AbcExport job flag) in the order Maya shows them.
# "verbose" is a flag of the command itself, not of the job.
ADVANCED_FLAGS = (
    ("verbose", "Verbose", None),
    ("noNormals", "No Normals", "-noNormals"),
    ("renderableOnly", "Renderable Only", "-ro"),
    ("stripNamespaces", "Strip Namespaces", "-stripNamespaces"),
    ("uvWrite", "UV Write", "-uvWrite"),
    ("writeColorSets", "Write Color Sets", "-writeColorSets"),
    ("writeFaceSets", "Write Face Sets", "-writeFaceSets"),
    ("wholeFrameGeo", "Whole Frame Geo", "-wholeFrameGeo"),
    ("worldSpace", "World Space", "-worldSpace"),
    ("writeVisibility", "Write Visibility", "-writeVisibility"),
    ("filterEulerRotations", "Filter Euler Rotations", "-eulerFilter"),
    ("writeCreases", "Write Creases", "-autoSubd"),
    ("writeUVSets", "Write UV Sets", "-writeUVSets"),
)

CALLBACKS = (
    ("perFrameCallbackMel", "Per Frame Callback MEL:", "-melPerFrameCallback"),
    ("postJobCallbackMel", "Post Job Callback MEL:", "-melPostJobCallback"),
    ("perFrameCallbackPython", "Per Frame Callback Python:", "-pythonPerFrameCallback"),
    ("postJobCallbackPython", "Post Job Callback Python:", "-pythonPostJobCallback"),
)


class OptionsError(ValueError):
    """The options cannot be turned into a valid AbcExport job."""


@dataclass
class TimeRange:
    mode: int = TIME_SLIDER
    # For modes other than START_END these are the last values read from a scene.
    start: float = 1.0
    end: float = 24.0
    step: float = 1.0
    sampleEnabled: bool = False
    sampleLow: float = -0.2
    sampleHigh: float = 0.2


@dataclass
class AbcOptions:
    """Defaults are Maya's factory settings."""

    ranges: List[TimeRange] = field(default_factory=lambda: [TimeRange()])
    preRoll: bool = False
    preRollStart: float = 0.0
    preRollStep: float = 1.0
    attrs: List[str] = field(default_factory=list)
    attrPrefixes: List[str] = field(default_factory=list)
    verbose: bool = False
    noNormals: bool = False
    renderableOnly: bool = False
    stripNamespaces: bool = False
    uvWrite: bool = False
    writeColorSets: bool = False
    writeFaceSets: bool = False
    wholeFrameGeo: bool = False
    worldSpace: bool = False
    writeVisibility: bool = False
    filterEulerRotations: bool = False
    writeCreases: bool = False
    writeUVSets: bool = False
    perFrameCallbackMel: str = ""
    postJobCallbackMel: str = ""
    perFrameCallbackPython: str = ""
    postJobCallbackPython: str = ""

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        known = {f.name for f in fields(cls)}
        range_keys = {f.name for f in fields(TimeRange)}
        values = {k: v for k, v in data.items() if k in known}
        ranges = [
            TimeRange(**{k: v for k, v in r.items() if k in range_keys})
            for r in values.pop("ranges", [])
        ]
        return cls(ranges=ranges or [TimeRange()], **values)


def fmt(value):
    """Format a number the way Maya's table does: 101, -0.2, 1.5."""
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def pre_roll_end(start, first_frame, step):
    """Last pre-roll frame that is still before the first cached frame."""
    if step <= 0 or start >= first_frame:
        return start
    return start + (math.ceil((first_frame - start) / step - 1e-9) - 1) * step


def adjust_overlaps(ranges, index):
    """Trim or drop the ranges that overlap ranges[index].

    Returns a new list; the inputs are not modified. Trimmed ranges become
    START_END because they no longer match the scene value they came from.
    """
    cur = ranges[index]
    before, after = [], []
    for r in ranges[:index]:
        if r.start >= cur.start:
            continue
        if r.end >= cur.start:
            end = pre_roll_end(r.start, cur.start, r.step)
            r = TimeRange(**{**asdict(r), "end": end, "mode": START_END})
        before.append(r)
    for r in ranges[index + 1:]:
        if r.end <= cur.end:
            continue
        if r.start <= cur.end:
            # Mirror image of pre_roll_end: step backwards from the range end.
            start = -pre_roll_end(-r.end, -cur.end, r.step)
            r = TimeRange(**{**asdict(r), "start": start, "mode": START_END})
        after.append(r)
    return before + [cur] + after


def _quote(text):
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def build_job(options, file_path, roots):
    """Return the string for ``cmds.AbcExport(jobArg=...)``.

    ``roots`` must be explicit: AbcExport writes the entire scene when no
    -root is given, which is never what an "export selection" wants.
    """
    if not roots:
        raise OptionsError("export할 오브젝트가 없습니다.")
    if not file_path:
        raise OptionsError("파일 경로가 없습니다.")

    args = []
    first = options.ranges[0].start
    if options.preRoll:
        if options.preRollStep <= 0:
            raise OptionsError("Pre-Roll Step은 0보다 커야 합니다.")
        if options.preRollStart >= first:
            raise OptionsError("Pre-Roll Start는 첫 번째 캐시 프레임보다 앞이어야 합니다.")
        end = pre_roll_end(options.preRollStart, first, options.preRollStep)
        args += ["-frameRange", fmt(options.preRollStart), fmt(end),
                 "-step", fmt(options.preRollStep), "-preRoll"]

    for r in options.ranges:
        label = f"{fmt(r.start)}-{fmt(r.end)}"
        if r.start > r.end:
            raise OptionsError(f"[{label}] Start가 End보다 큽니다.")
        if r.step <= 0:
            raise OptionsError(f"[{label}] Step은 0보다 커야 합니다.")
        args += ["-frameRange", fmt(r.start), fmt(r.end)]
        if r.step != 1:
            args += ["-step", fmt(r.step)]
        if r.sampleEnabled:
            if not -r.step <= r.sampleLow <= 0:
                raise OptionsError(f"[{label}] Low는 -Step ~ 0 사이여야 합니다.")
            if not 0 <= r.sampleHigh <= r.step:
                raise OptionsError(f"[{label}] High는 0 ~ Step 사이여야 합니다.")
            for sample in (r.sampleLow, 0, r.sampleHigh):
                args += ["-frameRelativeSample", fmt(sample)]

    for attr in options.attrs:
        args += ["-attr", re.sub(r"\W", "_", attr, flags=re.ASCII)]
    for prefix in options.attrPrefixes:
        args += ["-attrPrefix", re.sub(r"\W", "_", prefix, flags=re.ASCII)]

    args += [flag for name, _, flag in ADVANCED_FLAGS if flag and getattr(options, name)]
    args += ["-dataFormat", "ogawa"]
    for name, _, flag in CALLBACKS:
        if getattr(options, name):
            args += [flag, _quote(getattr(options, name))]
    for root in roots:
        args += ["-root", root]
    args += ["-file", _quote(file_path.replace("\\", "/"))]
    return " ".join(args)
