# Architecture

Dépoli est une visionneuse en Python (PySide6, numpy) dont tous les pixels sont calculés par un noyau en C, chargé par ctypes. Une seule chaîne de rendu sert à l'écran, à la comparaison et aux RTI.

## Découpage

Les dépendances vont dans un seul sens : `interface` utilise le reste, `lecture`, `noyau` et les modules de rendu n'importent jamais `interface`.

| Racine de `depoli/` | Rôle |
|---|---|
| `__main__.py` | point d'entrée |
| `rendu.py` | niveau de pyramide, profil d'écran (`Ecran`), `Reglages`, `rendre()` |
| `couleur.py` | profils ICC : matrice et courbes, lcms pour les profils à tables |
| `orientation.py` | les huit orientations : composer, appliquer à un tableau |
| `copie.py` | **seul module qui écrit un fichier** : copie TIFF, relue puis mise en place sans écrasement |
| `systeme.py` | appels au système sans Qt : mémoire disponible, renommage sans remplacement |
| `textes.py` | tous les textes à l'écran |
| `compiler.py` | compile le noyau |

| `noyau/` | Rôle |
|---|---|
| `__init__.py` | chargement ctypes, découpage du travail entre fils |
| `commun.h` | lecture d'un pixel en lumière linéaire, partagée |
| `rendu.c` | pixels d'écran depuis l'image décodée, marques d'écrêtage |
| `niveaux.c` | niveaux de pyramide, marques et histogramme |
| `copie.c` | tons d'une copie enregistrée |
| `rti.c` | éclairage d'un RTI, réductions des coefficients |

| `lecture/` | Rôle |
|---|---|
| `fichier.py` | `charger()` : point d'entrée, aperçu des fichiers longs à lire |
| `formats.py` | TIFF, PNG, JPEG : en-tête, contrôles, décodage |
| `nef.py` | aperçu JPEG intégré d'un NEF |
| `segments.py` | TIFF bande par bande ou tuile par tuile |
| `zones.py` | TIFF lu par zones : `ImageZones`, fil `Lecteur`, niveaux exacts |
| `charge.py` | image décodée (`Charge`), pyramide, profil |
| `rti.py`, `rti_fichiers.py` | modèle d'un RTI et lecture des fichiers PTM, HSH, Relight |
| `chargeur.py`, `analyse.py`, `fils.py` | fils de lecture et de calcul |
| `dossier.py`, `balises.py`, `memoire.py`, `erreurs.py` | images d'un dossier, métadonnées TIFF, budget de mémoire, causes d'échec |

| `interface/` | Rôle |
|---|---|
| `fenetre.py` | assemble les composants, porte les commandes, glisser-déposer |
| `navigation.py` | images affichées, dossier parcouru, demandes aux fils |
| `vue.py`, `dessin.py` | zone d'image : géométrie, souris, dessin ; grille et messages |
| `barres.py`, `flottants.py` | barres ; éléments posés sur l'image |
| `clavier.py`, `menus.py` | raccourcis, menus |
| `comparaison.py`, `lumiere.py`, `infos.py`, `aide.py`, `accueil.py` | étiquettes et rideau, lumière d'un RTI, panneau Infos, raccourcis, écran vide et zones de dépôt |
| `enregistrement.py` | dialogue « Enregistrer une copie », fil d'écriture, avis |
| `widgets.py`, `style.py`, `pictogrammes.py`, `bureau.py` | briques communes ; profil d'écran, dossier et codes des touches |

Les icônes de l'application sont dans `depoli/icones/`, dessinées par `outils/icones.py`.

## Du fichier à l'écran

1. `Fenetre.ouvrir` passe le chemin à `Navigation`, qui le demande au `Chargeur`.
2. Un fil du chargeur appelle `lecture.fichier.charger` : il rend une `Charge` (pixels et pyramide), une `ImageZones` (TIFF plus grand que le budget) ou un `Rti`. Un fichier long à lire donne d'abord un aperçu.
3. `Vue.montrer` la place. `Vue.composer` rend un tampon par côté affiché avec `rendu.rendre`.
4. `rendu.rendre` choisit le niveau, décrit la source (`Charge.source` : pixels, table d'entrée, réduction, coin d'une zone) et appelle le noyau.
5. Le noyau calcule chaque pixel d'écran : code du fichier, table `il` (lumière linéaire), matrice écran `m`, table `ol` (code d'écran sur 8 bits). `a[6]` mène d'un pixel d'écran à un pixel de l'image : `X = a0 x + a1 y + a2`.

Zoom de 100 % et plus : plus proche voisin ; en dessous : moyenne de surface. Chaque niveau de pyramide est la moitié du précédent, couleur codée en racine carrée de la lumière linéaire, multipliée par l'alpha.

Avec des réglages non nuls : lumière linéaire réduite, négatif en codes sRGB, puis `m` (qui contient gris et exposition), puis courbe d'écran et contraste. Le fond n'est jamais réglé. Rotation et retournements ne sont que dans `a`.

**RTI.** Les coefficients (n, h, w) sur 8 bits se ramènent à trois accumulateurs, puis RVB direct, matrice YCC ou produit par la couleur fixe. `depoli_eclairer` produit les codes sRGB d'une zone, qui suivent ensuite la chaîne ordinaire. Au-delà de 50 % de zoom, le calcul part du niveau 0 ; en deçà, des coefficients réduits pendant un mouvement, puis de l'image entière à l'arrêt.

**Comparaison.** Une seule `Vue`, deux images, un côté actif ; zoom, centre et réglages sont communs. Chaque côté a son volet (rectangle de centrage et bande de colonnes calculée) : côte à côte, deux rectangles ; rideau, le même rectangle coupé en deux bandes.

**Très gros fichiers.** Un TIFF tuilé ou pyramidal plus grand que le budget garde en mémoire un niveau de fond ; le fil `Lecteur` lit les segments visibles. Les seuils sont dans `lecture/fichier.py` et `lecture/memoire.py`.

## Fils d'exécution

| Fil | Fait |
|---|---|
| interface (Qt) | widgets, rendu (le noyau répartit les lignes entre des fils à lui) |
| `Chargeur` (2) | image affichée d'abord, puis voisines ; liste du dossier |
| `Lecteur` | segments des images lues par zones |
| `Analyse` | zones écrêtées et histogramme |
| écriture | une copie à la fois |

Les fils de fond ne touchent jamais un widget : ils émettent des signaux, reçus en file d'attente par le fil de l'interface.

## Règles à ne pas casser

- Les fichiers ouverts ne sont jamais modifiés ; seul `copie.py` écrit, dans un nouveau fichier.
- Aucun accès au réseau.
- Le fil de l'interface ne lit jamais un segment.
- L'origine de l'image tombe sur un pixel physique entier (`Vue.origine`) : le 1:1 est exact à toute échelle.
- `Vue.point_image` refait le calcul du noyau : même formule ; le noyau se compile sans `-ffast-math` ni contraction des flottants.
- Réglages à zéro : sortie identique octet à octet à celle du chemin neutre.
- Un tableau n'est alloué qu'après `memoire.exiger`.
- Une image n'est affichée que du côté qui porte son chemin.
- Un traitement nouveau des tons se prouve contre `tests/reference.py`, écrit sans le code testé.

## Tests

`tests/` suit le même découpage (`lecture/`, `interface/`, le reste à la racine). `conftest.py` porte les fabriques de fenêtre et de fichiers, `fabrique.py` et `fabrique_rti.py` les images de synthèse. `test_durees.py` se lance sur une machine au repos.
