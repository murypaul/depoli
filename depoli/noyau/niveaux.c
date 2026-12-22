/* Niveaux de pyramide, marques d'écrêtage et histogramme. */
#include "commun.h"

/* Niveau de pyramide suivant : moyenne 2x2 en lumière linéaire, couleur multipliée par l'alpha.
   La couleur est rangée en racine carrée de la lumière, pour garder la précision des ombres ; l'alpha tel quel. */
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

/* Marques d'écrêtage et histogramme, sur les valeurs du fichier. Marque par pixel : 2 si un canal de couleur est
   au maximum, sinon 1 si un canal de couleur est à 0, sinon 0. hist : 3 x 256 effectifs. */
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

/* Niveau suivant des marques : maximum 2x2, pour qu'un seul pixel survive à toute réduction. */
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
