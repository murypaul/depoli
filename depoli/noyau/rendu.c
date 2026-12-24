/* Une seule chaîne de rendu : chaque pixel d'écran est calculé depuis l'image décodée.
   Chemin neutre : code du fichier -> lumière linéaire (il, par canal) -> matrice écran (m) -> courbe d'écran (ol).
   Chemin réglé : réduction de surface, puis négatif (neg), gris et exposition (tous deux repliés dans m), matrice
   écran, courbe d'écran, contraste sur le code d'écran (olc). Rotation et retournements ne sont que dans le
   passage écran -> image a. Le fond n'est jamais réglé.
   Chemin flottant (outils d'analyse) : le chemin réglé, mais les codes d'écran sortent en 4 flottants par pixel
   (R, V, B, puis 1 dans l'image ou 0 sur le fond), pris dans olf au lieu de ol. */
#include <emmintrin.h>
#include "commun.h"

#define ABI 8

int depoli_abi(void) { return ABI; }

typedef struct {
    const double *a;    /* écran -> pixels de la source : X = a0 x + a1 y + a2, Y = a3 x + a4 y + a5 */
    double ew, eh;      /* étendue de l'image, en pixels de la source */
    const float *m;     /* 3x3 */
    const uint8_t *ol;  /* 3 tables de 65536 entrées : lumière linéaire (neutre) ou sa racine (réglé) */
    uint32_t fond;
    const float *fond_lin;
    const float *neg;   /* NULL, ou négatif de la lumière linéaire, indexé par sa racine */
    const uint8_t *olc; /* NULL (chemin neutre), ou courbe d'écran puis contraste */
    const float *kl;    /* NULL, ou contraste de lumière à lumière, pour les pixels translucides */
    const float *olf, *olfc;    /* chemin flottant : ol et olc en codes flottants */
} Vue;

/* indice de table par la racine carrée : pas fins dans les ombres, où les courbes d'écran sont raides.
   Trois canaux à la fois (SSE2, présent sur tout x86-64) : mêmes opérations IEEE qu'un à un. */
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

/* Chemin réglé : indices des trois tables de sortie. Rend 0 si le pixel est transparent, 2 s'il est composé sur
   le fond (courbe d'écran sans contraste), 1 sinon. */
INLINE int ton_indices(const Vue *u, float *v, const int alpha, int *i)
{
    float a = 1.f;
    if (alpha) {
        a = v[3];
        if (a <= 0) return 0;
        float r = 1.f / a;
        v[0] *= r; v[1] *= r; v[2] *= r;
    }
    if (u->neg) {
        int j[4];
        racines(_mm_setr_ps(v[0], v[1], v[2], 0), j);
        for (int c = 0; c < 3; c++) v[c] = u->neg[j[c]];
    }
    const float *m = u->m;    /* m v, une ligne par voie */
    __m128 x = _mm_mul_ps(_mm_setr_ps(m[0], m[3], m[6], 0), _mm_set1_ps(v[0]));
    x = _mm_add_ps(x, _mm_mul_ps(_mm_setr_ps(m[1], m[4], m[7], 0), _mm_set1_ps(v[1])));
    x = _mm_add_ps(x, _mm_mul_ps(_mm_setr_ps(m[2], m[5], m[8], 0), _mm_set1_ps(v[2])));
    int etat = 1;
    if (alpha && a < .99999f) {   /* contraste sur l'image, puis pose sur le fond */
        const __m128 zero = _mm_setzero_ps(), un = _mm_set1_ps(1.f);
        x = _mm_min_ps(_mm_max_ps(x, zero), un);
        if (u->kl) {
            int j[4];
            racines(x, j);
            x = _mm_setr_ps(u->kl[j[0]], u->kl[65536 + j[1]], u->kl[131072 + j[2]], 0);
        }
        const __m128 fond = _mm_setr_ps(u->fond_lin[0], u->fond_lin[1], u->fond_lin[2], 0);
        x = _mm_add_ps(_mm_mul_ps(_mm_set1_ps(a), x), _mm_mul_ps(_mm_set1_ps(1.f - a), fond));
        etat = 2;
    }
    racines(x, i);
    return etat;
}

INLINE uint32_t sortie_ton(const Vue *u, float *v, const int alpha)
{
    int i[4];
    const int etat = ton_indices(u, v, alpha, i);
    if (!etat) return u->fond;
    const uint8_t *t = etat == 2 ? u->ol : u->olc;
    return 0xff000000u | (uint32_t)t[i[0]] << 16 | (uint32_t)t[65536 + i[1]] << 8 | t[131072 + i[2]];
}

/* Pose un pixel dans la ligne o. ton : 0 neutre, 1 réglé, 2 flottant. v NULL : le fond. */
INLINE void poser(const Vue *u, uint32_t *o, long x, float *v, const int alpha, const int ton)
{
    if (ton < 2) {
        o[x] = !v ? u->fond : ton ? sortie_ton(u, v, alpha) : sortie(u, v, alpha);
        return;
    }
    float *d = (float *)o + 4 * x;
    int i[4];
    const int etat = v ? ton_indices(u, v, alpha, i) : 0;
    if (!etat) { d[0] = d[1] = d[2] = d[3] = 0; return; }
    const float *t = etat == 2 ? u->olf : u->olfc;
    d[0] = t[i[0]]; d[1] = t[65536 + i[1]]; d[2] = t[131072 + i[2]]; d[3] = 1;
}

/* Vrai du 1:1 à l'agrandissement, rotation fine comprise : un pixel d'écran prend un pixel de l'image, sans
   moyenne. */
static int au_point(const double *a) { return hypot(a[0], a[3]) <= 1.0001 && hypot(a[1], a[4]) <= 1.0001; }

/* Empreinte d'un pixel d'écran le long d'un axe de l'image, quand elle couvre trois cases au plus.
   Sous les quarts de tour seulement : chaque axe de l'image dépend alors d'un seul axe de l'écran. Sous une
   rotation fine, ligne() prend pour empreinte la boîte englobante du pixel. */
typedef struct {
    long i0;
    int n;              /* 0 : le centre du pixel est hors de l'image */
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

/* mêmes sommes, dans le même ordre, que le chemin général de ligne() */
INLINE void ligne_reduite(const Source *s, const Vue *u, uint32_t *o, long debut, long w, const Axe *colonnes,
                          const Axe *ligne_ecran, const int droit, const int t16, const int nc, const int ton)
{
    const int alpha = nc == 2 || nc == 4, nv = alpha ? 4 : 3;
    for (long x = debut; x < w; x++) {
        const Axe *h = droit ? colonnes + x : ligne_ecran;    /* le long des colonnes de l'image */
        const Axe *b = droit ? ligne_ecran : colonnes + x;    /* le long des lignes de l'image */
        if (!h->n || !b->n) { poser(u, o, x, NULL, alpha, ton); continue; }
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
        poser(u, o, x, v, alpha, ton);
    }
}

INLINE void ligne(const Source *s, const Vue *u, uint32_t *o, long y, long debut, long w,
                  const int t16, const int nc, const int ton)
{
    const double *a = u->a;
    const int alpha = nc == 2 || nc == 4;
    const double ex = fabs(a[0]) + fabs(a[1]), ey = fabs(a[3]) + fabs(a[4]);
    const long W = s->W;
    const int point = au_point(a);
    for (long x = debut; x < w; x++) {
        double X = a[0] * (x + .5) + a[1] * (y + .5) + a[2];
        double Y = a[3] * (x + .5) + a[4] * (y + .5) + a[5];
        float v[4];
        if (X < 0 || Y < 0 || X >= u->ew || Y >= u->eh) { poser(u, o, x, NULL, alpha, ton); continue; }
        if (point) {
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
        poser(u, o, x, v, alpha, ton);
    }
}

/* Les mêmes boucles en sortie flottante, dans leur propre fonction : le code du chemin ordinaire ne change pas. */
static __attribute__((noinline)) void rendu_flottant(const Source *s, const Vue *u, uint32_t *d, long w, long h,
                                                     const Axe *t, const int droit, const long pave, int t16, int nc,
                                                     int fils)
{
#pragma omp parallel for schedule(dynamic, 1) num_threads(fils)
    for (long haut = 0; haut < h; haut += 16)
        for (long x = 0; x < w; x += pave)
            for (long y = haut; y < h && y < haut + 16; y++) {
                uint32_t *o = d + 4 * w * y;
                const long fin = x + pave < w ? x + pave : w;
                if (t) {
#define F(T, C) ligne_reduite(s, u, o, x, fin, t, t + w + y, droit, T, C, 2)
                    SELON_FORMAT(F)
#undef F
                } else {
#define F(T, C) ligne(s, u, o, y, x, fin, T, C, 2)
                    SELON_FORMAT(F)
#undef F
                }
            }
}

void depoli_rendu(const void *px, int t16, int nc, int premul, long W, long H, const float *il, long n,
                  uint32_t *d, long w, long h, const double *a, double ew, double eh,
                  const float *m, const uint8_t *ol, uint32_t fond, const float *fond_lin,
                  const float *neg, const uint8_t *olc, const float *kl, const float *olf, const float *olfc,
                  int fils)
{
    const Source s = source(px, W, H, il, n, premul);
    const Vue u = {a, ew, eh, m, ol, fond, fond_lin, neg, olc, kl, olf, olfc};
    /* Après un quart de tour, une ligne d'écran traverse les lignes de l'image : par pavés, les lignes de cache
       lues pour une ligne servent aux suivantes. */
    const long pave = a[1] != 0 ? 64 : w;
    const int droit = a[0] != 0;
    const int quarts = (a[1] == 0 && a[3] == 0) || (a[0] == 0 && a[4] == 0);
    const double ex = fabs(a[0]) + fabs(a[1]), ey = fabs(a[3]) + fabs(a[4]);
    Axe *t = NULL;    /* une entrée par colonne d'écran, puis par ligne d'écran */
    if (quarts && (ex > 1.0001 || ey > 1.0001) && ex <= 2.0001 && ey <= 2.0001 && (t = malloc((w + h) * sizeof *t))) {
        axes(t, w, droit ? a[0] : a[3], droit ? a[2] : a[5], droit ? ew : eh);
        axes(t + w, h, droit ? a[4] : a[1], droit ? a[5] : a[2], droit ? eh : ew);
    }
    if (olf) {
        rendu_flottant(&s, &u, d, w, h, t, droit, pave, t16, nc, fils);
        free(t);
        return;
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

/* Cases [deb, fin) touchées, le long d'un axe de l'image, par chacun des n pixels d'un axe de l'écran. */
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

/* Les marques sous une rotation fine : les deux axes de l'écran se mêlent, chaque pixel prend le maximum des cases
   de sa boîte englobante. Même condition « dans l'image » que ligne(). */
static __attribute__((noinline)) void marquer_tourne(const uint8_t *marques, long W, long H, uint32_t *d, long w,
                                                     long h, const double *a, double ew, double eh,
                                                     const uint32_t *couleurs, int fils)
{
    const double ex = fabs(a[0]) + fabs(a[1]), ey = fabs(a[3]) + fabs(a[4]);
    const int point = au_point(a);
#pragma omp parallel for schedule(dynamic, 16) num_threads(fils)
    for (long y = 0; y < h; y++)
        for (long x = 0; x < w; x++) {
            const double X = a[0] * (x + .5) + a[1] * (y + .5) + a[2];
            const double Y = a[3] * (x + .5) + a[4] * (y + .5) + a[5];
            if (X < 0 || Y < 0 || X >= ew || Y >= eh) continue;
            long i0 = (long)X, j0 = (long)Y, i1 = i0 + 1, j1 = j0 + 1;
            if (!point) {
                i0 = (long)(X - ex / 2 > 0 ? X - ex / 2 : 0);
                j0 = (long)(Y - ey / 2 > 0 ? Y - ey / 2 : 0);
                i1 = (long)ceil(X + ex / 2 < ew ? X + ex / 2 : ew);
                j1 = (long)ceil(Y + ey / 2 < eh ? Y + ey / 2 : eh);
            }
            if (i1 > W) i1 = W;
            if (j1 > H) j1 = H;
            uint8_t m = 0;
            for (long j = j0; j < j1; j++)
                for (long i = i0; i < i1; i++)
                    m = marques[j * W + i] > m ? marques[j * W + i] : m;
            if (m) d[y * w + x] = couleurs[m - 1];
        }
}

/* Peint les marques sur une fenêtre rendue : maximum de toutes les cases que touche le pixel d'écran.
   Même passage écran -> image que depoli_rendu ; couleurs[0] pour la marque 1, couleurs[1] pour la marque 2.
   Quand a est diagonale ou antidiagonale (quarts de tour), les deux axes sont indépendants. */
void depoli_marquer(const uint8_t *marques, long W, long H, uint32_t *d, long w, long h, const double *a,
                    double ew, double eh, const uint32_t *couleurs, int fils)
{
    if (!((a[1] == 0 && a[3] == 0) || (a[0] == 0 && a[4] == 0))) {
        marquer_tourne(marques, W, H, d, w, h, a, ew, eh, couleurs, fils);
        return;
    }
    const int droit = a[0] != 0;    /* x à l'écran suit les colonnes de l'image */
    long *t = malloc(2 * (w + h) * sizeof *t);
    if (!t) return;
    long *x0 = t, *x1 = t + w, *y0 = t + 2 * w, *y1 = t + 2 * w + h;
    bornes(w, droit ? a[0] : a[3], droit ? a[2] : a[5], droit ? ew : eh, droit ? W : H, x0, x1);
    bornes(h, droit ? a[4] : a[1], droit ? a[5] : a[2], droit ? eh : ew, droit ? H : W, y0, y1);
    const long sx = droit ? 1 : W, sy = droit ? W : 1;
    /* une réduction touche deux ou trois cases par axe : une fenêtre fixe de 3 x 3, cases répétées et sans
       branchement, coûte moins que les boucles */
    long plus = 0;
    for (long x = 0; x < w; x++) if (x1[x] - x0[x] > plus) plus = x1[x] - x0[x];
    for (long y = 0; y < h; y++) if (y1[y] - y0[y] > plus) plus = y1[y] - y0[y];
    const int fixe = plus == 3;
    const long pave = droit ? w : 64;    /* par pavés après un quart de tour, comme depoli_rendu */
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

/* Rendu à demi-définition vers la fenêtre : le pixel (x, y) de d, dans la boîte [x0, y0, x1, y1) de l'image, prend
   la case ((x + dx) / 2, (y + dy) / 2) de s, ramenée dans les cases [i0, j0, i1, j1) dont le centre est dans
   l'image ; hors de la boîte, le fond. */
void depoli_doubler(const uint32_t *s, long sw, uint32_t *d, long w, long h, long dx, long dy, const long *boite,
                    const long *cases, uint32_t fond, int fils)
{
#define BORNE(v, bas, haut) ((v) < (bas) ? (bas) : (v) > (haut) ? (haut) : (v))
#pragma omp parallel for schedule(static) num_threads(fils)
    for (long y = 0; y < h; y++) {
        uint32_t *o = d + y * w;
        const int dedans = y >= boite[1] && y < boite[3];
        const long g = dedans ? BORNE(boite[0], 0, w) : w, e = dedans ? BORNE(boite[2], g, w) : w;
        const uint32_t *l = s + BORNE((y + dy) / 2, cases[1], cases[3] - 1) * sw;
        for (long x = 0; x < g; x++) o[x] = fond;
        for (long x = g; x < e; x++) o[x] = l[BORNE((x + dx) / 2, cases[0], cases[2] - 1)];
        for (long x = e; x < w; x++) o[x] = fond;
    }
#undef BORNE
}
