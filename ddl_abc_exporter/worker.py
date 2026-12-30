"""Runs inside mayapy and keeps one scene open between requests.

Requests arrive on stdin, one JSON object per line. Events go to stdout, one
per line, as EVENT_PREFIX followed by JSON; all other output is Maya's own.
The process ends when stdin closes. See session.MayaSession for the other side.
"""
import json
import os
import sys
from pathlib import Path

# mayapy starts this file by path, so make the package importable.
if __name__ == "__main__":
    sys.path[0] = str(Path(__file__).resolve().parents[1])

EVENT_PREFIX = "@@DDL@@"


def emit(event):
    # The leading newline ends any partial line that Maya has written.
    sys.__stdout__.write(f"\n{EVENT_PREFIX}{json.dumps(event)}\n")
    sys.__stdout__.flush()


def reference_files():
    from maya import cmds
    found = set()
    for node in cmds.ls(type="reference") or []:
        try:
            found.add(cmds.referenceQuery(node, filename=True, withoutCopyNumber=True))
        except RuntimeError:
            pass  # shared or orphaned reference nodes have no file
    return sorted(found)


def open_scene(request):
    from maya import cmds
    from ddl_abc_exporter import maya_ops
    from ddl_abc_exporter.settings import write_json

    emit({"event": "opening"})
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
        emit({"event": "log", "message": f"Scene 경고: {str(error).strip()}"})
    write_json(request["output"], maya_ops.list_transforms())
    emit({"event": "opened", "references": reference_files()})


def export(request):
    from ddl_abc_exporter import maya_ops
    from ddl_abc_exporter.options import AbcOptions

    for event in maya_ops.export_events(
            request["items"], AbcOptions.from_dict(request["options"]),
            lambda: os.path.exists(request["stop_file"]), emit):
        emit(event)
    emit({"event": "exported"})


def main():
    import maya.standalone
    maya.standalone.initialize(name="python")
    commands = {"open": open_scene, "export": export}
    for line in iter(sys.__stdin__.buffer.readline, b""):
        request = json.loads(line)
        try:
            commands[request["command"]](request)
        except Exception as error:
            emit({"event": "fatal", "message": str(error).strip() or repr(error)})
    maya.standalone.uninitialize()


if __name__ == "__main__":
    main()
