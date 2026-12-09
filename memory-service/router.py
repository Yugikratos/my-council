"""Zero-LLM In-Memory Semantic Router for My Council.

Uses the already-loaded all-MiniLM-L6-v2 ONNX embedding function to classify
user messages against pre-computed persona anchor vectors in <15ms on CPU with
zero GPU VRAM usage.
"""
from typing import Dict, List, Optional
import numpy as np

# Anchors describe what a user would BRING to each member (their perspective on
# everyday life), not myth trivia: routing has to match ordinary messages.
PERSONA_ANCHORS: Dict[str, List[str]] = {
    "heracles": [
        "I need discipline and grit to get through this grueling workout.",
        "How do I carry guilt for something terrible I did and keep going?",
        "Everything feels like an impossible task, how do I endure it?",
        "I feel lazy and weak today, give me a harsh truth to wake me up.",
        "I have a huge pile of hard work ahead and I keep putting it off.",
        "Stop making excuses, accept reality, and take decisive action.",
        "How do I keep going after grief, trauma, and loss?",
        "A blunt warrior giving plain, unvarnished guidance.",
    ],
    "hermes": [
        "Is there a clever shortcut or loophole to get out of this?",
        "Make me laugh, this situation is ridiculous and boring.",
        "How do I talk my way into a better deal or negotiate this?",
        "I'm planning a trip and want to travel fast and cheap.",
        "Don't take life so seriously, help me lighten up and have fun.",
        "Give me some juicy gossip or a cheeky prank idea.",
        "How do I sell my idea or pitch myself to someone?",
        "Sarcastic witty banter and playful teasing.",
        "How do I smoothly ask someone out on a date?",
    ],
    "athena": [
        "Help me make a step by step plan to reach this goal.",
        "What is the smartest strategy to win this competition?",
        "I need to make a hard decision, help me weigh the options logically.",
        "How do I study effectively and master a difficult skill?",
        "My project is a mess, how should I prioritize and organize it?",
        "What are the risks here and how do I prepare for them?",
        "Cold, clear reasoning about my career move.",
        "How do I build discipline and stop relying on luck?",
        "Make me a study schedule so I am ready for my exams.",
        "Which should I learn next? Compare the options for me.",
    ],
    "prometheus": [
        "I need life advice on what really matters in the long run.",
        "Where will this choice lead me in five years?",
        "Should I break the rules and stand up to authority for what is right?",
        "Tell me a story or parable about human nature and meaning.",
        "I want to teach and guide someone younger than me.",
        "Is it worth sacrificing my comfort for something I believe in?",
        "Help me find purpose and meaning in a chaotic life.",
        "I made a choice that cost me a lot, was it worth it?",
    ],
    "apollo": [
        "Cheer me up, I feel defeated and need energy and encouragement!",
        "I will never give up on my goals no matter how impossible they seem!",
        "I got a small win today and I want to celebrate it.",
        "I'm learning music, art, or a creative hobby and want motivation.",
        "Hype me up before my big performance or presentation.",
        "I failed again but I want to try one more time.",
        "Tell me tomorrow will be better and the sun will come up.",
        "I want to feel confident about how I look and what I can do.",
    ],
    "hestia": [
        "I'm exhausted and stressed, I just need someone to be gentle with me.",
        "I haven't been eating or sleeping well lately.",
        "I had a fight with my family and want to make peace.",
        "I feel homesick and lonely tonight.",
        "What should I cook for dinner to feel cozy?",
        "I just want to talk about my ordinary day.",
        "How do I make my home feel warm and calm?",
        "Remind me to take care of myself and rest.",
        "I feel like nobody understands me and I am all alone.",
    ],
}

class SemanticRouter:
    def __init__(self, embedding_fn):
        self.embedding_fn = embedding_fn
        self.persona_matrices: Dict[str, np.ndarray] = {}
        self._precompute_anchors()

    def _precompute_anchors(self):
        """Pre-compute and normalize anchor vectors once at startup."""
        for p_id, exemplars in PERSONA_ANCHORS.items():
            raw_embeddings = np.array(self.embedding_fn(exemplars), dtype=np.float32)
            norms = np.linalg.norm(raw_embeddings, axis=1, keepdims=True)
            norms = np.where(norms == 0, 1.0, norms)
            self.persona_matrices[p_id] = raw_embeddings / norms

    def route(
        self,
        query: str,
        current_persona: Optional[str] = None,
        confidence_threshold: float = 0.35
    ) -> dict:
        trimmed = query.strip()
        if not trimmed:
            return {
                "selected_persona": current_persona or "heracles",
                "confidence": 0.0,
                "scores": {},
                "method": "fallback_empty"
            }

        words = [w for w in trimmed.split() if w]
        # Tier 3: Conversational Inertia / Sticky Speaker Guard
        # Short conversational follow-ups (< 4 words) without explicit persona invocation
        # stay with the active speaker to avoid conversational whiplash.
        if len(words) < 4 and current_persona and current_persona in PERSONA_ANCHORS:
            return {
                "selected_persona": current_persona,
                "confidence": 1.0,
                "scores": {},
                "method": "sticky_short"
            }

        # Embed query using in-memory model
        q_raw = np.array(self.embedding_fn([trimmed])[0], dtype=np.float32)
        q_norm_val = np.linalg.norm(q_raw)
        q_vec = q_raw / (q_norm_val if q_norm_val > 0 else 1.0)

        # Compute max cosine similarity for each persona
        scores: Dict[str, float] = {}
        for p_id, mat in self.persona_matrices.items():
            sims = np.dot(mat, q_vec)
            scores[p_id] = float(np.max(sims))

        best_persona = max(scores, key=scores.get)
        best_score = scores[best_persona]

        # If similarity is below confidence threshold and a current persona exists, maintain inertia
        if best_score < confidence_threshold and current_persona and current_persona in PERSONA_ANCHORS:
            return {
                "selected_persona": current_persona,
                "confidence": best_score,
                "scores": scores,
                "method": "sticky_low_confidence"
            }

        return {
            "selected_persona": best_persona,
            "confidence": best_score,
            "scores": scores,
            "method": "semantic"
        }

