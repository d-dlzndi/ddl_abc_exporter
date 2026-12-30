"""Everything that needs a Maya scene, behind one small interface."""
import os

from .options import (ADVANCED_FLAGS, CALLBACKS, CURRENT_FRAME, RENDER_SETTINGS,
                      TIME_SLIDER, AbcOptions, OptionsError, TimeRange, build_job)


class StandaloneHost:
    """No scene is open: options can be edited, scene values are unknown."""

    in_maya = False

    def query_range(self, mode):
        return None

    def default_directory(self):
        return ""


class MayaHost:
    in_maya = True

    def __init__(self):
        from maya import cmds, mel
        self.cmds = cmds
        self.mel = mel

    def query_range(self, mode):
        """(start, end) of a scene-driven mode, or None for START_END."""
        cmds = self.cmds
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

    def default_directory(self):
        cmds = self.cmds
        rule = cmds.workspace(fileRuleEntry="alembicCache") or "cache/alembic"
        return cmds.workspace(expandName=rule)

    def add_scene_listener(self, callback):
        events = ("timeChanged", "playbackRangeChanged", "SceneOpened", "NewSceneOpened")
        return [self.cmds.scriptJob(event=(e, callback)) for e in events]

    def remove_scene_listener(self, jobs):
        for job in jobs:
            if self.cmds.scriptJob(exists=job):
                self.cmds.scriptJob(kill=job, force=True)

    def channel_box_attributes(self):
        """Long names of the attributes selected in the main Channel Box."""
        cmds = self.cmds
        box = "mainChannelBox"
        if not cmds.channelBox(box, query=True, exists=True):
            return []
        nodes = cmds.ls(selection=True) or []
        shapes = (cmds.listRelatives(nodes, shapes=True, fullPath=True) or []) if nodes else []
        found = []
        for flag, owners in (("selectedMainAttributes", nodes),
                             ("selectedShapeAttributes", shapes)):
            for attr in cmds.channelBox(box, query=True, **{flag: True}) or []:
                for node in owners:
                    if cmds.attributeQuery(attr, node=node, exists=True):
                        name = cmds.attributeQuery(attr, node=node, longName=True)
                        if name not in found:
                            found.append(name)
                        break
        return found

    def native_options(self):
        """The options last used in Maya's own Alembic export dialog."""
        def get(name, default):
            var = "Alembic_export" + name
            return self.cmds.optionVar(query=var) if self.cmds.optionVar(exists=var) else default

        def get_list(name, default):
            value = get(name, default)
            return list(value) if isinstance(value, (list, tuple)) else [value]

        columns = [get_list(name, default) for name, default in (
            ("CacheTimeRanges", TIME_SLIDER), ("Starts", 1.0), ("Ends", 24.0),
            ("EvaluateEverys", 1.0), ("EnableFrameRelativeSamples", 0),
            ("LowFrameRelativeSamples", -0.2), ("HighFrameRelativeSamples", 0.2))]
        ranges = [TimeRange(int(m), s, e, st, bool(on), lo, hi)
                  for m, s, e, st, on, lo, hi in zip(*columns)]

        options = AbcOptions(
            ranges=ranges or [TimeRange()],
            preRoll=bool(get("EnablePreRoll", 0)),
            preRollStart=get("PreRollStartFrame", 0.0),
            preRollStep=get("PreRollStep", 1.0),
            attrs=[a for a in get("Attr", "").split(",") if a],
            attrPrefixes=[a for a in get("AttrPrefix", "").split(",") if a],
        )
        for name, _, _ in ADVANCED_FLAGS:
            # optionVars capitalise the field name: uvWrite -> UVWrite.
            var = "UVWrite" if name == "uvWrite" else name[0].upper() + name[1:]
            setattr(options, name, bool(get(var, 0)))
        for name, _, _ in CALLBACKS:
            setattr(options, name, get(name[0].upper() + name[1:], ""))
        return options

    def export_selection(self, options, file_path):
        """Export the current selection. Returns the job string that was run."""
        cmds = self.cmds
        roots = cmds.ls(selection=True, long=True) or []
        if not roots:
            raise OptionsError("선택된 오브젝트가 없습니다. Maya에서 먼저 선택해 주세요.")
        job = build_job(options, file_path, roots)
        if not cmds.pluginInfo("AbcExport", query=True, loaded=True):
            cmds.loadPlugin("AbcExport", quiet=True)
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        print(f"AbcExport {'-verbose ' if options.verbose else ''}-j {job}")
        cmds.AbcExport(jobArg=job, verbose=options.verbose)
        return job


def detect_host():
    """MayaHost inside an interactive Maya session, else StandaloneHost."""
    try:
        from maya import cmds
        if not cmds.about(batch=True):
            return MayaHost()
    except (ImportError, AttributeError):
        pass  # plain Python, or mayapy without an initialised maya.standalone
    return StandaloneHost()
