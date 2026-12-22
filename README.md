# Dépoli

Visionneuse d'images lourdes et exactes : TIFF 8 et 16 bits, JPEG, PNG, aperçu JPEG des NEF. Comparaison de deux images, côte à côte ou en rideau. Les fichiers sont ouverts en lecture seule. Exigences : `docs/02_cctp.md`. Licence : GPL-3.0-or-later (question Q2 ouverte).

## Installer

```
./installer.sh             # installe ou met à jour, sans droits d'administration
./installer.sh --retirer   # retire tout
```

Python 3.12, gcc et git. Installe la version commitée dans `/mnt/ssd1/app/DEPOLI` (autre dossier : variable `DEPOLI_APP`), la commande `~/.local/bin/depoli`, l'entrée de menu et les icônes. La visionneuse par défaut ne change pas.

## Développer (depuis le dépôt)

Python 3.12 et gcc. Dépendances : PySide6-Essentials, numpy, tifffile, imagecodecs, Pillow.

```
python3 -m venv .venv
.venv/bin/pip install PySide6-Essentials numpy tifffile imagecodecs Pillow pytest pytest-qt ruff
```

## Compiler le noyau

```
.venv/bin/python -m depoli.compiler
```

À refaire après toute modification de `depoli/noyau.c`. Sans lui, Dépoli ne démarre pas.

## Lancer

```
.venv/bin/python -m depoli [fichier]
```

## Touches

| Action | Touche |
|---|---|
| 1:1 au pointeur, puis image entière | clic, 1 |
| Image entière | Ctrl+0, 0 |
| Rotation à droite, à gauche | R, Maj+R |
| Retournement horizontal, vertical | H, V |
| Négatif, nuances de gris | N, M |
| Rétablir l'affichage | Retour arrière |
| Grille | G |
| Garder zoom et réglages | K |
| Comparer, fermer la comparaison | C (Échap ferme aussi) |
| Informations | I |
| Raccourcis | F1 |
| Zoom, déplacement | molette, + et - ; glisser, Maj + flèches |
| Image suivante, précédente | Droite ou Page suiv., Gauche ou Page préc. |
| Première, dernière | Début, Fin |
| Menu | clic droit, touche Menu, Maj+F10 |
| Fond sombre | B |
| Plein écran, retour | F ou F11, Échap |
| Rideau, quand la ligne a le clavier (Tab) | Gauche, Droite |
| Ouvrir | Ctrl+O |

## Très gros fichiers

- Fichier de plus de 256 Mio : aperçu marqué « Aperçu » (un pixel du fichier sur quelques-uns), puis l'image complète. Il n'est pas préchargé comme voisine.
- TIFF tuilé ou pyramidal plus grand que le budget de mémoire (quart de la mémoire, 8 Gio au plus) : lu par zones.
- Image qui ne tient pas dans la mémoire disponible, sans tuiles ni pyramide : message chiffré.

## Tester

```
.venv/bin/pytest            # toute la suite, sans fenêtre
.venv/bin/pytest -s -k n0   # durées affichées
.venv/bin/ruff check .
.venv/bin/python tests/mesures_reelles.py nef nas24   # fichiers réels, hors de la suite (voir le script)
```
