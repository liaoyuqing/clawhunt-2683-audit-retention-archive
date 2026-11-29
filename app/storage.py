"""Archive object storage. Local directory stands in for the archive area."""
import os
from pathlib import Path


class LocalObjectStorage:
    """Writes archive objects under a root directory.

    The production deployment points the root at the object-store archive area;
    the key layout is the same either way.
    """

    def __init__(self, root: str | os.PathLike):
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        candidate = (self.root / key).resolve()
        root = self.root.resolve()
        if root != candidate and root not in candidate.parents:
            raise ValueError("archive key escapes the storage root: %s" % key)
        return candidate

    def put(self, key: str, data: bytes) -> str:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return key

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()


def archive_object_key(org_id: str, site_id: str, month: str) -> str:
    return "audit-archive/org=%s/site=%s/%s.tar.gz" % (org_id, site_id, month)
