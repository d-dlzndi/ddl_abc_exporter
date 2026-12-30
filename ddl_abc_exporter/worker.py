"""Runs inside mayapy, on the request file named by REQUEST_VARIABLE.

Events go to stdout, one per line, as EVENT_PREFIX followed by JSON. All other
output is Maya's own. See runs.BackgroundRun for the other side.
"""
import json
import os
import sys
from pathlib import Path

# mayapy starts this file by path, so make the package importable.
if __name__ == "__main__":
    sys.path[0] = str(Path(__file__).resolve().parents[1])

EVENT_PREFIX = "@@DDL@@"
REQUEST_VARIABLE = "DDL_ABC_REQUEST"


def emit(**event):
    # The leading newline ends any partial line that Maya has written.
    sys.__stdout__.write(f"\n{EVENT_PREFIX}{json.dumps(event)}\n")
    sys.__stdout__.flush()


def open_scene(request):
    from maya import cmds
    # Relative paths in the scene resolve against its project.
    project = request.get("workspace") or next(
        (str(p) for p in Path(request["scene"]).parents if (p / "workspace.mel").is_file()), None)
    if project:
        cmds.workspace(project, openWorkspace=True)
    try:
        cmds.file(request["scene"], open=True, force=True, prompt=False)
    except RuntimeError as error:
        # Maya also raises for recoverable problems such as a missing plug-in,
        # after it has loaded the rest of the scene.
        opened = cmds.file(query=True, sceneName=True)
        if not opened or not os.path.samefile(opened, request["scene"]):
            raise
        emit(event="log", message=f"Scene 경고: {str(error).strip()}")


def run(request):
    from ddl_abc_exporter import maya_ops
    from ddl_abc_exporter.options import AbcOptions
    from ddl_abc_exporter.settings import write_json

    emit(event="opening")
    open_scene(request)
    emit(event="opened")
    if request["command"] == "hierarchy":
        write_json(request["output"], maya_ops.list_transforms())
        return
    options = AbcOptions.from_dict(request["options"])
    for event in maya_ops.export_events(request["items"], options,
                                        lambda: os.path.exists(request["stop_file"])):
        emit(**event)


def main():
    request = json.loads(Path(os.environ[REQUEST_VARIABLE]).read_text(encoding="utf-8"))
    import maya.standalone
    maya.standalone.initialize(name="python")
    try:
        run(request)
        emit(event="finished")
    except Exception as error:
        emit(event="fatal", message=str(error).strip() or repr(error))
    maya.standalone.uninitialize()


if __name__ == "__main__":
    main()
