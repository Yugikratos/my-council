// My Council — frontend chat logic.
//
// The browser owns the conversation (the server is stateless): we keep the full
// session log here and send it with every turn. Switching personas keeps one
// continuous session — the transcript stays, and each speaker is recorded so the
// server can attribute the other Council members' turns to the active persona.

const chatEl = document.getElementById("chat");
const formEl = document.getElementById("composer");
const inputEl = document.getElementById("input");
const sendBtn = document.getElementById("send");
const rosterEl = document.getElementById("roster");

let personas = []; // [{ id, displayName }] from GET /api/personas
let activeId = null; // id of the currently selected persona
let currentAbortController = null;

// The session log, in order. Each entry is one turn:
//   { role: "user", content }
//   { role: "assistant", content, persona }   // persona = who said it
const history = [];

function activePersona() {
  if (activeId === "auto") {
    return { id: "auto", displayName: "Council" };
  }
  return personas.find((p) => p.id === activeId);
}

const PERSONA_PLACEHOLDERS = {
  heracles: "Speak plainly.",
  hermes: "What's the deal?",
  athena: "State your goal.",
  prometheus: "Think ahead...",
  apollo: "Any good news?",
  hestia: "How are you?",
  auto: "Address the Council...",
};

function applyTheme(id) {
  const appEl = document.querySelector(".app");
  if (!appEl) return;
  [...appEl.classList].forEach((c) => {
    if (c.startsWith("theme-")) appEl.classList.remove(c);
  });
  appEl.classList.add(`theme-${id}`);
  if (inputEl) {
    inputEl.placeholder = PERSONA_PLACEHOLDERS[id] || "Speak plainly.";
  }
}

// --- Council turns (all six answer) -----------------------------------------
// While the Council speaks, the avatar and theme follow whoever is talking. With
// speech, that is whoever's clip is PLAYING, since the text runs well ahead.

let councilOnStage = false;

function showSpeaker(id) {
  if (window.avatarManager?.activeId === id) return;
  applyTheme(id);
  window.avatarManager?.switchPersona(id);
}

// The Council is done: give the stage back to the selected persona.
function leaveStage() {
  if (!councilOnStage) return;
  councilOnStage = false;
  if (activeId !== "auto") showSpeaker(activeId);
}

if (window.voiceManager) {
  window.voiceManager.onSpeaker = (id) => {
    if (councilOnStage) showSpeaker(id);
  };
  window.voiceManager.onFinished = () => {
    // Muted while members are still answering: the end of the stream handles it.
    if (!inputEl.disabled) leaveStage();
  };
}

// --- Persona roster (header picker) ---------------------------------------

async function loadPersonas() {
  try {
    const res = await fetch("/api/personas");
    const data = await res.json();
    personas = data.personas;
    // Default to "auto" (Council) mode for intelligent multi-agent routing
    activeId = "auto";
    renderRoster();
    
    // Set initial theme class on the app container
    const defaultPersona = data.default ?? personas[0]?.id;
    if (defaultPersona) {
      applyTheme(defaultPersona);
    }
    
    if (window.avatarManager && defaultPersona) {
      window.avatarManager.switchPersona(defaultPersona);
    }
  } catch {
    // If this fails the server is down; the first send will surface the error.
  }
}

function renderRoster() {
  rosterEl.innerHTML = "";

  // Council (Auto-Route) option
  const autoBtn = document.createElement("button");
  autoBtn.type = "button";
  autoBtn.className = "persona-btn" + (activeId === "auto" ? " active" : "");
  autoBtn.textContent = "⚡ Council";
  autoBtn.setAttribute("aria-pressed", String(activeId === "auto"));
  autoBtn.addEventListener("click", () => switchPersona("auto"));
  rosterEl.appendChild(autoBtn);

  for (const p of personas) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "persona-btn" + (p.id === activeId ? " active" : "");
    btn.textContent = p.displayName;
    btn.setAttribute("aria-pressed", String(p.id === activeId));
    btn.addEventListener("click", () => switchPersona(p.id));
    rosterEl.appendChild(btn);
  }
}

function switchPersona(id) {
  if (id === activeId) return;
  activeId = id;
  if (councilOnStage) {
    // Picking someone ends the Council's turn, including speech still to come.
    currentAbortController?.abort();
    window.voiceManager?.stop();
    councilOnStage = false;
  }
  renderRoster();
  
  if (id === "auto") {
    addDivider("The Council (Auto-Route)");
    if (inputEl) inputEl.placeholder = PERSONA_PLACEHOLDERS.auto;
  } else {
    applyTheme(id);
    const persona = personas.find((p) => p.id === id);
    if (persona) addDivider(persona.displayName);
    if (window.avatarManager) {
      window.avatarManager.switchPersona(id);
    }
  }
  
  inputEl.focus();
}

// --- UI helpers -----------------------------------------------------------

// Add a message bubble and return its body element (so we can stream into it).
function addMessage(role, text = "", speaker = "") {
  const bubble = document.createElement("div");
  bubble.className = `msg ${role}`;

  if (role !== "error") {
    const who = document.createElement("span");
    who.className = "who";
    who.textContent = role === "user" ? "You" : speaker;
    bubble.appendChild(who);
  }

  const body = document.createElement("span");
  body.className = "body";
  body.textContent = text;
  bubble.appendChild(body);

  chatEl.appendChild(bubble);
  scrollToBottom();
  return body;
}

// A light marker in the transcript showing which persona now holds the floor.
function addDivider(name) {
  const last = chatEl.lastElementChild;
  if (last && last.classList.contains("divider")) last.remove(); // collapse repeats
  const div = document.createElement("div");
  div.className = "divider";
  div.textContent = name;
  chatEl.appendChild(div);
  scrollToBottom();
}

function scrollToBottom() {
  chatEl.scrollTop = chatEl.scrollHeight;
}

function setBusy(busy) {
  sendBtn.disabled = busy;
  inputEl.disabled = busy;
  rosterEl.querySelectorAll("button").forEach((b) => (b.disabled = busy));
  if (!busy) inputEl.focus();
}

// Replace a streaming bubble with an error message.
function showError(body, message) {
  const bubble = body.parentElement;
  bubble.className = "msg error";
  bubble.textContent = message;
  scrollToBottom();
}

// Auto-grow the textarea as you type, and toggle deep-active styling if "/deep" is typed.
inputEl.addEventListener("input", () => {
  inputEl.style.height = "auto";
  // scrollHeight leaves out the border; without it a single line shows a scrollbar.
  const border = inputEl.offsetHeight - inputEl.clientHeight;
  inputEl.style.height = Math.min(inputEl.scrollHeight + border, 160) + "px";
  
  if (inputEl.value.trim().startsWith("/deep")) {
    inputEl.classList.add("deep-active");
  } else {
    inputEl.classList.remove("deep-active");
  }
});

// Click affordance to prepend /deep to composer.
const deepTrigger = document.getElementById("deep-trigger");
if (deepTrigger) {
  deepTrigger.addEventListener("click", () => {
    const val = inputEl.value.trim();
    if (!val.startsWith("/deep")) {
      inputEl.value = "/deep " + inputEl.value.trim();
      inputEl.value = inputEl.value.trim() + " "; // Add extra space
    }
    inputEl.classList.add("deep-active");
    inputEl.focus();
    inputEl.dispatchEvent(new Event("input"));
  });
}

// Click affordance to address the whole Council.
document.getElementById("council-trigger")?.addEventListener("click", () => {
  const val = inputEl.value.trim();
  if (!/^council\b/i.test(val)) inputEl.value = `Council, ${val}`;
  inputEl.focus();
  inputEl.dispatchEvent(new Event("input"));
});

// Enter sends; Shift+Enter inserts a newline.
inputEl.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    formEl.requestSubmit();
  }
});

// --- Chat flow ------------------------------------------------------------

formEl.addEventListener("submit", async (e) => {
  e.preventDefault();
  const text = inputEl.value.trim();
  if (!text) return;

  // Concurrency guard: abort any active running stream first
  if (currentAbortController) {
    currentAbortController.abort();
  }
  currentAbortController = new AbortController();
  const signal = currentAbortController.signal;

  // Stop any active audio playback immediately from previous turns
  if (window.voiceManager) {
    window.voiceManager.stop();
  }
  leaveStage();

  // Stop any active microphone listening when manually submitting a chat message
  if (window.micManager) {
    window.micManager.notifyChatStart();
  }

  const persona = activePersona();
  if (!persona) return; // personas haven't loaded yet

  // Detect if this is a deep turn
  const isDeep = text.startsWith("/deep");
  const displayMsg = isDeep ? text.slice(5).trim() : text;

  // Show and record the user's message.
  const userMsgBody = addMessage("user", displayMsg);
  if (isDeep) {
    userMsgBody.parentElement.classList.add("deep");
    const badge = document.createElement("span");
    badge.className = "deep-badge";
    badge.textContent = "Deep Query";
    const whoEl = userMsgBody.parentElement.querySelector(".who");
    if (whoEl) {
      whoEl.after(badge);
    }
  }

  history.push({ role: "user", content: text });

  inputEl.value = "";
  inputEl.style.height = "auto";
  inputEl.classList.remove("deep-active");
  setBusy(true);

  // Placeholder bubble for the streaming reply, labeled with the active persona.
  let replyBody = addMessage("persona", "", persona.displayName);
  replyBody.parentElement.classList.add("cursor");

  if (window.avatarManager) {
    window.avatarManager.setTalking(true, isDeep);
  }

  let reply = "";
  let errored = false;
  let currentSpeakerId = persona.id;

  // Put the current reply in the session log, recording who said it so later
  // personas see it attributed by name. Safe to call twice.
  let recorded = false;
  const recordReply = () => {
    if (recorded || !reply || errored) return;
    recorded = true;
    history.push({ role: "assistant", content: reply, persona: currentSpeakerId });
  };

  // Council turn: the first member takes the waiting bubble, the rest get their own.
  let councilSpeech = false;
  let speakers = 0;
  const startSpeaker = ({ personaId, displayName }) => {
    if (speakers++ > 0) {
      recordReply();
      replyBody.parentElement.classList.remove("cursor");
      if (!reply) replyBody.parentElement.remove();
      replyBody = addMessage("persona", "", displayName);
      replyBody.parentElement.classList.add("cursor");
      reply = "";
      recorded = false;
    } else {
      const whoEl = replyBody.parentElement.querySelector(".who");
      if (whoEl) whoEl.textContent = displayName;
    }
    currentSpeakerId = personaId;
    if (speakers === 1 || !councilSpeech || window.voiceManager?.muted) showSpeaker(personaId);
  };

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ personaId: persona.id, messages: history }),
      signal,
    });

    if (!res.ok) {
      throw new Error(`Server error (${res.status}).`);
    }

    await readStream(res, (event) => {
      if (event.type === "route") {
        currentSpeakerId = event.personaId;
        const whoEl = replyBody.parentElement.querySelector(".who");
        if (whoEl) whoEl.textContent = event.displayName;
        applyTheme(event.personaId);
        if (window.avatarManager) {
          window.avatarManager.switchPersona(event.personaId);
          window.avatarManager.setTalking(true, isDeep);
        }
      } else if (event.type === "council") {
        councilOnStage = true;
        councilSpeech = event.speech;
      } else if (event.type === "speaker") {
        startSpeaker(event);
      } else if (event.type === "token") {
        reply += event.value;
        replyBody.textContent = reply;
        scrollToBottom();
      } else if (event.type === "notice") {
        // Non-fatal info (e.g. memory unavailable) — show above the reply bubble.
        const n = document.createElement("div");
        n.className = "notice";
        n.textContent = event.message;
        chatEl.insertBefore(n, replyBody.parentElement);
        scrollToBottom();
      } else if (event.type === "error") {
        errored = true;
        showError(replyBody, event.message);
      } else if (event.type === "done") {
        // Record now, not when the stream closes: speech keeps it open for a while,
        // and a new message sent meanwhile aborts it.
        recordReply();
        // --- CLOUD-REPLY SIGNAL HOOK ---
        // Styled dynamically based on event.source ("cloud" | "local").
        // Apply the deep mode styling and badge ONLY when source is genuinely "cloud".
        if (event.source === "cloud") {
          replyBody.parentElement.classList.add("deep");
          if (!replyBody.parentElement.querySelector(".deep-badge")) {
            const badge = document.createElement("span");
            badge.className = "deep-badge";
            badge.textContent = "Deep Mind";
            const whoEl = replyBody.parentElement.querySelector(".who");
            if (whoEl) whoEl.after(badge);
          }
        }
        // Restore input widgets as soon as the text is done. The avatar keeps
        // its thinking pose while the server finishes synthesizing speech, so it
        // doesn't drop to idle for a few seconds before the voice starts: the
        // first audio clip switches it to talking (AvatarManager.setSpeaking),
        // and the stream closing clears it if no audio comes (finally below).
        // Muted: no audio will play, so go idle now.
        setBusy(false);
        if (window.avatarManager && window.voiceManager?.muted) {
          window.avatarManager.setTalking(false);
        }
      } else if (event.type === "audio") {
        if (window.voiceManager) {
          window.voiceManager.handleAudioEvent(event);
        }
      }
    });

    if (reply) {
      recordReply();
    } else if (!errored) {
      // Nothing came back and no error reported — drop the empty bubble.
      replyBody.parentElement.remove();
    }
  } catch (err) {
    if (err.name === "AbortError") {
      return;
    }
    showError(replyBody, err.message || "Could not reach the server.");
  } finally {
    // Only cleanup global state if this is the latest active query
    if (currentAbortController?.signal === signal) {
      replyBody.parentElement?.classList.remove("cursor");
      setBusy(false);
      
      if (window.avatarManager) {
        window.avatarManager.setTalking(false);
      }

      // No speech on its way (muted or unavailable): nothing else will end the turn.
      if (!window.voiceManager?.activeUtteranceId) leaveStage();

      // Notify MicManager that the turn is complete!
      if (window.micManager && typeof window.micManager.onChatTurnComplete === "function") {
        window.micManager.onChatTurnComplete();
      }
    } else {
      replyBody.parentElement?.classList.remove("cursor");
      if (!reply) {
        replyBody.parentElement?.remove();
      }
    }
  }
});

// Read a Server-Sent Events stream (frames separated by a blank line, each line
// prefixed with "data:") and invoke onEvent for every JSON payload.
async function readStream(res, onEvent) {
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });

    let sepIndex;
    while ((sepIndex = buffer.indexOf("\n\n")) !== -1) {
      const frame = buffer.slice(0, sepIndex).trim();
      buffer = buffer.slice(sepIndex + 2);
      if (!frame.startsWith("data:")) continue;

      try {
        onEvent(JSON.parse(frame.slice(5).trim()));
      } catch {
        // Ignore a malformed frame rather than breaking the stream.
      }
    }
  }
}

// Toggle collapse/expand of the chat panel.
const toggleBtn = document.getElementById("chat-toggle");
const appContainer = document.querySelector(".app");

if (toggleBtn && appContainer) {
  toggleBtn.addEventListener("click", () => {
    appContainer.classList.toggle("collapsed");
  });
}

// Boot: load the roster, then focus the input.
loadPersonas().finally(() => inputEl.focus());
