"""My Council — migrate stored memories to the Greek Council (v3 roster).

The Council's personas were redesigned in v3 as an original Greek mythology
council, and each legacy persona ID maps to one Greek member (see ID_MAP).
Memories are tagged with persona ids, so without this private memories would be
orphaned (their `target` would match no persona) and lost to retrieval.

For every entry tagged with an old id this:
  - remaps persona_id / target / persona_name to the new member, and
  - on raw turns, sets `legacy_persona` to the old id. The app (server/context.js)
    then uses the USER's words from that turn but never the old character's
    reply, so a Greek member is never handed a legacy persona's lines as its own.

Safe to re-run: entries already migrated are skipped. Before any change the
whole data directory is copied to a timestamped backup next to it.

Stop the memory service before running:
    .\\.venv\\Scripts\\python.exe memory-service\\migrate_v3_greek.py
Add --dry-run to only report what would change.
"""
import os
import shutil
import sys
from collections import Counter
from datetime import datetime

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import chromadb

import config

# Legacy persona IDs (pre-v3) -> Greek Council ids.
ID_MAP = {
    "kratos": "heracles",
    "dante": "hermes",
    "vergil": "athena",
    "jiraiya": "prometheus",
    "naruto": "apollo",
    "anya": "hestia",
}
NAMES = {
    "heracles": "Heracles",
    "hermes": "Hermes",
    "athena": "Athena",
    "prometheus": "Prometheus",
    "apollo": "Apollo",
    "hestia": "Hestia",
}


def remap(meta: dict):
    """Return the migrated metadata, or None if this entry needs no change."""
    old_pid = meta.get("persona_id")
    old_target = meta.get("target")
    if old_pid not in ID_MAP and old_target not in ID_MAP:
        return None

    m = dict(meta)
    if old_pid in ID_MAP:
        m["persona_id"] = ID_MAP[old_pid]
        m["persona_name"] = NAMES[m["persona_id"]]
    if old_target in ID_MAP:
        m["target"] = ID_MAP[old_target]
    if m.get("memory_type", "raw_turn") != "consolidated_fact" and old_pid in ID_MAP:
        m["legacy_persona"] = old_pid
    return m


def backup_data_dir() -> str:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = f"{config.DATA_DIR.rstrip(os.sep)}-backup-{stamp}"
    shutil.copytree(config.DATA_DIR, dest)
    return dest


def migrate(dry_run: bool = False) -> None:
    print(f"ChromaDB data: {config.DATA_DIR}")
    client = chromadb.PersistentClient(path=config.DATA_DIR)
    try:
        collection = client.get_collection(config.COLLECTION_NAME)
    except Exception as e:
        print(f"Collection '{config.COLLECTION_NAME}' not found: {e}")
        return

    data = collection.get(include=["metadatas"])
    ids, metas = data["ids"], data["metadatas"]
    print(f"Entries: {len(ids)}")

    updates = [(i, remap(m or {})) for i, m in zip(ids, metas)]
    updates = [(i, m) for i, m in updates if m is not None]
    print(f"Entries to migrate: {len(updates)}")
    print("By new member:", dict(Counter(m["persona_id"] for _, m in updates)))
    if not updates:
        print("Nothing to do.")
        return
    if dry_run:
        print("Dry run — no changes written.")
        return

    # Release the client's file handles before copying the data directory.
    del collection, client
    print(f"Backup written to: {backup_data_dir()}")

    collection = chromadb.PersistentClient(path=config.DATA_DIR).get_collection(
        config.COLLECTION_NAME
    )
    for start in range(0, len(updates), 50):
        batch = updates[start:start + 50]
        collection.update(ids=[i for i, _ in batch], metadatas=[m for _, m in batch])

    left = [m for m in collection.get(include=["metadatas"])["metadatas"] if remap(m or {})]
    print(f"Migrated {len(updates)} entries. Entries still on old ids: {len(left)}")


if __name__ == "__main__":
    migrate(dry_run="--dry-run" in sys.argv)
