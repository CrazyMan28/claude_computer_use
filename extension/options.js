const $ = (id) => document.getElementById(id);

async function refresh() {
  let st = null;
  try { st = await chrome.runtime.sendMessage({ type: "cu-status" }); } catch (e) { /* waking */ }
  $("status").innerHTML = st && st.connected
    ? '<span class="ok">● connected</span> to 127.0.0.1:' + st.port
    : '<span class="bad">● not connected</span>' +
      (st && st.lastPairError ? " — pairing: " + st.lastPairError : " — is the ccu server running? (`ccu doctor`)");
}

async function load() {
  const cfg = await chrome.storage.local.get({ port: 8830, token: "" });
  $("port").value = cfg.port;
  $("token").value = cfg.token;
}

$("pair").addEventListener("click", async () => {
  $("status").textContent = "pairing…";
  await chrome.runtime.sendMessage({ type: "cu-pair" }).catch(() => {});
  await load();
  setTimeout(refresh, 1200);
});

$("save").addEventListener("click", async () => {
  await chrome.storage.local.set({
    port: parseInt($("port").value, 10) || 8830,
    token: $("token").value.trim(),
  });
  await chrome.runtime.sendMessage({ type: "cu-reconnect" }).catch(() => {});
  setTimeout(refresh, 1200);
});

load();
refresh();
setInterval(refresh, 2000);
