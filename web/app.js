const baseUrlInput = document.getElementById("baseUrlInput");
const tokenInput = document.getElementById("tokenInput");
const projectInput = document.getElementById("projectInput");
const traceInput = document.getElementById("traceInput");
const healthBadge = document.getElementById("healthBadge");
const sidecarBadge = document.getElementById("sidecarBadge");
const stateOutput = document.getElementById("stateOutput");
const searchOutput = document.getElementById("searchOutput");
const execOutput = document.getElementById("execOutput");
const eventFeed = document.getElementById("eventFeed");

let wsConn = null;

baseUrlInput.value = window.location.origin || "http://127.0.0.1:7420";

function newTraceId() {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  const tid = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  traceInput.value = tid;
  return tid;
}

function getBaseUrl() {
  return (baseUrlInput.value || window.location.origin).replace(/\/+$/, "");
}

function authHeaders(traceId) {
  const headers = {
    "Content-Type": "application/json",
    "X-Trace-Id": traceId,
  };
  const tok = tokenInput.value.trim();
  if (tok) {
    headers.Authorization = `Bearer ${tok}`;
  }
  return headers;
}

async function callPowerd(path, method = "GET", body = null) {
  const traceId = newTraceId();
  const opts = { method, headers: authHeaders(traceId) };
  if (body !== null) {
    opts.body = JSON.stringify(body);
  }
  const resp = await fetch(`${getBaseUrl()}${path}`, opts);
  const text = await resp.text();
  let parsed = text;
  try {
    parsed = JSON.parse(text);
  } catch {
    // Keep raw text when error body is plain text
  }
  if (!resp.ok) {
    throw new Error(`HTTP ${resp.status}: ${typeof parsed === "string" ? parsed : JSON.stringify(parsed)}`);
  }
  return parsed;
}

function setBadge(el, label, cls) {
  el.textContent = label;
  el.className = `badge ${cls}`;
}

function appendEventRow(ev) {
  const item = document.createElement("li");
  const seq = ev.sequence ?? "?";
  const kind = ev.event_type ?? "event";
  const actor = ev.actor ?? "unknown";
  const tid = ev.correlation_id ?? "-";
  item.textContent = `#${seq} [${kind}] actor=${actor} trace=${tid}`;
  eventFeed.prepend(item);
  while (eventFeed.children.length > 50) {
    eventFeed.removeChild(eventFeed.lastElementChild);
  }
}

async function refreshHealthAndState() {
  try {
    const health = await callPowerd("/api/v1/health");
    setBadge(healthBadge, `powerd: ${health.status}`, health.status === "ok" ? "badge-ok" : "badge-err");
    const sc = health.knowledge_sidecar || {};
    if (sc.available) {
      setBadge(sidecarBadge, "Sidecar: live", "badge-ok");
    } else {
      setBadge(sidecarBadge, "Sidecar: degraded (offline)", "badge-warn");
    }
    const pid = encodeURIComponent(projectInput.value.trim() || "prj_control_plane");
    if (tokenInput.value.trim()) {
      const stateResp = await callPowerd(`/api/v1/projects/${pid}/state`);
      stateOutput.textContent = JSON.stringify(stateResp, null, 2);
      const eventsResp = await callPowerd(`/api/v1/projects/${pid}/events?from_sequence=1`);
      const events = Array.isArray(eventsResp) ? eventsResp : eventsResp.events || [];
      eventFeed.replaceChildren();
      for (const ev of events) {
        appendEventRow(ev);
      }
    } else {
      stateOutput.textContent = JSON.stringify(health, null, 2);
    }
  } catch (err) {
    setBadge(healthBadge, "powerd: unreachable", "badge-err");
    stateOutput.textContent = String(err);
  }
}

let pollTimer = null;

function connectEventsWs() {
  if (wsConn !== null) {
    wsConn.close();
  }
  if (pollTimer !== null) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
  const base = getBaseUrl().replace(/^http/, "ws");
  const pid = encodeURIComponent(projectInput.value.trim());
  const url = `${base}/ws/events?project_id=${pid}`;
  wsConn = new WebSocket(url);
  wsConn.addEventListener("open", () => {
    setBadge(healthBadge, "powerd: ok (WS live)", "badge-ok");
  });
  wsConn.addEventListener("message", (msg) => {
    try {
      appendEventRow(JSON.parse(msg.data));
    } catch {
      // Ignore malformed frame
    }
  });
  wsConn.addEventListener("error", () => {
    setBadge(healthBadge, "powerd: ok (WS rejected; authenticated poll)", "badge-warn");
    if (pollTimer === null && tokenInput.value.trim()) {
      pollTimer = setInterval(() => {
        void refreshHealthAndState();
      }, 2500);
    }
  });
}

document.getElementById("refreshBtn").addEventListener("click", () => {
  void refreshHealthAndState();
});

document.getElementById("wsConnectBtn").addEventListener("click", () => {
  connectEventsWs();
});

document.getElementById("searchBtn").addEventListener("click", () => {
  void (async () => {
    try {
      const vaultRoot = document.getElementById("vaultInput").value.trim();
      const query = document.getElementById("queryInput").value.trim();
      const mode = document.getElementById("modeSelect").value;
      const res = await callPowerd("/api/v1/search", "POST", {
        vault_root: vaultRoot,
        query,
        mode,
        limit: 10,
        rerank: mode === "hybrid",
      });
      searchOutput.textContent = JSON.stringify(res, null, 2);
    } catch (err) {
      searchOutput.textContent = String(err);
    }
  })();
});

document.getElementById("execBtn").addEventListener("click", () => {
  void (async () => {
    try {
      const command = document.getElementById("execCmdInput").value.trim();
      const argsRaw = document.getElementById("execArgsInput").value.trim();
      const args = argsRaw ? argsRaw.split(/\s+/) : [];
      const res = await callPowerd("/api/v1/exec", "POST", {
        capability_profile: "readonly",
        command,
        args,
        actor: "web_spa",
        audit_project_id: projectInput.value.trim() || "prj_control_plane",
      });
      execOutput.textContent = JSON.stringify(res, null, 2);
    } catch (err) {
      execOutput.textContent = String(err);
    }
  })();
});

void refreshHealthAndState();
