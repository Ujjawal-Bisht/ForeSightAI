"""Keep validated provider responses so interrupted simulations can resume."""

from contextlib import closing
from hashlib import sha256
from pathlib import Path
from sqlite3 import connect

from pydantic import BaseModel


class ReactionCheckpoint:
    def __init__(self, path: Path, model: str):
        self.path = path
        self.model = model
        with closing(connect(self.path)) as connection, connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS reactions (prompt_key TEXT PRIMARY KEY, payload TEXT NOT NULL)"
            )

    def _key(self, prompt: str) -> str:
        return sha256(f"{self.model}\0{prompt}".encode()).hexdigest()

    def load(self, prompt: str) -> str | None:
        with closing(connect(self.path)) as connection, connection:
            row = connection.execute(
                "SELECT payload FROM reactions WHERE prompt_key = ?", (self._key(prompt),)
            ).fetchone()
        return row[0] if row else None

    def save(self, prompt: str, reaction: BaseModel) -> None:
        with closing(connect(self.path)) as connection, connection:
            connection.execute(
                "INSERT INTO reactions (prompt_key, payload) VALUES (?, ?) "
                "ON CONFLICT (prompt_key) DO NOTHING",
                (self._key(prompt), reaction.model_dump_json()),
            )
