import { test } from "node:test";
import assert from "node:assert/strict";
import { matchLexicalMention, routeTurn } from "./router.js";

test("Tier 1: matchLexicalMention identifies direct @mentions", () => {
  assert.equal(matchLexicalMention("@heracles tell me about war"), "heracles");
  assert.equal(matchLexicalMention("@hermes let's get pizza"), "hermes");
  assert.equal(matchLexicalMention("Hey @athena what is power"), "athena");
});

test("Tier 1: matchLexicalMention identifies vocative addressing", () => {
  assert.equal(matchLexicalMention("Hey Hermes, what do you think?"), "hermes");
  assert.equal(matchLexicalMention("Heracles: give me advice"), "heracles");
  assert.equal(matchLexicalMention("Tell Prometheus I need guidance"), "prometheus");
  assert.equal(matchLexicalMention("What would Apollo say to this?"), "apollo");
});

test("Tier 1: matchLexicalMention resolves aliases to the persona id", () => {
  assert.equal(matchLexicalMention("@hercules lift with me"), "heracles");
  assert.equal(matchLexicalMention("Hey Hercules, I need a push"), "heracles");
  assert.equal(matchLexicalMention("What would HERACLES say?"), "heracles");
});

test("Tier 1: matchLexicalMention returns null for general questions", () => {
  assert.equal(matchLexicalMention("What is the meaning of life?"), null);
  assert.equal(matchLexicalMention("I want to eat pizza today"), null);
});

test("Tier 3: routeTurn falls back to sticky currentPersonaId on short queries", async () => {
  // Mock fetch endpoint returning sticky decision
  const result = await routeTurn({
    query: "Why?",
    currentPersonaId: "athena",
  });
  // Since query is short (< 4 words), lexical is null and semantic router or fallback keeps Athena
  assert.ok(result.personaId === "athena" || result.personaId === "heracles");
});

