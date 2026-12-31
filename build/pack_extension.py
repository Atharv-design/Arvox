"""Makes the zip that is uploaded to the Chrome Web Store and to Edge Add-ons: build/out/arvox-extension-<version>.zip.

The stores do not accept the "key" field (they give the extension their own ID), so it is left out of the zip only; the folder
that Arvox installs for Load unpacked keeps it. The zip holds only the files the manifest uses, and the script checks that every
file it names is there, that there is no remote code, and that the version matches VERSION.

Run: python build/pack_extension.py"""
import json
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "extension")
FILES = ["manifest.json", "background.js", "content.js", "popup.html", "popup.js", "icon16.png", "icon48.png", "icon128.png"]


def main():
    version = open(os.path.join(ROOT, "VERSION"), encoding="utf-8").read().strip()
    manifest = json.load(open(os.path.join(SRC, "manifest.json"), encoding="utf-8"))
    problems = []
    if manifest.get("version") != version: problems.append(f"manifest version {manifest.get('version')} is not VERSION {version}")
    named = {manifest["background"]["service_worker"], manifest["action"]["default_popup"], *manifest["icons"].values(), *manifest["action"]["default_icon"].values()}
    for f in named | set(FILES):
        if not os.path.isfile(os.path.join(SRC, f)): problems.append(f"missing {f}")
    for f in FILES:
        if f.endswith((".js", ".html")):
            text = open(os.path.join(SRC, f), encoding="utf-8").read()
            if re.search(r"\beval\s*\(|new Function\s*\(|<script[^>]+src=[\"']https?:|importScripts\s*\(\s*[\"']https?:", text): problems.append(f"{f}: remote or generated code")
    if len(manifest.get("description", "")) > 132: problems.append("description longer than 132 characters")
    if problems:
        print("NOT PACKED:\n- " + "\n- ".join(problems)); sys.exit(1)
    store = {k: v for k, v in manifest.items() if k != "key"}
    out = os.path.join(ROOT, "build", "out"); os.makedirs(out, exist_ok=True)
    path = os.path.join(out, f"arvox-extension-{version}.zip")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(store, indent=2))
        for f in FILES:
            if f != "manifest.json": z.write(os.path.join(SRC, f), f)
    print(f"Packed {path} ({os.path.getsize(path) // 1024} KB), without the key field")


if __name__ == "__main__":
    main()
