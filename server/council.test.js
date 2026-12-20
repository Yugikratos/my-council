import { test } from "node:test";
import assert from "node:assert/strict";

import { councilQuestion, openingRule, askCouncil } from "./council.js";
import { buildOllamaMessages } from "./context.js";
import { allPersonas, getPersona } from "./personas/index.js";

test("councilQuestion strips the address and keeps the question", () => {
  const q = "should I quit my job?";
  for (const t of [`Council, ${q}`, `hey Council, ${q}`, `The Council: ${q}`, `@council ${q}`]) {
    assert.equal(councilQuestion(t), q, t);
  }
  // Speech-to-text: no comma, or the homophone.
  assert.equal(councilQuestion(`Council ${q}`), q);
  assert.equal(councilQuestion(`Counsel, ${q}`), q);
  assert.equal(
    councilQuestion("What does the Council think about moving?"),
    "What does the Council think about moving?"
  );
});

test("councilQuestion ignores messages that aren't for the Council", () => {
  for (const t of [
    "",
    "Should I quit my job?",
    "Council tax is too high",
    "I work for the city council, it's dull",
    "Hey Council!",
    "Athena, should I trust the council?",
  ]) {
    assert.equal(councilQuestion(t), null, t);
  }
});

test("openingRule fits the kind of question", () => {
  assert.match(openingRule("Should I text my ex? I miss them."), /with yes or no/);
  assert.match(openingRule("My friend lied. Do I confront them or let it go?"), /options/);
  assert.match(openingRule("I never finish projects. What do I do?"), /Do not begin with yes/);
  assert.match(openingRule("help me calm down"), /Do not begin with yes/);
});

function run(overrides = {}) {
  const events = [];
  const prompts = [];
  const spoken = [];
  const opts = {
    members: allPersonas(),
    messages: [{ role: "user", content: "Should I go?" }],
    memories: new Map([["athena", [{ user_message: "SECRET", persona_id: "athena", reply: "ok" }]]]),
    send: (e) => events.push(e),
    stream: async function* (messages) {
      prompts.push(messages);
      yield "Yes, go now and enjoy it. ";
      yield "It is worth it. This third sentence must be cut.";
    },
    tts: { enqueue: (s, last, id) => spoken.push([id, s]), finish: () => spoken.push("finish") },
    ...overrides,
  };
  return askCouncil(opts).then((replies) => ({ replies, events, prompts, spoken }));
}

test("every member answers once, in order, in their own voice", async () => {
  const ids = allPersonas().map((p) => p.id);
  const { replies, events, spoken } = await run();

  assert.deepEqual(events[0], { type: "council", members: ids, speech: true });
  assert.deepEqual(events.filter((e) => e.type === "speaker").map((e) => e.personaId), ids);
  assert.deepEqual(replies.map((r) => r.persona.id), ids);
  assert.ok(replies.every((r) => r.text === "Yes, go now and enjoy it. It is worth it."));
  assert.equal(spoken.pop(), "finish");
  assert.deepEqual([...new Set(spoken.map(([id]) => id))], ids);
});

test("a member's private memories reach only that member", async () => {
  const { prompts } = await run();
  const withSecret = prompts.map((p) => JSON.stringify(p).includes("SECRET"));
  assert.deepEqual(withSecret, allPersonas().map((p) => p.id === "athena"));
});

test("stops asking members once the client has gone", async () => {
  const controller = new AbortController();
  let calls = 0;
  const { replies } = await run({
    signal: controller.signal,
    stream: async function* () {
      calls++;
      controller.abort();
      yield "Yes, do it today.";
    },
  });
  assert.equal(calls, 1);
  assert.equal(replies.length, 1);
});

test("after a Council turn, a member sees the question and only its own answer", () => {
  const log = [
    { role: "user", content: "Council, should I go?" },
    { role: "assistant", persona: "heracles", content: "HERACLES-WORDS" },
    { role: "assistant", persona: "athena", content: "ATHENA-WORDS" },
    { role: "user", content: "Why?" },
  ];
  const [system, ...turns] = buildOllamaMessages(getPersona("athena"), log);
  assert.deepEqual(turns, [
    { role: "user", content: "Council, should I go?" },
    { role: "assistant", content: "ATHENA-WORDS" },
    { role: "user", content: "Why?" },
  ]);
  assert.ok(!system.content.includes("HERACLES-WORDS"));

  // Someone who wasn't part of it only learns that it happened.
  const [other, ...otherTurns] = buildOllamaMessages(getPersona("hestia"), log);
  assert.deepEqual(otherTurns, [{ role: "user", content: "Why?" }]);
  assert.ok(other.content.includes("User to Heracles, Athena"));
  assert.ok(!other.content.includes("ATHENA-WORDS"));
});
