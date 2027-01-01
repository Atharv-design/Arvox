# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Puts a private Windows Python, the libraries and the app into build/work/stage."""
import glob
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "build", "work")
PY, STAGE = os.path.join(WORK, "py"), os.path.join(WORK, "stage")
RUN = os.path.join(STAGE, "runtime"); SITE = os.path.join(RUN, "Lib", "site-packages")

shutil.rmtree(STAGE, ignore_errors=True); os.makedirs(RUN)
for f in ["python.exe", "pythonw.exe", "python3.dll", "python312.dll", "vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll",
          "msvcp140_1.dll", "msvcp140_2.dll"]:
    shutil.copy(os.path.join(PY, f), RUN)
SKIP = {"site-packages", "test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "__pycache__", "pydoc_data",
        "venv", "unittest", "curses", "dbm", "wsgiref"}                     # sqlite3 stays: Arvox keeps its memory of the PC in it
shutil.copytree(os.path.join(PY, "Lib"), os.path.join(RUN, "Lib"), ignore=lambda _, n: [x for x in n if x in SKIP])
shutil.copytree(os.path.join(PY, "DLLs"), os.path.join(RUN, "DLLs"), ignore=lambda _, n: [
    x for x in n if x.startswith(("_test", "_tkinter", "tcl", "tk")) or x.endswith((".pdb", ".ico"))])
for p in ["libssl*", "libcrypto*", "ffi*", "zlib*", "libexpat*", "liblzma*", "libbz2*", "sqlite3*"]:
    for f in glob.glob(os.path.join(PY, "Library", "bin", p + ".dll")): shutil.copy(f, RUN)
with open(os.path.join(RUN, "python312._pth"), "w") as f: f.write("Lib\nDLLs\nLib\\site-packages\n..\\app\n")

subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-compile", "--no-deps", "--only-binary=:all:",
                "--platform", "win_amd64", "--python-version", "3.12", "--target", SITE,
                "-r", os.path.join(ROOT, "build", "req.txt")], check=True)

# Qt: keep only what Arvox uses.
QT = os.path.join(SITE, "PySide6")
KEEP = {"__init__.py", "_config.py", "_git_pyside_version.py", "QtCore.pyd", "QtGui.pyd", "QtWidgets.pyd", "Qt6Core.dll",
        "Qt6Gui.dll", "Qt6Widgets.dll", "pyside6.abi3.dll", "plugins", "msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll",
        "vcruntime140.dll", "vcruntime140_1.dll"}


def drop(path): shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)


for n in os.listdir(QT):
    if n not in KEEP: drop(os.path.join(QT, n))
for folder, keep in ((".", {"platforms", "imageformats"}), ("platforms", {"qwindows.dll"}), ("imageformats", {"qico.dll", "qjpeg.dll"})):
    for n in os.listdir(os.path.join(QT, "plugins", folder)):
        if n not in keep: drop(os.path.join(QT, "plugins", folder, n))
shutil.rmtree(os.path.join(SITE, "bin"), ignore_errors=True)
for n in ("_avif", "_imagingft", "_webp", "_imagingcms"):                    # Pillow: NOCA only needs raw pixels, PNG and JPEG (about 6 MB less)
    for f in glob.glob(os.path.join(SITE, "PIL", n + ".*.pyd")): os.remove(f)
for folder, _, files in os.walk(STAGE):
    for f in files:
        if f.endswith((".pyi", ".pyc", ".lib", ".pdb", ".h")): os.remove(os.path.join(folder, f))

APP = os.path.join(STAGE, "app"); os.makedirs(APP)
for f in ["arvox.py", "commands.py", "screen.py", "ai.py", "rules.py", "roman.py", "shortcut.py", "mic.py", "update.py", "suggest.py", "wake.py", "who.py", "live.py", "hands.py", "auto.py", "cal.py", "engine.py", "index.py", "signing.py", "waits.py", "learn.py", "vault.py", "changes.py", "resume.py", "trail.py", "vision.py", "flows.py", "health.py", "offline.py", "accent.py", "predict.py", "universal.py", "instant.py", "vad.py", "agents.py", "agents_ui.py", "copilot.py", "copilot_ui.py", "loopback.py", "apps.py", "auth.py", "auth_ui.py", "outreach.py", "outreach_ui.py", "circle.py", "tasks.py", "keys.py", "skills.py", "mail.py", "contacts.py", "whatsapp.py", "calics.py", "browser.py", "webuia.py", "ghost.py", "nocaweb.py", "nocaweb_worker.py", "browserpack.py", "hotwords.py", "wakegate.py", "contract.py", "settle.py", "spine.py", "nocabridge.py", "bridge_host.py", "bridge_host.bat", "planner.py", "reply.py", "sound.py", "look.py", "files.py", "shell.py", "guide.py", "wishes.py"]: shutil.copy(os.path.join(ROOT, "src", f), APP)
shutil.copy(os.path.join(ROOT, "VERSION"), APP)
NOCA_SKIP = {"tests", "docs", "scripts", "legacy", "macos", "__pycache__"}   # NVIDIA NOCA (Apache-2.0), unchanged; pythonw.exe runs its hidden UI Automation worker
shutil.copytree(os.path.join(ROOT, "src", "noca"), os.path.join(APP, "noca"), ignore=lambda _, n: [x for x in n if x in NOCA_SKIP])
shutil.copytree(os.path.join(ROOT, "src", "fonts"), os.path.join(APP, "fonts"))
shutil.copytree(os.path.join(ROOT, "src", "ps"), os.path.join(APP, "ps"))                     # Arvox's own Excel scripts (skills.py)
shutil.copytree(os.path.join(ROOT, "extension"), os.path.join(APP, "extension"))           # Arvox's browser extension, loaded once with Load unpacked (browser.py)
shutil.copytree(os.path.join(ROOT, "licenses"), os.path.join(STAGE, "licenses"))
shutil.copy(os.path.join(ROOT, "LICENSE"), os.path.join(STAGE, "licenses", "Arvox-GPL-3.0.txt"))
shutil.copy(os.path.join(PY, "LICENSE_PYTHON.txt"), os.path.join(STAGE, "licenses"))
shutil.copy(os.path.join(ROOT, "src", "fonts", "OFL.txt"), os.path.join(STAGE, "licenses", "Nunito-OFL.txt"))
shutil.copy(os.path.join(ROOT, "assets", "arvox.ico"), STAGE)
