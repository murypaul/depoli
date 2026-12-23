# Dépoli

Visionneuse d'images pour Linux, conçue pour l'imagerie scientifique et les fichiers de grande taille.

![Deux monnaies comparées côte à côte](docs/captures/comparaison.png)

Les fichiers ouverts ne sont jamais modifiés. Dépoli n'envoie aucune donnée et ne se connecte à GitHub que pour une recherche de mise à jour, à la demande.

## Formats

- TIFF 8 et 16 bits, y compris BigTIFF. Pour un fichier plus grand que la mémoire, Dépoli peut écrire une copie en tuiles avec pyramide.
- JPEG et PNG.
- HEIC et HEIF, 8, 10 et 12 bits : image principale.
- NEF : aperçu JPEG intégré.
- RTI : PTM, HSH et Relight.

Non gérés : CMJN, Lab, valeurs flottantes, 1 bit. Un message indique la cause.

## Affichage

- À 100 %, un pixel du fichier occupe un pixel physique de l'écran.
- Les profils ICC du fichier et de l'écran sont appliqués.
- La valeur sous le pointeur est lue dans le fichier, en 8 ou 16 bits.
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

## Analyse

- Pipette sur une zone de 1 à 101 pixels de côté : moyenne et écart type par canal, L\*a\*b\* (D50) de la moyenne.
- Règle en pixels du fichier, ou en mm après étalonnage sur une longueur connue.
- Loupe à 100 % sous le pointeur.
- Canal rouge, vert ou bleu du fichier, en gris.
- Contraste local avec dosage, sur un voisinage de 65 pixels d'écran.
- Couleurs décorrélées, mesurées sur la partie visible, en fausses couleurs.
- Histogramme des valeurs du fichier et zones écrêtées.

## RTI

La lumière se place sur un disque, ou par son azimut et sa hauteur, au degré. Trois rendus : naturel, reflets renforcés, relief (normales en fausses couleurs).

![Le même RTI en PTM et en HSH, sous la même lumière](docs/captures/rti.png)

![Reflets et relief du même RTI, séparés par le rideau](docs/captures/rideau.png)

## Copies

- Enregistrer une copie : nouveau fichier TIFF, avec ou sans les réglages d'affichage.
- Copier la vue : partie visible dans le presse-papiers, en sRGB, avec grille, règle et outils d'analyse.
- « Ouvrir avec… » : l'original est transmis à une autre application.

## Installation

Il faut Python 3.12 ou plus, gcc et un accès à PyPI pour les dépendances. L'installation se fait dans le dossier personnel, sans droits d'administration.

```
git clone https://github.com/murypaul/depoli
cd depoli
./installer.sh
```

Sans git : télécharger `depoli-X.Y.Z.tar.gz` dans la [dernière version](https://github.com/murypaul/depoli/releases/latest), décompresser, puis lancer `./installer.sh`.

Si un paquet du système manque, le script s'arrête et donne la commande pour l'installer. La visionneuse par défaut ne change pas.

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
