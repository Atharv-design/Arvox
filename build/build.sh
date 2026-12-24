#!/bin/bash
# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
# Builds Arvox-Setup.exe on Linux. Needs: python3 with pip, curl, nsis, mingw-w64.
set -euo pipefail
cd "$(dirname "$0")"
VERSION=$(tr -d ' \r\n' < ../VERSION)
[[ $VERSION =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "VERSION must look like 0.3.0"; exit 1; }
mkdir -p work
if [ ! -f work/py/python312.dll ]; then
  curl -sSfL https://conda.anaconda.org/conda-forge/linux-64/micromamba-2.10.0-1.tar.bz2 | tar xj -C work bin/micromamba
  MAMBA_ROOT_PREFIX=$PWD/work/root work/bin/micromamba create -y -q --platform win-64 -p "$PWD/work/py" \
    -c conda-forge --override-channels python=3.12
fi
python3 mkruntime.py
x86_64-w64-mingw32-windres "-DVER_NUM=${VERSION//./,},0" "-DVER_TEXT=\\\"$VERSION\\\"" launcher.rc -O coff -o work/launcher.res
x86_64-w64-mingw32-gcc -O2 -municode -mwindows -static launcher.c work/launcher.res -o work/stage/Arvox.exe -lshell32
x86_64-w64-mingw32-gcc -O3 -march=x86-64-v2 -ffast-math -shared -static -DEAR_BIN='"../src/ear/ear.bin"' ../src/ear/ear.c -o work/stage/app/ear.dll
makensis -V2 "-DVERSION=$VERSION" arvox.nsi
python3 publish.py
ls -l ../Arvox-Setup.exe
