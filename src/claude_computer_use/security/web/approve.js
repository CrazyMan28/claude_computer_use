"use strict";
// Everything an agent sends (tool arguments, names) is untrusted: only ever
// put it on the page with textContent, never innerHTML.
(function () {
  const KEY = "ccu_approver_token";
  const $ = (id) => document.getElementById(id);
  let token = localStorage.getItem(KEY) || "";
  let state = null;
  let seen = new Set();
  let picked = "";

  // Pairing link: /approve#token=ccua_...  (the fragment never reaches the server)
  const m = location.hash.match(/token=([A-Za-z0-9_\-]+)/);
  if (m) {
    token = m[1];
    localStorage.setItem(KEY, token);
    history.replaceState(null, "", location.pathname);
  }

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  async function api(path, body) {
    const r = await fetch(path, {
      method: body ? "POST" : "GET",
      headers: Object.assign({ Authorization: "Bearer " + token },
        body ? { "Content-Type": "application/json" } : {}),
      body: body ? JSON.stringify(body) : undefined,
      cache: "no-store",
    });
    if (r.status === 401) { showPair("That token was not accepted."); throw new Error("unauthorized"); }
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
  }

  function showPair(msg) {
    $("pair").hidden = false;
    $("app").hidden = true;
    $("status").textContent = msg || "";
  }

  function renderPending() {
    const box = $("pending");
    box.replaceChildren();
    if (!state.pending.length) { box.append(el("p", "muted", "Nothing waiting.")); return; }
    let fresh = false;
    for (const p of state.pending) {
      if (!seen.has(p.id)) { seen.add(p.id); fresh = true; }
      const c = el("div", "card " + p.tier);
      c.append(el("strong", "", p.client + " wants to run " + p.tool));
      c.append(el("div", "muted", p.tier + " · " + p.seconds_left + "s left, then it's denied"));
      c.append(el("pre", "", p.args));
      const a = el("div", "actions");
      const mk = (label, cls, approve, remember) => {
        const b = el("button", cls, label);
        b.type = "button";
        b.onclick = () => api("/api/decide", { id: p.id, approve, remember }).then(refresh).catch(() => {});
        return b;
      };
      a.append(mk("Approve once", "approve", true, false), mk("Deny", "deny", false, false),
               mk("Always allow " + p.tool, "small", true, true), mk("Always deny " + p.tool, "small", false, true));
      c.append(a);
      box.append(c);
    }
    if (fresh && navigator.vibrate) navigator.vibrate([200, 100, 200]);
  }

  function ruleSelect(value, withDefault, onchange) {
    const s = el("select");
    const opts = (withDefault ? ["default"] : []).concat(["allow", "ask", "deny"]);
    for (const o of opts) { const op = el("option", "", o); op.value = o; s.append(op); }
    s.value = value || (withDefault ? "default" : "deny");
    s.onchange = () => onchange(s.value);
    return s;
  }

  function renderClients() {
    const names = Object.keys(state.clients);
    const pick = $("clientPick");
    if (!picked || !names.includes(picked)) picked = names.find((n) => n !== "claude-code") || names[0];
    if (pick.options.length !== names.length) {
      pick.replaceChildren(...names.map((n) => { const o = el("option", "", n); o.value = n; return o; }));
      pick.onchange = () => { picked = pick.value; renderClients(); };
    }
    pick.value = picked;
    const c = state.clients[picked];
    const save = (body) => api("/api/client/" + encodeURIComponent(picked), body).then(refresh).catch(() => {});
    $("clientEnabled").checked = !!c.enabled;
    $("clientEnabled").onchange = (e) => save({ enabled: e.target.checked });
    $("clientInfo").textContent = (c.loopback_only ? "Only from this PC. " : "Can connect over Tailscale. ") +
      (c.expires_at ? "Token expires " + new Date(c.expires_at).toLocaleDateString() + "." : "Token never expires.");

    const tiers = $("tiers");
    tiers.replaceChildren();
    for (const t of ["read", "control", "dangerous"]) {
      const row = el("div", "rule");
      row.append(el("span", "", t), ruleSelect(c.tiers[t], false, (v) => save({ tiers: { [t]: v } })));
      tiers.append(row);
    }
    const tools = $("tools");
    if (document.activeElement && tools.contains(document.activeElement)) return;
    tools.replaceChildren();
    for (const [tool, tier] of Object.entries(state.tools)) {
      const row = el("div", "rule");
      row.append(el("span", "", tool + " (" + tier + ")"),
        ruleSelect(c.tools[tool], true, (v) => save({ tools: { [tool]: v } })));
      tools.append(row);
    }
  }

  async function renderAudit() {
    const { entries } = await api("/api/audit?limit=30");
    const ol = $("audit");
    ol.replaceChildren(...entries.map((e) => {
      const li = el("li", e.outcome);
      li.textContent = new Date(e.ts).toLocaleTimeString() + " · " + e.client + " · " + e.tool + " · " + e.outcome +
        (e.reason ? " (" + e.reason + ")" : "");
      return li;
    }));
  }

  let n = 0;
  async function refresh() {
    if (!token) { showPair(); return; }
    try {
      state = await api("/api/state");
    } catch (e) {
      if (e.message !== "unauthorized") $("status").textContent = "Can't reach your PC (" + e.message + ").";
      return;
    }
    $("pair").hidden = true;
    $("app").hidden = false;
    const k = $("kill");
    k.classList.toggle("on", state.kill_switch);
    k.textContent = state.kill_switch ? "Turn agents back on" : "Kill switch";
    $("status").textContent = state.kill_switch ? "Kill switch is ON: every agent call is denied." : "Connected.";
    renderPending();
    if (document.activeElement !== $("clientPick")) renderClients();
    if (n++ % 5 === 0) renderAudit().catch(() => {});
  }

  $("kill").onclick = () => {
    if (!state) return;
    api("/api/kill", { on: !state.kill_switch }).then(refresh).catch(() => {});
  };
  $("saveToken").onclick = () => {
    token = $("tokenInput").value.trim();
    localStorage.setItem(KEY, token);
    $("tokenInput").value = "";
    refresh();
  };
  $("forget").onclick = () => { localStorage.removeItem(KEY); token = ""; showPair(); };

  refresh();
  setInterval(refresh, 2000);
})();
