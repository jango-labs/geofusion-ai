"""Central configuration. No secrets live here: keys come from the environment / data/runtime/secrets.json (git-ignored)."""
from __future__ import annotations
import json, os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
PACKS = DATA / "packs"
CACHE = DATA / "cache" / "http"
RUNTIME = DATA / "runtime"
MODELS = DATA / "models"
UPLOADS = RUNTIME / "uploads"
EXPORTS = RUNTIME / "exports"
BACKUPS = RUNTIME / "backups"
DB_PATH = RUNTIME / "geofusion.db"

HOST = "127.0.0.1"          # never 0.0.0.0 — see SECURITY.md
API_PORT = int(os.environ.get("GEOFUSION_API_PORT", "8850"))
UI_PORT = int(os.environ.get("GEOFUSION_UI_PORT", "8851"))

USER_AGENT = "GeoFusionAI/0.1 (local single-user demo; github.com/none)"
OLLAMA_URL = os.environ.get("GEOFUSION_OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.environ.get("GEOFUSION_OLLAMA_MODEL", "gemma4:e4b")
OLLAMA_TIMEOUT_S = float(os.environ.get("GEOFUSION_OLLAMA_TIMEOUT", "90"))

# Hard budgets (spec: bounded caches, disk quotas, compute budgets)
HTTP_TIMEOUT_S = 25.0
HTTP_MAX_BYTES = 80 * 1024 * 1024
CACHE_QUOTA_BYTES = 1024 * 1024 * 1024        # 1 GiB of HTTP cache
UPLOAD_MAX_BYTES = 12 * 1024 * 1024
EXPORTS_QUOTA_BYTES = 400 * 1024 * 1024         # reports + uploaded/annotated images; oldest pruned first
MAX_QUERY_AREA_KM2 = 250_000                  # per-tool extent cap
MAX_ROWS = 20_000
AVIATION_PROVIDERS = os.environ.get("GEOFUSION_AVIATION_PROVIDERS", "adsb_lol,adsb_fi,opensky")      # live-position provider order (adsb.lol is primary; adsb.fi / OpenSky take over when it is unavailable or its daily allowance is used)
AVIATION_POLL_S = float(os.environ.get("GEOFUSION_AVIATION_POLL_S", "10"))   # shared ADS-B poll interval per region (>= 8 s enforced)
LIVE_TESTS = os.environ.get("GEOFUSION_LIVE_TESTS") == "1"

def ensure_dirs() -> None:
    for p in (PACKS, CACHE, RUNTIME, MODELS, UPLOADS, EXPORTS, BACKUPS):
        p.mkdir(parents=True, exist_ok=True)

def secret(name: str) -> str | None:
    """Env var first, then data/runtime/secrets.json. Never logged."""
    v = os.environ.get(name)
    if v:
        return v
    f = RUNTIME / "secrets.json"
    if f.exists():
        try:
            return json.loads(f.read_text()).get(name)
        except Exception:
            return None
    return None


def prune_dir(path: Path, max_bytes: int) -> int:
    """Delete oldest files until the directory is under quota. Returns bytes freed."""
    if not path.exists(): return 0
    files = sorted((f for f in path.rglob("*") if f.is_file()), key=lambda f: f.stat().st_mtime)
    total = sum(f.stat().st_size for f in files); freed = 0
    for f in files:
        if total <= max_bytes: break
        n = f.stat().st_size; f.unlink(missing_ok=True); total -= n; freed += n
    return freed
