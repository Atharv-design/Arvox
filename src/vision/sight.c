/* sight: small, fast picture work for Arvox's local vision. Pictures never leave the PC; this only counts pixels.
   shrink: a BGRA screen picture to a small grey one (average of f x f blocks)
   gdiff:  how much of two small grey pictures differs, and where
   blobs:  boxes of compact shapes with clear edges: icons and buttons that Windows does not name */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif

API void shrink(const uint8_t *bgra, int w, int h, int stride, int f, uint8_t *out) {
    int ow = w / f, oh = h / f;
    for (int y = 0; y < oh; y++)
        for (int x = 0; x < ow; x++) {
            unsigned sum = 0;
            for (int j = 0; j < f; j++) {
                const uint8_t *p = bgra + (size_t)(y * f + j) * stride + (size_t)x * f * 4;
                for (int i = 0; i < f; i++, p += 4) sum += (p[2] * 77 + p[1] * 150 + p[0] * 29) >> 8;
            }
            out[y * ow + x] = (uint8_t)(sum / (f * f));
        }
}

API double gdiff(const uint8_t *a, const uint8_t *b, int w, int h, int thr, int *box) {
    int n = 0, x0 = w, y0 = h, x1 = -1, y1 = -1;
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            int d = (int)a[y * w + x] - (int)b[y * w + x];
            if (d < 0) d = -d;
            if (d > thr) { n++; if (x < x0) x0 = x; if (y < y0) y0 = y; if (x > x1) x1 = x; if (y > y1) y1 = y; }
        }
    box[0] = x0; box[1] = y0; box[2] = x1 + 1; box[3] = y1 + 1;
    return w && h ? (double)n / ((double)w * h) : 0.0;
}

API int blobs(const uint8_t *g, int w, int h, int edge, int minside, int maxside, int *boxes, int most) {
    uint8_t *m = calloc((size_t)w * h, 1);
    int *stack = malloc(sizeof(int) * (size_t)w * h);
    if (!m || !stack) { free(m); free(stack); return 0; }
    for (int y = 1; y < h - 1; y++)                      /* edges, thickened by one pixel so a shape's outline joins up */
        for (int x = 1; x < w - 1; x++) {
            int gx = g[y * w + x + 1] - g[y * w + x - 1], gy = g[(y + 1) * w + x] - g[(y - 1) * w + x];
            if (gx < 0) gx = -gx;
            if (gy < 0) gy = -gy;
            if (gx + gy > edge) { m[y * w + x] = 1; m[y * w + x + 1] = 1; m[(y + 1) * w + x] = 1; }
        }
    int found = 0;
    for (int s = 0; s < w * h && found < most; s++) {
        if (m[s] != 1) continue;
        int top = 0, x0 = w, y0 = h, x1 = 0, y1 = 0, count = 0;
        stack[top++] = s; m[s] = 2;
        while (top) {
            int p = stack[--top], x = p % w, y = p / w; count++;
            if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
            int nb[4] = {p - 1, p + 1, p - w, p + w};
            for (int k = 0; k < 4; k++) {
                int q = nb[k];
                if (q < 0 || q >= w * h || (k == 0 && x == 0) || (k == 1 && x == w - 1)) continue;
                if (m[q] == 1) { m[q] = 2; stack[top++] = q; }
            }
        }
        int bw = x1 - x0 + 1, bh = y1 - y0 + 1;
        if (bw >= minside && bh >= minside && bw <= maxside && bh <= maxside && count * 6 >= bw * bh / 2) {
            boxes[found * 4] = x0; boxes[found * 4 + 1] = y0; boxes[found * 4 + 2] = x1 + 1; boxes[found * 4 + 3] = y1 + 1; found++;
        }
    }
    free(m); free(stack);
    return found;
}
