"""What the window needs from the Maya session it runs in, if any."""
import os

from PySide6 import QtCore

from . import maya_ops
from .maya_install import (MAYA_VERSION, PLUGIN, find_mayapy, find_plugin,
                           options_from_option_vars, read_option_vars, user_prefs_file)
from .settings import prune_descendants


def plugin_file_status():
    """(usable, description) of AbcExport, judged by its file."""
    if not find_mayapy():
        return False, f"Maya {MAYA_VERSION}를 찾을 수 없습니다."
    path = find_plugin()
    if not path:
        return False, f"Maya {MAYA_VERSION}에서 {PLUGIN}.mll을 찾을 수 없습니다."
    return True, f"{PLUGIN} (export할 때 자동으로 불러옵니다)\n{path}"


class StandaloneHost:
    """No scene is open here; a mayapy worker reads scenes when asked to."""

    in_maya = False

    def query_range(self, mode):
        return None

    def native_options(self):
        """Maya's options as of the last time it saved its preferences.

        Raises OSError if the preferences cannot be read.
        """
        documents = QtCore.QStandardPaths.writableLocation(
            QtCore.QStandardPaths.DocumentsLocation)
        text = user_prefs_file(documents).read_text(encoding="utf-8", errors="replace")
        return options_from_option_vars(read_option_vars(text))

    def plugin_status(self):
        """(usable, description) of AbcExport."""
        return plugin_file_status()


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
        """The options last used in Maya's own Alembic export dialog."""
        prefix = "Alembic_export"
        names = [n for n in self.cmds.optionVar(list=True) if n.startswith(prefix)]
        return options_from_option_vars(
            {n[len(prefix):]: self.cmds.optionVar(query=n) for n in names})

    def plugin_status(self):
        """(usable, description) of AbcExport. Does not load it."""
        if not self.cmds.pluginInfo(PLUGIN, query=True, loaded=True):
            return plugin_file_status()
        path = self.cmds.pluginInfo(PLUGIN, query=True, path=True)
        version = self.cmds.pluginInfo(PLUGIN, query=True, version=True)
        return True, f"{PLUGIN} {version} (loaded)\n{path}"


def detect_host():
    """MayaHost inside an interactive Maya session, else StandaloneHost."""
    try:
        from maya import cmds
        if not cmds.about(batch=True):
            return MayaHost()
    except (ImportError, AttributeError):
        pass  # plain Python, or mayapy without an initialised maya.standalone
    return StandaloneHost()
