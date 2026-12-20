// Council mode: "Council, should I ...?" gets one short answer from EVERY member.
//
// Each member answers separately and never sees the others' replies from this
// turn: a small model shown another member's words copies their voice (the same
// rule as context.js). Replies are generated one at a time because the GPU can
// only run one, but speech starts as soon as the first sentence is ready.

import { buildOllamaMessages } from "./context.js";
import { createReplyFilter } from "./reply-filter.js";
import { SentenceStreamer } from "./sentence-streamer.js";

// One verdict plus, at most, one reason.
const MAX_SENTENCES = 2;

// "Council, ..." / "Hey Council: ..." / "@council ...". Speech-to-text often drops
// the comma or hears "counsel", so a bare leading name also counts when a question
// or request follows it ("Council should I ..."), but not "Council tax is due".
const ADDRESS =
  /^\s*(?:(?:hey|hi|hello|ok|okay|so|dear)\s+)?(?:the\s+)?coun(?:cil|sel)\s*[,:!]\s*/i;
const AT_ADDRESS = /(?:^|\s)@council\b[,:]?\s*/i;
const SPOKEN_ADDRESS =
  /^\s*(?:(?:hey|hi|ok|okay|so|dear)\s+)?(?:the\s+)?coun(?:cil|sel)\s+(?=(?:should|shall|what|who|when|where|which|why|how|is|are|am|can|could|would|will|do|does|did|i|i'm|i’m|my|tell|help|give|please)\b)/i;
const REFERENCE =
  /\b(?:ask\s+the\s+council|what\s+(?:do|does|would)\s+the\s+council\s+(?:think|say|suggest))\b/i;

/**
 * If the message is addressed to the whole Council, return the question to ask
 * them (without the "Council," part). Otherwise null.
 * @param {string} text
 * @returns {string|null}
 */
export function councilQuestion(text) {
  if (!text) return null;
  for (const pattern of [ADDRESS, AT_ADDRESS, SPOKEN_ADDRESS]) {
    if (pattern.test(text)) {
      // Nothing left means a bare "Hey Council!", which isn't a question for six.
      return text.replace(pattern, " ").trim() || null;
    }
  }
  return REFERENCE.test(text) ? text.trim() : null;
}

// How a verdict should open depends on the question. Told to always start with yes
// or no, the model answers "What do I do?" with "Yes."; given sample openings, it
// copies them into every reply. So pick the fitting rule here, with no examples.
export function openingRule(question) {
  // The last sentence that asks something; the rest is background.
  const asked = question.match(/[^.!?]+\?/g)?.pop().trim() ?? question;
  if (/\bor\b/i.test(asked)) return "Begin by naming which of the user's options you pick.";
  if (/^(?:so\s+)?(?:should|shall|is|are|am|can|could|would|will|do|does|did)\b/i.test(asked)) {
    return "Begin with yes or no.";
  }
  return "Begin with the one thing the user should do. Do not begin with yes or no.";
}

/** Extra system text that turns a chatty persona into one voice on a panel. */
export function councilInstruction(persona, question) {
  return (
    "[COUNCIL QUESTION] The user has asked the whole Council, and each member gives one verdict. " +
    "Reply with ONE short sentence of at most 18 words. " +
    `${openingRule(question)} Then give your reason. ` +
    "Never answer with a question, never say it depends, and never tell the user to define, decide, or think about it. " +
    "Do not use your usual catchphrases. " +
    `Judge it only by your own angle: ${persona.councilAngle}`
  );
}

/**
 * Ask every member in turn, streaming SSE events through `send`.
 *
 * Events: { type: "council", members, speech }, then for each member
 * { type: "speaker", personaId, displayName } followed by its tokens. Audio events
 * share one utterance and carry the personaId whose voice they are.
 *
 * @param {object} opts
 * @param {Array<object>} opts.members    personas, in speaking order
 * @param {Array<object>} opts.messages   session log ending with the question
 * @param {Map<string, Array>} opts.memories  retrieved memories by persona id
 * @param {(event: object) => void} opts.send
 * @param {(messages: Array, opts: object) => AsyncIterable<string>} opts.stream
 * @param {object|null} opts.tts          pipeline from createTtsPipeline, or null
 * @param {AbortSignal} [opts.signal]     aborted when the client goes away
 * @returns {Promise<Array<{persona: object, text: string}>>} completed replies
 */
export async function askCouncil({ members, messages, memories, send, stream, tts, signal }) {
  const replies = [];
  const question = messages.at(-1).content;
  send({ type: "council", members: members.map((m) => m.id), speech: Boolean(tts) });

  for (const persona of members) {
    if (signal?.aborted) break;
    send({ type: "speaker", personaId: persona.id, displayName: persona.displayName });

    const filter = createReplyFilter({
      displayName: persona.displayName,
      maxSentences: MAX_SENTENCES,
    });
    const sentences = new SentenceStreamer({ minChars: 20 });
    const emit = (text) => {
      if (!text) return;
      send({ type: "token", value: text });
      for (const s of sentences.push(text)) tts?.enqueue(s, false, persona.id);
    };

    const prompt = buildOllamaMessages(
      persona,
      messages,
      memories.get(persona.id) ?? [],
      councilInstruction(persona, question)
    );
    for await (const token of stream(prompt, { signal })) emit(filter.push(token));
    emit(filter.flush());
    for (const s of sentences.flush()) tts?.enqueue(s, false, persona.id);

    const text = filter.text();
    if (text) replies.push({ persona, text });
  }

  tts?.finish();
  return replies;
}
