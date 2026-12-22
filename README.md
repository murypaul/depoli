# Dépoli

Visionneuse d'images lourdes et exactes : TIFF 8 et 16 bits, JPEG, PNG, aperçu JPEG des NEF, RTI (PTM, HSH, Relight). Comparaison de deux images, côte à côte ou en rideau. Les fichiers ouverts ne sont jamais modifiés ; la seule écriture est « Enregistrer une copie », toujours dans un nouveau fichier. Architecture : `docs/architecture.md`. Licence : GPL-3.0-or-later (question Q2 ouverte).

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

À refaire après toute modification des sources C de `depoli/noyau/`. Sans lui, Dépoli ne démarre pas.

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
| Lumière d'un RTI | Ctrl+glisser ; flèches sur le disque, double-clic : de face |
| Ouvrir | Ctrl+O |

## RTI

Formats : PTM (LRGB, RGB, compressé JPEG), HSH (`.rti`, `.hsh`, 1, 4 ou 9 termes), dossier Relight (`info.json` : ptm et hsh en rgb ou lrgb, rbf en mycc). Un dossier Relight s'ouvre par son `info.json` ou par dépôt du dossier. PTM compressé JPEG : lu d'après le code de Relight, jamais essayé sur un fichier réel.

- Lumière : disque en haut à droite (glisser, flèches quand il a le clavier, double-clic : de face), ou Ctrl+glisser sur l'image. Barre d'état : azimut (0° en haut de l'écran, sens horaire) et hauteur sur le plan de l'image (90° : de face). La lumière reste attachée à l'objet quand l'affichage tourne.
- Naturel : le modèle du fichier, sRGB supposé.
- Relief : normales en fausses couleurs (x rouge, y vert, z bleu ; plat : 128, 128, 255). Normale = solution de trois luminances du modèle sous des lumières à 45° de hauteur, azimuts 90°, 210° et 330°.
- Reflets : (1 - f) x naturel + f x max(n . h, 0)^16, sur les codes sRGB ; h : demi-direction entre la lumière et l'oeil ; f : force, 50 % au départ.
- Comparer, « Même image » : le même RTI sous deux lumières, avec « Lumière liée » décochée.
- Pas d'histogramme ni de zones écrêtées (les valeurs dépendent de la lumière). Valeur sous le pointeur : « Calculé ». Copie : TIFF 8 bits du rendu en cours.
- Pendant un mouvement, en réduction, le rendu part de coefficients réduits (et parfois d'un niveau plus grossier) ; le calcul exact revient 120 ms après l'arrêt.

## Enregistrer une copie

Bouton de la pastille « Affichage modifié » ou clic droit ; aucune touche. Copie TIFF (deflate, prédicteur) du côté actif : même profondeur, mêmes canaux, profil ICC et résolution repris, pixels debout (orientation 1), première page seulement. Nom proposé : `<nom>_copie.tif`, numéroté s'il est pris ; aucun nom existant n'est accepté, à la casse près.

- Rotation et retournement : pixels de l'original, réarrangés.
- Tons (non cochés d'avance) : recalculés depuis les valeurs du fichier, dans son profil, dans l'ordre de l'écran (négatif, gris, exposition, contraste) ; 16 bits si la source est en 16 bits, 8 bits sinon. Le contraste porte sur les codes sRGB : sur un écran sRGB, la copie s'écarte de l'affichage d'au plus 2 niveaux sur 255 (mesuré : 1). Exceptions : couleurs hors gamut sRGB ; valeurs qui dépassent le maximum du fichier après exposition (écrêtées dans son espace) ; Adobe RGB 8 bits, où un canal sombre peut s'écarter de 10 niveaux (un pas de code y en vaut jusqu'à 13) ; fichiers 8 bits linéaires. Profil à tables ou illisible : tons non proposés.
- Métadonnées reprises : EXIF et GPS, XMP, IPTC, date, auteur, droits, description, appareil, logiciel, champs de Windows. Non reprises : note du fabricant (MakerNote), interopérabilité, dimensions EXIF, vignettes, ressources Photoshop hors IPTC (dont les tracés), balises GeoTIFF, GDAL et privées, descriptions de tifffile, ImageJ ou OME, autres pages, commentaire JPEG, XMP étendu.
- Pas de copie : NEF (l'image vient de son aperçu JPEG), canaux supplémentaires autres qu'un alpha.

Le fichier s'écrit sous un nom provisoire (`.<nom>.depoli-xxxxxxxx.partiel`), est relu, puis reçoit son nom sans rien remplacer. Annulation, échec ou fermeture de la fenêtre le retirent ; seul un arrêt brutal (processus tué, coupure) peut en laisser un.

## Très gros fichiers

- Fichier de plus de 256 Mio : aperçu marqué « Aperçu » (un pixel du fichier sur quelques-uns), puis l'image complète. Il n'est pas préchargé comme voisine.
- TIFF tuilé ou pyramidal plus grand que le budget de mémoire (quart de la mémoire, 8 Gio au plus) : lu par zones.
- Image qui ne tient pas dans la mémoire disponible, sans tuiles ni pyramide : message chiffré.

## Tester

```
.venv/bin/pytest            # toute la suite, sans fenêtre
.venv/bin/pytest -s tests/test_durees.py   # durées affichées
.venv/bin/ruff check .
.venv/bin/python interne/mesures_reelles.py nef nas24   # fichiers réels, hors de la suite (voir le script)
```
