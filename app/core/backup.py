"""One-click backup and restore of the whole database."""

import os
import sqlite3
import tempfile
from datetime import datetime

MAGIC = b"SQLite format 3\x00"


class BackupError(ValueError):
    """Raised when a file is not a database this app can restore."""


def backup_bytes(database_path):
    """A consistent copy of the database, safe to take while it is in use."""
    if not os.path.exists(database_path):
        raise BackupError("There is no database to back up yet.")
    handle, temp_path = tempfile.mkstemp(suffix=".sqlite")
    os.close(handle)
    try:
        source = sqlite3.connect(database_path)
        target = sqlite3.connect(temp_path)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()
        with open(temp_path, "rb") as handle:
            return handle.read()
    finally:
        os.unlink(temp_path)


def restore_bytes(database_path, payload):
    """Replace the database with a backup, keeping the old one as a fallback."""
    if not payload or not payload.startswith(MAGIC):
        raise BackupError("That file is not a database backup.")
    handle, temp_path = tempfile.mkstemp(suffix=".sqlite")
    os.close(handle)
    try:
        with open(temp_path, "wb") as out:
            out.write(payload)
        check = sqlite3.connect(temp_path)
        try:
            tables = [
                row[0]
                for row in check.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            ]
            if not tables:
                raise BackupError("That backup is empty.")
        finally:
            check.close()
        if os.path.exists(database_path):
            os.replace(database_path, database_path + ".before-restore")
        os.replace(temp_path, database_path)
    finally:
        if os.path.exists(temp_path):
            os.unlink(temp_path)
    return True


def backup_filename():
    return "backup-%s.sqlite" % datetime.now().strftime("%Y%m%d-%H%M")
