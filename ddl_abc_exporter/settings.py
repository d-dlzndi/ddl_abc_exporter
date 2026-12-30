"""The Abc Settings (.json) document: items plus the options they share.

Pure Python, shared by the UI and the mayapy worker.
"""
import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List

from .options import MODE_LABELS, START_END, AbcOptions, OptionsError

VERSION = 1
DEFAULT_NAME = "abc_export.json"
READY, EXPORTING, DONE, FAILED, SKIPPED = "Ready", "Exporting", "Done", "Failed", "Skipped"


@dataclass
class ExportItem:
    name: str
    objects: List[str] = field(default_factory=list)  # full DAG paths
    mode: int = START_END
    # For scene-driven modes these are the last values read from a scene.
    start: float = 1.0
    end: float = 24.0
    enabled: bool = True


@dataclass
class AbcSettings:
    scene: str = ""
    folder: str = ""
    prefix: str = ""
    suffix: str = ""
    items: List[ExportItem] = field(default_factory=list)
    options: AbcOptions = field(default_factory=AbcOptions)

    def to_dict(self):
        return {"version": VERSION, **asdict(self)}

    @classmethod
    def from_dict(cls, data):
        """Raises ValueError with a readable reason if the data is unusable."""
        try:
            if data["version"] > VERSION:
                raise ValueError("더 새로운 버전의 DDL Abc Exporter에서 저장한 파일입니다.")
            items = []
            for raw in data["items"]:
                if raw["mode"] not in MODE_LABELS:
                    raise ValueError(f"알 수 없는 Frame Range mode: {raw['mode']}")
                items.append(ExportItem(
                    str(raw["name"]), [str(o) for o in raw["objects"]], raw["mode"],
                    float(raw["start"]), float(raw["end"]), bool(raw["enabled"])))
            return cls(items=items, options=AbcOptions.from_dict(data["options"]),
                       **{k: str(data[k]) for k in ("scene", "folder", "prefix", "suffix")})
        except (KeyError, TypeError, AttributeError) as error:
            raise ValueError(f"Abc Settings 파일이 아니거나 손상되었습니다: {error!r}") from error

    @classmethod
    def load(cls, path):
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    def save(self, path):
        write_json(path, self.to_dict())

    def output_name(self, item):
        return f"{self.prefix}{item.name}{self.suffix}.abc"

    def output_path(self, item):
        return os.path.join(self.folder, self.output_name(item)).replace("\\", "/")

    def validate(self, items):
        """Raise OptionsError if the given items cannot be exported."""
        self.options.validate()
        if not items:
            raise OptionsError("export할 Item이 없습니다.")
        if not os.path.isabs(self.folder):
            raise OptionsError("Export Folder에 전체 경로를 입력해 주세요.")
        seen = {}
        for item in items:
            label = f"[{item.name}]"
            if not item.name.strip():
                raise OptionsError("Name이 비어 있는 Item이 있습니다.")
            output = self.output_name(item)
            if re.search(r'[\\/:*?"<>|\x00-\x1f]', output):
                raise OptionsError(f'{label} 파일명에 쓸 수 없는 문자가 있습니다: \\ / : * ? " < > |')
            if output.lower() in seen:
                raise OptionsError(f"Output File이 겹칩니다: {output}")
            seen[output.lower()] = item
            if not item.objects:
                raise OptionsError(f"{label} Object가 없습니다.")
            if item.mode == START_END and item.start > item.end:
                raise OptionsError(f"{label} Frame Range의 시작이 끝보다 큽니다.")


def save_options(path, options):
    """Write the shared options alone, without scene, folder or items."""
    write_json(path, {"version": VERSION, "options": options.to_dict()})


def load_options(path):
    """Shared options from an options file or a whole Abc Settings file."""
    try:
        return AbcOptions.from_dict(json.loads(Path(path).read_text(encoding="utf-8"))["options"])
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError("Common Options가 들어 있지 않은 파일입니다.") from error


def write_json(path, data):
    """Write through a temporary file so a failure cannot truncate the original."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def prune_descendants(paths):
    """Drop duplicates and children of other listed paths, keeping the order.

    AbcExport refuses roots that are parented to each other, and exporting the
    parent already includes the child.
    """
    unique = list(dict.fromkeys(paths))
    known = set(unique)

    def has_listed_parent(path):
        parts = path.split("|")
        return any("|".join(parts[:i]) in known for i in range(2, len(parts)))

    return [p for p in unique if not has_listed_parent(p)]


def item_name_for(objects, taken):
    """A file-safe, unused item name based on the first object."""
    leaf = objects[0].rsplit("|", 1)[-1].rsplit(":", 1)[-1] if objects else "item"
    taken = {name.lower() for name in taken}
    name, number = leaf, 2
    while name.lower() in taken:
        name, number = f"{leaf}{number}", number + 1
    return name
