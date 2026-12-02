import hashlib
import json
import os
import shutil
import stat
import tempfile
from pathlib import Path
from uuid import UUID

from app.core.errors import AppError
from app.models import Artifact

CHUNK = 1024 * 1024


def digest(path: Path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


class Storage:
    def __init__(self, settings):
        self.root = settings.storage_dir / "projects"
        self.reserve = settings.disk_reserve_mb * CHUNK

    def path(self, project_id, relative="."):
        try:
            canonical = str(UUID(project_id))
        except (ValueError, TypeError) as exc:
            raise AppError("PROJECT_NOT_FOUND", "Project not found.", 404) from exc
        candidate = self.root / canonical / relative
        project = self.root / canonical
        if (
            canonical != project_id
            or not candidate.is_relative_to(project)
            or ".." in candidate.parts
        ):
            raise AppError("UNSAFE_PATH", "Invalid storage location.", 400)
        for entry in (self.root, project, candidate):
            self._reject_link(entry)
        for parent in candidate.parents:
            if parent == project or not parent.is_relative_to(project):
                break
            self._reject_link(parent)
        if not candidate.resolve().is_relative_to(project.resolve()):
            raise AppError("UNSAFE_PATH", "Invalid storage location.", 400)
        return candidate

    @staticmethod
    def _reject_link(path):
        try:
            info = path.lstat()
        except FileNotFoundError:
            return
        if stat.S_ISLNK(info.st_mode) or (
            getattr(info, "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        ):
            raise AppError("UNSAFE_PATH", "Linked storage paths are not supported.", 400)

    def space(self, needed):
        if shutil.disk_usage(self.root).free < needed + self.reserve:
            raise AppError("INSUFFICIENT_DISK_SPACE", "Free storage space and retry.", 507)

    def artifact(self, project_id, kind, path, media_type, version, fingerprint, checksum=None):
        if not path.is_file() or path.stat().st_size == 0:
            raise AppError(
                "ARTIFACT_INVALID", "An expected output file is missing or empty.", 500, True
            )
        return Artifact(
            project_id=project_id,
            type=kind,
            relative_path=path.relative_to(self.path(project_id)).as_posix(),
            media_type=media_type,
            size_bytes=path.stat().st_size,
            checksum=checksum or digest(path),
            version=version,
            input_fingerprint=fingerprint,
        )

    def valid(self, project_id, record, fingerprint, verify_hash=True):
        if not record or record.input_fingerprint != fingerprint:
            return False
        try:
            path = self.path(project_id, record.relative_path)
            return (
                path.is_file()
                and path.stat().st_size == record.size_bytes
                and (not verify_hash or digest(path) == record.checksum)
            )
        except (OSError, AppError):
            return False

    def delete(self, project_id):
        folder = self.path(project_id)
        if folder.exists():
            shutil.rmtree(folder)
