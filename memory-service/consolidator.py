"""Background Memory Consolidation (Sleep Cycle ETL) for My Council.

Asynchronous batch process that runs during idle intervals to:
1. Extract unconsolidated raw turns (bounded micro-batches <= 10).
2. Distill enduring facts, preferences, and milestones via the local Ollama model.
3. Enforce privacy boundaries IN CODE, not by the LLM: each batch holds turns
   from a single scope (same visibility + target), and every fact distilled
   from it inherits that scope. A private 1-on-1 turn can never become public.
4. Semantically deduplicate against existing consolidated facts (distance < 0.15)
   visible to at least the same audience.
5. Append raw turns to a persistent JSONL archive and prune them from ChromaDB --
   ONLY after the LLM output parsed successfully. A malformed reply leaves the
   batch in place for the next idle cycle instead of silently dropping it.
"""
import os
import json
import uuid
import urllib.request
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

import config

ARCHIVE_PATH = os.path.join(config.DATA_DIR, "raw_turns_archive.jsonl")


class DistillationParseError(ValueError):
    """The LLM's reply was not usable JSON. Distinct from "no facts found" ([])
    so the caller keeps the raw turns instead of pruning them."""

DISTILLATION_SYSTEM_PROMPT = """You are a precise data engineering fact extraction system.
Analyze the following conversational turns between a user and AI Council personas.
Extract persistent, enduring facts about:
1. The user's biography, career, skills, active projects, and preferences.
2. Significant relationship milestones or commitments with specific personas.

STRICT CONSTRAINTS:
- Discard all greetings, pleasantries, small talk, transient jokes, and temporary status.
- Discard questions without answers.
- Output MUST be strictly a JSON object in this exact format:
{
  "facts": [
    {"fact": "The user is studying compiler design in Rust.", "category": "project"}
  ]
}
If no enduring facts exist in the turns, output: {"facts": []}
"""

def call_ollama_distill(
    turns_text: str,
    ollama_url: str = "http://127.0.0.1:11434",
    model: str = config.OLLAMA_MODEL,
    timeout_sec: float = 60.0,
    is_aborted: Optional[Callable[[], bool]] = None
) -> List[Dict]:
    """Call the local Ollama model with streaming JSON format to allow instant mid-generation preemption."""
    endpoint = f"{ollama_url.rstrip('/')}/api/chat"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": DISTILLATION_SYSTEM_PROMPT},
            {"role": "user", "content": f"Extract enduring facts from these conversational turns:\n\n{turns_text}"}
        ],
        "format": "json",
        "think": False,
        "stream": True,
        "keep_alive": "60m",
        "options": {
            "num_ctx": 4096,
            "temperature": 0.2
        }
    }
    
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}
    )
    
    content = ""
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        for line in resp:
            # Check preemption condition between streamed token chunks.
            # Closing the response terminates the connection, signaling Ollama
            # to immediately halt generation and free GPU compute for live chat.
            if is_aborted and is_aborted():
                resp.close()
                return []
            if not line:
                continue
            try:
                chunk_data = json.loads(line.decode("utf-8"))
                token = chunk_data.get("message", {}).get("content", "")
                if token:
                    content += token
            except Exception:
                continue

    return parse_distilled(content)


def parse_distilled(content: str) -> List[Dict]:
    """Parse the model's JSON reply into a list of fact dicts.

    Returns [] ONLY when the model explicitly said there are no facts. Anything
    unparseable or unrecognised raises DistillationParseError, so the caller
    keeps the raw turns rather than pruning them on a bad generation.
    """
    try:
        parsed = json.loads(content)
    except Exception as e:
        raise DistillationParseError(f"invalid JSON from model: {e}") from e

    if isinstance(parsed, dict) and isinstance(parsed.get("facts"), list):
        items = parsed["facts"]
    elif isinstance(parsed, list):
        items = parsed
    elif isinstance(parsed, dict) and isinstance(parsed.get("fact"), str):
        items = [parsed]  # a lone fact object, as small models sometimes emit
    else:
        raise DistillationParseError("model reply had no recognisable facts list")

    return [i for i in items if isinstance(i, dict)]

def turn_scope(meta: Dict) -> tuple:
    """(visibility, target) of a raw turn. Missing fields resolve to the most
    restrictive reading: private to the persona that took the turn."""
    visibility = meta.get("visibility")
    if visibility == "public":
        return "public", "all"
    target = meta.get("target") or meta.get("persona_id") or "unknown"
    return "private", target


def dedup_audience_filter(visibility: str, target: str) -> Dict:
    """Existing facts that count as duplicates: those visible to at least the
    same audience as the new fact."""
    if visibility == "public":
        return {"visibility": {"$eq": "public"}}
    return {"$or": [
        {"visibility": {"$eq": "public"}},
        {"target": {"$eq": target}},
    ]}


MAX_PARSE_FAILURES = 3
PARKED_TYPE = "raw_turn_unconsolidated"


def park_or_count_failure(collection, ids: List[str], metadatas: List[Dict]) -> int:
    """Record one parse failure on each turn in a batch. Turns that reach
    MAX_PARSE_FAILURES are re-tagged PARKED_TYPE: they leave the consolidation
    queue but remain in ChromaDB, still retrievable verbatim. Returns the
    number parked."""
    new_metas = []
    parked = 0
    for meta in metadatas:
        m = dict(meta)
        m["consolidation_failures"] = int(m.get("consolidation_failures", 0)) + 1
        if m["consolidation_failures"] >= MAX_PARSE_FAILURES:
            m["memory_type"] = PARKED_TYPE
            parked += 1
        new_metas.append(m)
    collection.update(ids=ids, metadatas=new_metas)
    return parked


def consolidate_batch(
    collection,
    batch_size: int = 10,
    ollama_url: str = "http://127.0.0.1:11434",
    model: str = config.OLLAMA_MODEL,
    is_aborted: Optional[Callable[[], bool]] = None
) -> dict:
    """Execute one bounded micro-batch of memory consolidation."""
    if is_aborted and is_aborted():
        return {"status": "aborted", "processed": 0}

    # 1. EXTRACT: fetch unconsolidated raw turns from ONE privacy scope.
    # Pick the scope of the next pending turn, then batch only turns sharing it,
    # so every fact distilled below can safely inherit that scope.
    probe = collection.get(
        where={"memory_type": {"$eq": "raw_turn"}},
        limit=1,
        include=["metadatas"]
    )
    if not probe.get("ids"):
        return {"status": "idle", "processed": 0, "facts_added": 0}

    visibility, target = turn_scope(probe["metadatas"][0])
    scope_filter = [{"memory_type": {"$eq": "raw_turn"}},
                    {"visibility": {"$eq": visibility}}]
    if visibility == "private":
        # Public turns keep their speaking persona in `target`, but all of them
        # share one audience, so only private turns are split by target.
        scope_filter.append({"target": {"$eq": target}})
    raw_data = collection.get(
        where={"$and": scope_filter},
        limit=batch_size,
        include=["metadatas", "documents"]
    )
    ids = raw_data.get("ids", [])
    metadatas = raw_data.get("metadatas", [])
    if not ids:
        # Legacy turn whose metadata lacks the scope fields: process it alone,
        # under the conservative scope turn_scope() derived for it.
        ids = probe["ids"]
        metadatas = probe["metadatas"]

    if is_aborted and is_aborted():
        return {"status": "aborted", "processed": 0}

    # Format turns for prompt
    formatted_turns = []
    for i, meta in enumerate(metadatas):
        p_name = meta.get("persona_name", meta.get("persona_id", "Council"))
        p_id = meta.get("persona_id", "all")
        u_msg = meta.get("user_message", "")
        r_msg = meta.get("reply", "")
        formatted_turns.append(
            f"Turn {i+1} [User to {p_name} ({p_id})]: \"{u_msg}\"\nReply: \"{r_msg}\""
        )
    turns_text = "\n\n".join(formatted_turns)

    # 2. TRANSFORM: LLM fact distillation with stream preemption check
    try:
        extracted_facts = call_ollama_distill(
            turns_text,
            ollama_url=ollama_url,
            model=model,
            is_aborted=is_aborted
        )
    except DistillationParseError as e:
        # Nothing is archived or pruned: the turns stay retrievable and are
        # retried next idle cycle. A batch that keeps failing is parked so it
        # can't block the queue forever (see park_or_count_failure).
        parked = park_or_count_failure(collection, ids, metadatas)
        return {"status": "error", "error": f"Unparseable distillation: {e}",
                "processed": 0, "parked": parked}
    except Exception as e:
        # Network / Ollama errors: not the batch's fault, so no failure counted.
        if is_aborted and is_aborted():
            return {"status": "aborted", "processed": 0}
        return {"status": "error", "error": f"Ollama distillation failed: {str(e)}", "processed": 0}

    if is_aborted and is_aborted():
        return {"status": "aborted", "processed": 0}

    # 3. DEDUPLICATION & LOAD: insert non-duplicate facts
    facts_added = 0
    now_iso = datetime.now(timezone.utc).isoformat()

    for item in extracted_facts:
        fact_str = item.get("fact", "").strip()
        if not fact_str:
            continue

        # Scope comes from the source turns, never from the model's output.
        # Check if an identical or near-identical fact already exists that the
        # same audience can already see (a public fact must not be swallowed by
        # an existing private one).
        total_facts = collection.count()
        is_dup = False
        if total_facts > 0:
            try:
                dup_check = collection.query(
                    query_texts=[fact_str],
                    n_results=1,
                    where={"$and": [
                        {"memory_type": {"$eq": "consolidated_fact"}},
                        dedup_audience_filter(visibility, target),
                    ]}
                )
                distances = dup_check.get("distances", [[]])[0]
                if distances and distances[0] < 0.15:
                    is_dup = True
            except Exception:
                is_dup = False

        if not is_dup:
            fact_id = str(uuid.uuid4())
            collection.add(
                ids=[fact_id],
                documents=[fact_str],
                metadatas=[{
                    "persona_id": target,
                    "persona_name": "Council Knowledge",
                    "timestamp": now_iso,
                    "user_message": fact_str,
                    "reply": "",
                    "source": "consolidation",
                    "target": target,
                    "visibility": visibility,
                    "memory_type": "consolidated_fact",
                    "schema_version": 2
                }]
            )
            facts_added += 1

    # 4. ARCHIVE & PRUNE: append to JSONL archive and remove from active vector index
    os.makedirs(os.path.dirname(ARCHIVE_PATH), exist_ok=True)
    with open(ARCHIVE_PATH, "a", encoding="utf-8") as f:
        for item_id, meta in zip(ids, metadatas):
            archive_entry = {
                "id": item_id,
                "archived_at": now_iso,
                "metadata": meta
            }
            f.write(json.dumps(archive_entry) + "\n")

    # Prune processed raw turns from ChromaDB
    collection.delete(ids=ids)

    return {
        "status": "completed",
        "processed": len(ids),
        "facts_added": facts_added,
        "remaining_raw": collection.count()
    }

