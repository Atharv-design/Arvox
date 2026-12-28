Arvox. Copyright (C) 2026 Atharv Gupta.
Arvox is free software under the GNU General Public License, version 3 only. It comes with no warranty.
The full text is in Arvox-GPL-3.0.txt, and the source code is at https://github.com/Atharv-design/Arvox.

Arvox by Atharv Gupta uses these open source parts, unchanged:
Python (PSF licence), Qt 6 and PySide6 (LGPL v3, separate DLL files that you may replace; source at https://code.qt.io),
grpcio, requests, keyring, pynput (LGPL v3), sounddevice with PortAudio, cffi, certifi and their helpers.
The "Hey Arvox" listener contains Google's speech embedding model (Apache License 2.0, https://www.kaggle.com/models/google/speech-embedding),
converted to C. The part that knows the name was trained for Arvox with computer-made voices (Piper) and public recordings.
Licence texts are in runtime\Lib\site-packages\*.dist-info. The Nunito font is under the SIL Open Font Licence.
The voice check contains CAM++ from 3D-Speaker (Apache License 2.0, https://github.com/modelscope/3D-Speaker), with its numbers stored in 8 bits,
and ONNX Runtime by Microsoft (MIT licence, ONNXRuntime-MIT.txt). Arvox was tuned with the AudioMNIST recordings (MIT licence), which are not included.
Hearing when someone speaks uses Silero VAD by the Silero Team (MIT licence, SileroVAD-MIT.txt, https://github.com/snakers4/silero-vad),
run by the same ONNX Runtime.
The built-in agent engine is under the Apache License 2.0 (Engine-Apache-2.0.txt); what Arvox changed in it is in Engine-changes.txt.
Its own libraries keep their licences in engine\*.dist-info.
