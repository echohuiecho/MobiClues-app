"""Delete the local database and stored images."""

import shutil
from pathlib import Path

from app.config import get_settings


def main() -> None:
    settings = get_settings()
    if settings.database_url.startswith("sqlite:///"):
        path = Path(settings.database_url.removeprefix("sqlite:///"))
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(str(path) + suffix)
            if candidate.is_file():
                candidate.unlink()
    if settings.blob_store == "local" and settings.blob_dir.exists():
        shutil.rmtree(settings.blob_dir)
    if not settings.database_url.startswith("sqlite:///") or settings.blob_store != "local":
        print("Hosted data (Supabase database or bucket) is not deleted by this script.")
    print("purged")


if __name__ == "__main__":
    main()
