# Journal des modifications

Le format suit [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) et les numéros de version suivent [Semantic Versioning](https://semver.org/lang/fr/spec/v2.0.0.html).

## [Non publié]

## [1.4.0] - 2026-12-30

### Ajouté

- « Enregistrer » sur l'original : même nom, même format. « Garder l'original à côté », coché à chaque fois, le renomme `<nom>_original` ; décoché, une confirmation nomme ce qui sera perdu. Remplacement par renommages, après relecture.
- Les métadonnées qu'un fichier neuf n'aura pas (note du fabricant, vignette, GeoTIFF, balises privées, XMP étendu…) sont nommées avant l'écriture, copie TIFF comprise.
- « Enregistrer une copie » : PNG, JPEG XL, JPEG 2000, WebP et JPEG en plus du TIFF. Le format de l'original est proposé quand il peut porter l'image ; l'extension tapée choisit le format.
- JPEG vers JPEG sans rognage ni tons : sans recompression, seule l'orientation change.
- Copie JPEG avec perte : qualité réglable.
- Ce qu'un format ne peut pas porter est grisé avec sa cause ; les métadonnées qu'il ne reprend pas sont nommées avant l'écriture.

### Modifié

- « Enregistrer une copie… » devient « Enregistrer… » : où, format, qualité, modifications à écrire, ouverture rapide (TIFF).

### Corrigé

- Entrée depuis une case à cocher lançait l'écriture (copie, « Accélérer » sur un dossier) : elle annule.
- JPEG 2000 avec profil ICC : les valeurs étaient converties vers sRGB à la lecture, puis montrées et copiées avec le profil d'origine.
- JPEG 2000 : EXIF, XMP et IPTC lus dans les boîtes « uuid » et repris dans la copie.

## [1.3.0] - 2026-12-29

### Ajouté

- « Rogner » (X) : un cadre sur l'image, puis « Enregistrer une copie » n'écrit que cette partie, valeurs inchangées.
- WebP, AVIF, JPEG XL, JPEG 2000 et GIF, en 8 et 16 bits, avec profil et orientation. Animation : première image, nombre dit.
- TGA, PCX, PBM, PGM, PPM et ICO.
- TIFF 1, 2 et 4 bits, à palette, entiers signés ou de 32 bits, flottants. Valeurs étalées pour l'écran, étalement écrit dans la barre d'état, valeurs du fichier sous le pointeur.
- CMJN (TIFF et JPEG) et Lab, convertis pour l'écran.
- PNG 1 bit.
- La navigation du dossier prend aussi btf, tf8, jpe, jfif et apng.
- Bruts DNG, CR2, CR3, ARW, RAF, ORF et RW2 : aperçu de l'appareil, comme le NEF, avec ses dimensions si elles diffèrent du brut.
- EXR et FITS.
- PSD et PSB (image aplatie), XCF en mode normal.
- SVG et SVGZ, retracés à chaque zoom, sans accès au réseau ni à d'autres fichiers.
- Lames SVS et NDPI, par zones, avec les niveaux du fichier.

### Modifié

- NEF : le plus grand aperçu est montré même s'il est plus petit que le brut, avec les deux dimensions.

### Corrigé

- PNG et HEIF en courbe PQ ou HLG : refusés avec un message, au lieu d'être montrés avec une courbe ordinaire.
- JPEG XL à pertes d'un profil large : les couleurs transposées en BT.2100 sont dites.
- TIFF à canaux supplémentaires : le nombre de canaux montrés est dit.
- DNG et autres bruts bâtis sur TIFF : la vignette de la première page s'ouvrait à la place de l'image, sans le dire.
- APNG : le nombre d'images est dit.
- AVIF : « Format non géré » ou ouverture, au lieu de « Fichier défectueux ».

## [1.2.0] - 2026-12-24

### Ajouté

- « Infos » : prise de vue (date, auteur, droits, appareil, objectif, focale, vitesse, ouverture, ISO, logiciel), lue dans l'EXIF, le XMP et l'IPTC.
- « Recaler », en comparaison : décalage au pixel et rotation fine d'une image sur l'autre, dimensions différentes comprises.
- « Accélérer des fichiers du dossier… » : plusieurs TIFF choisis dans une liste, traités l'un après l'autre avec les mêmes contrôles. Un échec laisse le fichier d'origine et passe au suivant.
- « Infos » en comparaison : une colonne par image, lignes différentes signalées par « ≠ ».
- « Infos » : un clic sur une valeur la copie.
- BMP, de 1 à 32 bits par pixel, palettes et RLE compris.

### Modifié

- Copie aux tons recalculés : toujours en 16 bits. Depuis un Adobe RGB 8 bits, un canal sombre pouvait s'écarter de l'affichage de 10 niveaux.

### Corrigé

- Copie « Ouverture rapide » d'une image pivotée ou retournée, sans réglage de tons : les niveaux réduits de la pyramide étaient faux, ou la copie s'interrompait. La pleine définition était juste. Les copies de ce type faites avec la 1.0.0 ou la 1.1.0 sont à refaire.
- Différence de deux images dont une seule a le contraste local : résultat faux, ou arrêt brutal de Dépoli dans une grande fenêtre.
- Nom de fichier contenant des balises : montré tel quel.
- Fenêtre de mise à jour : notes de version mises en forme.

## [1.1.0] - 2026-12-24

### Ajouté

- « Accélérer l'ouverture de ce fichier… », pour un TIFF de plus de 256 Mio sans pyramide : la pyramide s'ajoute au fichier lui-même, qui garde son nom, ses octets, sa date et ses attributs. Après une coupure, Dépoli remet l'original, propose « Terminer » ou retire le fichier provisoire. L'opération se fait en fond, après confirmation, et le nouveau fichier est comparé à l'original avant de le remplacer. Linux seulement, sur disque local ou partage SMB ; refusé sur NTFS, exFAT, FAT et les autres partages, et pour un fichier d'un partage qui porte des données annexes de Windows ou de macOS.
- Préchargement du dossier : ouvrir une image suffit, les autres se préparent en mémoire en version réduite à la taille de l'écran. Passer de l'une à l'autre ne demande plus de lecture ; l'image complète remplace l'« Aperçu » dès que le défilement s'arrête.
- Fichiers de plus de 256 Mio : un aperçu TIFF se prépare aussi, tiré de la pyramide du fichier ou, à défaut, d'un échantillon de ses lignes.

### Modifié

- Les images quittées ne restent en mémoire qu'en version réduite ; les valeurs, la pipette et les copies attendent l'image complète.

## [1.0.0] - 2026-12-23

Première version publiée.

### Ajouté

- Formats : TIFF 8 et 16 bits (BigTIFF compris), JPEG, PNG, HEIC et HEIF, aperçu JPEG des NEF, RTI (PTM, HSH, Relight).
- Affichage : un pixel du fichier par pixel d'écran à 100 %, profils ICC du fichier et de l'écran, valeurs lues dans le fichier.
- Pendant un mouvement, finesse adaptée à la vitesse de la machine ; rendu exact à l'arrêt.
- Réglages d'affichage : exposition, contraste, négatif, gris, rotation, retournement, grille.
- Comparaison : côte à côte, rideau vertical ou horizontal, bascule, différence amplifiée ; réglages liés ou propres à chaque image.
- Analyse : pipette avec CIELAB (D50), règle, loupe, canaux, contraste local, couleurs décorrélées, histogramme, zones écrêtées.
- RTI : lumière au disque ou au degré, rendus naturel, reflets et relief.
- Copies : TIFF, avec ou sans réglages, en tuiles avec pyramide (au-delà de 3,9 Go, darktable ne les lit pas) ; vue dans le presse-papiers ; « Ouvrir avec… ».
- Installation sans droits d'administration, recherche de mise à jour à la demande.

[Non publié]: https://github.com/murypaul/depoli/compare/v1.4.0...HEAD
[1.4.0]: https://github.com/murypaul/depoli/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/murypaul/depoli/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/murypaul/depoli/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/murypaul/depoli/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/murypaul/depoli/releases/tag/v1.0.0
