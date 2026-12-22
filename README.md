# Dépoli

Visionneuse d'images pour Linux, conçue pour l'imagerie scientifique et les fichiers de grande taille.

![Deux monnaies comparées côte à côte](docs/captures/comparaison.png)

## Formats

- TIFF 8 et 16 bits, y compris BigTIFF. Pour un fichier plus grand que la mémoire, Dépoli peut écrire une copie en tuiles avec pyramide.
- JPEG et PNG.
- HEIC et HEIF, 8, 10 et 12 bits : image principale.
- NEF : aperçu JPEG intégré.
- RTI : PTM, HSH et Relight, avec lumière mobile.

![Le même RTI en PTM et en HSH, sous la même lumière](docs/captures/rti.png)

![Reflets et relief du même RTI, séparés par le rideau](docs/captures/rideau.png)

## Affichage

- À 100 %, un pixel du fichier occupe un pixel physique de l'écran.
- Les profils ICC du fichier et de l'écran sont appliqués.
- La valeur sous le pointeur est lue dans le fichier, en 8 ou 16 bits.
- Exposition, contraste, négatif, rotation et grille n'agissent que sur l'affichage.
- Deux images se comparent côte à côte ou avec un rideau, vertical ou horizontal.
- Couleurs décorrélées, mesurées sur la partie visible, en fausses couleurs.
- Contraste local avec dosage, sur un voisinage de 65 pixels d'écran.
- Canal rouge, vert ou bleu du fichier, en gris.
- Loupe à 100 % sous le pointeur, L maintenue.
- Règle en pixels du fichier, ou en mm après étalonnage sur une longueur connue.
- En comparaison : bascule au même endroit et différence amplifiée.
- Pipette sur une zone de 1 à 101 pixels du fichier : moyenne et écart type par canal, L*a*b* (D50) de la moyenne.
- Copie de la vue dans le presse-papiers, aides comprises, en sRGB.
- « Ouvrir avec… » au clic droit : l'original est transmis à une application du système.

![Monnaie affichée à 100 %](docs/captures/un_pour_un.png)

L'image affichée, réglages compris, peut s'enregistrer dans un nouveau fichier TIFF.

Essayé sur Linux Mint 22 (X11). Windows n'est pas géré.

## Installation

Python 3.12 ou plus, gcc, et un accès à PyPI pour les dépendances. Aucun droit d'administration.

```
git clone https://github.com/murypaul/depoli
cd depoli
./installer.sh
```

`./installer.sh` s'exécute aussi depuis l'archive d'une version, décompressée. La visionneuse par défaut ne change pas.

Dossier : `~/.local/share/depoli`, ou celui de la variable `DEPOLI_APP`.

## Mise à jour

Bouton « ? », « Rechercher une mise à jour… ».

Depuis un clone : `git pull`, puis `./installer.sh`.

Les versions précédentes restent sur le disque. L'installateur les liste.

## Retrait

`./installer.sh --retirer` liste les fichiers et dossiers à effacer. Il ne supprime rien.

## Touches

| Action | Touche |
|---|---|
| 1:1 au pointeur, puis image entière | clic, 1 |
| Image entière | Ctrl+0 |
| Image suivante, précédente | Droite, Gauche |
| Zoom, déplacement | molette ; glisser |
| Comparer | C |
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

Voir [docs/architecture.md](docs/architecture.md).

## Licence

GPL-3.0-or-later.

Les formats RTI viennent de [Relight](https://github.com/cnr-isti-vclab/relight) (CNR-ISTI). Merci à ses auteurs.
