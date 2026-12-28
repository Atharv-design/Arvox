#!/bin/bash
# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
# Builds Arvox-Setup.exe on Linux. Needs: python3 with pip, curl, nsis, mingw-w64.
set -euo pipefail
cd "$(dirname "$0")"
VERSION=$(tr -d ' \r\n' < ../VERSION)
[[ $VERSION =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "VERSION must look like 0.3.0"; exit 1; }
mkdir -p work/ort
if [ ! -f work/py/python312.dll ]; then
  curl -sSfL https://conda.anaconda.org/conda-forge/linux-64/micromamba-2.10.0-1.tar.bz2 | tar xj -C work bin/micromamba
  MAMBA_ROOT_PREFIX=$PWD/work/root work/bin/micromamba create -y -q --platform win-64 -p "$PWD/work/py" \
    -c conda-forge --override-channels python=3.12
fi
python3 mkruntime.py
python3 mkengine.py
x86_64-w64-mingw32-windres "-DVER_NUM=${VERSION//./,},0" "-DVER_TEXT=\\\"$VERSION\\\"" launcher.rc -O coff -o work/launcher.res
x86_64-w64-mingw32-gcc -O2 -municode -mwindows -static launcher.c work/launcher.res -o work/stage/Arvox.exe -lshell32
x86_64-w64-mingw32-gcc -O3 -march=x86-64-v2 -ffast-math -shared -static -DEAR_BIN='"../src/ear/ear.bin"' ../src/ear/ear.c -o work/stage/app/ear.dll
x86_64-w64-mingw32-gcc -O3 -march=x86-64-v2 -shared -static ../src/vision/sight.c -o work/stage/app/sight.dll
if [ ! -f work/ort/lib/onnxruntime.dll ]; then
  [ -f work/ort.zip ] || curl -sSfLo work/ort.zip https://github.com/microsoft/onnxruntime/releases/download/v1.20.1/onnxruntime-win-x64-1.20.1.zip
  echo "78d447051e48bd2e1e778bba378bec4ece11191c9e538cf7b2c4a4565e8f5581  work/ort.zip" | sha256sum -c --quiet
  python3 -c "import zipfile; z = zipfile.ZipFile('work/ort.zip'); [open('work/ort/' + n.split('/')[-1], 'wb').write(z.read(n)) for n in z.namelist() if n.endswith(('.h', 'LICENSE', 'ThirdPartyNotices.txt'))]"
  mkdir -p work/ort/lib; python3 -c "import zipfile; z = zipfile.ZipFile('work/ort.zip'); open('work/ort/lib/onnxruntime.dll', 'wb').write(z.read('onnxruntime-win-x64-1.20.1/lib/onnxruntime.dll'))"
fi
x86_64-w64-mingw32-gcc -O3 -march=x86-64-v2 -shared -static -D_Frees_ptr_opt_= -Iwork/ort ../src/voice/who.c -o work/stage/app/voiceprint.dll
x86_64-w64-mingw32-gcc -O3 -march=x86-64-v2 -shared -static -D_Frees_ptr_opt_= -Iwork/ort ../src/voice/vad.c -o work/stage/app/silero.dll
cp work/ort/lib/onnxruntime.dll ../src/voice/who.onnx ../src/voice/vad.onnx work/stage/app/
cp work/ort/LICENSE work/stage/licenses/ONNXRuntime-MIT.txt
cp work/ort/ThirdPartyNotices.txt work/stage/licenses/ONNXRuntime-notices.txt
makensis -V2 "-DVERSION=$VERSION" arvox.nsi
python3 publish.py
ls -l ../Arvox-Setup.exe
SIZE=$(stat -c %s ../Arvox-Setup.exe)
[ "$SIZE" -le 99614720 ] || { echo "Arvox-Setup.exe is $SIZE bytes: over 95 MB. GitHub refuses files over 100 MB, and updates come from there."; exit 1; }
