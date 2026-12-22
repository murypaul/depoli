/* RTI : plans de coefficients (n, H, W) sur 8 bits, lignes de haut en bas. */
#include <math.h>
#include <stdint.h>

#define INLINE static inline __attribute__((always_inline))

/* Répartit n composantes entrelacées dans des plans : la composante i du pixel k va en dst[vers[i] * plan + k]. */
void depoli_repartir(const uint8_t *src, long pixels, int n, const int *vers, uint8_t *dst, long plan, int fils)
{
#pragma omp parallel for schedule(static) num_threads(fils)
    for (int i = 0; i < n; i++) {
        uint8_t *d = dst + vers[i] * plan;
        for (long k = 0; k < pixels; k++) d[k] = src[k * n + i];
    }
}

/* Niveau de coefficients suivant : moyenne 2x2 arrondie des octets, dernières ligne et colonne répétées. */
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
    int n;                /* nombre de plans */
    const float *g, *c0;  /* 3 x n gains et 3 constantes : les trois accumulateurs sont linéaires dans les octets */
    const float *m;       /* NULL, ou 3x3 des accumulateurs vers RVB (YCC) */
    const int *base;      /* NULL, ou les trois plans de la couleur que multiplie l'accumulateur 0 (LRGB) */
    const float *k, *k0;  /* 3 x n et 3 : la normale avant normalisation, linéaire dans les octets */
    int mode;
    float force;
    const float *demi;    /* demi-direction entre la lumière et l'œil */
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
            s *= s; s *= s; s *= s; s *= s;    /* puissance 16 */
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

/* Codes éclairés de la zone (x0, y0, w, h) d'une pile de plans de largeur W et hauteur H, dans dst (h, w, 3). */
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
