function show(s) {
  document.getElementById("dot").className = "d" + (s.connected ? " on" : "");
  document.getElementById("txt").textContent = s.connected ? "Connected to Arvox" : "Not connected";
  document.getElementById("why").textContent = s.connected ? "" : (s.error && /not found|forbidden/i.test(s.error) ? "Open Arvox once, so it can set up the link." : (s.error || "Is Arvox running?"));
  document.getElementById("last").textContent = s.last ? "Last: " + s.last : "";
  document.getElementById("get").hidden = !!s.connected || !(s.error && /not found|forbidden/i.test(s.error));      // the desktop app is not installed
}
document.getElementById("dl").onclick = e => { e.preventDefault(); chrome.tabs.create({ url: "https://github.com/Atharv-design/Arvox/releases/latest" }); };
chrome.runtime.sendMessage({ op: "status" }, show);
document.getElementById("again").onclick = () => chrome.runtime.sendMessage({ op: "reconnect" }, s => setTimeout(() => chrome.runtime.sendMessage({ op: "status" }, show), 800));
