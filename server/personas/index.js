// Persona registry — the single source of truth for which personas exist.
// The rest of the app only talks to this registry, never to individual persona
// files. To add another member of the Council: create a file in this folder
// (see heracles.js) and add it to the `roster` array below.

import { heracles } from "./heracles.js";
import { hermes } from "./hermes.js";
import { athena } from "./athena.js";
import { prometheus } from "./prometheus.js";
import { apollo } from "./apollo.js";
import { hestia } from "./hestia.js";

// Order here controls the order the names appear in the UI roster.
const roster = [heracles, hermes, athena, prometheus, apollo, hestia];

const personas = Object.fromEntries(roster.map((p) => [p.id, p]));

// Every name the user might type for a persona (its id plus any aliases, e.g.
// "hercules"), lower-cased, mapped to the persona id. Used by the router.
const nameToId = new Map();
for (const p of roster) {
  for (const name of [p.id, ...(p.aliases ?? [])]) nameToId.set(name.toLowerCase(), p.id);
}

// The persona loaded by default. CLAUDE.md's runtime flow calls for "random on
// launch" eventually; we keep a fixed default for now so behavior is predictable.
export const DEFAULT_PERSONA_ID = heracles.id;

// Look up a persona by id. Returns undefined if it doesn't exist.
export function getPersona(id) {
  return personas[id];
}

// Resolve a typed name or alias ("Hercules", "athena") to a persona id.
export function resolvePersonaName(name) {
  return nameToId.get(String(name).toLowerCase());
}

// All names the router should recognise (ids + aliases).
export function personaNames() {
  return [...nameToId.keys()];
}

// Every member, in roster order (used when the whole Council answers).
export function allPersonas() {
  return [...roster];
}

// Public-facing list (no system prompts) — used to populate the UI picker.
export function listPersonas() {
  return roster.map(({ id, displayName }) => ({ id, displayName }));
}
