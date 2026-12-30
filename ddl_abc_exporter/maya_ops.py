"""Scene operations shared by the Maya window and the mayapy worker."""
import os
import time

from .options import CURRENT_FRAME, RENDER_SETTINGS, START_END, TIME_SLIDER, build_job
from .settings import DONE, EXPORTING, FAILED, SKIPPED, prune_descendants


def query_range(mode):
    """(start, end) of a scene-driven mode, or None for START_END."""
    from maya import cmds
    if mode == CURRENT_FRAME:
        now = cmds.currentTime(query=True)
        return now, now
    if mode == RENDER_SETTINGS:
        return (cmds.getAttr("defaultRenderGlobals.startFrame"),
                cmds.getAttr("defaultRenderGlobals.endFrame"))
    if mode == TIME_SLIDER:
        return (cmds.playbackOptions(query=True, minTime=True),
                cmds.playbackOptions(query=True, maxTime=True))
    return None


def list_transforms():
    """Full paths of all transforms except the startup cameras."""
    from maya import cmds
    startup = set()
    for camera in cmds.ls(type="camera", long=True) or []:
        if cmds.camera(camera, query=True, startupCamera=True):
            startup.add(camera.rsplit("|", 1)[0])
    return [t for t in cmds.ls(type="transform", long=True) or [] if t not in startup]


def export_item(item, options):
    """Export one item. Returns the (start, end) that was written."""
    from maya import cmds
    missing = [o for o in item["objects"] if not cmds.objExists(o)]
    if missing:
        raise RuntimeError("Scene에 없는 Object: " + ", ".join(missing))
    frames = (item["start"], item["end"])
    if item["mode"] != START_END:
        frames = query_range(item["mode"])

    path = item["path"]
    folder, name = os.path.split(path)
    # Write next to the target and swap at the end: a failed or stopped export
    # never damages the cache that is already there.
    temporary = f"{folder}/.{os.getpid()}_{name}"
    job = build_job(options, *frames, temporary, prune_descendants(item["objects"]))
    os.makedirs(folder, exist_ok=True)
    try:
        cmds.AbcExport(jobArg=job, verbose=options.verbose)
        if not os.path.isfile(temporary):
            raise RuntimeError("AbcExport가 파일을 만들지 않았습니다.")
        try:
            os.replace(temporary, path)
        except PermissionError as error:
            raise RuntimeError(f"다른 프로그램이 사용 중이라 덮어쓸 수 없습니다: {path}") from error
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)
    return frames


def export_events(items, options, should_stop):
    """Export items one by one, yielding an event dict before and after each.

    A failed item is reported and the remaining items continue.
    """
    from maya import cmds
    if not cmds.pluginInfo("AbcExport", query=True, loaded=True):
        cmds.loadPlugin("AbcExport", quiet=True)
    for index, item in enumerate(items):
        if should_stop():
            for rest in range(index, len(items)):
                yield {"event": "item", "index": rest, "status": SKIPPED}
            return
        yield {"event": "item", "index": index, "status": EXPORTING}
        began = time.time()
        event = {"event": "item", "index": index}
        try:
            event["start"], event["end"] = export_item(item, options)
            event["status"] = DONE
        except Exception as error:  # one bad item must not end the batch
            event["status"] = FAILED
            event["message"] = str(error).strip() or repr(error)
        event["seconds"] = time.time() - began
        yield event
