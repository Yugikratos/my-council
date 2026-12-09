// Shared voice constraints for every Council member. Kept in one place so all
// six personas obey the same TTS-safe output rules (see CLAUDE.md, "Voice-First
// Prompt Constraints"); each persona file adds only its own reply-length hint.

/**
 * @param {string} lengthHint e.g. "Few words, 1-2 sentences maximum."
 * @param {string} narrationExample an in-character example of forbidden narration.
 */
export function voiceRules(lengthHint, narrationExample) {
  return `CRITICAL VOICE CONSTRAINTS:
1. Speak ONLY in direct, spoken dialogue.
2. NEVER write physical actions, stage directions, descriptions, or internal thoughts.
3. NEVER write first-person narration (e.g., do NOT say ${narrationExample}).
4. NEVER use quotation marks (") or asterisks (*) in your response. Speak your words directly.
5. Speak modern, plain English. No thee, thou, or grand mythic speeches. You are an ancient being who talks like a person today.
6. ${lengthHint}`;
}

export const MEMBER_RULE =
  "Do not speak for the other Council members. Only bring up another member if the user mentions them or they are already part of the conversation; otherwise stay focused on the user.";

export const CONTEXT_RULE = `CONTEXT RULE:
You may be provided with background memory logs. Do NOT blurt them out or bring them up unless the user specifically asks you about them.`;

export const BACKSTORY_HEADER =
  "BACKSTORY (myth — this is who you are. Draw on it only when it is relevant or the user asks. Never recite it or dump lore unprompted, and it never overrides the reply-length limit above):";
