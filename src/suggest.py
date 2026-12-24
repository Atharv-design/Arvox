# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Sends a suggestion to Atharv, through the user's own email app.
On Atharv's PC a private key file lets it go out directly. That file is outside the project, so it is never on GitHub."""
import os
from urllib.parse import quote

import requests

EMAIL = "atharvgupta790@gmail.com"
KEY_FILE = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "Arvox", "mail-key.txt")


def mail_link(name="", text=""):
    if not text: return f"mailto:{EMAIL}"
    return f"mailto:{EMAIL}?subject={quote('Arvox suggestion from ' + name)}&body={quote(text)}"


def send(name, text):
    """'sent', 'mail' when the user's own email app should be used, or what went wrong."""
    try:
        with open(KEY_FILE, encoding="utf-8-sig") as f: key = f.read().strip()
    except OSError: return "mail"
    if not key: return "mail"
    name = " ".join(name.split())[:60]
    try:
        r = requests.post("https://api.resend.com/emails", timeout=12, allow_redirects=False, headers={"Authorization": "Bearer " + key},
                          json={"from": "Arvox <onboarding@resend.dev>", "to": [EMAIL], "subject": f"Arvox suggestion from {name}",
                                "text": f"{text[:1000]}\n\nFrom: {name}"})
    except (requests.RequestException, ValueError): return "No internet, or a wrong key file."
    if r.status_code == 200: return "sent"
    return {401: "Resend did not accept the key.", 403: "Resend: wrong account email.",
            429: "Resend's limit is reached, try later."}.get(r.status_code, f"Resend said {r.status_code}.")
