"""What the window needs from the Maya session it runs in, if any."""
import os

from . import maya_ops
from .options import ADVANCED_FLAGS, CALLBACKS, AbcOptions
from .settings import prune_descendants


class StandaloneHost:
    """No scene is open here; a mayapy worker reads scenes when asked to."""

    in_maya = False

    def query_range(self, mode):
        return None

    def missing(self, objects):
        return []


class MayaHost:
    in_maya = True

    def __init__(self):
        from maya import cmds
        self.cmds = cmds

    def query_range(self, mode):
        return maya_ops.query_range(mode)

    def missing(self, objects):
        return [o for o in objects if not self.cmds.objExists(o)]

    # -- scene ------------------------------------------------------------

    def scene_path(self):
        return self.cmds.file(query=True, sceneName=True)

    def workspace(self):
        return self.cmds.workspace(query=True, rootDirectory=True)

    def default_directory(self):
        rule = self.cmds.workspace(fileRuleEntry="alembicCache") or "cache/alembic"
        return self.cmds.workspace(expandName=rule)

    def scene_for_background(self, folder):
        """A file on disk that matches the open scene, unsaved changes included.

        An unmodified scene is used as it is. Otherwise a copy is written to
        ``folder``; the open scene keeps its name and its unsaved state.
        """
        cmds = self.cmds
        path = self.scene_path()
        if path and os.path.isfile(path) and not cmds.file(query=True, modified=True):
            return path
        kind = (cmds.file(query=True, type=True) or ["mayaBinary"])[0]
        if kind not in ("mayaAscii", "mayaBinary"):
            kind = "mayaBinary"
        copy = os.path.join(str(folder), "scene" + (".ma" if kind == "mayaAscii" else ".mb"))
        return cmds.file(copy, exportAll=True, preserveReferences=True, type=kind, force=True)

    def add_scene_listener(self, callback):
        events = ("timeChanged", "playbackRangeChanged", "SceneOpened",
                  "NewSceneOpened", "SceneSaved")
        return [self.cmds.scriptJob(event=(e, callback)) for e in events]

    def remove_scene_listener(self, jobs):
        for job in jobs:
            if self.cmds.scriptJob(exists=job):
                self.cmds.scriptJob(kill=job, force=True)

    # -- selection --------------------------------------------------------

    def selection(self):
        """Selected transforms. Shapes and components count as their transform."""
        cmds = self.cmds
        found = []
        for node in cmds.ls(selection=True, long=True, objectsOnly=True) or []:
            if cmds.objectType(node, isAType="transform"):
                found.append(node)
            elif cmds.objectType(node, isAType="shape"):
                found += cmds.listRelatives(node, parent=True, fullPath=True) or []
        return prune_descendants(found)

    def select(self, objects):
        self.cmds.select([o for o in objects if self.cmds.objExists(o)], replace=True)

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

    # -- options ----------------------------------------------------------

    def native_options(self):
        """The options last used in Maya's own Alembic export dialog.

        Pre-roll is left out: Maya stores an absolute frame, which has no
        meaning for items with their own ranges.
        """
        def get(name, default):
            var = "Alembic_export" + name
            if not self.cmds.optionVar(exists=var):
                return default
            value = self.cmds.optionVar(query=var)
            if isinstance(value, (list, tuple)):  # one value per time range
                return value[0] if value else default
            return value

        options = AbcOptions(
            step=get("EvaluateEverys", 1.0),
            sampleEnabled=bool(get("EnableFrameRelativeSamples", 0)),
            sampleLow=get("LowFrameRelativeSamples", -0.2),
            sampleHigh=get("HighFrameRelativeSamples", 0.2),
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


def detect_host():
    """MayaHost inside an interactive Maya session, else StandaloneHost."""
    try:
        from maya import cmds
        if not cmds.about(batch=True):
            return MayaHost()
    except (ImportError, AttributeError):
        pass  # plain Python, or mayapy without an initialised maya.standalone
    return StandaloneHost()
