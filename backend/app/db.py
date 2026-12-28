import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def connect(path: Path) -> Iterator[sqlite3.Connection]:
    """Open the database, commit on success, roll back on error, always close."""
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        # Overwrite deleted rows, so withdrawn answers and photos are really gone.
        connection.execute("PRAGMA secure_delete = ON")
        with connection:
            yield connection
    finally:
        connection.close()
