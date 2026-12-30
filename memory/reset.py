"""Queue an owner-confirmed reset and execute it only on a cold start."""
import json
import secrets
import shutil
from pathlib import Path

from config.paths import ROOT_DIR, data_dir, env_path
from memory.note_files import _atomic_write

MARKER = ".pending-memory-reset.json"
MAP_FILES = ("person_map.json", "person_map.names.json", "person_map.links.json")


def _roots(settings):
    base = data_dir().resolve()
    protected = [ROOT_DIR, Path.cwd(), Path.home(), env_path(), base]
    reserved = [base / "agents", base / "identity", base / "library", Path(settings.library_dir)]
    reserved.append(base / "board")
    reserved += [ROOT_DIR / d for d in ("core", "memory", "interfaces", "config", "command",
                                        "setup", "scripts", "tests", ".git", ".venv")]
    roots = []
    for name in ("memory_dir", "notes_dir"):
        path = Path(getattr(settings, name))
        root = path.resolve()
        if (not str(getattr(settings, name)).strip() or path.is_symlink()
                or root.parent == root.parent.parent or root.is_mount()
                or any(p.resolve().is_relative_to(root) for p in protected + reserved)
                or any(root.is_relative_to(p.resolve()) for p in reserved)
                or (root.exists() and not root.is_dir())):
            raise ValueError("Unsafe memory or notes directory")
        roots.append(root)
    if roots[0].is_relative_to(roots[1]) or roots[1].is_relative_to(roots[0]):
        raise ValueError("Memory and notes directories overlap")
    return roots


def queue_reset(settings):
    roots = _roots(settings)
    marker = data_dir() / MARKER
    if marker.exists():
        raise ValueError("Reset already pending")
    ticket = secrets.token_hex(16)
    _atomic_write(marker, json.dumps({"ticket": ticket, "roots": list(map(str, roots))}))
    return ticket


def apply_pending_reset(settings):
    """Raise on any mismatch or partial deletion. Keep the marker for retry."""
    base = data_dir()
    marker = base / MARKER
    if marker.is_symlink():
        raise ValueError("Invalid reset marker")
    if not marker.exists():
        return None
    pending = json.loads(marker.read_text(encoding="utf-8"))
    roots = _roots(settings)
    ticket = pending["ticket"]
    if (pending["roots"] != list(map(str, roots)) or not isinstance(ticket, str)
            or len(ticket) != 32):
        raise ValueError("Reset configuration changed. Check memory and notes paths.")
    # Always derive deletion targets from validated settings, never the marker.
    for root in roots:
        if root.exists():
            shutil.rmtree(root)
        root.mkdir(parents=True)
    for name in MAP_FILES:
        (base / name).unlink(missing_ok=True)
    marker.unlink()
    return ticket
