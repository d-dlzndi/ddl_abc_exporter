"""Real export through MayaHost. Run with mayapy."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import maya.standalone
maya.standalone.initialize()
from maya import cmds, mel

from ddl_abc_exporter.host import MayaHost
from ddl_abc_exporter.options import ADVANCED_FLAGS, START_END, AbcOptions, TimeRange

host = MayaHost()
cube = cmds.polyCube()[0]
cmds.setKeyframe(cube, attribute="tx", time=1, value=0)
cmds.setKeyframe(cube, attribute="tx", time=10, value=9)
cmds.keyTangent(cube, attribute="tx", inTangentType="linear", outTangentType="linear")
cmds.polySphere()
cmds.select(cube)
cmds.playbackOptions(minTime=3, maxTime=8)
assert host.query_range(2) == (3.0, 8.0)
host.native_options()

options = AbcOptions(ranges=[TimeRange(START_END, 2, 6, 2, True, -0.25, 0.25),
                             TimeRange(START_END, 8, 10)],
                     preRoll=True, preRollStart=0)
for name, _, _ in ADVANCED_FLAGS:
    setattr(options, name, name not in ("verbose", "noNormals"))
options.postJobCallbackMel = r'global string $abcMel; $abcMel = "a \"b\" c";'
options.postJobCallbackPython = "import sys; sys.abc_py = 'x \"y\" \\\\ z'"
options.perFrameCallbackPython = "import sys; sys.abc_frames = getattr(sys, 'abc_frames', []) + [#FRAME#]"

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    path = Path(folder, "새 폴더", "테스트 a.abc").as_posix()
    host.export_selection(options, path)
    assert Path(path).stat().st_size > 0
    print("FRAMES", sys.abc_frames)
    assert mel.eval('global string $abcMel; string $t = $abcMel;') == 'a "b" c'
    assert sys.abc_py == 'x "y" \\ z', sys.abc_py

    cmds.file(new=True, force=True)
    cmds.loadPlugin("AbcImport", quiet=True)
    cmds.AbcImport(path, mode="import")
    assert cmds.objExists("pCube1") and not cmds.objExists("pSphere1")
    cmds.currentTime(6)
    assert abs(cmds.getAttr("pCube1.tx") - 5) < 1e-3, cmds.getAttr("pCube1.tx")
    cmds.file(new=True, force=True)
print("MAYA EXPORT OK")
