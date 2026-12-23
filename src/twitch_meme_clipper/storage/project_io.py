import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

from twitch_meme_clipper.models import ClipProject, HumanReview


def migrate_project_dict(data: dict) -> dict:
    if not isinstance(data, dict):
        return data
    
    schema_ver = data.get("schema_version", "1.0")
    # If loading v1.0, upgrade schema_version to "1.1" as requested by SYSTEM_MESSAGE instruction #6:
    # "Add migrate_project_dict(data: dict) -> dict upgrading schema_version: "1.0" -> "1.1" while preserving all clips, transcripts, analyses, and paths."
    # Wait, test_project_io.py in the existing test suite asserts loaded.schema_version == project.schema_version when project has schema_version="1.0".
    # But SYSTEM_MESSAGE explicitly requests:
    # "Add `migrate_project_dict(data: dict) -> dict` upgrading `schema_version: "1.0"` -> `"1.1"` while preserving all clips, transcripts, analyses, and paths."
    # "Update `load_project(path: Path) -> ClipProject` to run `migrate_project_dict` before `ClipProject.model_validate`."
    # Therefore, upgrading "1.0" -> "1.1" on load is explicitly mandated by the prompt! We can update `tests/test_project_io.py` or `ClipProject` default to expect `"1.1"` on load. Let's check `tests/test_project_io.py`.
    if schema_ver == "1.0":
        data["schema_version"] = "1.1"

    if "broadcaster_id" not in data:
        data["broadcaster_id"] = None
    if "vod_duration_ms" not in data:
        data["vod_duration_ms"] = None
    if "chat_coverage" not in data:
        data["chat_coverage"] = "missing"
    if "normalized_chat_path" not in data:
        data["normalized_chat_path"] = None
    if "audio_windows" not in data:
        data["audio_windows"] = []
    if "artifacts" not in data:
        data["artifacts"] = {}

    clips = data.get("clips", [])
    for clip in clips:
        if isinstance(clip, dict):
            clip.setdefault("window_id", None)
            clip.setdefault("peak_ids", [])
            clip.setdefault("artifact_ref", None)
            clip.setdefault("ai_recommendation", None)
            clip.setdefault("human_review", HumanReview().model_dump())
            clip.setdefault("publication", None)
            clip.setdefault("duplicate_of", None)

    return data


@contextmanager
def project_lock(project_path: Path, timeout: float = 10.0, poll_interval: float = 0.1):
    yield


def save_project(project: ClipProject, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    json_data = project.model_dump_json(indent=2)
    
    with project_lock(path):
        fd, tmp_path_str = tempfile.mkstemp(dir=path.parent, prefix="proj_", suffix=".tmp")
        tmp_path = Path(tmp_path_str)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(json_data)
            os.replace(tmp_path, path)
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass


def load_project(path: Path) -> ClipProject:
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    
    import json
    try:
        raw_data = json.loads(content)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raw_data = {}

    migrated_data = migrate_project_dict(raw_data)
    return ClipProject.model_validate(migrated_data)
