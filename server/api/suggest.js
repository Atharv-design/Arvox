// Receives a suggestion from Arvox and emails it. The Resend key lives only in Vercel, as RESEND_API_KEY.
const seen = new Map();                      // address -> times, so one person cannot flood the inbox

function tooMany(ip) {
  const now = Date.now();
  if (seen.size > 5000) seen.clear();
  const times = (seen.get(ip) || []).filter((t) => now - t < 3600e3);
  times.push(now); seen.set(ip, times);
  return times.length > 5;
}

const clean = (value, most) => (typeof value === "string" ? value : "").replace(/[\u0000-\u0009\u000b-\u001f\u007f]/g, " ").trim().slice(0, most);

export default async function handler(req, res) {
  if (req.method !== "POST") return res.status(405).json({ ok: false });
  const body = req.body && typeof req.body === "object" ? req.body : {};
  const name = clean(body.name, 60).replace(/\n/g, " "), text = clean(body.text, 1000);
  if (!name || text.length < 3) return res.status(400).json({ ok: false });
  if (tooMany(String(req.headers["x-real-ip"] || "unknown"))) return res.status(429).json({ ok: false });
  const { RESEND_API_KEY, TO_EMAIL } = process.env;
  if (!RESEND_API_KEY || !TO_EMAIL) return res.status(500).json({ ok: false });
  try {
    const r = await fetch("https://api.resend.com/emails", {
      method: "POST",
      headers: { Authorization: `Bearer ${RESEND_API_KEY}`, "Content-Type": "application/json" },
      body: JSON.stringify({ from: "Arvox <onboarding@resend.dev>", to: [TO_EMAIL], subject: `Arvox suggestion from ${name}`,
                             text: `${text}\n\nFrom: ${name}` }),
    });
    if (!r.ok) console.error("Resend said", r.status);
    return res.status(r.ok ? 200 : 502).json({ ok: r.ok });
  } catch { return res.status(502).json({ ok: false }); }
}
