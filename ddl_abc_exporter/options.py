"""Alembic export options: data model, validation, and AbcExport job string.

Pure Python (no Maya, no Qt), so saved options can be reused by a headless
mayapy process. Behaviour mirrors Maya 2025's performAlembicExport.mel and
doAlembicExportArgList.mel.
"""
import math
import re
from dataclasses import asdict, dataclass, field
from typing import List

# Frame range modes. Values match the Alembic_exportCacheTimeRanges optionVar.
RENDER_SETTINGS = 1
TIME_SLIDER = 2
START_END = 3
CURRENT_FRAME = 4
MODE_LABELS = {START_END: "Start/End", TIME_SLIDER: "Time Slider",
               RENDER_SETTINGS: "Render settings", CURRENT_FRAME: "Current frame"}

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
class AbcOptions:
    """Options shared by every item. Defaults are Maya's factory settings.

    Pre-roll starts a number of frames before each item's own first frame
    (Maya's dialog uses one absolute frame), so it works for any range.
    """

    step: float = 1.0
    sampleEnabled: bool = False
    sampleLow: float = -0.2
    sampleHigh: float = 0.2
    preRoll: bool = False
    preRollFrames: float = 10.0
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
        """Unknown keys are ignored. Raises ValueError for a wrong type."""
        options = cls()
        for name, default in cls().to_dict().items():
            value = data.get(name, default)
            if isinstance(default, float) and type(value) is int:
                value = float(value)
            if type(value) is not type(default) or (
                    isinstance(value, list) and not all(isinstance(v, str) for v in value)):
                raise ValueError(f"옵션 값이 잘못되었습니다: {name} = {value!r}")
            setattr(options, name, value)
        return options

    def validate(self):
        """Raise OptionsError if AbcExport would reject these options."""
        if self.step <= 0:
            raise OptionsError("Step은 0보다 커야 합니다.")
        if self.sampleEnabled:
            if not -self.step <= self.sampleLow <= 0:
                raise OptionsError("Frame relative sample의 Low는 -Step ~ 0 사이여야 합니다.")
            if not 0 <= self.sampleHigh <= self.step:
                raise OptionsError("Frame relative sample의 High는 0 ~ Step 사이여야 합니다.")
        if self.preRoll and (self.preRollFrames <= 0 or self.preRollStep <= 0):
            raise OptionsError("Pre-Roll의 Start와 Step은 0보다 커야 합니다.")


def fmt(value):
    """Format a number the way Maya's table does: 101, -0.2, 1.5."""
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def pre_roll_end(start, first_frame, step):
    """Last pre-roll frame that is still before the first cached frame."""
    if step <= 0 or start >= first_frame:
        return start
    return start + (math.ceil((first_frame - start) / step - 1e-9) - 1) * step


def _quote(text):
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def build_job(options, start, end, file_path, roots):
    """Return the string for ``cmds.AbcExport(jobArg=...)``.

    ``roots`` must be explicit: AbcExport writes the entire scene when no
    -root is given, which is never what an item wants.
    """
    options.validate()
    if not roots:
        raise OptionsError("Object가 없습니다.")
    if start > end:
        raise OptionsError(f"Frame Range의 시작이 끝보다 큽니다: {fmt(start)}-{fmt(end)}")

    args = []
    if options.preRoll:
        first = start - options.preRollFrames
        last = pre_roll_end(first, start, options.preRollStep)
        args += ["-frameRange", fmt(first), fmt(last),
                 "-step", fmt(options.preRollStep), "-preRoll"]
    args += ["-frameRange", fmt(start), fmt(end)]
    if options.step != 1:
        args += ["-step", fmt(options.step)]
    if options.sampleEnabled:
        for sample in (options.sampleLow, 0, options.sampleHigh):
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
