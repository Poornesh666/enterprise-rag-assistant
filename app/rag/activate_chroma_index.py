
"""Safely activate a previously validated ChromaDB build."""

import gc
from pathlib import Path

import chromadb

from app.core.config import settings


active_dir = Path(settings.chroma_db_path)
temp_dir = active_dir.parent / (
    "chroma_db_build_910d7c5788b343a791b8bebe2ab9f97b"
)
backup_dir = active_dir.parent / f"{active_dir.name}_backup"


def main() -> None:
    # Refuse to proceed if the expected directories are missing.
    if not active_dir.is_dir():
        raise FileNotFoundError(f"Active index missing: {active_dir}")

    if not temp_dir.is_dir():
        raise FileNotFoundError(f"Temporary index missing: {temp_dir}")

    if backup_dir.exists():
        raise FileExistsError(
            f"Backup already exists: {backup_dir}. "
            "Nothing was changed."
        )

    # Validate the replacement before changing either directory.
    client = chromadb.PersistentClient(path=str(temp_dir))
    try:
        collection = client.get_collection(settings.collection_name)
        count = collection.count()
        metadata = collection.get(include=["metadatas"])["metadatas"]

        missing_source = sum("source" not in m for m in metadata)
        missing_role = sum("role" not in m for m in metadata)
        missing_category = sum("category" not in m for m in metadata)

        print("Temporary chunks:", count)
        print("Missing source:", missing_source)
        print("Missing role:", missing_role)
        print("Missing category:", missing_category)

        if count == 0 or any(
            (missing_source, missing_role, missing_category)
        ):
            raise RuntimeError(
                "Temporary index validation failed; no directories changed."
            )
    finally:
        # ChromaDB 1.5.9 exposes stop() on its internal System.
        # This is an internal API, not a stable public close method.
        client._system.stop()
        del client
        gc.collect()

    moved_old_index = False

    try:
        # Keep the old index as a rollback copy.
        active_dir.rename(backup_dir)
        moved_old_index = True

        # Activate the already-built replacement.
        temp_dir.rename(active_dir)

    except Exception:
        # Restore the old index if activation failed.
        if moved_old_index and backup_dir.exists():
            if not active_dir.exists():
                backup_dir.rename(active_dir)

        raise

    print("\nReplacement activated.")
    print("Previous index retained at:", backup_dir)
    print("Active index:", active_dir)
    print("Next: verify the active index in a fresh process.")


if __name__ == "__main__":
    main()
