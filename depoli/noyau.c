/* Single rendering chain: every screen pixel is computed from the decoded image.
   Neutral path: file code -> linear light (il, per channel) -> screen matrix (m) -> screen curve (ol).
   Adjusted path (struct Ton): area reduction, then negative (neg), grey and exposure (both folded
   into m), screen matrix, screen curve, contrast on the screen code (olc). Rotation and flips
   are only in the screen-to-image mapping a. The background is never adjusted.
   Built without -ffast-math and without fp contraction: the screen-to-image mapping
   must give the same result here and in Python. */
#include <stdint.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include <emmintrin.h>

#define ABI 4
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
    const uint8_t *ol;  /* 3 tables of 65536 entries, indexed by linear light (neutral) or its root (adjusted) */
    uint32_t fond;
    const float *fond_lin;
    const float *neg;   /* NULL, or negative of linear light, indexed by its root */
    const uint8_t *olc; /* NULL (neutral path), or screen curve then contrast */
    const float *kl;    /* NULL, or contrast as linear light to linear light, for translucent pixels */
} Vue;

/* table index from the square root: fine steps in the shadows, where screen curves are steep.
   Three channels at once (SSE2, baseline of x86-64): same IEEE operations as one by one. */
INLINE void racines(__m128 x, int *i)
{
    x = _mm_min_ps(_mm_max_ps(x, _mm_setzero_ps()), _mm_set1_ps(1.f));
    x = _mm_add_ps(_mm_mul_ps(_mm_sqrt_ps(x), _mm_set1_ps(65535.f)), _mm_set1_ps(.5f));
    _mm_storeu_si128((__m128i *)i, _mm_cvttps_epi32(x));
}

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

INLINE uint32_t sortie_ton(const Vue *u, float *v, const int alpha)
{
    float a = 1.f;
    if (alpha) {
        a = v[3];
        if (a <= 0) return u->fond;
        float r = 1.f / a;
        v[0] *= r; v[1] *= r; v[2] *= r;
    }
    if (u->neg) {
        int i[4];
        racines(_mm_setr_ps(v[0], v[1], v[2], 0), i);
        for (int c = 0; c < 3; c++) v[c] = u->neg[i[c]];
    }
    const float *m = u->m;    /* m v, one row per lane */
    __m128 x = _mm_mul_ps(_mm_setr_ps(m[0], m[3], m[6], 0), _mm_set1_ps(v[0]));
    x = _mm_add_ps(x, _mm_mul_ps(_mm_setr_ps(m[1], m[4], m[7], 0), _mm_set1_ps(v[1])));
    x = _mm_add_ps(x, _mm_mul_ps(_mm_setr_ps(m[2], m[5], m[8], 0), _mm_set1_ps(v[2])));
    const uint8_t *t = u->olc;
    if (alpha && a < .99999f) {   /* contrast the image, then lay it over the background */
        const __m128 zero = _mm_setzero_ps(), un = _mm_set1_ps(1.f);
        x = _mm_min_ps(_mm_max_ps(x, zero), un);
        if (u->kl) {
            int i[4];
            racines(x, i);
            x = _mm_setr_ps(u->kl[i[0]], u->kl[65536 + i[1]], u->kl[131072 + i[2]], 0);
        }
        const __m128 fond = _mm_setr_ps(u->fond_lin[0], u->fond_lin[1], u->fond_lin[2], 0);
        x = _mm_add_ps(_mm_mul_ps(_mm_set1_ps(a), x), _mm_mul_ps(_mm_set1_ps(1.f - a), fond));
        t = u->ol;
    }
    int i[4];
    racines(x, i);
    return 0xff000000u | (uint32_t)t[i[0]] << 16 | (uint32_t)t[65536 + i[1]] << 8 | t[131072 + i[2]];
}

/* Area footprint of one screen pixel along one image axis, when it spans at most three cells.
   Screen rotations are quarter turns: each image axis depends on one screen axis only. */
typedef struct {
    long i0;
    int n;              /* 0: the pixel centre is outside the image */
    float p[3];
} Axe;

static void axes(Axe *t, long n, double pas, double origine, double etendue)
{
    const double e = fabs(pas);
    for (long k = 0; k < n; k++) {
        double X = pas * (k + .5) + origine;
        t[k].n = 0;
        if (X < 0 || X >= etendue) continue;
        double x0 = X - e / 2, x1 = X + e / 2;
        if (x0 < 0) x0 = 0;
        if (x1 > etendue) x1 = etendue;
        t[k].i0 = (long)x0;
        for (long i = t[k].i0; i < x1 && t[k].n < 3; i++)
            t[k].p[t[k].n++] = (float)((i + 1 < x1 ? i + 1 : x1) - (i > x0 ? i : x0));
    }
}

/* same sums, in the same order, as the general path of ligne() */
INLINE void ligne_reduite(const Source *s, const Vue *u, uint32_t *o, long debut, long w, const Axe *colonnes,
                          const Axe *ligne_ecran, const int droit, const int t16, const int nc, const int ton)
{
    const int alpha = nc == 2 || nc == 4, nv = alpha ? 4 : 3;
    for (long x = debut; x < w; x++) {
        const Axe *h = droit ? colonnes + x : ligne_ecran;    /* along image columns */
        const Axe *b = droit ? ligne_ecran : colonnes + x;    /* along image rows */
        if (!h->n || !b->n) { o[x] = u->fond; continue; }
        float v[4], r[4] = {0, 0, 0, 0}, t = 0;
        for (int j = 0; j < b->n; j++) {
            const long rang = (b->i0 + j) * s->W + h->i0;
            for (int i = 0; i < h->n; i++) {
                float q = b->p[j] * h->p[i];
                lit(s, rang + i, t16, nc, v);
                for (int c = 0; c < nv; c++) r[c] += q * v[c];
                t += q;
            }
        }
        t = 1.f / t;
        for (int c = 0; c < nv; c++) v[c] = r[c] * t;
        o[x] = ton ? sortie_ton(u, v, alpha) : sortie(u, v, alpha);
    }
}

INLINE void ligne(const Source *s, const Vue *u, uint32_t *o, long y, long debut, long w,
                  const int t16, const int nc, const int ton)
{
    const double *a = u->a;
    const int alpha = nc == 2 || nc == 4;
    const double ex = fabs(a[0]) + fabs(a[1]), ey = fabs(a[3]) + fabs(a[4]);
    const long W = s->W;
    for (long x = debut; x < w; x++) {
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
        o[x] = ton ? sortie_ton(u, v, alpha) : sortie(u, v, alpha);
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
                  const float *m, const uint8_t *ol, uint32_t fond, const float *fond_lin,
                  const float *neg, const uint8_t *olc, const float *kl, int fils)
{
    const Source s = source(px, W, H, il, n, premul);
    const Vue u = {a, ew, eh, m, ol, fond, fond_lin, neg, olc, kl};
    /* After a quarter turn a screen row crosses the image rows: going tile by tile, the cache lines
       read for a row serve the next ones. */
    const long pave = a[0] == 0 ? 64 : w;
    const int droit = a[0] != 0;
    const double ex = fabs(a[0]) + fabs(a[1]), ey = fabs(a[3]) + fabs(a[4]);
    Axe *t = NULL;    /* one entry per screen column then per screen row */
    if ((ex > 1.0001 || ey > 1.0001) && ex <= 2.0001 && ey <= 2.0001 && (t = malloc((w + h) * sizeof *t))) {
        axes(t, w, droit ? a[0] : a[3], droit ? a[2] : a[5], droit ? ew : eh);
        axes(t + w, h, droit ? a[4] : a[1], droit ? a[5] : a[2], droit ? eh : ew);
    }
#pragma omp parallel for schedule(dynamic, 1) num_threads(fils)
    for (long haut = 0; haut < h; haut += 16)
        for (long x = 0; x < w; x += pave)
            for (long y = haut; y < h && y < haut + 16; y++) {
                uint32_t *o = d + w * y;
                const long fin = x + pave < w ? x + pave : w;
                if (t && olc) {
#define F(T, C) ligne_reduite(&s, &u, o, x, fin, t, t + w + y, droit, T, C, 1)
                    SELON_FORMAT(F)
#undef F
                } else if (t) {
#define F(T, C) ligne_reduite(&s, &u, o, x, fin, t, t + w + y, droit, T, C, 0)
                    SELON_FORMAT(F)
#undef F
                } else if (olc) {
#define F(T, C) ligne(&s, &u, o, y, x, fin, T, C, 1)
                    SELON_FORMAT(F)
#undef F
                } else {
#define F(T, C) ligne(&s, &u, o, y, x, fin, T, C, 0)
                    SELON_FORMAT(F)
#undef F
                }
            }
    free(t);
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

/* Clipping marks and histogram, from file values. Mark per pixel: 2 if a colour channel is at its
   maximum, else 1 if a colour channel is 0, else 0. hist: 3 x 256 counts. */
void depoli_analyse(const void *px, int t16, int nc, long W, long H, uint8_t *marques, long long *hist, int fils)
{
    const int couleurs = nc <= 2 ? 1 : 3;
    const unsigned maxi = t16 ? 65535 : 255, decalage = t16 ? 8 : 0;
    long long h[3 * 256] = {0};
#pragma omp parallel for schedule(static) num_threads(fils) reduction(+ : h[:768])
    for (long y = 0; y < H; y++)
        for (long x = 0; x < W; x++) {
            long i = y * W + x;
            uint8_t marque = 0;
            for (int c = 0; c < couleurs; c++) {
                unsigned v = t16 ? ((const uint16_t *)px)[i * nc + c] : ((const uint8_t *)px)[i * nc + c];
                h[256 * c + (v >> decalage)]++;
                if (v == maxi) marque = 2;
                else if (v == 0 && !marque) marque = 1;
            }
            marques[i] = marque;
        }
    memcpy(hist, h, sizeof h);
}

/* Next level of the marks: maximum of 2x2, so that a single pixel survives any reduction. */
void depoli_reduire(const uint8_t *s, long W, long H, uint8_t *d, int fils)
{
    long w = (W + 1) / 2, h = (H + 1) / 2;
#pragma omp parallel for schedule(static) num_threads(fils)
    for (long y = 0; y < h; y++) {
        const uint8_t *a = s + 2 * y * W, *b = 2 * y + 1 < H ? a + W : a;
        for (long x = 0; x < w; x++) {
            long X = 2 * x, X1 = X + 1 < W ? X + 1 : X;
            uint8_t m = a[X] > a[X1] ? a[X] : a[X1], n = b[X] > b[X1] ? b[X] : b[X1];
            d[y * w + x] = m > n ? m : n;
        }
    }
}

/* Cells [deb, fin) touched along one image axis by each of the n screen pixels of one screen axis. */
static void bornes(long n, double pas, double origine, double etendue, long cellules, long *deb, long *fin)
{
    const double e = fabs(pas);
    for (long k = 0; k < n; k++) {
        double X = pas * (k + .5) + origine;
        if (e <= 1.0001) {
            deb[k] = (long)X;
            fin[k] = X < 0 || X >= etendue ? deb[k] : deb[k] + 1;
        } else {
            double x0 = X - e / 2, x1 = X + e / 2;
            if (x0 < 0) x0 = 0;
            if (x1 > etendue) x1 = etendue;
            deb[k] = (long)x0;
            fin[k] = x0 < x1 ? (long)ceil(x1) : deb[k];
            if (fin[k] > cellules) fin[k] = cellules;
        }
    }
}

/* Paint the marks over a rendered window: maximum over every mark cell the screen pixel touches.
   Same mapping as depoli_rendu; couleurs[0] for mark 1, couleurs[1] for mark 2.
   a is diagonal or anti-diagonal (quarter turns), so the two axes are independent. */
void depoli_marquer(const uint8_t *marques, long W, long H, uint32_t *d, long w, long h, const double *a,
                    double ew, double eh, const uint32_t *couleurs, int fils)
{
    const int droit = a[0] != 0;    /* screen x runs along image columns */
    long *t = malloc(2 * (w + h) * sizeof *t);
    if (!t) return;
    long *x0 = t, *x1 = t + w, *y0 = t + 2 * w, *y1 = t + 2 * w + h;
    bornes(w, droit ? a[0] : a[3], droit ? a[2] : a[5], droit ? ew : eh, droit ? W : H, x0, x1);
    bornes(h, droit ? a[4] : a[1], droit ? a[5] : a[2], droit ? eh : ew, droit ? H : W, y0, y1);
    const long sx = droit ? 1 : W, sy = droit ? W : 1;
    /* reductions touch two or three cells per axis: a fixed 3 x 3 window, repeated cells and no branch,
       costs less than the loops */
    long plus = 0;
    for (long x = 0; x < w; x++) if (x1[x] - x0[x] > plus) plus = x1[x] - x0[x];
    for (long y = 0; y < h; y++) if (y1[y] - y0[y] > plus) plus = y1[y] - y0[y];
    const int fixe = plus == 3;
    const long pave = droit ? w : 64;    /* tiles after a quarter turn, as in depoli_rendu */
#pragma omp parallel for schedule(dynamic, 1) num_threads(fils)
    for (long haut = 0; haut < h; haut += 16)
    for (long gauche = 0; gauche < w; gauche += pave)
    for (long y = haut; y < h && y < haut + 16; y++) {
        if (y0[y] >= y1[y]) continue;
        const long j0 = y0[y] * sy, j1 = (y0[y] + 1 < y1[y] ? y0[y] + 1 : y0[y]) * sy, j2 = (y1[y] - 1) * sy;
        for (long x = gauche; x < w && x < gauche + pave; x++) {
            uint8_t m = 0;
            if (fixe) {
                if (x0[x] >= x1[x]) continue;
                const long i0 = x0[x] * sx, i1 = (x0[x] + 1 < x1[x] ? x0[x] + 1 : x0[x]) * sx, i2 = (x1[x] - 1) * sx;
#define M(i, j) m = marques[(i) + (j)] > m ? marques[(i) + (j)] : m;
                M(i0, j0) M(i1, j0) M(i2, j0) M(i0, j1) M(i1, j1) M(i2, j1) M(i0, j2) M(i1, j2) M(i2, j2)
#undef M
            } else {
                for (long j = y0[y]; j < y1[y]; j++)
                    for (long i = x0[x]; i < x1[x]; i++) {
                        uint8_t v = marques[i * sx + j * sy];
                        m = v > m ? v : m;
                    }
            }
            if (m) d[y * w + x] = couleurs[m - 1];
        }
    }
    free(t);
}

/* Saved copy: tones computed from file codes, written back in the file's own colour space, in double. */
INLINE double srgb_code(double v)    /* odd extension: out of gamut values survive the round trip */
{
    double a = fabs(v), c = a <= 0.0031308 ? 12.92 * a : 1.055 * pow(a, 1 / 2.4) - 0.055;
    return copysign(c, v);
}

INLINE double srgb_lin(double c)
{
    double a = fabs(c), v = a <= 0.04045 ? a / 12.92 : pow((a + 0.055) / 1.055, 2.4);
    return copysign(v, c);
}

INLINE double borne(double v) { return v > 0 ? v < 1 ? v : 1 : 0; }

INLINE void produit(const double *m, double *v)
{
    double a = v[0], b = v[1], c = v[2];
    for (int k = 0; k < 3; k++) v[k] = m[3 * k] * a + m[3 * k + 1] * b + m[3 * k + 2] * c;
}

/* il: 3 x ni, file code -> linear light (negative included). ol: 3 x no, root of linear light -> code 0..1.
   lum: NULL, or weights for grey. k: contrast factor on sRGB codes (1: none). vers, retour: linear file RGB
   to linear sRGB and back. assoc: colour premultiplied by alpha in the file codes. */
void depoli_copier(const void *src, int t16, int nc, int assoc, long n, const double *il, long ni,
                   const double *lum, double gain, double k, const double *vers, const double *retour,
                   const double *ol, long no, void *dst, int fils)
{
    const int couleurs = nc <= 2 ? 1 : 3, alpha = nc == 2 || nc == 4;
    const long maxi = t16 ? 65535 : 255;
#define LU(p) (t16 ? (long)((const uint16_t *)src)[p] : (long)((const uint8_t *)src)[p])
#define MIS(p, x) do { if (t16) ((uint16_t *)dst)[p] = (uint16_t)(x); else ((uint8_t *)dst)[p] = (uint8_t)(x); } while (0)
#pragma omp parallel for schedule(static) num_threads(fils)
    for (long i = 0; i < n; i++) {
        const long p = i * nc;
        const long a = alpha ? LU(p + nc - 1) : maxi;
        double v[3] = {0, 0, 0};
        if (alpha) MIS(p + nc - 1, a);
        if (assoc && !a) {    /* nothing to divide by: the pixel stays as it is */
            for (int c = 0; c < couleurs; c++) MIS(p + c, LU(p + c));
            continue;
        }
        for (int c = 0; c < couleurs; c++) {
            long code = LU(p + c);
            if (assoc) {
                code = (code * maxi + a / 2) / a;
                if (code > maxi) code = maxi;
            }
            v[c] = il[c * ni + code];
        }
        if (lum && couleurs == 3)
            v[0] = v[1] = v[2] = lum[0] * v[0] + lum[1] * v[1] + lum[2] * v[2];
        for (int c = 0; c < couleurs; c++) v[c] = borne(v[c] * gain);
        if (k != 1) {
            if (couleurs == 3) produit(vers, v);
            for (int c = 0; c < couleurs; c++) {
                double code = srgb_code(v[c]), bas = code < 0 ? code : 0, haut = code > 1 ? code : 1;
                double x = .5 + k * (code - .5);
                v[c] = srgb_lin(x < bas ? bas : x > haut ? haut : x);
            }
            if (couleurs == 3) produit(retour, v);
        }
        for (int c = 0; c < couleurs; c++) {
            const double *table = ol + c * no;
            double r = sqrt(borne(v[c])) * (no - 1);
            long j = (long)r;
            if (j > no - 2) j = no - 2;
            double code = (table[j] + (r - j) * (table[j + 1] - table[j])) * maxi;
            long sortie_ = (long)(code + .5);
            if (assoc) sortie_ = (sortie_ * a + maxi / 2) / maxi;
            MIS(p + c, sortie_);
        }
    }
#undef LU
#undef MIS
}

/* ---- RTI: coefficient planes (n, H, W), 8 bits, rows from top to bottom ---- */

/* Spread n interleaved components over planes: component i of pixel k goes to dst[vers[i] * plan + k]. */
void depoli_repartir(const uint8_t *src, long pixels, int n, const int *vers, uint8_t *dst, long plan, int fils)
{
#pragma omp parallel for schedule(static) num_threads(fils)
    for (int i = 0; i < n; i++) {
        uint8_t *d = dst + vers[i] * plan;
        for (long k = 0; k < pixels; k++) d[k] = src[k * n + i];
    }
}

/* Next coefficient level: rounded mean of 2x2 bytes, last row and column repeated. */
void depoli_reduire_plans(const uint8_t *src, int n, long W, long H, uint8_t *dst, int fils)
{
    const long w = (W + 1) / 2, h = (H + 1) / 2;
#pragma omp parallel for schedule(static) collapse(2) num_threads(fils)
    for (int i = 0; i < n; i++)
        for (long y = 0; y < h; y++) {
            const uint8_t *a = src + i * W * H + 2 * y * W, *b = 2 * y + 1 < H ? a + W : a;
            uint8_t *d = dst + i * w * h + y * w;
            for (long x = 0; x < W / 2; x++)
                d[x] = (uint8_t)((a[2 * x] + a[2 * x + 1] + b[2 * x] + b[2 * x + 1] + 2) >> 2);
            if (W & 1) d[w - 1] = (uint8_t)((a[W - 1] + b[W - 1] + 1) >> 1);
        }
}

#define BLOC 256
enum { NATUREL, RELIEF, REFLETS };

typedef struct {
    int n;                /* planes */
    const float *g, *c0;  /* 3 x n gains and 3 constants: the three accumulators are linear in the bytes */
    const float *m;       /* NULL, or 3x3 from the accumulators to RGB (YCC) */
    const int *base;      /* NULL, or the three planes of the colour that accumulator 0 multiplies (LRGB) */
    const float *k, *k0;  /* 3 x n and 3: the normal, before normalising, linear in the bytes */
    int mode;
    float force;
    const float *demi;    /* half vector between the light and the eye */
} Lampe;

INLINE void somme(float *restrict a, const float *g, float c, int n, const uint8_t *px, long plan, int w)
{
    for (int x = 0; x < w; x++) a[x] = c;
    for (int i = 0; i < n; i++) {
        const float q = g[i];
        const uint8_t *restrict p = px + i * plan;
        if (q == 0) continue;
        for (int x = 0; x < w; x++) a[x] += q * (float)p[x];
    }
}

INLINE uint8_t code8(float v)
{
    v = v > 0 ? v : 0;
    v = v < 1 ? v : 1;
    return (uint8_t)(int)(v * 255.f + .5f);
}

__attribute__((target_clones("avx2", "default")))
static void eclairer_bloc(const Lampe *l, const uint8_t *px, long plan, int w, uint8_t *restrict o)
{
    float v[3][BLOC], q[3][BLOC];
    if (l->mode != RELIEF) {
        for (int j = 0; j < (l->base ? 1 : 3); j++)
            somme(v[j], l->g + j * l->n, l->c0[j], l->n, px, plan, w);
        if (l->base) {
            const uint8_t *restrict r = px + l->base[0] * plan, *restrict g = px + l->base[1] * plan,
                                   *restrict b = px + l->base[2] * plan;
            for (int x = 0; x < w; x++) {
                const float L = v[0][x] * (1.f / 255.f);
                v[0][x] = L * (float)r[x];
                v[1][x] = L * (float)g[x];
                v[2][x] = L * (float)b[x];
            }
        } else if (l->m) {
            const float *m = l->m;
            for (int x = 0; x < w; x++) {
                const float a = v[0][x], b = v[1][x], c = v[2][x];
                v[0][x] = m[0] * a + m[1] * b + m[2] * c;
                v[1][x] = m[3] * a + m[4] * b + m[5] * c;
                v[2][x] = m[6] * a + m[7] * b + m[8] * c;
            }
        }
    }
    if (l->mode != NATUREL) {
        for (int j = 0; j < 3; j++)
            somme(q[j], l->k + j * l->n, l->k0[j], l->n, px, plan, w);
        for (int x = 0; x < w; x++) {
            const float a = q[0][x], b = q[1][x], c = q[2][x], s = a * a + b * b + c * c;
            const float r = 1.f / sqrtf(s > 1e-12f ? s : 1.f);
            q[0][x] = a * r;
            q[1][x] = b * r;
            q[2][x] = s > 1e-12f ? c * r : 1.f;
        }
    }
    if (l->mode == RELIEF) {
        for (int c = 0; c < 3; c++)
            for (int x = 0; x < w; x++) v[c][x] = .5f * q[c][x] + .5f;
    } else if (l->mode == REFLETS) {
        const float *h = l->demi, f = l->force;
        for (int x = 0; x < w; x++) {
            float s = q[0][x] * h[0] + q[1][x] * h[1] + q[2][x] * h[2];
            s = s > 0 ? s : 0;
            s *= s; s *= s; s *= s; s *= s;    /* power 16 */
            for (int c = 0; c < 3; c++) {
                float u = v[c][x] > 0 ? v[c][x] : 0;
                u = u < 1 ? u : 1;
                v[c][x] = (1.f - f) * u + f * s;
            }
        }
    }
    for (int x = 0; x < w; x++) {
        o[3 * x] = code8(v[0][x]);
        o[3 * x + 1] = code8(v[1][x]);
        o[3 * x + 2] = code8(v[2][x]);
    }
}

/* Lit codes of the zone (x0, y0, w, h) of a plane stack of width W and height H, into dst (h, w, 3). */
void depoli_eclairer(const uint8_t *px, int n, long W, long H, long x0, long y0, long w, long h,
                     const float *g, const float *c0, const float *m, const int *base,
                     const float *k, const float *k0, int mode, float force, const float *demi,
                     uint8_t *dst, int fils)
{
    const Lampe l = {n, g, c0, m, base, k, k0, mode, force, demi};
#pragma omp parallel for schedule(dynamic, 8) num_threads(fils)
    for (long y = 0; y < h; y++)
        for (long x = 0; x < w; x += BLOC)
            eclairer_bloc(&l, px + (y0 + y) * W + x0 + x, W * H, (int)(w - x < BLOC ? w - x : BLOC),
                          dst + 3 * (y * w + x));
}
