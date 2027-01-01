# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Builds the signed Browser Pack (src/browserpack.py): the Windows cp312 site-packages NOCA's browser controller needs, zipped, plus a
signature file made with the same RSA key as update.json (build/publish.py). Upload both files to the GitHub release v<VERSION>:

  build/work/arvox-browser-pack-<VERSION>.zip
  build/work/arvox-browser-pack-<VERSION>.zip.sig

  python build/mkbrowserpack.py                 # Windows pack, signed with the update key
  python build/mkbrowserpack.py --here          # a pack for this computer's Python (tests only)
  python build/mkbrowserpack.py --unsigned      # build and measure only, no signature file

The key is read by openssl only; this script never prints or copies it."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile

TOP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REQ = os.path.join(TOP, "build", "browserpack-req.txt")
SDIST_ONLY = ["emoji==1.7.0"]                      # pure Python, published without a wheel: built into a wheel here
DROP_DIRS = {"__pycache__", "tests", "test", "testing"}
NAME = "arvox-browser-pack"


def key_path():
    return next((k for k in (os.environ.get("ARVOX_SIGN_KEY", ""), os.path.join(TOP, "private", "update-signing-key.pem"),
                             os.path.expanduser("~/keys/arvox-update.pem")) if k and os.path.isfile(k)), "")


def build(out, version, here=False):
    work = os.path.join(out, "browserpack-build"); wheels, site = os.path.join(work, "wheels"), os.path.join(work, "site-packages")
    shutil.rmtree(work, ignore_errors=True); os.makedirs(wheels); os.makedirs(site)
    subprocess.run([sys.executable, "-m", "pip", "wheel", "-q", "--no-deps", "-w", wheels, *SDIST_ONLY], check=True)
    plat = [] if here else ["--platform", "win_amd64", "--python-version", "3.12", "--implementation", "cp"]
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "--no-compile", "--only-binary=:all:", *plat, "--find-links", wheels,
                    "--target", site, "-r", REQ], check=True)
    shutil.rmtree(os.path.join(site, "bin"), ignore_errors=True)
    for folder, dirs, files in os.walk(site, topdown=True):
        for d in [d for d in dirs if d in DROP_DIRS and "dist-info" not in folder]: shutil.rmtree(os.path.join(folder, d)); dirs.remove(d)
        for f in files:
            if f.endswith((".pyc", ".pyo")): os.remove(os.path.join(folder, f))
    zpath = os.path.join(out, f"{NAME}-{version}.zip")
    names = []
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for folder, dirs, files in os.walk(site):
            dirs.sort()
            for f in sorted(files):
                full = os.path.join(folder, f); arc = "site-packages/" + os.path.relpath(full, site).replace(os.sep, "/")
                info = zipfile.ZipInfo(arc, (2026, 1, 1, 0, 0, 0)); info.compress_type = zipfile.ZIP_DEFLATED; info.external_attr = 0o644 << 16
                with open(full, "rb") as fh: z.writestr(info, fh.read(), compresslevel=9)
                names.append(arc)
    shutil.rmtree(work, ignore_errors=True)
    return zpath, len(names)


def sign(zpath, version, files, key):
    data = open(zpath, "rb").read()
    meta = {"name": NAME, "version": version, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "files": files}
    canon = json.dumps(meta, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    meta["sig"] = subprocess.run(["openssl", "dgst", "-sha256", "-sign", key], input=canon, capture_output=True, check=True).stdout.hex()
    with open(zpath + ".sig", "w", encoding="utf-8", newline="\n") as f: json.dump(meta, f, indent=1)
    return meta


def main(argv):
    version = open(os.path.join(TOP, "VERSION"), encoding="utf-8").read().strip()
    out = os.path.join(TOP, "build", "work")
    if "--version" in argv: version = argv[argv.index("--version") + 1]
    if "--out" in argv: out = argv[argv.index("--out") + 1]
    os.makedirs(out, exist_ok=True)
    key = "" if "--unsigned" in argv else key_path()
    if "--unsigned" not in argv and not key: raise SystemExit("No signing key: an unsigned Browser Pack would be refused by every Arvox, so nothing was built")
    zpath, files = build(out, version, "--here" in argv)
    size = os.path.getsize(zpath)
    if key: sign(zpath, version, files, key)
    print(f"{os.path.basename(zpath)}: {size} bytes ({size / 1_000_000:.1f} MB), {files} files" + ("" if key else ", NOT signed"))
    return zpath


if __name__ == "__main__":
    main(sys.argv[1:])
