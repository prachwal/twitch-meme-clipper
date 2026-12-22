import os
import tempfile
from pathlib import Path

from twitch_meme_clipper.models import ClipProject


def save_project(project: ClipProject, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    json_data = project.model_dump_json(indent=2)
    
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
    return ClipProject.model_validate_json(content)
