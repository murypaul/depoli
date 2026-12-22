# Carte du code

Lots 1 à 3. Une seule chaîne de rendu : `noyau.c`, appelée par `rendu.py`.

| Fichier | Rôle |
|---|---|
| `depoli/noyau.c` | pixels d'écran depuis l'image décodée ; niveaux de pyramide ; marques d'écrêtage et histogramme |
| `depoli/noyau.py`, `compiler.py` | chargement ctypes, compilation |
| `depoli/rendu.py` | niveau de pyramide, profil d'écran (`Ecran`, tables des réglages), `Reglages`, `rendre()` |
| `depoli/couleur.py` | profils ICC à matrice, tables, lcms pour les profils à tables |
| `depoli/lecture.py` | TIFF, JPEG, PNG, orientation, pyramide, causes d'échec (`Charge`) |
| `depoli/chargeur.py` | fils de lecture : priorités, abandon, préchargement, budget, liste du dossier |
| `depoli/dossier.py` | tri naturel |
| `depoli/vue.py` | une ou deux images : volets, géométrie en pixels physiques, souris, dessin, valeur sous le pointeur, orientation d'affichage, grille |
| `depoli/analyse.py` | fil des zones écrêtées et de l'histogramme |
| `depoli/panneaux.py` | barre du bas, curseurs, panneau Infos, raccourcis, étiquettes des vues comparées, ligne du rideau |
| `depoli/fenetre.py`, `icones.py` | barres, écran sans image, menus, clavier, navigation, comparaison, zones de dépôt |
| `depoli/systeme.py` | ce qui dépend du système : profil d'écran (colord, puis X11), dossier, codes des touches |
| `depoli/textes.py` | tous les textes à l'écran |

## Chaîne de rendu

Code du fichier, table `il` (lumière linéaire, par canal), matrice écran `m`, table `ol` (code d'écran sur 8 bits). `a[6]` mène d'un pixel d'écran à un pixel de l'image : `X = a0 x + a1 y + a2`. Zoom de 100 % et plus : plus proche voisin ; en dessous : moyenne de surface. Niveau `n` de la pyramide : moitié du précédent, couleur codée en racine carrée de la lumière linéaire, multipliée par l'alpha.

Réglages à zéro : chemin neutre ci-dessus. Sinon, chemin réglé (`Vue.olc` non nul) :

1. lumière linéaire du fichier, réduite ;
2. négatif en codes sRGB (`couleur.TABLE_NEGATIF`) ;
3. matrice `m`, qui contient les nuances de gris (ligne Y ramenée au D65, `couleur.luminance`), l'exposition et la matrice écran ;
4. courbe d'écran puis contraste (`olc`), tables indexées par la racine carrée de la lumière (pas fins dans les ombres).

Pixel translucide : réglages sur la couleur de l'image (contraste en lumière par `kl`), puis fond, jamais réglé, composé en lumière linéaire.

Rotation et retournements : seulement dans `a` (`Vue.affine`), permutation signée des axes. Zoom, centre et souris travaillent dans le repère tourné.

Zones écrêtées : marques par pixel (valeurs du fichier), pyramide par maximum, peintes après le rendu (`depoli_marquer`).

Moyenne de surface jusqu'à un pas de 2 pixels : poids calculés une fois par colonne et par ligne (`ligne_reduite`), mêmes sommes que le chemin général.

## Comparaison

Une seule `Vue`, deux images (`images`, côtés 0 et 1), un côté actif. Zoom, centre, orientation et réglages sont uniques. Le centre est tenu en pixels de l'image de référence (le côté actif, sinon l'autre) ; l'autre image reçoit la même fraction.

Chaque côté a un volet (`Vue.volet`) : le rectangle où l'image est centrée, et la bande de colonnes calculée. Côte à côte : deux rectangles séparés par 2 colonnes. Rideau : le même rectangle (toute la zone), deux bandes de part et d'autre de la coupure. `Vue.composer` rend un tampon par bande avec `rendu.rendre` : chaque colonne est calculée une fois. Sans comparaison : un seul volet, toute la fenêtre.

Fenêtre : `chemins` par côté, une liste d'images par dossier affiché, les deux images affichées jamais évincées du cache.

## Invariants

- L'origine de l'image tombe sur un pixel physique entier (`Vue.origine`).
- `Vue.point_image` refait le calcul du noyau : même formule, dans le repère de la bande du côté, compilé sans `-ffast-math` ni contraction.
- `Vue._frac` : décalage du widget sur la grille physique, relevé au dessin ; il sert au dessin et au pointeur.
- Une image n'est affichée que d'un côté dont le chemin est le sien (`Fenetre._recu`).
- Orientation appliquée dans `lecture.orienter` seulement ; les coordonnées affichées sont celles du fichier.
- Réglages à zéro : sortie identique octet à octet à celle du chemin neutre.
- Une tonalité nouvelle se prouve contre `tests/reference.chaine`, écrite à part.
