// Copyright (C) 2026 Atharv Gupta
// SPDX-License-Identifier: GPL-3.0-only
/* Turns speech into 512 numbers that describe whose voice it is, on this PC only.
   Sound -> 80 mel bands every 10 ms -> CAM++ from 3D-Speaker (Apache 2.0), run by ONNX Runtime (MIT). */
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include "onnxruntime_c_api.h"
#ifdef _WIN32
#define OUT __declspec(dllexport)
#else
#define OUT __attribute__((visibility("default")))
#endif
enum { FRAME = 400, HOP = 160, N = 512, MEL = 80, SIZE = 512 };
typedef struct { const OrtApi *api; OrtEnv *env; OrtSession *session; OrtMemoryInfo *memory; float window[FRAME], bank[MEL][N / 2], c[N], s[N]; } Who;

static float mel(float f) { return 1127.f * logf(1.f + f / 700.f); }

/* base is what OrtGetApiBase() returned. NULL when the model cannot be used on this PC. */
OUT Who *who_new(const OrtApiBase *base, const void *model, size_t size) {
    Who *w = calloc(1, sizeof *w); OrtSessionOptions *o = NULL;
    if (!w) return NULL;
    w->api = base->GetApi(16);
    if (!w->api || w->api->CreateEnv(ORT_LOGGING_LEVEL_ERROR, "arvox", &w->env) || w->api->CreateSessionOptions(&o)) { free(w); return NULL; }
    OrtStatus *a = w->api->SetIntraOpNumThreads(o, 2), *b = w->api->SetInterOpNumThreads(o, 1);
    OrtStatus *c = w->api->SetSessionGraphOptimizationLevel(o, ORT_ENABLE_ALL), *d = w->api->AddSessionConfigEntry(o, "session.intra_op.allow_spinning", "0");
    OrtStatus *e = w->api->CreateSessionFromArray(w->env, model, size, o, &w->session);
    OrtStatus *f = w->api->CreateCpuMemoryInfo(OrtArenaAllocator, OrtMemTypeDefault, &w->memory);
    int bad = a || b || c || d || e || f; w->api->ReleaseSessionOptions(o);
    if (bad) { free(w); return NULL; }
    for (int i = 0; i < FRAME; i++) w->window[i] = powf(.5f - .5f * cosf(2 * (float)M_PI * i / (FRAME - 1)), .85f);
    for (int i = 0; i < N; i++) { w->c[i] = (float)cos(2 * M_PI * i / N); w->s[i] = (float)sin(2 * M_PI * i / N); }
    float lo = mel(20), step = (mel(7600) - lo) / (MEL + 1);
    for (int m = 0; m < MEL; m++) for (int k = 0; k < N / 2; k++) {
        float x = mel(16000.f * k / N), l = lo + m * step, r = l + 2 * step;
        w->bank[m][k] = x > l && x < r ? (x <= l + step ? x - l : r - x) / step : 0;
    }
    return w;
}

static void power(const Who *w, float *re, float *im) {                 /* in place FFT, 512 points */
    for (int i = 1, j = 0; i < N; i++) { int b = N >> 1; for (; j & b; b >>= 1) j ^= b; j ^= b; if (i < j) { float t = re[i]; re[i] = re[j]; re[j] = t; } }
    for (int len = 2; len <= N; len <<= 1) for (int i = 0; i < N; i += len) for (int k = 0; k < len / 2; k++) {
        int t = k * (N / len), a = i + k, b = a + len / 2; float c = w->c[t], s = -w->s[t], x = re[b] * c - im[b] * s, y = re[b] * s + im[b] * c;
        re[b] = re[a] - x; im[b] = im[a] - y; re[a] += x; im[a] += y;
    }
    for (int k = 0; k < N / 2; k++) re[k] = re[k] * re[k] + im[k] * im[k];
}

/* 16 kHz sound to one line of length 1. 0 when it worked. */
OUT int who_print(Who *w, const short *sound, int n, float *out) {
    int frames = (n + HOP / 2) / HOP; if (frames < 20) return 1;
    float *x = malloc(sizeof(float) * frames * MEL), mean[MEL] = {0};
    if (!x) return 2;
    for (int f = 0; f < frames; f++) {
        float re[N] = {0}, im[N] = {0}, avg = 0; int start = f * HOP + HOP / 2 - FRAME / 2;
        for (int i = 0; i < FRAME; i++) {                                 /* past the ends, the sound is mirrored */
            int p = start + i; while (p < 0 || p >= n) p = p < 0 ? -p - 1 : 2 * n - 1 - p;
            re[i] = sound[p] / 32768.f; avg += re[i];
        }
        avg /= FRAME; for (int i = 0; i < FRAME; i++) re[i] -= avg;
        for (int i = FRAME - 1; i > 0; i--) re[i] -= .97f * re[i - 1];
        re[0] -= .97f * re[0];
        for (int i = 0; i < FRAME; i++) re[i] *= w->window[i];
        power(w, re, im);
        for (int m = 0; m < MEL; m++) { float v = 0; for (int k = 0; k < N / 2; k++) v += w->bank[m][k] * re[k]; v = logf(v > 1.1920929e-7f ? v : 1.1920929e-7f); x[f * MEL + m] = v; mean[m] += v; }
    }
    for (int m = 0; m < MEL; m++) mean[m] /= frames;
    for (int i = 0; i < frames * MEL; i++) x[i] -= mean[i % MEL];
    int64_t shape[3] = {1, frames, MEL}; OrtValue *in = NULL, *res = NULL; float *v = NULL; const char *names[1] = {"x"}, *outs[1] = {"embedding"};
    OrtStatus *e = w->api->CreateTensorWithDataAsOrtValue(w->memory, x, sizeof(float) * frames * MEL, shape, 3, ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT, &in);
    if (!e) e = w->api->Run(w->session, NULL, names, (const OrtValue *const *)&in, 1, outs, 1, &res);
    if (!e) e = w->api->GetTensorMutableData(res, (void **)&v);
    if (!e) { float sum = 1e-9f; for (int i = 0; i < SIZE; i++) sum += v[i] * v[i]; sum = 1.f / sqrtf(sum); for (int i = 0; i < SIZE; i++) out[i] = v[i] * sum; }
    if (res) w->api->ReleaseValue(res);
    if (in) w->api->ReleaseValue(in);
    free(x); if (e) { w->api->ReleaseStatus(e); return 3; }
    return 0;
}
