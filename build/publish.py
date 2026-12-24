# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Copies the finished installer to the top folder and describes it in update.json. Pushing both reaches every user."""
import hashlib
import json
import os
import re
import shutil

TOP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
version = open(os.path.join(TOP, "VERSION"), encoding="utf-8").read().strip()
notes = re.search(rf"^## {re.escape(version)}\n(.*?)(?=^## |\Z)", open(os.path.join(TOP, "CHANGELOG.md"), encoding="utf-8").read(), re.S | re.M)
news = [x[2:].strip() for x in notes.group(1).splitlines() if x.startswith("- ")][:3] if notes else []
if not news: raise SystemExit(f"Write what is new in {version} in CHANGELOG.md first")
if max(map(len, news)) > 57: raise SystemExit("The first three lines in CHANGELOG.md must be under 58 letters each")
exe = os.path.join(TOP, "Arvox-Setup.exe")
shutil.copyfile(os.path.join(TOP, "build", "work", "Arvox-Setup.exe"), exe)
data = open(exe, "rb").read()
with open(os.path.join(TOP, "update.json"), "w", encoding="utf-8", newline="\n") as f:
    json.dump({"version": version, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "news": news}, f, indent=1)
