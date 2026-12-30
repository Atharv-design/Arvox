# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Zero-dependency Windows WASAPI Loopback capture for Interview Copilot.

Captures audio played to the default output device (headphones, Bluetooth, USB headset, or speakers) directly via
Windows CoreAudio (IMMDeviceEnumerator -> IAudioClient -> AUDCLNT_STREAMFLAGS_LOOPBACK -> IAudioCaptureClient),
converting it in real time to 16 kHz mono int16 PCM bytes for Arvox's STT router."""
import array
import ctypes
import sys
import time
from ctypes import POINTER, Structure, byref, c_int, c_uint, c_uint16, c_uint32, c_ulong, c_ushort, c_void_p, cast


class GUID(Structure):
    _fields_ = [("Data1", c_ulong), ("Data2", c_ushort), ("Data3", c_ushort), ("Data4", ctypes.c_ubyte * 8)]

    def __init__(self, text):
        import uuid
        u = uuid.UUID(text)
        super().__init__(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8).from_buffer_copy(u.bytes[8:]))


class WAVEFORMATEX(Structure):
    _fields_ = [
        ("wFormatTag", c_uint16),
        ("nChannels", c_uint16),
        ("nSamplesPerSec", c_uint32),
        ("nAvgBytesPerSec", c_uint32),
        ("nBlockAlign", c_uint16),
        ("wBitsPerSample", c_uint16),
        ("cbSize", c_uint16),
    ]


CLSID_MMDeviceEnumerator = GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
IID_IMMDeviceEnumerator = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
IID_IAudioClient = GUID("{1CB9AD4C-DBFA-4C32-B178-C2F568A703B2}")
IID_IAudioCaptureClient = GUID("{C8ADBD64-E71E-48A0-A4DE-185C395CD317}")

CLSCTX_ALL = 0x17
E_RENDER = 0
E_CONSOLE = 0
AUDCLNT_SHAREMODE_SHARED = 0
AUDCLNT_STREAMFLAGS_LOOPBACK = 0x00020000
AUDCLNT_BUFFERFLAGS_SILENT = 0x2
WAVE_FORMAT_IEEE_FLOAT = 3
WAVE_FORMAT_EXTENSIBLE = 0xFFFE
KSDATAFORMAT_SUBTYPE_IEEE_FLOAT = b"\x03\x00\x00\x00\x00\x00\x10\x00\x80\x00\x00\xaa\x00\x38\x9b\x71"


def _vtbl(ptr, index, restype, *argtypes):
    vt = cast(ptr, POINTER(POINTER(c_void_p))).contents
    fn_type = ctypes.WINFUNCTYPE(restype, c_void_p, *argtypes)
    return fn_type(vt[index])


def _release(ptr):
    if ptr:
        try:
            _vtbl(ptr, 2, c_ulong)(ptr)
        except Exception:
            pass


def _to_mono_int16(raw, channels, bits, is_float):
    """Convert raw multi-channel PCM/float frames to mono int16 samples (array 'h')."""
    if not raw or channels < 1:
        return array.array("h")
    out = array.array("h")
    if is_float and bits == 32:
        floats = array.array("f")
        usable = len(raw) - (len(raw) % (4 * channels))
        floats.frombytes(raw[:usable])
        for i in range(0, len(floats), channels):
            s = sum(floats[i:i + channels]) / channels
            if s > 1.0:
                s = 1.0
            elif s < -1.0:
                s = -1.0
            out.append(int(s * 32767.0))
    elif bits == 16:
        ints = array.array("h")
        usable = len(raw) - (len(raw) % (2 * channels))
        ints.frombytes(raw[:usable])
        for i in range(0, len(ints), channels):
            s = sum(ints[i:i + channels]) // channels
            out.append(max(-32768, min(32767, s)))
    return out


def _resample_array_16k(samples, src_rate):
    if not samples or src_rate == 16000:
        return samples
    n = len(samples)
    if n < 2:
        return samples
    out_n = max(1, int(n * 16000 / src_rate))
    out = array.array("h", [0] * out_n)
    step = (n - 1) / max(1, out_n - 1)
    for i in range(out_n):
        pos = i * step
        j = int(pos)
        frac = pos - j
        a = samples[j]
        b = samples[j + 1] if j + 1 < n else a
        out[i] = int(a + (b - a) * frac)
    return out


class LoopbackStream:
    """Pull-based Windows WASAPI loopback audio stream producing 16 kHz mono int16 PCM."""

    def __init__(self):
        if sys.platform != "win32":
            raise OSError("WASAPI loopback is only available on Windows")
        ole32 = ctypes.windll.ole32
        ole32.CoInitializeEx(None, 0)

        self.enum = c_void_p()
        hr = ole32.CoCreateInstance(
            byref(CLSID_MMDeviceEnumerator), None, CLSCTX_ALL,
            byref(IID_IMMDeviceEnumerator), byref(self.enum),
        )
        if hr != 0:
            raise OSError(f"CoCreateInstance failed: 0x{hr & 0xFFFFFFFF:x}")

        self.dev = c_void_p()
        hr = _vtbl(self.enum, 4, ctypes.c_long, c_int, c_int, POINTER(c_void_p))(
            self.enum, E_RENDER, E_CONSOLE, byref(self.dev)
        )
        if hr != 0:
            self.close()
            raise OSError(f"No default output device: 0x{hr & 0xFFFFFFFF:x}")

        self.client = c_void_p()
        hr = _vtbl(self.dev, 3, ctypes.c_long, POINTER(GUID), c_uint32, c_void_p, POINTER(c_void_p))(
            self.dev, byref(IID_IAudioClient), CLSCTX_ALL, None, byref(self.client)
        )
        if hr != 0:
            self.close()
            raise OSError(f"Activate IAudioClient failed: 0x{hr & 0xFFFFFFFF:x}")

        pwfx = c_void_p()
        hr = _vtbl(self.client, 8, ctypes.c_long, POINTER(c_void_p))(self.client, byref(pwfx))
        if hr != 0 or not pwfx:
            self.close()
            raise OSError(f"GetMixFormat failed: 0x{hr & 0xFFFFFFFF:x}")

        wfx = cast(pwfx, POINTER(WAVEFORMATEX)).contents
        self.rate = int(wfx.nSamplesPerSec)
        self.channels = int(wfx.nChannels)
        self.bits = int(wfx.wBitsPerSample)
        self.block_align = int(wfx.nBlockAlign)
        self.is_float = wfx.wFormatTag == WAVE_FORMAT_IEEE_FLOAT
        if wfx.wFormatTag == WAVE_FORMAT_EXTENSIBLE and wfx.cbSize >= 22:
            sub = ctypes.string_at(pwfx.value + 24, 16)
            self.is_float = (sub == KSDATAFORMAT_SUBTYPE_IEEE_FLOAT)

        # Initialize shared loopback mode (200 ms buffer)
        hns_buffer = 2_000_000
        hr = _vtbl(
            self.client, 3, ctypes.c_long,
            c_int, c_uint32, ctypes.c_longlong, ctypes.c_longlong, c_void_p, c_void_p,
        )(self.client, AUDCLNT_SHAREMODE_SHARED, AUDCLNT_STREAMFLAGS_LOOPBACK, hns_buffer, 0, pwfx, None)
        ole32.CoTaskMemFree(pwfx)
        if hr != 0:
            self.close()
            raise OSError(f"IAudioClient.Initialize loopback failed: 0x{hr & 0xFFFFFFFF:x}")

        self.capture = c_void_p()
        hr = _vtbl(self.client, 14, ctypes.c_long, POINTER(GUID), POINTER(c_void_p))(
            self.client, byref(IID_IAudioCaptureClient), byref(self.capture)
        )
        if hr != 0:
            self.close()
            raise OSError(f"GetService(IAudioCaptureClient) failed: 0x{hr & 0xFFFFFFFF:x}")

        hr = _vtbl(self.client, 10, ctypes.c_long)(self.client)  # Start
        if hr != 0:
            self.close()
            raise OSError(f"IAudioClient.Start failed: 0x{hr & 0xFFFFFFFF:x}")

        self._started = True

    def read_16k(self, wait_ms=60):
        """Return currently available audio as 16 kHz mono int16 PCM bytes (empty bytes if silent/none)."""
        time.sleep(wait_ms / 1000.0)
        chunks = array.array("h")
        pkt = c_uint32(0)
        get_next = _vtbl(self.capture, 5, ctypes.c_long, POINTER(c_uint32))
        get_buf = _vtbl(
            self.capture, 3, ctypes.c_long,
            POINTER(c_void_p), POINTER(c_uint32), POINTER(c_uint32), POINTER(ctypes.c_ulonglong), POINTER(ctypes.c_ulonglong),
        )
        rel_buf = _vtbl(self.capture, 4, ctypes.c_long, c_uint32)

        while True:
            hr = get_next(self.capture, byref(pkt))
            if hr != 0 or pkt.value == 0:
                break
            data_ptr = c_void_p()
            frames = c_uint32(0)
            flags = c_uint32(0)
            hr = get_buf(self.capture, byref(data_ptr), byref(frames), byref(flags), None, None)
            if hr != 0:
                break
            try:
                if frames.value > 0:
                    if flags.value & AUDCLNT_BUFFERFLAGS_SILENT or not data_ptr:
                        chunks.extend([0] * frames.value)
                    else:
                        raw = ctypes.string_at(data_ptr, frames.value * self.block_align)
                        chunks.extend(_to_mono_int16(raw, self.channels, self.bits, self.is_float))
            finally:
                rel_buf(self.capture, frames.value)

        if not chunks:
            return b""
        return _resample_array_16k(chunks, self.rate).tobytes()

    def close(self):
        if getattr(self, "_started", False) and getattr(self, "client", None):
            try:
                _vtbl(self.client, 11, ctypes.c_long)(self.client)  # Stop
            except Exception:
                pass
            self._started = False
        for name in ("capture", "client", "dev", "enum"):
            ptr = getattr(self, name, None)
            if ptr:
                _release(ptr)
                setattr(self, name, None)
