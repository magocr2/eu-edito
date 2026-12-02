"""
Persistent storage abstraction for Eu Edito.
Uses EU_EDITO_STORAGE_DIR (e.g., Railway Volume /data) when configured so videos and jobs persist cleanly.
"""
import os
import shutil
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def get_storage_root() -> Path:
    custom = (os.environ.get("EU_EDITO_STORAGE_DIR") or "").strip()
    if custom:
        root = Path(custom)
    elif Path("/data").exists() and os.access("/data", os.W_OK):
        root = Path("/data") / "eu_edito"
    else:
        root = BASE_DIR / "jobs_data"
    root.mkdir(parents=True, exist_ok=True)
    return root


STORAGE_ROOT = get_storage_root()
BROLLS_DIR = STORAGE_ROOT / "_brolls"
BROLLS_DIR.mkdir(parents=True, exist_ok=True)
CARDS_DIR = STORAGE_ROOT / "_cards"
CARDS_DIR.mkdir(parents=True, exist_ok=True)


def get_job_dir(job_id: str) -> Path:
    d = STORAGE_ROOT / job_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def cleanup_temp_dir(path: Path) -> None:
    try:
        if path.exists() and path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
    except Exception:
        pass


def cleanup_stale_jobs(max_age_hours: float = 4.0) -> list[str]:
    """Prune temporary job folders & old uploaded media older than max_age_hours while skipping active jobs."""
    cutoff = time.time() - max(0.25, float(max_age_hours)) * 3600.0
    active_cutoff = time.time() - 2.0 * 3600.0
    removed_ids: list[str] = []
    try:
        for item in STORAGE_ROOT.iterdir():
            if item.name.startswith("_"):
                if item.is_dir():
                    try:
                        for sub in item.iterdir():
                            if sub.is_file() and sub.stat().st_mtime < cutoff:
                                sub.unlink(missing_ok=True)
                    except Exception:
                        pass
                continue
            if not item.is_dir():
                continue
            try:
                latest_m = item.stat().st_mtime
                for sub in item.iterdir():
                    try:
                        latest_m = max(latest_m, sub.stat().st_mtime)
                    except Exception:
                        pass
                jfile = item / "job.json"
                if jfile.exists():
                    try:
                        import json
                        st = (json.loads(jfile.read_text(encoding="utf-8")).get("status") or "").lower()
                        if st in ("queued", "probing", "transcribing", "cutting", "rendering") and latest_m >= active_cutoff:
                            continue
                    except Exception:
                        pass
                if latest_m < cutoff:
                    shutil.rmtree(item, ignore_errors=True)
                    removed_ids.append(item.name)
            except Exception:
                pass
    except Exception:
        pass
    return removed_ids
