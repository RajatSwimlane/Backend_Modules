// ---------- Admin key ---------------------------------------------------
// Matches the default in .env.example. If you change ADMIN_API_KEY in .env,
// type the new value into the top-right box and click Save.
const DEFAULT_ADMIN_KEY = "change-me-admin-key";
const KEY_STORAGE = "hr_admin_key";

// Auto-seed the default on first visit so the dashboard "just works".
let adminKey = localStorage.getItem(KEY_STORAGE);
if (!adminKey) {
  adminKey = DEFAULT_ADMIN_KEY;
  localStorage.setItem(KEY_STORAGE, adminKey);
}

function updateKeyStatus() {
  const el = document.getElementById("key-status");
  if (adminKey) { el.textContent = "saved"; el.className = "pill pill-ok"; }
  else { el.textContent = "not set"; el.className = "pill pill-warn"; }
}
const keyInput = document.getElementById("admin-key");
keyInput.value = adminKey;
updateKeyStatus();

function saveKey() {
  adminKey = keyInput.value.trim();
  localStorage.setItem(KEY_STORAGE, adminKey);
  updateKeyStatus();
  // Clear any stale 401 entries from the activity panel on re-save
  document.getElementById("activity-list").innerHTML = "";
  refreshAll();
}
document.getElementById("save-key").onclick = saveKey;
keyInput.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); saveKey(); } });

// ---------- Fetch helpers ----------------------------------------------
async function api(path, { method = "GET", body, admin = true } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (admin) headers["x-admin-key"] = adminKey;
  const res = await fetch(path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  const text = await res.text();
  let data = null;
  if (text) {
    try { data = JSON.parse(text); } catch (_) { /* non-JSON (e.g. plain "Internal Server Error") */ }
  }
  if (!res.ok) {
    const msg = (data && data.detail) || text || `HTTP ${res.status}`;
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return data;
}

function toast(msg, isError) {
  // Cheap toast: drop a line into the activity list client-side
  const list = document.getElementById("activity-list");
  const li = document.createElement("li");
  li.className = isError ? "error" : "";
  li.innerHTML = `<span class="ts">${new Date().toLocaleTimeString()}</span>
                  <span class="kind">${isError ? "UI.error" : "UI"}</span>
                  <span class="msg">${msg}</span>`;
  list.insertBefore(li, list.firstChild);
}

// ---------- Tab switching ----------------------------------------------
const tabs = document.querySelectorAll(".tab");
const panels = document.querySelectorAll(".panel");
tabs.forEach((t) => t.addEventListener("click", () => {
  tabs.forEach((x) => x.classList.remove("active"));
  t.classList.add("active");
  const target = t.dataset.tab;
  panels.forEach((p) => p.classList.toggle("hidden", p.dataset.panel !== target));
  refreshFor(target);
}));

// MCQ / coding form switch
document.querySelectorAll(".qswitch").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll(".qswitch").forEach((x) => x.classList.remove("active"));
  b.classList.add("active");
  document.getElementById("form-mcq").classList.toggle("hidden", b.dataset.q !== "mcq");
  document.getElementById("form-coding").classList.toggle("hidden", b.dataset.q !== "coding");
}));

// ---------- Dashboard stats --------------------------------------------
async function refreshStats() {
  const statsEl = document.getElementById("stats");
  if (!adminKey) {
    statsEl.innerHTML = `<div class="stat"><div class="l">Admin key required</div><div class="n">—</div></div>`;
    return;
  }
  try {
    const [cands, qs, tests, invs, resSum] = await Promise.all([
      api("/api/admin/candidates"),
      api("/api/admin/questions"),
      api("/api/admin/tests"),
      api("/api/invites"),
      api("/api/results"),
    ]);
    statsEl.innerHTML = `
      <div class="stat"><div class="l">Candidates</div><div class="n">${cands.length}</div></div>
      <div class="stat"><div class="l">Questions</div><div class="n">${qs.length}</div></div>
      <div class="stat"><div class="l">Tests</div><div class="n">${tests.length}</div></div>
      <div class="stat"><div class="l">Invites</div><div class="n">${invs.length}</div></div>
      <div class="stat"><div class="l">Results</div><div class="n">${resSum.count}</div></div>
      <div class="stat"><div class="l">Pending invites</div><div class="n">${invs.filter((i)=>i.status==="pending").length}</div></div>
      <div class="stat"><div class="l">Sent</div><div class="n">${invs.filter((i)=>["sent","reminded","opened"].includes(i.status)).length}</div></div>
      <div class="stat"><div class="l">Submitted</div><div class="n">${invs.filter((i)=>i.status==="submitted").length}</div></div>
    `;
  } catch (e) {
    statsEl.innerHTML = `<div class="stat"><div class="l">Error</div><div class="n">${e.message}</div></div>`;
  }
}

// ---------- Candidates -------------------------------------------------
document.getElementById("form-candidate").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  const body = {
    name: f.name.value.trim(),
    email: f.email.value.trim(),
    phone: f.phone.value.trim(),
  };
  try {
    await api("/api/admin/candidates", { method: "POST", body });
    toast(`Candidate "${body.name}" created`);
    f.reset();
    refreshCandidates();
  } catch (err) { toast(err.message, true); }
});

async function refreshCandidates() {
  if (!adminKey) return;
  const rows = await api("/api/admin/candidates").catch(() => []);
  const tbody = document.querySelector("#table-candidates tbody");
  tbody.innerHTML = rows.map((c) =>
    `<tr><td>${escapeHtml(c.name)}</td><td>${escapeHtml(c.email)}</td><td>${escapeHtml(c.phone || "")}</td><td class="idcell">${c.id}</td></tr>`
  ).join("") || `<tr><td colspan="4" class="muted">No candidates yet. Add one above.</td></tr>`;
}

// ---------- Questions --------------------------------------------------
document.getElementById("form-mcq").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  const ids = [...f.querySelectorAll('[name="opt_id[]"]')].map((i) => i.value.trim());
  const texts = [...f.querySelectorAll('[name="opt_text[]"]')].map((i) => i.value.trim());
  const corrects = [...f.querySelectorAll('[name="opt_correct[]"]:checked')].map((i) => i.value);

  const options = ids.map((id, i) => ({ id, text: texts[i] })).filter((o) => o.id && o.text);
  const body = {
    type: "mcq",
    prompt: f.prompt.value.trim(),
    max_score: Number(f.max_score.value),
    options,
    correct_option_ids: corrects,
    allow_multiple: f.allow_multiple.value === "true",
  };
  try {
    await api("/api/admin/questions", { method: "POST", body });
    toast("MCQ question created");
    f.reset();
    refreshQuestions();
  } catch (err) { toast(err.message, true); }
});

document.getElementById("add-tc").addEventListener("click", () => {
  const row = document.createElement("div");
  row.className = "tc-row";
  row.innerHTML = `<input name="tc_input[]" placeholder="input"/><input name="tc_expected[]" placeholder="expected"/><label>hidden<input type="checkbox" name="tc_hidden[]" value="1" checked/></label><input name="tc_weight[]" type="number" value="1" step="0.5"/>`;
  document.getElementById("tc-rows").appendChild(row);
});

document.getElementById("form-coding").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  const inputs = [...f.querySelectorAll('[name="tc_input[]"]')].map((i) => i.value);
  const expected = [...f.querySelectorAll('[name="tc_expected[]"]')].map((i) => i.value);
  const hidden = [...document.querySelectorAll('#tc-rows .tc-row')].map((row) =>
    !!row.querySelector('[name="tc_hidden[]"]:checked')
  );
  const weights = [...f.querySelectorAll('[name="tc_weight[]"]')].map((i) => Number(i.value));

  const test_cases = inputs.map((_, i) => ({
    input: inputs[i],
    expected_output: expected[i],
    hidden: hidden[i],
    weight: weights[i],
  })).filter((tc) => tc.expected_output !== "");

  const body = {
    type: "coding",
    prompt: f.prompt.value.trim(),
    max_score: Number(f.max_score.value),
    time_limit_ms: Number(f.time_limit_ms.value),
    starter_code: f.starter_code.value,
    test_cases,
    language: "python",
  };
  try {
    await api("/api/admin/questions", { method: "POST", body });
    toast("Coding question created");
    f.reset();
    refreshQuestions();
  } catch (err) { toast(err.message, true); }
});

async function refreshQuestions() {
  if (!adminKey) return;
  const rows = await api("/api/admin/questions").catch(() => []);
  const tbody = document.querySelector("#table-questions tbody");
  tbody.innerHTML = rows.map((q) =>
    `<tr><td><span class="pill pill-info">${q.type}</span></td><td>${escapeHtml(q.prompt)}</td><td>${q.max_score}</td><td class="idcell">${q.id}</td></tr>`
  ).join("") || `<tr><td colspan="4" class="muted">No questions yet.</td></tr>`;

  // Also repopulate test picker
  const picker = document.getElementById("test-question-picker");
  picker.innerHTML = rows.map((q) =>
    `<label><input type="checkbox" value="${q.id}" data-qid="${q.id}"/> <span class="pill pill-info">${q.type}</span> ${escapeHtml(q.prompt).slice(0,100)}</label>`
  ).join("") || `<div class="muted">Create questions first.</div>`;
}

// ---------- Tests ------------------------------------------------------
document.getElementById("form-test").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  const qids = [...document.querySelectorAll('#test-question-picker input:checked')].map((c) => c.value);
  if (!qids.length) { toast("Pick at least one question", true); return; }
  const body = {
    title: f.title.value.trim(),
    description: f.description.value.trim(),
    duration_minutes: Number(f.duration_minutes.value),
    passing_score: Number(f.passing_score.value),
    question_ids: qids,
  };
  try {
    await api("/api/admin/tests", { method: "POST", body });
    toast(`Test "${body.title}" created`);
    f.reset();
    refreshTests();
  } catch (err) { toast(err.message, true); }
});

async function refreshTests() {
  if (!adminKey) return;
  const rows = await api("/api/admin/tests").catch(() => []);
  const tbody = document.querySelector("#table-tests tbody");
  tbody.innerHTML = rows.map((t) =>
    `<tr><td>${escapeHtml(t.title)}</td><td>${t.duration_minutes}m</td><td>${(t.question_ids || []).length}</td><td>${t.passing_score}</td><td class="idcell">${t.id}</td></tr>`
  ).join("") || `<tr><td colspan="5" class="muted">No tests yet.</td></tr>`;
}

// ---------- Invites ----------------------------------------------------
document.getElementById("form-invite").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  const body = {
    candidate_id: f.candidate_id.value,
    test_id: f.test_id.value,
    scheduled_at: new Date(f.scheduled_at.value).toISOString(),
  };
  if (f.expires_at.value) body.expires_at = new Date(f.expires_at.value).toISOString();
  try {
    await api("/api/invites", { method: "POST", body });
    toast("Invite scheduled");
    refreshInvites();
  } catch (err) { toast(err.message, true); }
});

async function refreshInvites() {
  if (!adminKey) return;
  const [invs, cands, tests] = await Promise.all([
    api("/api/invites").catch(() => []),
    api("/api/admin/candidates").catch(() => []),
    api("/api/admin/tests").catch(() => []),
  ]);
  // populate dropdowns
  const candSel = document.querySelector('#form-invite [name="candidate_id"]');
  const testSel = document.querySelector('#form-invite [name="test_id"]');
  if (candSel) candSel.innerHTML = cands.map((c) => `<option value="${c.id}">${escapeHtml(c.name)} — ${escapeHtml(c.email)}</option>`).join("");
  if (testSel) testSel.innerHTML = tests.map((t) => `<option value="${t.id}">${escapeHtml(t.title)}</option>`).join("");

  // default scheduled_at to now
  const sa = document.querySelector('#form-invite [name="scheduled_at"]');
  if (sa && !sa.value) {
    const now = new Date();
    now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
    sa.value = now.toISOString().slice(0, 16);
  }

  const candMap = Object.fromEntries(cands.map((c) => [c.id, c]));
  const testMap = Object.fromEntries(tests.map((t) => [t.id, t]));

  const tbody = document.querySelector("#table-invites tbody");
  tbody.innerHTML = invs.map((inv) => {
    const c = candMap[inv.candidate_id] || {};
    const t = testMap[inv.test_id] || {};
    const statusClass = inv.status === "submitted" ? "pill-ok" : inv.status === "expired" || inv.status === "cancelled" ? "pill-err" : "pill-info";
    return `<tr>
      <td>${escapeHtml(c.name || "")}<br><small>${escapeHtml(c.email || "")}</small></td>
      <td>${escapeHtml(t.title || inv.test_id)}</td>
      <td>${fmt(inv.scheduled_at)}</td>
      <td>${fmt(inv.expires_at)}</td>
      <td><span class="pill ${statusClass}">${inv.status}</span></td>
      <td>
        <button data-act="dispatch" data-id="${inv.id}">Dispatch now</button>
        <button data-act="cancel"   data-id="${inv.id}">Cancel</button>
        <button data-act="reset"    data-id="${inv.id}" title="Wipe session + answers so the candidate can retake">Reset</button>
        <button data-act="copy-link" data-id="${inv.id}" title="Copy candidate take-link (first-use only)">Copy link</button>
      </td>
    </tr>`;
  }).join("") || `<tr><td colspan="6" class="muted">No invites yet.</td></tr>`;

  tbody.querySelectorAll("button").forEach((b) => b.addEventListener("click", async () => {
    const id = b.dataset.id, act = b.dataset.act;
    try {
      if (act === "reset") {
        if (!confirm("Reset wipes the session and any saved answers so the candidate can retake the test. Continue?")) return;
        await api(`/api/admin/invites/${id}/reset`, { method: "POST" });
        toast("Session reset — candidate can retake using the same link");
      } else if (act === "copy-link") {
        // The invite token is re-signed by dispatch; to get a fresh valid link,
        // we re-dispatch and copy the server's URL format. Here we show the user
        // a quick hint — for true copy, use "Dispatch now" + check outbox/email.
        toast("To copy the link: click Dispatch now, then open the outbox/ folder or email to grab the URL.");
      } else {
        await api(`/api/invites/${id}/${act}`, { method: "POST" });
        toast(`Invite ${act} OK`);
      }
      refreshInvites();
    } catch (err) { toast(err.message, true); }
  }));
}

// ---------- Results ----------------------------------------------------
document.getElementById("refresh-results").addEventListener("click", refreshResults);
document.getElementById("download-csv").addEventListener("click", async () => {
  if (!adminKey) { toast("Set admin key first", true); return; }
  const res = await fetch("/api/results/export.csv", { headers: { "x-admin-key": adminKey } });
  if (!res.ok) { toast(`CSV download failed: ${res.status}`, true); return; }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = "results.csv"; a.click();
  URL.revokeObjectURL(url);
  toast("CSV downloaded");
});

async function refreshResults() {
  if (!adminKey) return;
  const data = await api("/api/results").catch(() => ({ results: [] }));
  const tbody = document.querySelector("#table-results tbody");
  tbody.innerHTML = (data.results || []).map((r) => {
    const passedClass = r.passed ? "pill-ok" : "pill-err";
    return `<tr>
      <td>${escapeHtml(r.candidate_name || "")}<br><small>${escapeHtml(r.candidate_email || "")}</small></td>
      <td>${escapeHtml(r.test_title || "")}</td>
      <td>${r.total_score} / ${r.max_score}</td>
      <td>${r.percentage}%</td>
      <td><span class="pill ${passedClass}">${r.passed ? "yes" : "no"}</span></td>
      <td>${r.trigger}</td>
      <td>${fmt(r.finalized_at)}</td>
      <td><button data-rid="${r.id}">View</button></td>
    </tr>`;
  }).join("") || `<tr><td colspan="8" class="muted">No results yet.</td></tr>`;

  tbody.querySelectorAll("button").forEach((b) => b.addEventListener("click", async () => {
    const rid = b.dataset.rid;
    try {
      const full = await api(`/api/results/${rid}`);
      document.getElementById("result-detail").classList.remove("hidden");
      document.getElementById("result-detail-body").textContent = JSON.stringify(full, null, 2);
    } catch (err) { toast(err.message, true); }
  }));
}

// ---------- Activity log (SSE) -----------------------------------------
function connectActivity() {
  const url = adminKey
    ? `/api/admin/activity/stream?k=${encodeURIComponent(adminKey)}`
    : `/api/admin/activity/stream`;
  // SSE can't set custom headers easily; server also accepts ?k= or cookie.
  // Our server uses x-admin-key via dependency; to work around we pass the key
  // by opening a short XHR that primes a cookie-less session. For simplicity we
  // embed the key into the URL and let require_admin see it via header? Not possible.
  // Workaround: use fetch w/ ReadableStream to include the header.

  const statusEl = document.getElementById("activity-status");

  if (!adminKey) {
    statusEl.textContent = "no admin key";
    statusEl.className = "pill pill-warn";
    return;
  }

  fetch("/api/admin/activity/stream", {
    headers: { "x-admin-key": adminKey, "Accept": "text/event-stream" },
  }).then(async (res) => {
    if (!res.ok) {
      statusEl.textContent = `error ${res.status}`;
      statusEl.className = "pill pill-err";
      return;
    }
    statusEl.textContent = "live";
    statusEl.className = "pill pill-ok";

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      let idx;
      while ((idx = buf.indexOf("\n\n")) >= 0) {
        const raw = buf.slice(0, idx);
        buf = buf.slice(idx + 2);
        const line = raw.split("\n").find((l) => l.startsWith("data:"));
        if (!line) continue;
        try {
          const entry = JSON.parse(line.slice(5).trim());
          pushActivity(entry);
        } catch (_) { /* ignore */ }
      }
    }
    statusEl.textContent = "disconnected";
    statusEl.className = "pill pill-warn";
  }).catch((err) => {
    statusEl.textContent = "offline";
    statusEl.className = "pill pill-err";
    console.error(err);
  });
}

function pushActivity(entry) {
  const list = document.getElementById("activity-list");
  const li = document.createElement("li");
  const kind = entry.kind || "event";
  const status = entry.status || "";
  const isJob = kind.startsWith("job");
  li.className = isJob ? "job" : "req";
  if (status >= 400) li.className = "error";

  const statusClass = status >= 500 ? "status-5xx" : status >= 400 ? "status-4xx" : status ? "status-2xx" : "";
  const statusHtml = status ? `<span class="${statusClass}">${status}</span>` : "";

  li.innerHTML = `
    <span class="ts">${new Date(entry.ts).toLocaleTimeString()}</span>
    <span class="kind">${escapeHtml(kind)}</span>
    ${statusHtml}
    <span class="msg">${escapeHtml(entry.message || "")}</span>
  `;
  list.insertBefore(li, list.firstChild);
  while (list.children.length > 300) list.removeChild(list.lastChild);
}

// ---------- Utilities --------------------------------------------------
function escapeHtml(s) {
  if (s === null || s === undefined) return "";
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function fmt(iso) {
  if (!iso) return "";
  // If the ISO string has no tz marker, treat it as UTC so the browser
  // displays it correctly in the user's local timezone.
  let s = String(iso);
  if (s.includes("T") && !/Z$|[+-]\d\d:?\d\d$/.test(s)) s += "Z";
  return new Date(s).toLocaleString();
}

// ---------- Master refresh --------------------------------------------
function refreshFor(tab) {
  if (tab === "dashboard") refreshStats();
  else if (tab === "candidates") refreshCandidates();
  else if (tab === "questions") refreshQuestions();
  else if (tab === "tests") refreshTests();
  else if (tab === "invites") refreshInvites();
  else if (tab === "results") refreshResults();
}
function refreshAll() {
  refreshStats();
  refreshCandidates();
  refreshQuestions();
  refreshTests();
  refreshInvites();
  refreshResults();
  connectActivity();
}

refreshAll();
setInterval(refreshStats, 10000);
