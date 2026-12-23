"""Sends a suggestion to Atharv. The mail key is on the server, never in this app."""
import re
from urllib.parse import quote

import requests

EMAIL = "atharvgupta790@gmail.com"
ADDRESS = "https://raw.githubusercontent.com/Atharv-design/Arvox/main/server/address.txt"


def mail_link(name="", text=""):
    if not text: return f"mailto:{EMAIL}"
    return f"mailto:{EMAIL}?subject={quote('Arvox suggestion from ' + name)}&body={quote(text)}"


def send(name, text):
    """'sent', 'mail' when the user's own email app should be used, or 'wait' after too many in an hour."""
    try:
        r = requests.get(ADDRESS, timeout=6)
        server = r.text.strip() if r.status_code == 200 else ""
        if not re.fullmatch(r"https://[a-z0-9-]+\.vercel\.app", server): return "mail"
        r = requests.post(server + "/api/suggest", json={"name": name, "text": text}, timeout=12, allow_redirects=False)
        return "sent" if r.status_code == 200 else "wait" if r.status_code == 429 else "mail"
    except requests.RequestException: return "mail"
