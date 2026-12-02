"""Fixture/data packs: bounded, licensed, provenance-stamped datasets under data/packs/<id>/ (built by scripts/build_packs.py)."""
from __future__ import annotations
import hashlib, json
from datetime import datetime, timezone
from pathlib import Path
from . import config


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for ch in iter(lambda: f.read(1 << 20), b""):
            h.update(ch)
    return h.hexdigest()


class PackWriter:
    def __init__(self, pack_id: str, title: str, region_bbox=None, notes: str = ""):
        self.dir = config.PACKS / pack_id; self.dir.mkdir(parents=True, exist_ok=True)
        self.m = {"id": pack_id, "title": title, "region_bbox": region_bbox, "built_at": datetime.now(timezone.utc).isoformat(), "notes": notes, "files": []}

    @classmethod
    def resume(cls, pack_id: str):
        """Re-open an existing pack to add/replace files without touching the rest (keeps captured snapshots intact)."""
        m = manifest(pack_id)
        w = cls(pack_id, m["title"], m.get("region_bbox"), m.get("notes", "")); w.m = m; return w

    def write_json(self, name: str, obj, *, source_id: str, source_url: str, license: str, attribution: str, retrieved_at: str,
                   as_of: str, state: str, record_count: int | None = None, note: str = ""):
        p = self.dir / name
        p.write_text(json.dumps(obj, separators=(",", ":"), default=str))
        self.m["files"] = [f for f in self.m["files"] if f["path"] != name]
        self.m["files"].append({"path": name, "source_id": source_id, "source_url": source_url, "license": license, "attribution": attribution,
                                "retrieved_at": retrieved_at, "as_of": as_of, "state": state, "record_count": record_count, "bytes": p.stat().st_size, "sha256": sha256(p), "note": note})
        return p

    def close(self):
        (self.dir / "manifest.json").write_text(json.dumps(self.m, indent=1))
        return self.m


def pack_dir(pid: str) -> Path:
    return config.PACKS / pid


def manifest(pid: str) -> dict | None:
    p = pack_dir(pid) / "manifest.json"
    return json.loads(p.read_text()) if p.exists() else None


def list_packs() -> list[dict]:
    out = []
    if config.PACKS.exists():
        for d in sorted(config.PACKS.iterdir()):
            m = d / "manifest.json"
            if m.exists():
                out.append(json.loads(m.read_text()))
    return out


_CACHE: dict[tuple[str, str], tuple[float, object]] = {}
_CACHE_MAX_FILE = 3 * 1024 * 1024          # only small/medium files are kept parsed in memory (big GeoJSON expands ~15x as Python objects)
_CACHE_MAX_ENTRIES = 24


def load_json(pid: str, name: str):
    """Parsed pack JSON. Small files are cached (invalidated by mtime); large ones are re-read per call to bound RAM on a shared 16 GB Mac."""
    p = pack_dir(pid) / name
    if not p.exists():
        raise FileNotFoundError(f"pack file missing: {pid}/{name} — run `scripts/build_packs.py {pid}`")
    st = p.stat(); key = (pid, name); hit = _CACHE.get(key)
    if hit and hit[0] == st.st_mtime: return hit[1]
    obj = json.loads(p.read_text())
    if st.st_size <= _CACHE_MAX_FILE:
        if len(_CACHE) >= _CACHE_MAX_ENTRIES: _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = (st.st_mtime, obj)
    return obj


def file_meta(pid: str, name: str) -> dict:
    m = manifest(pid) or {}
    for f in m.get("files", []):
        if f["path"] == name:
            return f
    return {}
