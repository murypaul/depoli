/* Outils d'analyse sur les codes d'écran en virgule flottante : 4 valeurs par pixel, R, V, B de 0 à 1, puis 1 dans
   l'image ou 0 sur le fond. */
#include <emmintrin.h>
#include "commun.h"

INLINE float borne(float x) { return x < 0 ? 0 : x > 1 ? 1 : x; }

/* (R, V, B, x) de 0 à 1 vers 0xffRRGGBB, les quatre voies à la fois (SSE2). */
INLINE uint32_t octets(__m128 v)
{
    v = _mm_min_ps(_mm_max_ps(v, _mm_setzero_ps()), _mm_set1_ps(1.f));
    v = _mm_add_ps(_mm_mul_ps(v, _mm_set1_ps(255.f)), _mm_set1_ps(.5f));
    __m128i i = _mm_cvttps_epi32(_mm_shuffle_ps(v, v, _MM_SHUFFLE(3, 0, 1, 2)));    /* B, V, R */
    i = _mm_packs_epi32(i, i);
    return 0xff000000u | (uint32_t)_mm_cvtsi128_si32(_mm_packus_epi16(i, i));
}

/* Couleurs décorrélées : m (3 lignes de 4) appliquée à un pixel ; hors de l'image, les codes restent nuls. */
INLINE void colorer(float *v, const float *m)
{
    const float r = v[0], g = v[1], b = v[2];
    for (int c = 0; c < 3; c++)
        v[c] = v[3] * borne(m[4 * c] * r + m[4 * c + 1] * g + m[4 * c + 2] * b + m[4 * c + 3]);
}

void depoli_colorer(float *p, long n, const float *m, int fils)
{
#pragma omp parallel for schedule(static) num_threads(fils)
    for (long i = 0; i < n; i++) colorer(p + 4 * i, m);
}

#define GAIN .18f     /* écart ajouté à un pixel : dose x GAIN x (Y - moyenne) / (écart type + SEUIL) */
#define SEUIL .04f    /* borne le gain dans les plages unies */

/* Sommes d'un voisinage, par colonne : effectif, luminances et carrés des luminances des pixels de l'image. */
typedef struct { uint32_t *n, *s; uint64_t *q; } Sommes;

INLINE void ajouter(Sommes c, const uint16_t *y, const uint8_t *dedans, long w)
{
    for (long x = 0; x < w; x++) {
        c.n[x] += dedans[x];
        c.s[x] += y[x];
        c.q[x] += (uint64_t)((uint32_t)y[x] * (uint32_t)y[x]);
    }
}

INLINE void retirer(Sommes c, const uint16_t *y, const uint8_t *dedans, long w)
{
    for (long x = 0; x < w; x++) {
        c.n[x] -= dedans[x];
        c.s[x] -= y[x];
        c.q[x] -= (uint64_t)((uint32_t)y[x] * (uint32_t)y[x]);
    }
}

/* Contraste local, sans pavés : chaque pixel est comparé à la moyenne et à l'écart type de son voisinage de
   (2r + 1)², compté sur les seuls pixels de l'image. Sommes entières : le résultat ne dépend pas de la fenêtre.
   p : (H, W), la fenêtre et sa marge r ; m, si non NULL, lui est d'abord appliquée. Le résultat de la fenêtre
   (H - 2r, W - 2r) va en 0xffRRGGBB dans d (fond hors de l'image), ou, si d est NULL, dans p. y et dedans : (H, W),
   à disposition. */
void depoli_contraste_local(float *p, long W, long H, long r, float dose, const float *m, uint16_t *y,
                            uint8_t *dedans, uint32_t *d, uint32_t fond, int fils)
{
    const long w = W - 2 * r, h = H - 2 * r, cote = 2 * r + 1;
#pragma omp parallel for schedule(static) num_threads(fils)
    for (long i = 0; i < W * H; i++) {
        float *v = p + 4 * i;
        if (m) colorer(v, m);
        dedans[i] = v[3] > 0;    /* hors de l'image, les trois codes sont nuls */
        y[i] = (uint16_t)(borne(.2126f * v[0] + .7152f * v[1] + .0722f * v[2]) * 65535.f + .5f);
    }
    const long pas = (h + fils - 1) / fils;    /* une bande par fil */
#pragma omp parallel for schedule(static) num_threads(fils)
    for (long haut = 0; haut < h; haut += pas) {
        uint32_t *u = calloc(4 * W, sizeof *u);    /* n et s par colonne, puis n et s par pixel de la ligne */
        uint64_t *q = calloc(2 * W, sizeof *q);
        if (u && q) {
            const Sommes c = {u, u + W, q};
            uint32_t *n = u + 2 * W, *s = u + 3 * W;
            uint64_t *carres = q + W;
            for (long j = haut; j < haut + 2 * r; j++) ajouter(c, y + j * W, dedans + j * W, W);
            for (long j = haut; j < h && j < haut + pas; j++) {
                ajouter(c, y + (j + 2 * r) * W, dedans + (j + 2 * r) * W, W);
                uint32_t tn = 0, ts = 0;
                uint64_t tq = 0;
                for (long x = 0; x < 2 * r; x++) { tn += c.n[x]; ts += c.s[x]; tq += c.q[x]; }
                for (long x = 0; x < w; x++) {
                    n[x] = tn += c.n[x + cote - 1];
                    s[x] = ts += c.s[x + cote - 1];
                    carres[x] = tq += c.q[x + cote - 1];
                    tn -= c.n[x]; ts -= c.s[x]; tq -= c.q[x];
                }
                float *ligne = p + 4 * ((j + r) * W + r);
                const uint16_t *centre = y + (j + r) * W + r;
                uint32_t *o = d ? d + j * w : 0;
                for (long x = 0; x < w; x++) {
                    float *v = ligne + 4 * x;
                    if (!(v[3] > 0)) {
                        if (o) o[x] = fond;
                        continue;
                    }
                    const float inverse = 1.f / (float)n[x], moyenne = (float)s[x] * inverse;
                    const float var = (float)((double)((uint64_t)n[x] * carres[x] - (uint64_t)s[x] * s[x]))
                        * inverse * inverse;
                    const float ecart = dose * GAIN * ((float)centre[x] - moyenne) / (sqrtf(var) + SEUIL * 65535.f);
                    if (o)
                        o[x] = octets(_mm_add_ps(_mm_loadu_ps(v), _mm_set1_ps(ecart)));
                    else
                        for (int k = 0; k < 3; k++) v[k] = borne(v[k] + ecart);
                }
                retirer(c, y + j * W, dedans + j * W, W);
            }
        }
        free(u);
        free(q);
    }
}

/* Codes flottants vers 0xffRRGGBB ; le fond reste le fond. Avec autre (différence de deux images) :
   |p - autre| x facteur, là où les deux ont une image.
   p et autre : (h, w) pixels, lignes espacées de pas et de pas_autre pixels. */
void depoli_quantifier(const float *p, const float *autre, float facteur, uint32_t *d, long w, long h, long pas,
                       long pas_autre, uint32_t fond, int fils)
{
    const __m128 f = _mm_set1_ps(facteur), signe = _mm_set1_ps(-0.f);
#pragma omp parallel for schedule(static) num_threads(fils)
    for (long y = 0; y < h; y++)
        for (long x = 0; x < w; x++) {
            const float *a = p + 4 * (y * pas + x);
            uint32_t *o = d + y * w + x;
            if (!autre) {
                *o = a[3] > 0 ? octets(_mm_loadu_ps(a)) : fond;
            } else {
                const float *b = autre + 4 * (y * pas_autre + x);
                const __m128 ecart = _mm_andnot_ps(signe, _mm_sub_ps(_mm_loadu_ps(a), _mm_loadu_ps(b)));
                *o = a[3] > 0 && b[3] > 0 ? octets(_mm_mul_ps(ecart, f)) : fond;
            }
        }
}
