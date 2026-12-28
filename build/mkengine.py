# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Puts the built-in agent engine into build/work/stage/engine: its Python source at one fixed commit, its Windows libraries
(exact versions and SHA-256 from build/engine-req.txt) and its native extension (built by the GitHub Actions workflow
engine-extension.yml, checked by SHA-256). The engine is Apache-2.0 licensed; its licence goes to stage/licenses.

Changed from the original, as its licence asks us to say: the crypto mining parts (openjarvis/mining, the "mine" and "pearl"
commands) are left out; the startup banner is empty; and the package, its settings, its messages and its prompts carry Arvox's
names (package arvox_engine, the assistant calls itself Arvox). Nothing else is changed."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "build", "work")
STAGE = os.path.join(WORK, "stage"); ENGINE = os.path.join(STAGE, "engine")
SOURCE = os.path.join(WORK, "engine-src")
REPO, COMMIT = "open-jarvis/OpenJarvis", "5e15339ef6ff509e560296f92c62a61881e71bf5"
EXT_URL = f"https://github.com/Atharv-design/Arvox/releases/download/engine-ext-{COMMIT[:12]}-r3/"
EXT_SHA256 = "81663a18de56f69548d1ef8cae228ec5d3779cbdbf566d0a69c2576990dd56d6"   # r3: built by GitHub Actions with Arvox names everywhere
LEFT_OUT = ("mining",)
LEFT_OUT_COMMANDS = ("mine", "pearl")


def run(*cmd, cwd=None): subprocess.run(cmd, cwd=cwd, check=True)


def source():
    """The engine's source at the fixed commit, fetched once."""
    if os.path.isdir(os.path.join(SOURCE, ".git")):
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=SOURCE, capture_output=True, text=True).stdout.strip()
        if head == COMMIT: return
        shutil.rmtree(SOURCE)
    os.makedirs(SOURCE)
    run("git", "init", "-q", cwd=SOURCE)
    run("git", "remote", "add", "origin", f"https://github.com/{REPO}.git", cwd=SOURCE)
    run("git", "fetch", "-q", "--depth", "1", "origin", COMMIT, cwd=SOURCE)
    run("git", "checkout", "-q", "FETCH_HEAD", cwd=SOURCE)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=SOURCE, capture_output=True, text=True).stdout.strip()
    if head != COMMIT: sys.exit(f"engine source is at {head}, not {COMMIT}")


def copy_package():
    src = os.path.join(SOURCE, "src", "openjarvis")
    dst = os.path.join(ENGINE, "openjarvis")
    skip = lambda d, names: [n for n in names if n == "__pycache__" or n.endswith(".pyc")
                             or (os.path.normpath(d) == os.path.normpath(src) and n in LEFT_OUT)
                             or (os.path.basename(d) == "cli" and n in [c + "_cmd.py" for c in LEFT_OUT_COMMANDS])]
    shutil.copytree(src, dst, ignore=skip)
    cli = os.path.join(dst, "cli", "__init__.py")
    with open(cli, encoding="utf-8") as f: text = f.read()
    for c in LEFT_OUT_COMMANDS:
        for line in (f"    from openjarvis.cli.{c}_cmd import {c}\n", f"    cli.add_command({c}, \"{c}\")\n"):
            if text.count(line) != 1: sys.exit(f"engine CLI changed: {line.strip()!r} not found once")
            text = text.replace(line, "")
    with open(cli, "w", encoding="utf-8") as f: f.write(text)
    for c in LEFT_OUT: assert not os.path.exists(os.path.join(dst, c))
    # The package's version comes from git tags; without installed metadata it is read from here.
    meta = os.path.join(ENGINE, "openjarvis-0.0.0+arvox.dist-info"); os.makedirs(meta)
    with open(os.path.join(meta, "METADATA"), "w") as f: f.write(f"Metadata-Version: 2.1\nName: openjarvis\nVersion: 1.0.4+{COMMIT[:7]}\n")
    with open(os.path.join(meta, "RECORD"), "w") as f: f.write("")
    with open(os.path.join(meta, "INSTALLER"), "w") as f: f.write("arvox\n")


RENAMES = (("openjarvis_rust", "arvox_engine_rust"), ("OPENJARVIS", "ARVOX_ENGINE"), ("Open Jarvis", "Arvox"), ("OpenJarvis", "Arvox"),
           ("openjarvis", "arvox_engine"), ("JARVIS", "ARVOX"), ("Jarvis", "Arvox"), ("jarvis", "arvox"))
TEXT = (".py", ".toml", ".md", ".json", ".mjs", ".ts", ".sh", ".txt", ".yaml", ".yml", ".j2", ".jinja", ".cfg", ".ini", ".html", ".css", ".js")


def renamed(text):
    for a, b in RENAMES: text = text.replace(a, b)
    return text


def rename():
    """Arvox's names inside the engine: its package, settings, messages and the name its prompts give the assistant."""
    old, new = os.path.join(ENGINE, "openjarvis"), os.path.join(ENGINE, "arvox_engine")
    banner = os.path.join(old, "cli", "_banner.py")
    with open(banner, encoding="utf-8") as f: b = f.read()
    quiet = "    if quiet:\n        return\n    try:"
    if b.count(quiet) != 1: sys.exit("engine banner changed")
    with open(banner, "w", encoding="utf-8") as f: f.write(b.replace(quiet, "    return\n    try:"))
    os.rename(old, new)
    for folder, dirs, files in os.walk(new, topdown=False):
        for name in files:
            path = os.path.join(folder, name)
            if name.endswith(TEXT):
                with open(path, encoding="utf-8", errors="surrogateescape") as f: text = f.read()
                changed = renamed(text)
                if changed != text:
                    with open(path, "w", encoding="utf-8", errors="surrogateescape") as f: f.write(changed)
            if renamed(name) != name: os.rename(path, os.path.join(folder, renamed(name)))
        for name in dirs:
            if renamed(name) != name: os.rename(os.path.join(folder, name), os.path.join(folder, renamed(name)))
    meta = os.path.join(ENGINE, "openjarvis-0.0.0+arvox.dist-info")
    shutil.move(meta, os.path.join(ENGINE, "arvox_engine-0.0.0.dist-info"))
    with open(os.path.join(ENGINE, "arvox_engine-0.0.0.dist-info", "METADATA"), "w") as f: f.write(f"Metadata-Version: 2.1\nName: arvox_engine\nVersion: 1.0.4+{COMMIT[:7]}\n")
    left = [os.path.join(d, n) for d, ds, fs in os.walk(new) for n in ds + fs if "jarvis" in n.lower()]
    if left: sys.exit(f"names left: {left[:5]}")


def libraries():
    run(sys.executable, "-m", "pip", "install", "-q", "--no-compile", "--no-deps", "--only-binary=:all:", "--require-hashes",
        "--platform", "win_amd64", "--python-version", "3.12", "--implementation", "cp", "--target", ENGINE,
        "-r", os.path.join(ROOT, "build", "engine-req.txt"))
    shutil.rmtree(os.path.join(ENGINE, "bin"), ignore_errors=True)


# Only the engine's benchmark runner (evals, for developers) loads these, inside its dataset loaders; no Arvox feature
# does. Leaving them out keeps the installer under GitHub's 100 MB file limit, which the in-app update needs.
BENCHMARK_ONLY = ("datasets", "pandas", "pyarrow")


def prune():
    for name in os.listdir(ENGINE):
        base = name.split("-")[0].lower() if name.endswith(".dist-info") else name.lower()
        if base in BENCHMARK_ONLY or name.lower() in (n + ".libs" for n in BENCHMARK_ONLY):
            shutil.rmtree(os.path.join(ENGINE, name))
    for top in os.listdir(ENGINE):                                   # the libraries' own test suites, never run here
        if top.startswith("arvox_engine"): continue
        for here, dirs, _ in os.walk(os.path.join(ENGINE, top)):
            for d in [d for d in dirs if d == "tests"]: shutil.rmtree(os.path.join(here, d)); dirs.remove(d)
    left = [n for n in os.listdir(ENGINE) if n.split("-")[0].lower() in BENCHMARK_ONLY]
    if left: sys.exit(f"still in the engine: {left}")


def extension():
    """The native extension from this repository's release, checked by SHA-256."""
    cache = os.path.join(WORK, "engine-ext-r3"); os.makedirs(cache, exist_ok=True)
    sums_path = os.path.join(cache, "SHA256SUMS.txt")
    if not os.path.exists(sums_path):
        urllib.request.urlretrieve(EXT_URL + "SHA256SUMS.txt", sums_path)
    with open(sums_path) as f: wanted, name = f.read().split()[:2]
    name = name.lstrip("*")
    if EXT_SHA256 and wanted != EXT_SHA256: sys.exit("the engine extension's checksum is not the pinned one")
    wheel = os.path.join(cache, name)
    if not os.path.exists(wheel): urllib.request.urlretrieve(EXT_URL + name, wheel)
    with open(wheel, "rb") as f: got = hashlib.sha256(f.read()).hexdigest()
    if got != wanted: sys.exit(f"engine extension checksum {got} is not {wanted}")
    with zipfile.ZipFile(wheel) as z: z.extractall(ENGINE)
    return got


def licence():
    lic = os.path.join(STAGE, "licenses"); os.makedirs(lic, exist_ok=True)
    shutil.copy(os.path.join(SOURCE, "LICENSE"), os.path.join(lic, "Engine-Apache-2.0.txt"))
    with open(os.path.join(lic, "Engine-changes.txt"), "w") as f:
        f.write(f"The built-in agent engine is based on {REPO} at commit {COMMIT}, under the Apache License 2.0 (Engine-Apache-2.0.txt).\n"
                "Changed for Arvox: the crypto mining parts (the mining package and the 'mine' and 'pearl' commands) are left out; the startup\n"
                "banner is empty; the package is renamed arvox_engine and its settings, messages and prompts use Arvox's names.\n")


if __name__ == "__main__":
    shutil.rmtree(ENGINE, ignore_errors=True); os.makedirs(ENGINE)
    source(); copy_package(); rename(); libraries(); prune(); sha = extension(); licence()
    print(json.dumps({"engine": COMMIT[:12], "extension": sha[:16]}))
