"""Unit and integration tests for Phase 3 (Semantic Router) & Phase 4 (Consolidation).

Run:
  python memory-service/test_v2_features.py
"""
import sys
import os
import json
import unittest
import numpy as np

# Ensure memory-service dir is in sys.path
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import chromadb
from chromadb.utils import embedding_functions

from router import SemanticRouter, PERSONA_ANCHORS
import consolidator

class TestSemanticRouter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.embedding_fn = embedding_functions.DefaultEmbeddingFunction()
        cls.router = SemanticRouter(cls.embedding_fn)

    def test_anchor_matrices_initialized(self):
        self.assertEqual(len(self.router.persona_matrices), 6)
        for p_id in ["heracles", "hermes", "athena", "prometheus", "apollo", "hestia"]:
            self.assertIn(p_id, self.router.persona_matrices)
            self.assertEqual(self.router.persona_matrices[p_id].shape[1], 384)

    def test_semantic_routing_accuracy(self):
        cases = [
            ("I keep procrastinating on the gym, just tell me to get moving.", "heracles"),
            ("Know any sneaky trick to get out of this boring meeting?", "hermes"),
            ("Help me plan my exam revision schedule for the next three weeks.", "athena"),
            ("Is it worth quitting a safe job to chase what I actually believe in?", "prometheus"),
            ("I bombed my audition but I want to keep going, pump me up!", "apollo"),
            ("I'm so tired and I skipped dinner again tonight.", "hestia"),
        ]
        for query, expected_persona in cases:
            res = self.router.route(query)
            self.assertEqual(
                res["selected_persona"],
                expected_persona,
                f"Query '{query}' expected {expected_persona}, got {res['selected_persona']}"
            )
            self.assertEqual(res["method"], "semantic")
            self.assertGreater(res["confidence"], 0.35)

    def test_sticky_short_queries(self):
        # Short query (< 4 words) should stick to current_persona
        res = self.router.route("Why?", current_persona="hermes")
        self.assertEqual(res["selected_persona"], "hermes")
        self.assertEqual(res["method"], "sticky_short")

        res2 = self.router.route("Tell me more.", current_persona="athena")
        self.assertEqual(res2["selected_persona"], "athena")
        self.assertEqual(res2["method"], "sticky_short")

    def test_low_confidence_fallback(self):
        # Gibberish or random numbers should have low similarity and fall back
        res = self.router.route("1029384756 9988776655 44332211", current_persona="prometheus", confidence_threshold=0.5)
        if res["confidence"] < 0.5:
            self.assertEqual(res["selected_persona"], "prometheus")
            self.assertEqual(res["method"], "sticky_low_confidence")


class TestConsolidator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = chromadb.Client()
        cls.embedding_fn = embedding_functions.DefaultEmbeddingFunction()
        cls.collection = cls.client.create_collection(
            "test_consolidation",
            embedding_function=cls.embedding_fn
        )

    def setUp(self):
        # Clear collection before each test
        existing = self.collection.get()
        if existing["ids"]:
            self.collection.delete(ids=existing["ids"])
        # Never write the archive into the real chroma-data/ during tests.
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_archive = consolidator.ARCHIVE_PATH
        consolidator.ARCHIVE_PATH = os.path.join(self._tmp.name, "archive.jsonl")
        self._orig_distill = consolidator.call_ollama_distill

    def tearDown(self):
        consolidator.ARCHIVE_PATH = self._orig_archive
        consolidator.call_ollama_distill = self._orig_distill
        self._tmp.cleanup()

    def _raw(self, id_, persona, msg, visibility="private"):
        self.collection.add(
            ids=[id_],
            documents=[msg],
            metadatas=[{
                "persona_id": persona,
                "persona_name": persona.title(),
                "user_message": msg,
                "reply": "ok.",
                "source": "user",
                "target": persona,
                "visibility": visibility,
                "memory_type": "raw_turn",
            }],
        )

    def test_distillation_and_deduplication(self):
        # Seed test raw turns
        self.collection.add(
            ids=["raw-1", "raw-2"],
            documents=["I work at Google as a distributed systems engineer.", "I love drinking black coffee."],
            metadatas=[
                {
                    "persona_id": "heracles",
                    "persona_name": "Heracles",
                    "user_message": "I work at Google as a distributed systems engineer.",
                    "reply": "Good. Build strong systems.",
                    "source": "user",
                    "target": "heracles",
                    "visibility": "private",
                    "memory_type": "raw_turn",
                },
                {
                    "persona_id": "heracles",
                    "persona_name": "Heracles",
                    "user_message": "I love drinking black coffee.",
                    "reply": "Bitter, as it should be.",
                    "source": "user",
                    "target": "heracles",
                    "visibility": "private",
                    "memory_type": "raw_turn",
                }
            ]
        )

        self.assertEqual(self.collection.count(), 2)

        # Mock the ollama call to test ETL logic deterministically
        original_distill = consolidator.call_ollama_distill
        try:
            consolidator.call_ollama_distill = lambda text, **kwargs: [
                {
                    "fact": "The user is a distributed systems engineer at Google.",
                    "category": "career",
                    "visibility": "public",
                    "target": "all"
                },
                {
                    "fact": "The user prefers drinking black coffee.",
                    "category": "preference",
                    "visibility": "public",
                    "target": "all"
                }
            ]

            # Run consolidation batch
            res = consolidator.consolidate_batch(self.collection, batch_size=10)
            self.assertEqual(res["status"], "completed")
            self.assertEqual(res["processed"], 2)
            self.assertEqual(res["facts_added"], 2)

            # Raw turns should be pruned from ChromaDB
            remaining_raw = self.collection.get(where={"memory_type": {"$eq": "raw_turn"}})
            self.assertEqual(len(remaining_raw["ids"]), 0)

            # Consolidated facts should be present -- and, distilled from
            # PRIVATE Heracles turns, they stay private to Heracles even though the
            # (mocked) model claimed they were public.
            facts = self.collection.get(where={"memory_type": {"$eq": "consolidated_fact"}})
            self.assertEqual(len(facts["ids"]), 2)
            for meta in facts["metadatas"]:
                self.assertEqual(meta["visibility"], "private")
                self.assertEqual(meta["target"], "heracles")
                self.assertEqual(meta["source"], "consolidation")

            # Test deduplication: run second batch with duplicate fact
            self.collection.add(
                ids=["raw-3"],
                documents=["I work at Google as a systems engineer."],
                metadatas=[{
                    "persona_id": "hermes",
                    "persona_name": "Hermes",
                    "user_message": "I work at Google as a systems engineer.",
                    "reply": "Cool job!",
                    "source": "user",
                    "target": "hermes",
                    "visibility": "private",
                    "memory_type": "raw_turn",
                }]
            )

            consolidator.call_ollama_distill = lambda text, **kwargs: [
                {
                    # Semantically nearly identical to existing fact
                    "fact": "The user is a distributed systems engineer at Google.",
                    "category": "career",
                    "visibility": "public",
                    "target": "all"
                }
            ]

            res2 = consolidator.consolidate_batch(self.collection, batch_size=10)
            self.assertEqual(res2["status"], "completed")
            # Same fact, but Heracles's copy is private to Heracles -- Hermes can't
            # see it, so Hermes gets his own private copy (not a duplicate).
            self.assertEqual(res2["facts_added"], 1)

            # A THIRD private-to-Hermes turn with the same fact IS a duplicate.
            self._raw("raw-4", "hermes", "Still at Google, still distributed systems.")
            res3 = consolidator.consolidate_batch(self.collection, batch_size=10)
            self.assertEqual(res3["facts_added"], 0)

            # Archive file must exist and contain JSONL
            self.assertTrue(os.path.exists(consolidator.ARCHIVE_PATH))
            with open(consolidator.ARCHIVE_PATH, "r", encoding="utf-8") as f:
                lines = f.readlines()
                self.assertEqual(len(lines), 4)

        finally:
            consolidator.call_ollama_distill = original_distill

    def test_batches_never_mix_privacy_scopes(self):
        self._raw("k1", "heracles", "My father died last year.")
        self._raw("d1", "hermes", "I secretly want to quit my job.")
        self._raw("p1", "apollo", "I play guitar.", visibility="public")
        self._raw("p2", "hestia", "I have a cat named Miso.", visibility="public")

        seen = []
        def fake(text, **kw):
            seen.append(text)
            return [{"fact": f"fact {len(seen)}", "visibility": "public", "target": "all"}]
        consolidator.call_ollama_distill = fake

        for _ in range(3):
            consolidator.consolidate_batch(self.collection, batch_size=10)

        self.assertEqual(len(seen), 3)  # heracles-private, hermes-private, public
        for text in seen:
            self.assertFalse("hermes" in text and "heracles" in text)
        self.assertTrue(any("guitar" in t and "Miso" in t for t in seen))

        facts = self.collection.get(where={"memory_type": {"$eq": "consolidated_fact"}})
        scopes = sorted((m["visibility"], m["target"]) for m in facts["metadatas"])
        self.assertEqual(scopes, [("private", "heracles"), ("private", "hermes"), ("public", "all")])

    def test_parse_failure_keeps_turns_then_parks(self):
        self._raw("x1", "athena", "I train every morning at 5.")

        def bad(text, **kw):
            raise consolidator.DistillationParseError("garbage")
        consolidator.call_ollama_distill = bad

        for attempt in range(1, consolidator.MAX_PARSE_FAILURES + 1):
            res = consolidator.consolidate_batch(self.collection, batch_size=10)
            self.assertEqual(res["status"], "error")
            self.assertEqual(res["processed"], 0)
            # Never pruned: still in the store and retrievable.
            self.assertEqual(self.collection.count(), 1)

        meta = self.collection.get(ids=["x1"])["metadatas"][0]
        self.assertEqual(meta["memory_type"], consolidator.PARKED_TYPE)
        self.assertFalse(os.path.exists(consolidator.ARCHIVE_PATH))
        # Parked turns are out of the queue.
        res = consolidator.consolidate_batch(self.collection, batch_size=10)
        self.assertEqual(res["status"], "idle")

    def test_network_error_does_not_count_as_parse_failure(self):
        self._raw("n1", "prometheus", "I'm writing a novel.")
        def down(text, **kw):
            raise ConnectionError("ollama down")
        consolidator.call_ollama_distill = down
        for _ in range(5):
            consolidator.consolidate_batch(self.collection, batch_size=10)
        meta = self.collection.get(ids=["n1"])["metadatas"][0]
        self.assertEqual(meta["memory_type"], "raw_turn")
        self.assertNotIn("consolidation_failures", meta)

    def test_parse_distilled_shapes(self):
        p = consolidator.parse_distilled
        self.assertEqual(p('{"facts": []}'), [])
        self.assertEqual(p('[]'), [])
        self.assertEqual(p('{"facts": [{"fact": "a"}]}'), [{"fact": "a"}])
        self.assertEqual(p('{"fact": "a"}'), [{"fact": "a"}])
        for bad in ['', 'not json', '{"facts": ', '{"something": 1}', '42']:
            with self.assertRaises(consolidator.DistillationParseError):
                p(bad)

    def test_preemption_abort(self):
        self.collection.add(
            ids=["raw-abort"],
            documents=["Some raw message"],
            metadatas=[{
                "persona_id": "hestia",
                "persona_name": "Hestia",
                "user_message": "Some raw message",
                "reply": "Waku waku",
                "source": "user",
                "target": "hestia",
                "visibility": "private",
                "memory_type": "raw_turn",
            }]
        )
        # Abort condition is True immediately
        res = consolidator.consolidate_batch(
            self.collection,
            batch_size=10,
            is_aborted=lambda: True
        )
        self.assertEqual(res["status"], "aborted")
        self.assertEqual(res["processed"], 0)
        # Raw turn remains untouched
        self.assertEqual(self.collection.count(), 1)


if __name__ == "__main__":
    unittest.main()

