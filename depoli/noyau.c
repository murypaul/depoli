/* Single rendering chain: every screen pixel is computed from the decoded image.
   Values: file code -> linear light (il, per channel) -> screen matrix (m) -> screen curve (ol).
   Exposure, contrast, negative and grey (lot 2) only change a, il, m and ol.
   Built without -ffast-math and without fp contraction: the screen-to-image mapping
   must give the same result here and in Python. */
#include <stdint.h>
#include <math.h>
#include <string.h>

#define ABI 1
#define INLINE static inline __attribute__((always_inline))

int depoli_abi(void) { return ABI; }

typedef struct {
    const void *px;
    long W, H;
    const float *il[3];
    int premul;         /* colour already multiplied by alpha */
} Source;

/* linear, alpha-premultiplied sample at pixel index i */
INLINE void lit(const Source *s, long i, const int t16, const int nc, float *v)
{
    long p = i * nc;
#define S(k) (t16 ? (long)((const uint16_t *)s->px)[p + (k)] : (long)((const uint8_t *)s->px)[p + (k)])
    if (nc <= 2) {
        long g = S(0);
        v[0] = s->il[0][g]; v[1] = s->il[1][g]; v[2] = s->il[2][g];
    } else {
        v[0] = s->il[0][S(0)]; v[1] = s->il[1][S(1)]; v[2] = s->il[2][S(2)];
    }
    if (nc == 2 || nc == 4) {
        v[3] = (float)S(nc - 1) * (t16 ? 1.f / 65535.f : 1.f / 255.f);
        if (!s->premul) { v[0] *= v[3]; v[1] *= v[3]; v[2] *= v[3]; }
    } else
        v[3] = 1.f;
#undef S
}

/* il holds 3 tables of n entries; identical channels share one, to spare the cache */
static Source source(const void *px, long W, long H, const float *il, long n, int premul)
{
    Source s = {px, W, H, {il, il + n, il + 2 * n}, premul};
    for (int c = 1; c < 3; c++)
        if (!memcmp(il, il + c * n, n * sizeof *il)) s.il[c] = il;
    return s;
}

typedef struct {
    const double *a;    /* screen -> source pixels: X = a0 x + a1 y + a2, Y = a3 x + a4 y + a5 */
    double ew, eh;      /* image extent in source pixels */
    const float *m;     /* 3x3 */
    const uint8_t *ol;  /* 3 tables of 65536 entries */
    uint32_t fond;
    const float *fond_lin;
} Vue;

INLINE uint32_t sortie(const Vue *u, const float *v, const int alpha)
{
    uint32_t px = 0xff000000u;
    for (int c = 0; c < 3; c++) {
        const float *m = u->m + 3 * c;
        float x = m[0] * v[0] + m[1] * v[1] + m[2] * v[2];
        if (alpha) x += (1.f - v[3]) * u->fond_lin[c];
        x = x < 0 ? 0 : x > 1 ? 1 : x;
        px |= (uint32_t)u->ol[65536 * c + (int)(x * 65535.f + .5f)] << (16 - 8 * c);
    }
    return px;
}

INLINE void ligne(const Source *s, const Vue *u, uint32_t *o, long y, long w,
                  const int t16, const int nc)
{
    const double *a = u->a;
    const int alpha = nc == 2 || nc == 4;
    const double ex = fabs(a[0]) + fabs(a[1]), ey = fabs(a[3]) + fabs(a[4]);
    const long W = s->W;
    for (long x = 0; x < w; x++) {
        double X = a[0] * (x + .5) + a[1] * (y + .5) + a[2];
        double Y = a[3] * (x + .5) + a[4] * (y + .5) + a[5];
        float v[4];
        if (X < 0 || Y < 0 || X >= u->ew || Y >= u->eh) { o[x] = u->fond; continue; }
        if (ex <= 1.0001 && ey <= 1.0001) {
            lit(s, (long)Y * W + (long)X, t16, nc, v);
        } else {
            double x0 = X - ex / 2, x1 = X + ex / 2, y0 = Y - ey / 2, y1 = Y + ey / 2;
            if (x0 < 0) x0 = 0;
            if (y0 < 0) y0 = 0;
            if (x1 > u->ew) x1 = u->ew;
            if (y1 > u->eh) y1 = u->eh;
            const int nv = alpha ? 4 : 3;
            const long i0 = (long)x0, j0 = (long)y0;
            float r[4] = {0, 0, 0, 0}, t = 0;
            for (long j = j0; j < y1; j++) {
                float wy = (float)((j + 1 < y1 ? j + 1 : y1) - (j > y0 ? j : y0));
                for (long i = i0; i < x1; i++) {
                    float q = wy * (float)((i + 1 < x1 ? i + 1 : x1) - (i > x0 ? i : x0));
                    lit(s, j * W + i, t16, nc, v);
                    for (int c = 0; c < nv; c++) r[c] += q * v[c];
                    t += q;
                }
            }
            t = 1.f / t;
            for (int c = 0; c < nv; c++) v[c] = r[c] * t;
        }
        o[x] = sortie(u, v, alpha);
    }
}

#define SELON_FORMAT(F)                          \
    switch ((t16 ? 4 : 0) + nc - 1) {            \
    case 0: F(0, 1); break;                      \
    case 1: F(0, 2); break;                      \
    case 2: F(0, 3); break;                      \
    case 3: F(0, 4); break;                      \
    case 4: F(1, 1); break;                      \
    case 5: F(1, 2); break;                      \
    case 6: F(1, 3); break;                      \
    default: F(1, 4); break;                     \
    }

void depoli_rendu(const void *px, int t16, int nc, int premul, long W, long H, const float *il, long n,
                  uint32_t *d, long w, long h, const double *a, double ew, double eh,
                  const float *m, const uint8_t *ol, uint32_t fond, const float *fond_lin, int fils)
{
    const Source s = source(px, W, H, il, n, premul);
    const Vue u = {a, ew, eh, m, ol, fond, fond_lin};
#pragma omp parallel for schedule(dynamic, 16) num_threads(fils)
    for (long y = 0; y < h; y++) {
        uint32_t *o = d + w * y;
#define F(T, C) ligne(&s, &u, o, y, w, T, C)
        SELON_FORMAT(F)
#undef F
    }
}

/* Next pyramid level: mean of 2x2 in linear light, colour premultiplied by alpha.
   Colour is stored as sqrt(linear) to keep shadow precision, alpha as is. */
INLINE void moitie_ligne(const Source *s, uint16_t *d, long y, long w, const int t16, const int nc)
{
    const int alpha = nc == 2 || nc == 4, couleurs = nc <= 2 ? 1 : 3;
    long Y = 2 * y, Y1 = Y + 1 < s->H ? Y + 1 : Y;
    for (long x = 0; x < w; x++) {
        long X = 2 * x, X1 = X + 1 < s->W ? X + 1 : X;
        float v[4][4];
        lit(s, Y * s->W + X, t16, nc, v[0]);
        lit(s, Y * s->W + X1, t16, nc, v[1]);
        lit(s, Y1 * s->W + X, t16, nc, v[2]);
        lit(s, Y1 * s->W + X1, t16, nc, v[3]);
        uint16_t *o = d + (y * w + x) * nc;
        for (int c = 0; c < couleurs; c++) {
            float m = (v[0][c] + v[1][c] + v[2][c] + v[3][c]) * .25f;
            m = m < 0 ? 0 : m > 1 ? 1 : m;
            o[c] = (uint16_t)(sqrtf(m) * 65535.f + .5f);
        }
        if (alpha)
            o[nc - 1] = (uint16_t)((v[0][3] + v[1][3] + v[2][3] + v[3][3]) * .25f * 65535.f + .5f);
    }
}

void depoli_moitie(const void *px, int t16, int nc, int premul, long W, long H, const float *il, long n,
                   uint16_t *d, int fils)
{
    const Source s = source(px, W, H, il, n, premul);
    long w = (W + 1) / 2, h = (H + 1) / 2;
#pragma omp parallel for schedule(static) num_threads(fils)
    for (long y = 0; y < h; y++) {
#define F(T, C) moitie_ligne(&s, d, y, w, T, C)
        SELON_FORMAT(F)
#undef F
    }
}
