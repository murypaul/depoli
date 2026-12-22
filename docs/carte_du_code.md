# Carte du code

Lots 1 à 5 et 8. Une seule chaîne de rendu : `noyau.c`, appelée par `rendu.py`.

| Fichier | Rôle |
|---|---|
| `depoli/noyau.c` | pixels d'écran depuis l'image décodée ; niveaux de pyramide ; marques d'écrêtage et histogramme |
| `depoli/noyau.py`, `compiler.py` | chargement ctypes, compilation |
| `depoli/rendu.py` | niveau de pyramide, profil d'écran (`Ecran`, tables des réglages), `Reglages`, `rendre()` |
| `depoli/couleur.py` | profils ICC à matrice, tables, lcms pour les profils à tables |
| `depoli/lecture.py` | TIFF, JPEG, PNG, NEF, orientation, pyramide, causes d'échec, aperçu et mémoire requise (`Charge`, `Source`) |
| `depoli/segments.py` | TIFF bande par bande ou tuile par tuile : lecture au fil de l'eau, zone, lignes d'aperçu |
| `depoli/zones.py` | TIFF lu par zones : `ImageZones`, fil `Lecteur`, niveaux exacts calculés en fond |
| `depoli/chargeur.py` | fils de lecture : priorités, abandon, préchargement, budget, liste du dossier |
| `depoli/dossier.py` | tri naturel |
| `depoli/vue.py` | une ou deux images : volets, géométrie en pixels physiques, souris, dessin, valeur sous le pointeur, orientation d'affichage, grille |
| `depoli/copie.py` | **seul module qui écrit** : copie TIFF, fichier provisoire, relecture, mise en place sans écrasement |
| `depoli/balises.py` | métadonnées de l'original à reprendre (TIFF, JPEG, PNG), lecture seule |
| `depoli/enregistrement.py` | dialogue « Enregistrer une copie », fil d'écriture, avis |
| `depoli/rti.py` | RTI : lecture PTM, HSH, Relight ; `Rti` (plans 8 bits et réductions), `Eclairage` (source de pixels sous une lumière), poids, normales |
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

## RTI

Plans de coefficients (n, h, w) en 8 bits, ligne du haut d'abord. Toute variante se ramène à : trois accumulateurs `c0 + somme de g x octet`, puis soit rien (RGB), soit matrice YCC, soit produit par la couleur fixe (LRGB). La normale est aussi linéaire dans les octets (trois luminances sous trois lumières). `depoli_eclairer` calcule les codes sRGB 8 bits d'une zone ; la suite est la chaîne ordinaire (`rendu.rendre` lit `Eclairage.source` comme `Charge.source`).

- Zoom de plus de 50 % : codes calculés au niveau 0 sur la zone visible, exacts.
- En deçà, en mouvement : coefficients réduits (moyenne 2x2). À l'arrêt (`Vue.affiner`, 120 ms) : image entière calculée puis réduite en lumière linéaire, gardée pour les deux dernières lumières (`Rti.exact`).
- En mouvement et calcul trop long (`Eclairage.source`) : un niveau plus grossier.
- Lumière dans le repère de l'image (`Vue.lumieres`), convertie par la pose à l'écran (`Vue.direction`, `Vue.eclairer`).
- Widgets : `panneaux.Lampe` et `Disque`.

## Copie

`copie.enregistrer` : original inchangé (date, taille), nom libre à la casse près, fichier provisoire créé avec `O_EXCL`, bandes compressées en parallèle avec leur somme de contrôle, EXIF et GPS ajoutés en fin de fichier, relecture, puis `os.link`, à défaut `renameat2(RENAME_NOREPLACE)`, à défaut refus.

Tons : `noyau.c`, `depoli_copier`, en double précision, de l'espace du fichier au même espace. Négatif dans la table d'entrée, gris, exposition, écrêtage au gamut du fichier, contraste sur les codes sRGB (les composantes hors gamut sRGB ne sont pas rabattues), courbe du profil.

## Très gros fichiers

Le noyau lit toujours un tableau contigu, décrit par `Charge.source(a, largeur, hauteur)` : pixels, table d'entrée, réduction (`ex`, `ey`) et coin (`x0`, `y0`) quand ce n'est qu'une zone. `noyau.rendu` recule le pointeur de ce coin : le calcul est celui de l'image entière, au bit près.

- Seuils (`lecture.py`) : `DIRECT` 48 Mio, un TIFF se décode pendant qu'il se lit ; `LONG` 256 Mio, aperçu d'abord et pas de préchargement.
- Aperçu : une ligne sur n (ou un niveau de la pyramide), publié par le chargeur avant l'image ; ni valeur sous le pointeur, ni analyse.
- Zones : TIFF tuilé ou pyramidal dont l'image dépasse le budget. Niveau de fond gardé en entier, segments lus par `Lecteur`, fond agrandi à la place des absents.
- Niveaux réduits : ceux du fichier ne sont pas forcément réduits en lumière linéaire (mention « Aperçu ») ; `ImageZones.calculer` les refait, avec les marques d'écrêtage et l'histogramme.
- Mémoire : `lecture.exiger` avant toute allocation, sur `MemAvailable`.
- NEF : plus grand JPEG intégré, orientation du NEF, espace de couleur lu dans les notes Nikon.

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
- Aucun segment n'est lu par le fil de l'interface.
- Réglages à zéro : sortie identique octet à octet à celle du chemin neutre.
- Une tonalité nouvelle se prouve contre `tests/reference.chaine`, écrite à part.
