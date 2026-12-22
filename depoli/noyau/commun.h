/* Ce que partagent le rendu et les niveaux de pyramide : la lecture d'un pixel de l'image en lumière linéaire.

   La bibliothèque se compile sans -ffast-math et sans contraction des flottants : le calcul écran -> image doit
   donner ici le même résultat qu'en Python. */
#include <stdint.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

#define INLINE static inline __attribute__((always_inline))

typedef struct {
    const void *px;
    long W, H;
    const float *il[3];
    int premul;         /* couleur déjà multipliée par l'alpha */
} Source;

/* échantillon du pixel d'indice i : linéaire, couleur multipliée par l'alpha */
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

/* il : 3 tables de n entrées ; des canaux identiques en partagent une, pour ménager le cache */
static inline Source source(const void *px, long W, long H, const float *il, long n, int premul)
{
    Source s = {px, W, H, {il, il + n, il + 2 * n}, premul};
    for (int c = 1; c < 3; c++)
        if (!memcmp(il, il + c * n, n * sizeof *il)) s.il[c] = il;
    return s;
}

/* F(t16, nc) appelé avec des constantes : le compilateur spécialise la boucle pour chaque format */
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
