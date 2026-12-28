"""Authenticated local storage for destination credentials."""
import json
import os
from pathlib import Path
from threading import Lock

from cryptography.fernet import Fernet, InvalidToken


class IdentityStore:
    def __init__(self, path, state):
        external = os.environ.get("OPENPALAI_INITIATIVE_KEY_FILE")
        self.path = Path(external) if external else path.with_name("local.initiative-key")
        self.cipher = None
        self._lock = Lock()
        self.locked = {}
        self.create = not external and not any("sealed_key" in row for row in state.values())
        for destination, row in state.items():
            if "sealed_key" not in row:
                continue
            token = row.pop("sealed_key")
            row.pop("key", None)
            try:
                self.prepare()
                owner, secret = json.loads(self.cipher.decrypt(token))
                if owner != destination or not isinstance(secret, str) or not secret.strip():
                    raise ValueError
                row["key"] = secret
            except (OSError, InvalidToken, TypeError, ValueError):
                self.locked[destination] = token

    def prepare(self):
        with self._lock:
            self._load()

    def _load(self):
        if self.cipher is not None:
            return
        if self.create and not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
            with os.fdopen(os.open(self.path, flags, 0o600), "wb") as out:
                out.write(Fernet.generate_key())
                out.flush()
                os.fsync(out.fileno())
        self.cipher = Fernet(self.path.read_bytes().strip())
        self.create = False

    def seal(self, snapshot):
        for destination, row in snapshot.items():
            if not destination.endswith(":hol"):
                continue
            secret = row.pop("key", None)
            if destination in self.locked:
                row["sealed_key"] = self.locked[destination]
            elif secret:
                payload = json.dumps([destination, secret]).encode()
                row["sealed_key"] = self.cipher.encrypt(payload).decode("ascii")
