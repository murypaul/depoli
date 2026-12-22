# Carte du code

Lot 1. Une seule chaîne de rendu : `noyau.c`, appelée par `rendu.py`.

| Fichier | Rôle |
|---|---|
| `depoli/noyau.c` | pixels d'écran depuis l'image décodée ; niveaux de pyramide |
| `depoli/noyau.py`, `compiler.py` | chargement ctypes, compilation |
| `depoli/rendu.py` | niveau de pyramide, profil d'écran (`Ecran`), `rendre()` |
| `depoli/couleur.py` | profils ICC à matrice, tables, lcms pour les profils à tables |
| `depoli/lecture.py` | TIFF, JPEG, PNG, orientation, pyramide, causes d'échec (`Charge`) |
| `depoli/chargeur.py` | fils de lecture : priorités, abandon, préchargement, budget, liste du dossier |
| `depoli/dossier.py` | tri naturel |
| `depoli/vue.py` | géométrie en pixels physiques, souris, dessin, valeur sous le pointeur |
| `depoli/fenetre.py`, `icones.py` | barres, écran sans image, menu, clavier, navigation |
| `depoli/systeme.py` | ce qui dépend du système : colord, dossier, codes des touches |
| `depoli/textes.py` | tous les textes à l'écran |

## Chaîne de rendu

Code du fichier, table `il` (lumière linéaire, par canal), matrice écran `m`, table `ol` (code d'écran sur 8 bits). `a[6]` mène d'un pixel d'écran à un pixel de l'image : `X = a0 x + a1 y + a2`. Zoom de 100 % et plus : plus proche voisin ; en dessous : moyenne de surface. Niveau `n` de la pyramide : moitié du précédent, couleur codée en racine carrée de la lumière linéaire, multipliée par l'alpha.

Lot 2 sans toucher au noyau : rotation et retournement par `a` ; exposition et gris par `m` ; contraste et négatif par `ol` (ou `il` pour le négatif appliqué avant l'exposition, à composer aussi avec la table des niveaux).

## Invariants

- L'origine de l'image tombe sur un pixel physique entier (`Vue.origine`).
- `Vue.point_image` refait le calcul du noyau : même formule, compilé sans `-ffast-math` ni contraction.
- `Vue._frac` : décalage du widget sur la grille physique, relevé au dessin ; il sert au dessin et au pointeur.
- Une image n'est affichée que si son chemin est le chemin courant (`Fenetre._recu`).
- Orientation appliquée dans `lecture.orienter` seulement ; les coordonnées affichées sont celles du fichier.
