# Dépoli

Visionneuse d'images pour Linux, conçue pour l'imagerie scientifique et les fichiers de grande taille.

![Deux monnaies comparées côte à côte](docs/captures/comparaison.png)

Les fichiers ouverts ne sont pas modifiés, sauf à la demande : « Enregistrer » sur l'original, ou « Accélérer l'ouverture de ce fichier ». Dépoli n'envoie aucune donnée et ne se connecte à GitHub que pour une recherche de mise à jour, à la demande.

## Formats

- TIFF 8 et 16 bits, y compris BigTIFF. Pour un fichier plus grand que la mémoire, Dépoli peut écrire une copie en tuiles avec pyramide.
- TIFF 1, 2 et 4 bits, à palette, entiers signés ou de 32 bits, flottants de 16, 32 et 64 bits, CMJN et Lab.
- JPEG, PNG et APNG.
- WebP, AVIF, JPEG XL, JPEG 2000 (jp2, j2k, jpx, j2c) et GIF.
- HEIC et HEIF, 8, 10 et 12 bits : image principale.
- BMP, TGA, PCX, PBM, PGM, PPM et ICO (la plus grande image).
- Bruts DNG, NEF, ARW, CR2, CR3, RAF, ORF et RW2 : l'aperçu JPEG que l'appareil a mis dans le fichier, sans développement. Ses dimensions sont dites quand elles diffèrent de celles du brut.
- EXR (flottants 16 et 32 bits, lu comme lumière linéaire) et FITS (image non compressée, BZERO et BSCALE, première ligne en bas).
- PSD et PSB : l'image aplatie enregistrée dans le fichier. XCF : calques en mode normal, composés par Dépoli.
- SVG et SVGZ : dessin retracé à chaque zoom, sans accès au réseau ni à d'autres fichiers.
- Lames SVS et NDPI : par zones, avec les niveaux du fichier.
- RTI : PTM, HSH et Relight.

Un fichier se reconnaît à son contenu, sauf le TGA, à son extension. D'une animation ou d'un fichier à plusieurs images, seule la première est montrée, et leur nombre est dit.

Ce que l'écran ne montre pas tel quel est écrit dans la barre d'état :

- valeurs flottantes, signées ou de 32 bits (TIFF, EXR, FITS, PSD) : affichées de 0 à 1 si toutes y tiennent, sinon du minimum au maximum ; NaN et infinis à part. Le pointeur et la pipette lisent les valeurs du fichier ;
- CMJN : converti par son profil, sinon par une conversion simple ; Lab : converti en sRGB ;
- aperçu d'un brut ; canaux ou calques d'un fichier qui ne sont pas montrés ; transparence d'un PSD, montrée sur blanc ; références externes d'un SVG, ignorées ;
- ni histogramme ni zones écrêtées pour ces images. La différence de deux étalements différents est refusée.

La copie d'un TIFF, EXR ou FITS flottant, signé ou de 32 bits s'écrit en TIFF et garde ses valeurs ; les cartes d'en-tête d'un FITS ou d'un EXR n'y sont pas reprises. Elle n'est pas proposée pour un brut, un SVG, un XCF, une palette, le CMJN, le Lab, un FITS mis à l'échelle, un EXR montré en partie, ni un PSD avec transparence.

Non gérés : images HDR en courbe PQ ou HLG, développement des bruts, XCF à groupes ou à autres modes de fusion, lames SVS en JPEG 2000 YCbCr, FITS compressé, EXR à plusieurs parties ou profond, PDF. Un message indique la cause.

## Affichage

- À 100 %, un pixel du fichier occupe un pixel physique de l'écran.
- Les profils ICC du fichier et de l'écran sont appliqués.
- La valeur sous le pointeur est lue dans le fichier.
- Exposition, contraste, négatif, gris, rotation et grille n'agissent que sur l'affichage.
- Pendant un déplacement, le rendu peut être moins fin. Il redevient exact à l'arrêt.
- Le dossier de l'image se précharge en mémoire : une fois prêt, les flèches passent d'une image à l'autre sans attendre. En défilant, l'image s'affiche d'abord en « Aperçu », puis complète à l'arrêt.

![Monnaie affichée à 100 %](docs/captures/un_pour_un.png)

## Comparaison

Deux images, ou deux fois la même avec des réglages différents :

- côte à côte ;
- avec un rideau, vertical ou horizontal ;
- en bascule, au même endroit ;
- en différence amplifiée.

Zoom et position sont communs. Les réglages sont liés ou propres à chaque image.

« Recaler », dans le panneau Analyse, superpose deux prises de vue décalées : déplacement à la souris ou aux flèches, au pixel près, et rotation fine. Le recalage reste en mémoire, pour cette paire d'images ; il n'est écrit dans aucun fichier. L'échelle ne se règle pas.

## Analyse

- Pipette sur une zone de 1 à 101 pixels de côté : moyenne et écart type par canal, L\*a\*b\* (D50) de la moyenne.
- Règle en pixels du fichier, ou en mm après étalonnage sur une longueur connue.
- Loupe à 100 % sous le pointeur.
- Canal rouge, vert ou bleu du fichier, en gris.
- Contraste local avec dosage, sur un voisinage de 65 pixels d'écran.
- Couleurs décorrélées, mesurées sur la partie visible, en fausses couleurs.
- Histogramme des valeurs du fichier et zones écrêtées.
- Prise de vue, dans « Infos » : date, auteur, droits, appareil, objectif, réglages et logiciel, lus dans l'EXIF, le XMP et l'IPTC. En comparaison, une colonne par image, différences signalées par « ≠ ». Un clic copie une valeur.

## RTI

La lumière se place sur un disque, ou par son azimut et sa hauteur, au degré. Trois rendus : naturel, reflets renforcés, relief (normales en fausses couleurs).

![Le même RTI en PTM et en HSH, sous la même lumière](docs/captures/rti.png)

![Reflets et relief du même RTI, séparés par le rideau](docs/captures/rideau.png)

## Enregistrer

« Enregistrer… » écrit une copie, ou remplace l'original.

- Une copie (proposée d'abord) : nouveau fichier TIFF, PNG, JPEG XL, JPEG 2000, WebP ou JPEG, avec ou sans les réglages d'affichage. Le format de l'original est proposé quand il peut porter l'image.
  - PNG, JPEG XL, JPEG 2000 et WebP : sans perte. WebP : 8 bits, couleur seulement. JPEG : avec perte, qualité 95 au départ, sans alpha.
  - Tons recalculés : écrits en 16 bits, en 8 bits en WebP et JPEG.
  - JPEG vers JPEG sans rognage ni tons : sans recompression, seule l'orientation change.
  - Profil ICC, résolution, EXIF et XMP repris. IPTC : TIFF, JPEG 2000 et JPEG. Ce qui ne sera pas repris est dit avant l'écriture.
- Rogner (X) : un cadre tracé sur l'image, réglable à la souris, aux flèches ou en pixels. La copie ne garde que cette partie, sans changer les valeurs, avec le profil, la résolution et les métadonnées ; dimensions, repères et vignettes de l'image entière sont retirés. Espace + glisser déplace la vue. Non proposé en comparaison, ni pour un RTI, un brut ou un SVG.
- L'original : même nom et même format, image modifiée. « Garder l'original à côté » est coché à chaque fois : l'original intact prend le nom `<nom>_original.<ext>`. Décoché, une confirmation nomme ce qui sera perdu.
  - Le fichier neuf est écrit à côté, relu et comparé avant de prendre la place de l'original, par renommages. Après un arrêt, Dépoli remet l'original à son nom ou propose « Terminer », qui le nomme `_original` sans le supprimer.
  - La date de modification est celle de l'écriture ; droits, attributs étendus et ACL sont repris.
  - Non proposé pour un brut, un PSD, un XCF, un SVG, un RTI, une lame, un HEIC, un AVIF, plusieurs pages, une animation, une pyramide, une palette, des valeurs converties, une image plus grande que la mémoire, un lien, un fichier protégé, ni hors des disques admis pour « Accélérer ».
- Copier la vue : partie visible dans le presse-papiers, en sRGB, avec grille, règle et outils d'analyse.
- « Ouvrir avec… » : l'original est transmis à une autre application.

## Accélérer l'ouverture d'un fichier

Menu du clic droit, pour un TIFF de plus de 256 Mio sans pyramide, ou pour plusieurs fichiers du dossier, traités l'un après l'autre. Le fichier est remplacé, sous le même nom, par le même fichier augmenté d'une pyramide :

- tous les octets d'origine restent à leur place, sauf la position du premier répertoire dans l'en-tête ; pixels et métadonnées ne sont pas réécrits ;
- date de modification, droits, attributs étendus et ACL sont repris ; la date de création ne l'est que sur un partage SMB ;
- la somme de contrôle du fichier change ;
- le nouveau fichier est relu et comparé avant de prendre la place de l'ancien ;
- la place libre nécessaire est celle du fichier, plus un tiers de l'image non compressée ;
- accepté sur un disque Linux et sur un partage SMB ; refusé sur NTFS, exFAT, FAT et les autres partages, où certaines données du fichier ne sont pas visibles ;
- sur un partage SMB, refusé pour un fichier qui porte des données annexes de Windows ou de macOS (marque de téléchargement, par exemple) : Linux ne peut pas les reprendre ;
- refusé si un autre programme tient le fichier ouvert en écriture.

Après une coupure, à l'ouverture suivante du dossier :

- un original resté sous `<nom>.depoli-original` dont le nom est libre le reprend ;
- s'il est à côté du fichier en place, « Terminer » vérifie que celui-ci le contient en entier, attributs compris, puis le supprime ; sinon les deux restent ;
- le fichier provisoire abandonné est retiré, une heure au moins après sa dernière écriture.

## Installation

Il faut Python 3.12 ou plus, gcc et un accès à PyPI pour les dépendances. L'installation se fait dans le dossier personnel, sans droits d'administration.

```
git clone https://github.com/murypaul/depoli
cd depoli
./installer.sh
```

Sans git : télécharger `depoli-X.Y.Z.tar.gz` dans la [dernière version](https://github.com/murypaul/depoli/releases/latest), décompresser, puis lancer `./installer.sh`.

Si un paquet du système manque, le script s'arrête et donne la commande pour l'installer. Les applications par défaut déjà choisies ne changent pas ; un type de fichier sans choix peut s'ouvrir avec Dépoli.

Dossier : `~/.local/share/depoli`, ou celui de la variable `DEPOLI_APP`.

Essayé sur Linux Mint 22 (X11). Windows n'est pas géré.

### Mise à jour

Bouton « ? », « Rechercher une mise à jour… ». Depuis un clone : `git pull`, puis `./installer.sh`.

Les versions précédentes restent sur le disque. Le script les liste.

### Retrait

`./installer.sh --retirer` liste les fichiers et dossiers à effacer. Il ne supprime rien.

## Touches

| Action | Touche |
|---|---|
| 1:1 au pointeur, puis image entière | clic, 1 |
| Image entière | Ctrl+0 |
| Image suivante, précédente | Droite, Gauche |
| Zoom, déplacement | molette ; glisser |
| Comparer | C |
| Rogner | X |
| Rognage : cadre, copie | flèches, Maj+flèches ; Entrée |
| Rognage : déplacer la vue | Espace ou bouton du milieu + glisser |
| Analyse | A |
| Loupe | L maintenue |
| Pipette : figer, libérer | Maj+clic |
| Copier la vue | Ctrl+C |
| Infos | I |
| Raccourcis (liste complète) | F1 |

## Contribuer

```
python3 -m venv .venv && .venv/bin/pip install -r dependances.txt pytest pytest-qt ruff
.venv/bin/python -m depoli.compiler && .venv/bin/python -m depoli [fichier]
.venv/bin/pytest && .venv/bin/ruff check .
```

Voir [docs/architecture.md](docs/architecture.md) et le [journal des modifications](CHANGELOG.md).

## Licence

GPL-3.0-or-later.

Les formats RTI viennent de [Relight](https://github.com/cnr-isti-vclab/relight) (CNR-ISTI). Merci à ses auteurs.
