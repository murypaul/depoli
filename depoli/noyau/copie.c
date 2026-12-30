/* Tons d'une copie enregistrée : calculés depuis les codes du fichier, réécrits dans son propre espace de couleur,
   en double précision, sur 16 bits quelle que soit la profondeur lue. */
#include <math.h>
#include <stdint.h>

#define INLINE static inline __attribute__((always_inline))

INLINE double srgb_code(double v)    /* prolongé en fonction impaire : les valeurs hors gamut survivent à l'aller-retour */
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

/* il : 3 x ni, code du fichier -> lumière linéaire (négatif compris). ol : 3 x no, racine de la lumière -> code 0..1.
   lum : NULL, ou poids du gris. k : facteur de contraste sur les codes sRGB (1 : aucun). vers, retour : RVB linéaire
   du fichier vers sRGB linéaire et retour. assoc : couleur multipliée par l'alpha dans les codes du fichier.
   sortie_maxi : 65535, ou 255 pour des codes de 8 bits (sans assoc). */
void depoli_copier(const void *src, int t16, int nc, int assoc, long n, const double *il, long ni,
                   const double *lum, double gain, double k, const double *vers, const double *retour,
                   const double *ol, long no, long sortie_maxi, uint16_t *dst, int fils)
{
    const int couleurs = nc <= 2 ? 1 : 3, alpha = nc == 2 || nc == 4;
    const long maxi = t16 ? 65535 : 255, large = 65535 / maxi;    /* large : du code lu au code de 16 bits */
#define LU(p) (t16 ? (long)((const uint16_t *)src)[p] : (long)((const uint8_t *)src)[p])
#pragma omp parallel for schedule(static) num_threads(fils)
    for (long i = 0; i < n; i++) {
        const long p = i * nc;
        const long a = alpha ? LU(p + nc - 1) : maxi;
        double v[3] = {0, 0, 0};
        if (alpha) dst[p + nc - 1] = (uint16_t)(((int64_t)a * large * sortie_maxi + 32767) / 65535);
        if (assoc && !a) {    /* rien par quoi diviser : le pixel reste tel quel */
            for (int c = 0; c < couleurs; c++) dst[p + c] = (uint16_t)(LU(p + c) * large);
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
            double code = (table[j] + (r - j) * (table[j + 1] - table[j])) * sortie_maxi;
            long sortie_ = (long)(code + .5);
            if (assoc) sortie_ = (sortie_ * a + maxi / 2) / maxi;
            dst[p + c] = (uint16_t)sortie_;
        }
    }
#undef LU
}
