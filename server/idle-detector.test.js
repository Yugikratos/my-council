import test from "node:test";
import assert from "node:assert/strict";

import { config } from "./config.js";
import { IdleDetector } from "./idle-detector.js";

test("idle consolidation asks for the same model the chat uses", async (t) => {
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url, init) => {
    calls.push({ url, body: JSON.parse(init.body) });
    return { ok: true, json: async () => ({ processed: 0 }) };
  });
  t.mock.method(console, "log", () => {});
  const enabled = config.memory.enabled;
  config.memory.enabled = true;
  t.after(() => (config.memory.enabled = enabled));

  const detector = new IdleDetector({ idleThresholdMs: 1, memoryUrl: "http://memory" });
  detector.lastActivityTime = 0;
  await detector.checkIdle();

  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "http://memory/consolidate");
  assert.equal(calls[0].body.model, config.ollama.model);
});
