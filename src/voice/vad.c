// Copyright (C) 2026 Atharv Gupta
// SPDX-License-Identifier: GPL-3.0-only
/* Is someone speaking? Silero VAD (MIT, Silero Team), run by ONNX Runtime (MIT), on this PC only.
   16 kHz sound in steps of 512 samples (32 ms); each step gets a chance between 0 and 1 that it is speech.
   The model keeps a small memory (state) from one step to the next, and sees the last 64 samples before each step. */
#include <stdlib.h>
#include <string.h>
#include "onnxruntime_c_api.h"
#ifdef _WIN32
#define OUT __declspec(dllexport)
#else
#define OUT __attribute__((visibility("default")))
#endif
enum { STEP = 512, CONTEXT = 64, STATE = 2 * 1 * 128 };
typedef struct { const OrtApi *api; OrtEnv *env; OrtSession *session; OrtMemoryInfo *memory; float state[STATE], context[CONTEXT]; } Vad;

/* base is what OrtGetApiBase() returned. NULL when the model cannot be used on this PC. */
OUT Vad *vad_new(const OrtApiBase *base, const void *model, size_t size) {
    Vad *v = calloc(1, sizeof *v); OrtSessionOptions *o = NULL;
    if (!v) return NULL;
    v->api = base->GetApi(16);
    if (!v->api || v->api->CreateEnv(ORT_LOGGING_LEVEL_ERROR, "arvox-vad", &v->env) || v->api->CreateSessionOptions(&o)) { free(v); return NULL; }
    OrtStatus *a = v->api->SetIntraOpNumThreads(o, 1), *b = v->api->SetInterOpNumThreads(o, 1);     /* one thread: it is tiny, and the PC stays free */
    OrtStatus *c = v->api->SetSessionGraphOptimizationLevel(o, ORT_ENABLE_ALL), *d = v->api->AddSessionConfigEntry(o, "session.intra_op.allow_spinning", "0");
    OrtStatus *e = v->api->CreateSessionFromArray(v->env, model, size, o, &v->session);
    OrtStatus *f = v->api->CreateCpuMemoryInfo(OrtArenaAllocator, OrtMemTypeDefault, &v->memory);
    int bad = a || b || c || d || e || f; v->api->ReleaseSessionOptions(o);
    if (bad) { free(v); return NULL; }
    return v;
}

OUT void vad_reset(Vad *v) { memset(v->state, 0, sizeof v->state); memset(v->context, 0, sizeof v->context); }

/* One step of 512 samples. The chance that it is speech, or -1 when the model failed. */
OUT float vad_step(Vad *v, const short *sound) {
    float x[CONTEXT + STEP]; int64_t sr = 16000;
    memcpy(x, v->context, sizeof v->context);
    for (int i = 0; i < STEP; i++) x[CONTEXT + i] = sound[i] / 32768.f;
    int64_t xs[2] = {1, CONTEXT + STEP}, ss[3] = {2, 1, 128};
    OrtValue *in[3] = {NULL, NULL, NULL}, *out[2] = {NULL, NULL};
    const char *names[3] = {"input", "state", "sr"}, *outs[2] = {"output", "stateN"};
    float chance = -1;
    if (v->api->CreateTensorWithDataAsOrtValue(v->memory, x, sizeof x, xs, 2, ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT, &in[0])) goto done;
    if (v->api->CreateTensorWithDataAsOrtValue(v->memory, v->state, sizeof v->state, ss, 3, ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT, &in[1])) goto done;
    if (v->api->CreateTensorWithDataAsOrtValue(v->memory, &sr, sizeof sr, NULL, 0, ONNX_TENSOR_ELEMENT_DATA_TYPE_INT64, &in[2])) goto done;
    if (v->api->Run(v->session, NULL, names, (const OrtValue *const *)in, 3, outs, 2, out)) goto done;
    float *p = NULL, *s = NULL;
    if (v->api->GetTensorMutableData(out[0], (void **)&p) || v->api->GetTensorMutableData(out[1], (void **)&s)) goto done;
    chance = p[0];
    memcpy(v->state, s, sizeof v->state);
    memcpy(v->context, x + STEP, sizeof v->context);                     /* the last 64 samples, seen again before the next step */
done:
    for (int i = 0; i < 3; i++) if (in[i]) v->api->ReleaseValue(in[i]);
    for (int i = 0; i < 2; i++) if (out[i]) v->api->ReleaseValue(out[i]);
    return chance;
}

OUT void vad_free(Vad *v) {
    if (!v) return;
    v->api->ReleaseSession(v->session); v->api->ReleaseMemoryInfo(v->memory); v->api->ReleaseEnv(v->env); free(v);
}
