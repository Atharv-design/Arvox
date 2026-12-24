// Copyright (C) 2026 Atharv Gupta
// SPDX-License-Identifier: GPL-3.0-only
/* Listens for "Hey Arvox" on this PC. Sound goes in, a score comes out, nothing is stored or sent.
   Sound -> 32 mel bands per 10 ms -> Google's speech embedding (Apache 2.0) every 80 ms -> a small network trained for this one name. */
#include <math.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#define OUT __declspec(dllexport)
#else
#define OUT __attribute__((visibility("default")))
#endif
enum { WIN = 512, HOP = 160, BINS = 257, MEL = 32, EMB = 96, STEPS = 16, H1 = 64, H2 = 32, STEP = 1280 };
extern const float ear_weights[] __asm__("ear_weights");
__asm__(
#ifdef _WIN32
".section .rdata,\"dr\"\n"
#else
".section .rodata\n"
#endif
".globl ear_weights\n.balign 64\near_weights:\n.incbin \"" EAR_BIN "\"\n.text\n");

typedef struct { short in, out, kt, kf, pf, pool_t, pool_f; } Layer;      /* kernel over time and frequency, padding, pooling after it */
static const Layer NET[20] = {
    {1, 24, 3, 3, 1, 0, 0}, {24, 24, 1, 3, 1, 0, 0}, {24, 24, 3, 1, 0, 2, 2},
    {24, 48, 1, 3, 1, 0, 0}, {48, 48, 3, 1, 0, 0, 0}, {48, 48, 1, 3, 1, 0, 0}, {48, 48, 3, 1, 0, 1, 2},
    {48, 72, 1, 3, 1, 0, 0}, {72, 72, 3, 1, 0, 0, 0}, {72, 72, 1, 3, 1, 0, 0}, {72, 72, 3, 1, 0, 2, 2},
    {72, 96, 1, 3, 1, 0, 0}, {96, 96, 3, 1, 0, 0, 0}, {96, 96, 1, 3, 1, 0, 0}, {96, 96, 3, 1, 0, 1, 2},
    {96, 96, 1, 3, 1, 0, 0}, {96, 96, 3, 1, 0, 0, 0}, {96, 96, 1, 3, 1, 0, 0}, {96, 96, 3, 1, 0, 2, 2}, {96, 96, 3, 1, 0, 0, 0}};
#define ROOM (12 * 32 * 96)
typedef struct {
    float sound[WIN + STEP]; int have;
    float emb[STEPS][EMB], a[ROOM], b[ROOM], kept[2 * 32 * 96 * 11];
    int warm;
} Ear;
static float twiddle_c[WIN], twiddle_s[WIN];

/* weights: window[512], mel[257*32], then for each layer kernel [kt][kf][in][out] and bias[out], floor[1], then the small network */
static const float *MELW(void) { return ear_weights + WIN; }
static const float *CONV(void) { return ear_weights + WIN + BINS * MEL + 1; }

static void fft(float *re, float *im) {
    for (int i = 1, j = 0; i < WIN; i++) {
        int bit = WIN >> 1; for (; j & bit; bit >>= 1) j ^= bit; j ^= bit;
        if (i < j) { float t = re[i]; re[i] = re[j]; re[j] = t; t = im[i]; im[i] = im[j]; im[j] = t; }
    }
    for (int len = 2; len <= WIN; len <<= 1)
        for (int i = 0; i < WIN; i += len)
            for (int k = 0; k < len / 2; k++) {
                float c = twiddle_c[k * (WIN / len)], s = twiddle_s[k * (WIN / len)];
                float *r0 = re + i + k, *r1 = r0 + len / 2, *i0 = im + i + k, *i1 = i0 + len / 2;
                float x = *r1 * c - *i1 * s, y = *r1 * s + *i1 * c;
                *r1 = *r0 - x; *i1 = *i0 - y; *r0 += x; *i0 += y;
            }
}

static void mel_frame(const float *sound, float *out) {
    float re[WIN], im[WIN] = {0};
    for (int i = 0; i < WIN; i++) re[i] = sound[i] * ear_weights[i];
    fft(re, im);
    float sum[MEL] = {0}; const float *m = MELW();
    for (int k = 0; k < BINS; k++, m += MEL) {
        float p = re[k] * re[k] + im[k] * im[k];
        for (int j = 0; j < MEL; j++) sum[j] += p * m[j];
    }
    for (int j = 0; j < MEL; j++) out[j] = 10.f * log10f(sum[j] < 1e-10f ? 1e-10f : sum[j]) / 10.f + 2.f;
}

/* Takes the 8 newest mel frames. Every layer remembers its last two rows, so only new sound is worked on. */
static void embed(Ear *e, const float (*mel)[MEL], float *out) {
    float *x = e->a + 2 * 32 * EMB, *y = e->b + 2 * 32 * EMB; int R = 8, F = MEL; float *kept = e->kept;
    const float *w = CONV(), low = ear_weights[WIN + BINS * MEL];
    memcpy(x, mel, 8 * sizeof mel[0]);
    for (int l = 0; l < 20; l++) {
        const Layer *n = &NET[l]; int I = n->in, O = n->out, row = F * I; const float *bias = w + n->kt * n->kf * I * O;
        if (n->kt == 3) {                                   /* the two rows before the new ones */
            float *joined = x - 2 * row; memcpy(joined, kept, 2 * row * sizeof(float));
            memcpy(kept, joined + R * row, 2 * row * sizeof(float)); kept += 2 * row; x = joined;
        }
        for (int t = 0; t < R; t++) for (int f = 0; f < F; f++) {
            float *restrict o = y + (t * F + f) * O; memcpy(o, bias, O * sizeof(float));
            for (int kt = 0; kt < n->kt; kt++) for (int kf = 0; kf < n->kf; kf++) {
                int g = f + kf - n->pf; if (g < 0 || g >= F) continue;
                const float *in = x + ((t + kt) * F + g) * I, *k = w + (kt * n->kf + kf) * I * O;
                for (int i = 0; i < I; i++, k += O) { float v = in[i]; for (int c = 0; c < O; c++) o[c] += v * k[c]; }
            }
            if (l < 19) for (int c = 0; c < O; c++) { float v = o[c]; v = v < 0 ? .2f * v : v; o[c] = v < low ? low : v; }
        }
        w = bias + O; x = (x >= e->a && x < e->a + ROOM ? e->a : e->b) + 2 * 32 * EMB;
        if (n->pool_f) {
            int r2 = R / n->pool_t, f2 = F / n->pool_f; float *p = x;
            for (int t = 0; t < r2; t++) for (int f = 0; f < f2; f++, p += O) {
                memcpy(p, y + (t * n->pool_t * F + f * n->pool_f) * O, O * sizeof(float));
                for (int a = 0; a < n->pool_t; a++) for (int b = 0; b < n->pool_f; b++) {
                    const float *q = y + ((t * n->pool_t + a) * F + f * n->pool_f + b) * O;
                    for (int c = 0; c < O; c++) if (q[c] > p[c]) p[c] = q[c];
                }
            }
            R = r2; F = f2;
        } else { float *s = x; x = y; y = s; }
    }
    memcpy(out, x, EMB * sizeof(float));
}

/* the network trained for "Hey Arvox": mean[96], scale[96], 1536 -> 64 -> 32 -> 1 */
static float judge(const float (*emb)[EMB]) {
    const float *w = CONV(); for (int l = 0; l < 20; l++) w += (NET[l].kt * NET[l].kf * NET[l].in + 1) * NET[l].out;
    const float *mean = w, *scale = w + EMB; w += 2 * EMB;
    float h1[H1], h2[H2], z;
    memcpy(h1, w + STEPS * EMB * H1, sizeof h1);
    for (int s = 0; s < STEPS; s++) for (int i = 0; i < EMB; i++, w += H1) {
        float v = (emb[s][i] - mean[i]) * scale[i]; for (int c = 0; c < H1; c++) h1[c] += v * w[c];
    }
    w += H1; memcpy(h2, w + H1 * H2, sizeof h2);
    for (int i = 0; i < H1; i++, w += H2) if (h1[i] > 0) for (int c = 0; c < H2; c++) h2[c] += h1[i] * w[c];
    w += H2; z = w[H2];
    for (int i = 0; i < H2; i++) if (h2[i] > 0) z += h2[i] * w[i];
    return 1.f / (1.f + expf(-z));
}

OUT void ear_reset(Ear *e) {
    memset(e, 0, sizeof *e);
    float quiet[8][MEL]; for (int i = 0; i < 8; i++) for (int j = 0; j < MEL; j++) quiet[i][j] = -6.f;     /* what silence looks like */
    for (int i = 0; i < STEPS + 10; i++) { memmove(e->emb, e->emb + 1, (STEPS - 1) * sizeof e->emb[0]); embed(e, (const float (*)[MEL])quiet, e->emb[STEPS - 1]); }
}
OUT Ear *ear_new(void) {
    for (int i = 0; i < WIN; i++) { twiddle_c[i] = (float)cos(2 * 3.14159265358979 * i / WIN); twiddle_s[i] = -(float)sin(2 * 3.14159265358979 * i / WIN); }
    Ear *e = malloc(sizeof *e); if (e) ear_reset(e); return e;
}
OUT void ear_free(Ear *e) { free(e); }

/* The last 1.3 seconds as one line of length 1, to compare it with how the user says the name. */
OUT void ear_print(const Ear *e, float *out) {
    const float *mean = CONV(); for (int l = 0; l < 20; l++) mean += (NET[l].kt * NET[l].kf * NET[l].in + 1) * NET[l].out;
    const float *scale = mean + EMB; float sum = 1e-9f;
    for (int s = 0; s < STEPS; s++) for (int i = 0; i < EMB; i++) { float v = (e->emb[s][i] - mean[i]) * scale[i]; out[s * EMB + i] = v; sum += v * v; }
    sum = 1.f / sqrtf(sum); for (int i = 0; i < STEPS * EMB; i++) out[i] *= sum;
}
/* How much it sounds like the user's own examples: the average of the three closest, up to 1. */
OUT float ear_like(const Ear *e, const float *mine, int n) {
    float now[STEPS * EMB], top[3] = {-1, -1, -1}; ear_print(e, now);
    for (int k = 0; k < n; k++) {
        float v = 0; for (int i = 0; i < STEPS * EMB; i++) v += now[i] * mine[k * STEPS * EMB + i];
        for (int j = 0; j < 3; j++) if (v > top[j]) { float t = top[j]; top[j] = v; v = t; }
    }
    return n < 3 ? top[0] : (top[0] + top[1] + top[2]) / 3;
}

/* Feeds 16 kHz sound. Returns the highest score seen, 0 to 1. With out set, also hands over each embedding (used for training). */
OUT float ear_feed(Ear *e, const short *s, int n, float *out, int *count) {
    float best = 0; int made = 0;
    while (n > 0) {
        int take = WIN - HOP + STEP - e->have; if (take > n) take = n;
        for (int i = 0; i < take; i++) e->sound[e->have + i] = s[i];
        e->have += take; s += take; n -= take;
        if (e->have < WIN - HOP + STEP) break;
        float mel[8][MEL]; for (int i = 0; i < 8; i++) mel_frame(e->sound + i * HOP, mel[i]);
        memmove(e->sound, e->sound + STEP, (WIN - HOP) * sizeof(float)); e->have = WIN - HOP;
        memmove(e->emb, e->emb + 1, (STEPS - 1) * sizeof e->emb[0]);
        embed(e, (const float (*)[MEL])mel, e->emb[STEPS - 1]);
        if (out) memcpy(out + made * EMB, e->emb[STEPS - 1], EMB * sizeof(float));
        made++;
        if (++e->warm >= 9) { float v = judge((const float (*)[EMB])e->emb); if (v > best) best = v; }
    }
    if (count) *count = made;
    return best;
}
