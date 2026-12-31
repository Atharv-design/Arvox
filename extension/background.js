// Arvox for Chrome and Edge: the link between the page and the Arvox app on this PC (Arvox 0.43.0).
// It talks only to Arvox's own native host (com.arvox.bridge), which Chrome starts and which only this extension may use.
// Every request acts on the tab in front of the window the person last used, never on a background tab, and never on
// browser pages (chrome://, the Web Store) or on the deny list (banks, payments, password managers).
const HOST = "com.arvox.bridge";
const DENY = /(^|\.)(onlinesbi\.sbi|sbi\.co\.in|sbi|hdfcbank\.com|hdfc\.bank\.in|icicibank\.com|axisbank\.com|axis\.bank\.in|kotak\.com|kotak\.bank\.in|pnbindia\.in|bankofbaroda\.in|unionbankofindia\.co\.in|canarabank\.com|yesbank\.in|idfcfirstbank\.com|indusind\.com|aubank\.in|federalbank\.co\.in|bank\.in|paytm\.com|paytmbank\.com|phonepe\.com|paypal\.com|razorpay\.com|cashfree\.com|payu\.in|ccavenue\.com|billdesk\.com|stripe\.com|pay\.google\.com|npci\.org\.in|zerodha\.com|groww\.in|upstox\.com|angelone\.in|1password\.com|lastpass\.com|bitwarden\.com|dashlane\.com|keepersecurity\.com|nordpass\.com|proton\.me|accounts\.google\.com|login\.microsoftonline\.com|login\.live\.com|passwords\.google\.com)$/i;
const denied = url => {
  // the whole address counts: blob: and filesystem: carry the real site inside them
  try { let u = new URL(url); if (/^(blob|filesystem):$/.test(u.protocol)) u = new URL(u.pathname); return DENY.test(u.hostname); } catch (e) { return false; }
};
let port = null, wait = 1000, state = { connected: false, error: "", last: "" };

function connect() {
  try { port = chrome.runtime.connectNative(HOST); } catch (e) { state = { connected: false, error: String(e), last: state.last }; return retry(); }
  state.connected = true; state.error = ""; wait = 1000;
  port.onMessage.addListener(onRequest);
  port.onDisconnect.addListener(() => {
    state.connected = false; state.error = (chrome.runtime.lastError && chrome.runtime.lastError.message) || "Arvox closed the link";
    port = null; retry();
  });
  port.postMessage({ hello: "arvox-extension", version: chrome.runtime.getManifest().version });
}

function retry() { setTimeout(connect, wait); wait = Math.min(wait * 2, 30000); }

async function frontTab() {
  let [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  if (!tab || !tab.id) throw new Error("no tab is open");
  for (let i = 0; i < 30 && !tab.url; i++) {                                 // a page not yet committed: wait a little (up to 3 s)
    await new Promise(f => setTimeout(f, 100));
    tab = await chrome.tabs.get(tab.id).catch(() => tab);
  }
  const url = tab.url || "";
  if (!/^https?:/.test(url)) throw new Error(!url && tab.pendingUrl ? "the page is still loading; look again in a moment" : /^file:/.test(url) ? "Arvox does not read pages from your disk" : "Arvox cannot work on browser pages like this one");
  if (denied(url)) throw new Error("bank, payment and password pages are never read");
  // a payment or bank form can sit inside a shop's page in a frame: then the whole page is left alone
  try {
    const frames = await chrome.webNavigation.getAllFrames({ tabId: tab.id });
    if ((frames || []).some(f => denied(f.url))) throw new Error("this page has a bank or payment form inside it, so Arvox leaves it alone");
  } catch (e) { if (/bank or payment/.test(String(e.message))) throw e; }
  return tab;
}

async function ready(tab) {
  let r = null;
  try { r = await chrome.tabs.sendMessage(tab.id, { op: "ping" }, { frameId: 0 }); } catch (e) {}
  if (!(r && r.ok)) {
    await chrome.scripting.executeScript({ target: { tabId: tab.id, frameIds: [0] }, files: ["content.js"] });
    r = await chrome.tabs.sendMessage(tab.id, { op: "ping" }, { frameId: 0 });
  }
  if (r && (r.frames || []).some(denied)) throw new Error("this page has a bank or payment form inside it, so Arvox leaves it alone");
}

async function moved(tab) {
  for (let i = 0; i < 50; i++) {
    const t = await chrome.tabs.get(tab.id).catch(() => null);
    if (!t) break;
    if (t.url !== tab.url || t.status === "loading" || (t.pendingUrl && t.pendingUrl !== tab.url)) {
      for (let j = 0; j < 80 && t && (await chrome.tabs.get(tab.id)).status === "loading"; j++) await new Promise(f => setTimeout(f, 100));
      const done = await chrome.tabs.get(tab.id);
      return { ok: true, reacted: true, navigated: true, proof: ["the page changed to " + String(done.url || "").slice(0, 120)] };
    }
    await new Promise(f => setTimeout(f, 100));
  }
  return { ok: false, error: "the page went away before it answered, and the tab did not move; look again" };
}

async function onRequest(msg) {
  if (!msg || !msg.id) return;
  let answer;
  try {
    const tab = await frontTab();
    if (msg.tab && (msg.op === "act" || msg.op === "show") && msg.tab !== tab.id) throw new Error("another tab is in front now; look again");
    await ready(tab);
    let r; const opened = [];
    const born = t => { if (t.openerTabId === tab.id) opened.push(t); };                    // a press that opens a new tab
    if (msg.op === "act") chrome.tabs.onCreated.addListener(born);
    try { r = await chrome.tabs.sendMessage(tab.id, { op: msg.op, args: msg.args || {} }, { frameId: 0 }); }
    catch (e) {
      // a press that opens another page unloads the page before it can answer: that is the press working, when the tab really moved
      if (msg.op !== "act" || !/back\/forward cache|port closed|Receiving end|message channel/i.test(String(e && e.message))) throw e;
      r = await moved(tab);
    }
    finally { if (msg.op === "act") chrome.tabs.onCreated.removeListener(born); }
    if (opened.length && r && r.ok) { r.proof = (r.proof || []).concat(["a new tab opened"]); r.reacted = true; r.new_tab = true; }
    const now = await chrome.tabs.get(tab.id).catch(() => tab);
    answer = { id: msg.id, ok: !!(r && r.ok), result: r, tab: tab.id, window: tab.windowId, url: now.url, title: now.title, error: r && r.error };
  } catch (e) { answer = { id: msg.id, ok: false, error: String(e && e.message || e).slice(0, 200) }; }
  state.last = new Date().toLocaleTimeString() + " " + msg.op + (answer.ok ? " ok" : " - " + answer.error);
  try { port && port.postMessage(answer); } catch (e) {}
}

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (sender.id !== chrome.runtime.id) return;
  if (msg && msg.op === "status") { reply(state); return; }
  if (msg && msg.op === "reconnect") { if (!port) connect(); reply(state); return; }
});
chrome.runtime.onStartup.addListener(() => { if (!port) connect(); });
chrome.runtime.onInstalled.addListener(() => { if (!port) connect(); });
connect();
