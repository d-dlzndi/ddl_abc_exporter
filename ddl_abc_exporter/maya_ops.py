"""Scene operations shared by the Maya window and the mayapy worker."""
import os
import time
from dataclasses import replace

from .maya_install import PLUGIN
from .options import CURRENT_FRAME, RENDER_SETTINGS, TIME_SLIDER, build_job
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


def load_plugin():
    """Load AbcExport if needed. Raises RuntimeError if that is impossible."""
    from maya import cmds
    if not cmds.pluginInfo(PLUGIN, query=True, loaded=True):
        try:
            cmds.loadPlugin(PLUGIN, quiet=True)
        except RuntimeError as error:
            raise RuntimeError(
                f"{PLUGIN} 플러그인을 불러올 수 없습니다. {str(error).strip()}") from error


_frame_listener = None  # set while an item is being exported


def report_frame(frame):
    """Called by AbcExport for every frame it writes, through its MEL callback."""
    if _frame_listener:
        _frame_listener(frame)


def _with_progress(options):
    """Options that report each frame before running the user's own callback."""
    call = f'python("import {__name__}; {__name__}.report_frame(#FRAME#)"); '
    return replace(options, perFrameCallbackMel=call + options.perFrameCallbackMel)


def export_item(item, options, frames):
    """Export one item over the given (start, end)."""
    from maya import cmds
    missing = [o for o in item["objects"] if not cmds.objExists(o)]
    if missing:
        raise RuntimeError("Scene에 없는 Object: " + ", ".join(missing))

    path = item["path"]
    folder, name = os.path.split(path)
    # Write next to the target and swap at the end: a failed or stopped export
    # never damages the cache that is already there.
    temporary = f"{folder}/.{os.getpid()}_{name}"
    job = build_job(_with_progress(options), *frames, temporary,
                    prune_descendants(item["objects"]))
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


def export_events(items, options, should_stop, on_progress):
    """Export items one by one, yielding an event dict before and after each.

    The first event is the plan, with the frame range of every item. Frames
    within an item go to ``on_progress``, at most ten times a second. A failed
    item is reported and the remaining items continue.
    """
    global _frame_listener
    load_plugin()
    ranges = [query_range(i["mode"]) or (i["start"], i["end"]) for i in items]
    yield {"event": "plan", "ranges": ranges}
    for index, (item, frames) in enumerate(zip(items, ranges)):
        if should_stop():
            for rest in range(index, len(items)):
                yield {"event": "item", "index": rest, "status": SKIPPED}
            return
        yield {"event": "item", "index": index, "status": EXPORTING}
        began = last = time.time()

        def listen(frame, index=index):
            nonlocal last
            if time.time() - last >= 0.1:
                last = time.time()
                on_progress({"event": "progress", "index": index, "frame": frame})

        event = {"event": "item", "index": index, "status": DONE}
        _frame_listener = listen
        try:
            export_item(item, options, frames)
        except Exception as error:  # one bad item must not end the batch
            event["status"] = FAILED
            event["message"] = str(error).strip() or repr(error)
        finally:
            _frame_listener = None
        event["seconds"] = time.time() - began
        yield event
