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
| `cadre.py` | cadre de rognage, sans Qt : repères, gestes, ce que vise le pointeur |
| `filtres.py` | outils d'analyse sur les couleurs et les tons : `Filtres`, statistiques figées (`Mesure`) |
| `pipette.py` | mesure d'une zone : moyenne, écart type, L*a*b* |
| `applications.py` | applications qui ouvrent un type de fichier (`.desktop`, `mimeapps.list`), ligne de commande |
| `copie.py` | copie : un nouveau fichier, relu puis mis en place sans écrasement ; TIFF (bandes, ou tuiles et pyramide) |
| `original.py` | enregistrer sur l'original : refus, écriture à côté, preuve, échange demandé à `remplacement.py` |
| `inventaire.py` | ce qu'un fichier porte et qu'un fichier neuf n'aura pas (lecture seule) |
| `formats_copie.py` | PNG, JPEG XL, JPEG 2000, WebP, JPEG : ce que chacun porte, écriture, relecture |
| `conteneurs.py` | octets : bloc EXIF, segments JPEG, morceaux PNG, boîtes JP2 |
| `jxl_ecriture.py` | JPEG XL par libjxl (ctypes) |
| `acceleration.py` | pyramide ajoutée à un TIFF : refus, fichier neuf, preuve, attributs |
| `remplacement.py` | **seul module qui remplace un fichier de l'opérateur** : renommages sans écrasement, reprise après un arrêt |
| `tiff_brut.py` | répertoires TIFF octet par octet, sans interprétation |
| `miseajour.py` | **seul module qui contacte le réseau** : dernière version, téléchargement, contrôle, installation |
| `systeme.py` | appels au système sans Qt : mémoire disponible, renommage sans remplacement, attributs d'un fichier |
| `textes.py` | tous les textes à l'écran |
| `compiler.py` | compile le noyau |

| `noyau/` | Rôle |
|---|---|
| `__init__.py` | chargement ctypes, découpage du travail entre fils |
| `commun.h` | lecture d'un pixel en lumière linéaire, partagée |
| `rendu.c` | pixels d'écran depuis l'image décodée, marques d'écrêtage |
| `niveaux.c` | niveaux de pyramide, marques et histogramme |
| `copie.c` | tons d'une copie enregistrée, en 16 ou 8 bits |
| `rti.c` | éclairage d'un RTI, réductions des coefficients |
| `filtres.c` | couleurs décorrélées, contraste local, quantification et différence des codes flottants |

| `lecture/` | Rôle |
|---|---|
| `fichier.py` | `charger()` : point d'entrée, aperçu des fichiers longs à lire |
| `formats.py` | reconnaissance au contenu ; TIFF, PNG, JPEG, HEIF, BMP : en-tête, contrôles, décodage ; refus des bruts et des vignettes en première page |
| `courants.py`, `jxl.py` | WebP, AVIF, JPEG XL (libjxl par ctypes), JPEG 2000, GIF |
| `anciens.py` | TGA, PCX, PNM, ICO |
| `tiff_valeurs.py` | TIFF à palette, CMJN, Lab ou d'une profondeur autre que 8 et 16 bits : lu en entier |
| `etalement.py`, `conversion.py`, `origine.py` | valeurs étalées sur 16 bits ; CMJN et Lab vers sRGB ; valeurs du fichier gardées à part |
| `bmp.py` | décodeur BMP : palettes, champs de bits, RLE ; un alpha n'est lu que s'il est déclaré |
| `bruts.py` | aperçu JPEG intégré des bruts : structures TIFF, boîtes d'un CR3, en-tête RAF |
| `science.py` | EXR (libopenexr) et FITS |
| `retouche.py` | PSD et PSB aplatis ; XCF en mode normal, composé ici |
| `vectoriel.py` | SVG réécrit sans référence externe, puis tracé par zones à l'échelle de l'écran dans le fil `Lecteur` |
| `segments.py` | TIFF bande par bande ou tuile par tuile |
| `zones.py` | TIFF dont les valeurs restent dans le fichier : `HorsMemoire`, `ImageZones`, fil `Lecteur`, parcours du fichier |
| `charge.py` | image décodée (`Charge`), pyramide, profil |
| `rti.py`, `rti_fichiers.py` | modèle d'un RTI et lecture des fichiers PTM, HSH, Relight |
| `prise.py` | prise de vue montrée dans « Infos » : EXIF, XMP, IPTC, lus dans leur propre fil, panneau ouvert seulement, pour une image ou les deux comparées ; ni GPS, ni date de modification ; auteur et droits : tous les champs qui ne se répètent pas |
| `chargeur.py`, `analyse.py`, `fils.py` | fils de lecture et de calcul ; préchargement du dossier |
| `dossier.py`, `balises.py`, `memoire.py`, `erreurs.py` | images d'un dossier, métadonnées TIFF, budget de mémoire, causes d'échec |
| `elagage.py` | XMP et IPTC d'une copie rognée |

| `interface/` | Rôle |
|---|---|
| `fenetre.py` | assemble les composants, porte les commandes, glisser-déposer |
| `navigation.py` | images affichées, dossier parcouru, demandes aux fils |
| `vue.py`, `dessin.py` | zone d'image : géométrie, souris, dessin, copie de la vue ; grille, règle, pipette et messages |
| `finesse.py` | cran d'allègement des rendus en mouvement, d'après leur durée (sans Qt) |
| `barres.py`, `flottants.py` | barres ; éléments posés sur l'image |
| `clavier.py`, `menus.py` | raccourcis, menus |
| `comparaison.py`, `lumiere.py`, `analyse.py`, `infos.py`, `aide.py`, `accueil.py` | étiquettes et rideau, lumière d'un RTI, panneau Analyse, panneau Infos, raccourcis et « À propos », écran vide et zones de dépôt |
| `miseajour.py` | fenêtre « Mise à jour » |
| `enregistrement.py` | dialogue « Enregistrer » (copie ou original), confirmation, fil d'écriture, avis |
| `rognage.py` | outil « Rogner » : cadres par image, souris, tracé, panneau |
| `acceleration.py` | confirmation, choix dans le dossier (examen dans un fil à part), file en mémoire, fil et avis d'« Accélérer l'ouverture », reprise à l'ouverture d'un dossier |
| `widgets.py`, `style.py`, `pictogrammes.py`, `bureau.py` | briques communes ; profil d'écran, dossier, navigateur, codes des touches, lancement d'une application |

Les icônes de l'application sont dans `depoli/icones/`, dessinées par `outils/icones.py`.

Les lames SVS et NDPI passent par `formats.lame` : leurs niveaux sont des pages ordinaires, et elles se lisent par zones au-delà de 4096 pixels.

Un SVG (`vectoriel.Vectoriel`) n'a pas de valeurs : `source()` rend le dessin entier réduit en attendant que sa zone visible, tracée à l'échelle exacte, arrive du fil des lectures. QtSvg ne reçoit que la réécriture d'`assainir`, sans référence à un fichier ou au réseau.

## Du fichier à l'écran

1. `Fenetre.ouvrir` passe le chemin à `Navigation`, qui le demande au `Chargeur`.
2. Un fil du chargeur appelle `lecture.fichier.charger` : il rend une `Charge` (pixels et pyramide), une `ImageZones` (TIFF plus grand que le budget) ou un `Rti`. Un fichier long à lire donne d'abord un aperçu ; une image préchargée, sa version allégée.
3. `Vue.montrer` la place. `Vue.composer` rend un tampon par côté affiché avec `rendu.rendre`.
4. `rendu.rendre` choisit le niveau, décrit la source (`Charge.source` : pixels, table d'entrée, réduction, coin d'une zone) et appelle le noyau.
5. Le noyau calcule chaque pixel d'écran : code du fichier, table `il` (lumière linéaire), matrice écran `m`, table `ol` (code d'écran sur 8 bits). `a[6]` mène d'un pixel d'écran à un pixel de l'image : `X = a0 x + a1 y + a2`.

Zoom de 100 % et plus : plus proche voisin ; en dessous : moyenne de surface. Chaque niveau de pyramide est la moitié du précédent, couleur codée en racine carrée de la lumière linéaire, multipliée par l'alpha.

Avec des réglages non nuls : lumière linéaire réduite, négatif en codes sRGB, puis `m` (qui contient gris et exposition), puis courbe d'écran et contraste. Le fond n'est jamais réglé. Rotation et retournements ne sont que dans `a`.

**RTI.** Les coefficients (n, h, w) sur 8 bits se ramènent à trois accumulateurs, puis RVB direct, matrice YCC ou produit par la couleur fixe. `depoli_eclairer` produit les codes sRGB d'une zone, qui suivent ensuite la chaîne ordinaire. Au-delà de 50 % de zoom, le calcul part du niveau 0 ; en deçà, des coefficients réduits pendant un mouvement, puis de l'image entière à l'arrêt.

**HEIF.** pillow-heif, image principale seule. La bibliothèque applique irot, imir et le recadrage ; l'orientation de l'EXIF n'est pas appliquée. 10 et 12 bits : valeurs étendues sur 16 bits (le maximum reste le maximum), lues et affichées dans la profondeur du fichier (`Charge.bits`), copiées sur 16 bits (`Charge.bits_tableau`). Profil : ICC, sinon nclx sRGB ou Display P3 ; un autre nclx donne « Couleur approchée ». Un fichier dont une boîte dépasse la fin est refusé avant décodage : libheif peut rendre des tuiles vertes sans erreur. Une donnée abîmée à l'intérieur d'un fichier complet n'est pas détectée. L'annulation ne coupe pas le décodage en cours.

**Valeurs traduites.** Le noyau ne lit que des codes non signés de 8 ou 16 bits. Quand le fichier contient autre chose, `Charge.valeurs` est la traduction affichée et `Charge.origine` (`lecture/origine.py`) garde les valeurs du fichier : pointeur, pipette et copie les lisent ; histogramme, zones écrêtées, L*a*b* et ouverture rapide ne sont pas proposés ; la différence de deux étalements différents est refusée. Ces TIFF sont lus en entier : ni lecture par zones ni aperçu. Une famille nouvelle rend le même n-uplet que `formats.decoder`, avec l'origine en huitième élément s'il le faut, et passe par `etalement.etaler` pour des valeurs flottantes.

**AVIF, JPEG XL.** AVIF : pixels par imagecodecs (profondeur du fichier), profil et orientation par Pillow, courbe HDR et profondeur lues dans les boîtes. JPEG XL à pertes d'un profil que libjxl ne sait pas rendre : primaires BT.2100, courbe sRGB, 16 bits.

**Comparaison.** Une seule `Vue`, deux images, un côté actif (rideau horizontal : `couche`, bandes de rangées au lieu de colonnes ; « Même image » : le même fichier des deux côtés, à régler séparément en ouvrant le cadenas) ; zoom et position sont communs, dans le sens de l'écran (voir l'en-tête de `vue.py`). Chaque côté a ses aides (`Aides` : orientation, tons, lumière et rendu RTI, grille, zones écrêtées). Cadenas fermé (à chaque nouvelle comparaison), une commande change les deux ; ouvert, le côté actif. Refermer ne change rien. Chaque côté a son volet (rectangle de centrage et bande de colonnes calculée) : côte à côte, deux rectangles ; rideau, le même rectangle coupé en deux bandes.

**Recalage.** Un décalage et un angle par côté, rangés en mémoire par paire d'images (`Vue.recalages`). Seul le passage entre l'image et son repère tourné change (`_affine`, `vers_vue`) : `u - D/2 = pose . (R(angle) (X - C) + d)`. Sans rotation, le décalage est entier et le 1:1 exact. Avec rotation, un pixel d'écran prend le pixel de l'image le plus proche au 1:1 et au-delà, et la moyenne de sa boîte englobante en réduction ; la demi-définition des mouvements est écartée. Une paire recalée, ou dont l'outil est ouvert, est calée (`cale`) : zoom commun et position mesurée sur la taille du côté 0, pour un écart constant en pixels même entre images de dimensions différentes ; la différence y porte sur la partie commune. Ouvrir puis refermer l'outil sans rien recaler rend la vue d'avant. L'angle et le décalage montrés sont ceux de l'écran (`recalage_vu`), quelle que soit la pose.

**Très gros fichiers.** Un TIFF tuilé ou pyramidal plus grand que le budget garde en mémoire un niveau de fond ; le fil `Lecteur` lit les segments visibles. Les seuils sont dans `lecture/fichier.py`, `lecture/memoire.py` et `lecture/zones.py`.

## Préchargement du dossier

`Chargeur` garde deux réserves en mémoire ; rien n'est écrit sur le disque.

- **Complètes** (`_cache`, budget `memoire.budget_defaut`) : les images affichées et leurs voisines immédiates.
- **Allégées** (`_allegees`, `memoire.reserve_allegees` : un seizième de la mémoire, 1 Gio au plus) : le reste du dossier.

**Image allégée** (`charge.alleger`) : une `Charge` dont `niveaux` commence au niveau utile, sans les valeurs du fichier. `apercu` = (2^n, 2^n) : valeurs, pipette, copies et analyse la refusent, la mention « Aperçu » s'affiche, `bits` reste celui du fichier. C'est un nouvel objet : la complète affichée n'est pas touchée. Au niveau 0, la réserve garde l'image complète elle-même : ni relecture ni mention.

**Niveau utile** (`charge.Cible`, `Vue.cible`) : celui que lit l'image entière dans une vue couvrant tout l'écran, en pixels physiques, sous le quart de tour en cours. L'image entière d'une allégée est donc identique au pixel près. La cible change avec l'écran ou le quart de tour : les images devenues trop grossières sont relues.

**Ordre** : affichées, voisines (dans le sens du dernier défilement d'abord), suite du dossier dans ce sens, puis l'autre côté.

**Plafond.** D'après le poids moyen des images lues, un dossier qui ne tient pas passe un niveau plus grossier, une fois pour toutes tant que la cible reste. S'il ne tient toujours pas, la lecture s'arrête à la première image qui ne tient pas avec toutes celles qui la précèdent ; la réserve avance avec l'image affichée. Rien n'est relu en boucle.

**Lecture complète** d'une allégée affichée, et de ses voisines : après 150 ms sans changement d'image (`chargeur.DELAI`). Une image absente de la mémoire est lue sans délai. Une lecture pour l'image affichée abandonne les lectures de la suite ; pendant l'attente, une seule lecture de la suite reste permise. Tant qu'une voisine se lit, aucune lecture de la suite ne commence.

**Longs fichiers** (256 Mio et plus). Non affiché, un long fichier n'est jamais lu en entier : la réserve n'en prend qu'un aperçu, `fichier.decrire` (en-tête seul) puis `fichier.apercevoir`, les mêmes que l'aperçu d'une ouverture.

- TIFF avec pyramide : un niveau du fichier, à son rang dans l'ordre ci-dessus.
- TIFF sans pyramide : des lignes échantillonnées (`Plan.echantillonner`), après tout le reste du dossier ; retirées les premières quand la place manque.
- Autre format, ou TIFF sans aperçu possible : rien.

L'aperçu (`apercu` sans `niveaux`) est réduit vers le niveau de l'écran, puis sous le quart de la réserve (`charge.ajuster`), sinon abandonné. Son poids n'entre pas dans le poids moyen du dossier. Affiché, il est suivi de l'ouverture ordinaire (image entière, ou lecture par zones) après 150 ms. Un long fichier quitté reste en réserve allégé, sous le même quart.

**Hors préchargement** : images lues par zones (hors aperçu d'un long fichier), RTI. Un fichier illisible est passé sous silence ; le message vient quand on l'affiche. Mémoire faible : réserve rendue, reprise au changement d'image suivant.

## Outils d'analyse

Éteints à l'ouverture, sans coût : le rendu suit alors le chemin ordinaire. Ils sont propres à chaque côté (`Aides.filtres`, `Aides.regle`) et suivent le cadenas. Rien n'en est mémorisé ni enregistré dans une copie.

- **Canal isolé** : dans la matrice de rendu. C'est le canal du fichier, en lumière linéaire, pas celui de l'écran.
- **Couleurs décorrélées et contraste local** : chemin flottant de `rendu.c` (codes d'écran sur 4 flottants, le quatrième vaut 0 sur le fond), puis `filtres.c`. Seule la fenêtre est calculée, avec une marge de 32 pixels pour le contraste local.
- **Couleurs décorrélées** : moyenne et covariance des codes de la partie visible du côté actif, mesurées au premier dessin puis figées ; écart type de 0,2 sur chaque composante principale. Liés, les deux côtés reçoivent la même transformation. Image grise (moins de 2 niveaux entre canaux) : sans effet. Tant que des zones d'un fichier manquent, la mesure reste provisoire.
- **Contraste local** : sur la luminance des codes, `dose x 0,18 x (Y - moyenne) / (écart type + 0,04)`, voisinage de 65 x 65 pixels, ajouté aux trois canaux. Sommes entières glissantes : ni pavés ni dépendance au cadrage. Le rayon est en pixels d'écran : le coût ne dépend pas du zoom et l'effet garde la même taille à l'écran ; il change donc avec le zoom.
- **Différence** : |A - B| des codes d'écran de chaque côté, multiplié par le facteur. Refusée si les tailles affichées diffèrent.
- **Bascule et différence** : modes de la vue où les deux volets sont la vue entière (`SUPERPOSES`).
- **Loupe** : un second rendu de 321 x 321 pixels au zoom 1, avec les aides du côté visé.
- **Règle** : points au centre de pixels de l'image ; traits et étalonnages rangés par image (chemin, taille, signature), en mémoire. La résolution du fichier ne sert jamais.

## Pipette, copie de la vue, « Ouvrir avec… »

**Pipette.** Carré de 1, 3, 5, 11, 31 ou 101 pixels du fichier, tronqué aux bords. Il suit le pointeur ; Maj+clic le fige (le clic, la règle et le glisser gardent leur rôle). Moyenne et écart type (de population) portent sur les codes du fichier, dans sa profondeur ; l'alpha n'est pas compté. L*a*b* : chaque pixel passe en lumière linéaire par la table d'entrée de l'image, la moyenne passe par la matrice du profil (XYZ D50). Refusé pour un profil non calculable, et pour un alpha associé translucide. RTI : pas de pipette. NEF : valeurs de l'aperçu JPEG, signalées. Fichier lu par zones : seuls les segments du carré sont demandés (`ImageZones.zone`).

**Copie de la vue** (`Vue.instantane`). La fenêtre est recalculée au rendu exact avec un écran sRGB, puis peinte comme à l'écran, et rognée à l'image visible. Règle, grille, pipette, zones écrêtées, loupe, rideau et côte à côte y sont ; barres, panneaux et mentions n'y sont pas. Les outils d'analyse sont recalculés en codes sRGB ; les couleurs décorrélées gardent les statistiques mesurées à l'écran. Refusée tant qu'un segment manque ou que seul l'aperçu est là. Sous X11 le contenu appartient à Dépoli : il ne survit à la fermeture qu'avec un gestionnaire de presse-papiers (Cinnamon en a un).

**Ouvrir avec…** Le type vient de la base shared-mime-info, par le nom du fichier, avec les types dont il dérive. Les entrées masquées, `NoDisplay`, `Terminal=true` et Dépoli sont écartées. La ligne `Exec` est découpée ici et lancée sans interpréteur de commandes, le fichier en chemin absolu comme argument entier ; une ligne qui place le fichier à l'intérieur d'un argument est écartée. `PYTHONPATH` perd le code de Dépoli. Rien n'est écrit.

## Mouvement et arrêt

Un seul mécanisme. `Vue.composer` demande un rendu `vite` tant que l'image bouge ou qu'un réglage change ; il peut alors être approché. La vue redessine exactement 120 ms après l'arrêt (`REPOS`, `affiner`).

**Règles fixes**, sur toute machine :

- **Outils d'analyse** (couleurs décorrélées, contraste local, différence), sous 100 % : un niveau de pyramide de plus (`charge.allege`). Fichier lu par zones : de même ; sans niveaux exacts en mémoire ni pyramide dans le fichier, il n'y a rien de plus grossier à lire.
- **RTI** : coefficients réduits en réduction, et un niveau plus grossier quand le calcul juste approcherait 16 ms.

**Finesse** (`interface/finesse.py`). La vue chronomètre ses rendus en mouvement et en tire un cran pour le suivant :

| Cran | Ajoute |
|---|---|
| 0 | rien : les règles fixes |
| 1 | un niveau de pyramide pour tout rendu réduit |
| 2 | demi-définition d'écran : un pixel calculé pour 2 x 2 affichés (`rendu._Demi`, `depoli_doubler`) |

- Sous 100 % : crans 0, 1, 2, seuil 22 ms. À 100 % et plus, crans 0 et 2 seulement, seuil 33 ms : un niveau de pyramide n'y ferait rien gagner.
- Descente quand 2 des 3 derniers rendus dépassent le seuil. Remontée après 1 s au moins, si la durée prévue (gain mesuré à la descente) tient sous 80 % du seuil ; une remontée qui ne tient pas double le délai (60 s au plus). Après 30 s sous le demi-seuil, essai malgré la prévision.
- Un réglage par combinaison : agrandi ou réduit, disposition, image (type et taille), outils. Il survit au changement d'image de même taille.
- La grille des blocs part du coin de l'image : les bords ne bougent pas entre mouvement et arrêt, et à un zoom pair les pixels sont identiques.
- Pas de demi-définition pour un fichier lu par zones sans niveaux en mémoire.

**Jamais d'un rendu approché** : copie de la vue, loupe, statistiques des couleurs décorrélées (le dessin qui les mesure est exact), valeur et couleur relevées sous le pointeur (le relevé attend le rendu exact). Pipette, règle et enregistrement lisent les valeurs du fichier.

Le seuil de 16 ms de `test_durees.py` porte sur le rendu en mouvement. Le rendu exact à l'arrêt y est affiché sans seuil. Il s'allonge d'environ 20 % quand la machine calcule sans pause depuis plus de 28 s (limite de puissance du processeur). Le même fichier vérifie, sur 2 coeurs, 33 ms au plus en médiane en mouvement. Un processeur modeste est plus lent que deux coeurs d'une grosse machine : c'est là que les crans servent.

## Machine modeste

- **Fils** : les coeurs permis au processus (`os.sched_getaffinity`), tous jusqu'à 4, les trois quarts au-delà (`noyau.nombre_de_fils`). Le parcours d'analyse en prend la moitié.
- **Mémoire** (`memoire.a_l_aise`, sur `MemAvailable`) : une voisine et le dossier ne sont préchargés, et les images quittées ne sont gardées, que s'il reste, au-delà de la réserve de 512 Mio, quatre fois la taille de l'image affichée (512 Mio au moins). Tant que cette taille est inconnue : 2 Gio. Le cache des segments est borné au quart de la mémoire libre. L'image demandée n'est pas concernée.

## Fils d'exécution

| Fil | Fait |
|---|---|
| interface (Qt) | widgets, rendu (le noyau répartit les lignes entre des fils à lui) |
| `Chargeur` (2) | image affichée d'abord, puis voisines et dossier ; liste du dossier |
| `Lecteur` | segments des images lues par zones |
| `Analyse` | zones écrêtées et histogramme, avec avancement et abandon |
| écriture | une copie ou une accélération à la fois ; l'accélération, en priorité basse, attend les lectures de l'écran |
| mise à jour | recherche, ou téléchargement et installation |

Les fils de fond ne touchent jamais un widget : ils émettent des signaux, reçus en file d'attente par le fil de l'interface.

## Règles à ne pas casser

- Les fichiers ouverts ne sont jamais modifiés, sauf par « Accélérer l'ouverture » ou « Enregistrer » sur l'original, demandés par l'opérateur. `copie.py`, `acceleration.py` et `original.py` n'écrivent que des fichiers neufs ; seul `remplacement.py` renomme ou supprime un fichier de l'opérateur, et rien n'est jamais écrasé. Seule autre écriture : `miseajour.py` (téléchargement dans un dossier privé, journal, lancement de `installer.sh`). Hors de lui, seul « Ouvrir avec… » lance un programme (`bureau.lancer`).
- Aucun accès au réseau, sauf la mise à jour demandée : seul `miseajour.py` l'importe, seule sa fenêtre importe `miseajour.py`, seul le menu « ? » ouvre cette fenêtre. Ni minuteur, ni vérification au démarrage. `tests/test_garanties.py` l'établit.
- Le fil de l'interface ne lit jamais un segment.
- L'origine de l'image tombe sur un pixel physique entier (`Vue.origine`) : le 1:1 est exact à toute échelle.
- `Vue.point_image` refait le calcul du noyau : même formule ; le noyau se compile sans `-ffast-math` ni contraction des flottants.
- Réglages à zéro : sortie identique octet à octet à celle du chemin neutre.
- Un tableau n'est alloué qu'après `memoire.exiger`.
- Une image n'est affichée que du côté qui porte son chemin.
- Un traitement nouveau des tons se prouve contre `tests/reference.py`, écrit sans le code testé.

## Installation et mise à jour

`installer.sh` range dans son dossier (`~/.local/share/depoli`, `DEPOLI_APP`, ou celui de l'installation en place) :

```
versions/<n>/code        sources, noyau compilé, fichier INSTALLATION
versions/<n>/env         lien vers un environnement
environnements/<somme>.* Python et dépendances, partagés tant qu'elles ne changent pas
courante                 lien vers versions/<n>
```

La nouvelle version est construite à côté, essayée (compilation, import, démarrage hors écran), puis `courante` bascule d'un seul renommage. La commande `~/.local/bin/depoli` résout ce lien au lancement : une fenêtre ouverte garde sa version. Le script ne supprime rien ; il liste les versions qui ne servent plus.

La mise à jour lit `releases/latest` sur l'API de GitHub (User-Agent `depoli`, sans version). Elle exige l'archive `depoli-X.Y.Z.tar.gz` jointe à la version, sur un hôte de GitHub, dont la somme SHA-256 égale le champ `digest`. L'archive n'admet que fichiers et dossiers sous `depoli-X.Y.Z/`. Son `installer.sh` est ensuite lancé ; sa sortie va dans `~/.local/state/depoli/mise-a-jour.log`. Si les dépendances ont changé, `pip` les prend sur PyPI ; `pip` envoie à PyPI sa propre description du système. `INSTALLATION` absent (clone) : recherche seulement.

Publier : `CHANGELOG.md` (Keep a Changelog) daté, numéro dans `depoli/__init__.py` (Semantic Versioning), commit, étiquette `vX.Y.Z`, `outils/archive.sh`, puis joindre l'archive à la version GitHub, avec les notes de `outils/notes.sh`. Les notes de version s'affichent en Markdown mis en forme ; leur HTML reste du texte, aucune image n'est chargée, les liens ne s'ouvrent pas.

## RTI

Formats : PTM (LRGB, RGB, compressé JPEG), HSH (`.rti`, `.hsh`, 1, 4 ou 9 termes), dossier Relight (`info.json` : ptm et hsh en rgb ou lrgb, rbf en mycc). Un dossier Relight s'ouvre par son `info.json` ou par dépôt du dossier. PTM compressé JPEG : lu d'après le code de Relight, jamais essayé sur un fichier réel.

- Lumière : disque en haut à droite, ou Ctrl+glisser sur l'image ; du centre au bord, la hauteur baisse régulièrement de 90° à 0°. Curseurs d'azimut et de hauteur, au degré. Azimut : 0° en haut de l'écran, sens horaire. Hauteur sur le plan de l'image (90° : de face). La lumière reste attachée à l'objet quand l'affichage tourne.
- Naturel : le modèle du fichier, sRGB supposé.
- Relief : normales en fausses couleurs (x rouge, y vert, z bleu ; plat : 128, 128, 255). Normale : solution de trois luminances du modèle sous des lumières à 45° de hauteur, azimuts 90°, 210° et 330°.
- Reflets : (1 - f) x naturel + f x max(n . h, 0)^16, sur les codes sRGB ; h : demi-direction entre la lumière et l'oeil ; f : force, 50 % au départ.
- Ni histogramme ni zones écrêtées. Valeur sous le pointeur : « Calculé ». Copie : TIFF 8 bits du rendu en cours.
- Pendant un mouvement, en réduction, le rendu part de coefficients réduits (voir « Mouvement et arrêt »).

## Enregistrer une copie

Copie du côté actif : mêmes canaux, profil ICC et résolution repris, pixels debout (orientation 1), première page seulement. Le format suit l'extension (`formats_copie.du_nom`) ; celui de l'original est proposé s'il peut porter l'image, sinon TIFF (deflate, prédicteur). Nom proposé : `<nom>_copie.<ext>`, numéroté s'il est pris ; aucun nom existant n'est accepté, à la casse près. Le dernier format choisi n'est pas retenu.

- Rotation et retournement : pixels de l'original, réarrangés.
- Tons (non cochés d'avance) : recalculés depuis les valeurs du fichier, dans son profil, dans l'ordre de l'écran (négatif, gris, exposition, contraste), et écrits en 16 bits (8 en WebP et JPEG, arrondis une seule fois par le noyau) même depuis un fichier de 8 bits : dans un canal sombre, un pas de code Adobe RGB 8 bits vaut jusqu'à 13 niveaux d'écran. Sur un écran sRGB, la copie s'écarte de l'affichage d'au plus 2 niveaux sur 255 (mesuré : 1). Exceptions : couleurs hors gamut sRGB ; valeurs qui dépassent le maximum du fichier après exposition. Profil à tables ou illisible : tons non proposés.
- Métadonnées reprises : EXIF et GPS, XMP, IPTC, date, auteur, droits, description, appareil, logiciel, champs de Windows. Non reprises : note du fabricant, interopérabilité, dimensions EXIF, vignettes, ressources Photoshop hors IPTC, balises GeoTIFF, GDAL et privées, descriptions de tifffile, ImageJ ou OME, autres pages, commentaire JPEG, XMP étendu.
- HEIF : EXIF et XMP repris ; un profil décrit en nclx est écrit en ICC.
- Pas de copie : NEF, canaux supplémentaires autres qu'un alpha.

### Autres formats que le TIFF

| Format | Écrivain | Profil | EXIF, XMP | IPTC | Résolution | Refusé |
|---|---|---|---|---|---|---|
| PNG | imagecodecs, morceaux ajoutés | iCCP | eXIf, iTXt | perdu | pHYs, EXIF | alpha associé, côté de plus de 1 000 000 |
| JPEG XL | libjxl | flux (perdu si son espace n'est pas celui de l'image) | boîtes Exif, xml | perdu | EXIF | |
| JPEG 2000 | imagecodecs, boîtes récrites | colr | boîtes uuid | boîte uuid | res, EXIF | |
| WebP | imagecodecs, conteneur récrit | ICCP | EXIF, XMP | perdu | EXIF | gris, alpha associé, côté de plus de 16383 |
| JPEG | imagecodecs, segments ajoutés | APP2, en plusieurs segments | APP1, perdu au-delà de 64 Ko | APP13 | JFIF, EXIF | alpha, côté de plus de 65500 |

- Refusés partout sauf en TIFF : valeurs propres au fichier (flottants, signés, 32 bits), TIFF dont le blanc vaut 0 (sauf tons recalculés), image hors mémoire dont le cadre ne tient pas.
- L'image est écrite d'un bloc, en mémoire ; la place est demandée avant de lire (`formats_copie.exiger`). Les encodeurs PNG, JPEG 2000, WebP et JPEG ne s'interrompent pas : l'annulation prend effet après eux, et aucun fichier ne reste.
- Relecture par le décodeur de Dépoli : forme, profondeur, orientation, alpha, profil, et les valeurs (sauf JPEG). Recopie JPEG : octets comparés, décodage et orientation relus.
- Les métadonnées qu'un format peut perdre sont lues hors du fil de l'interface (`enregistrement.Metadonnees`) ; « Enregistrer la copie » attend (sauf en TIFF, où la liste arrive sans retenir le bouton).
- JPEG vers JPEG sans rognage ni tons (`conteneurs.jpeg_tourne`) : les octets de l'original, où seule l'orientation change (EXIF, XMP principal ; la miniature si elle avait la même). Le XMP étendu n'est pas touché : le principal en porte le condensat. Sans balise, le répertoire principal de l'EXIF est recopié en fin de bloc avec elle ; aucune autre position ne change. L'index d'un MPO suit.
- JPEG 2000 à profil ICC : à la lecture, la boîte du profil est neutralisée avant le décodage, sinon le décodeur convertit les valeurs vers sRGB.

Le fichier s'écrit sous un nom provisoire (`.<nom>.depoli-xxxxxxxx.partiel`), est relu, puis reçoit son nom sans rien remplacer. Seul un arrêt brutal peut en laisser un.

### Rognage

Un cadre (x, y, largeur, hauteur) compte en pixels de l'image telle qu'elle est lue, orientation EXIF appliquée, avant la pose : seule forme gardée (`Vue.rognage.cadres`, en mémoire, par image) et passée à `copie.enregistrer`. Souris, flèches et panneau travaillent sous la pose, par `cadre.tourner` et `cadre.detourner`. La copie découpe puis pose.

- Image hors mémoire : seuls les segments qui touchent le cadre sont décodés ; la mémoire demandée est celle du cadre. Un cadre qui tient en mémoire se copie sans « Ouverture rapide ». Un fichier en bandes à quart de tour, trop grand, n'est pas proposé à la copie, rognée ou non.
- Métadonnées : sont retirés les dimensions, la zone du sujet et le remplissage de l'EXIF ; du XMP, les dimensions, vignettes, zones repérées, recadrage Camera Raw, panorama et images jointes ; de l'IPTC, les enregistrements 3 à 9 et l'aperçu 2:200 à 202. Un bloc XMP ou IPTC illisible qui porte peut-être un de ces champs est retiré en entier. Sans cadre, rien ne change.
- À l'écran, le voile, les filets et les poignées sont hors du cadre : ses pixels ne changent pas. Ils sont absents de la copie de la vue.

### Ouverture rapide

Option de la copie : TIFF en tuiles de 512, deflate et prédicteur, réductions de moitié en SubIFD jusqu'à tenir dans une tuile, BigTIFF si le contenu non compressé dépasse 3,9 Go. Les SubIFD (et non des pages réduites) : GIMP ouvre la seule pleine définition, sans demander quelle page importer ; libvips et Dépoli lisent les niveaux.

- Source : un TIFF hors mémoire (`HorsMemoire`) est lu par bandes de segments entiers ; les autres images viennent de la mémoire. Rotation et retournements se font bande par bande ; un quart de tour d'un fichier en bandes qui ne tient pas en mémoire est refusé.
- Tons : ceux de la copie ordinaire, appliqués à la pleine définition avant réduction.
- Réductions : `noyau.moitie` (lumière linéaire, couleur multipliée par l'alpha), retour aux codes par la courbe inverse du profil ; profil à tables ou illisible : courbe sRGB.
- Les niveaux réduits sont calculés pendant l'écriture de la pleine définition et gardés compressés dans un fichier de réserve sans nom, dans le dossier d'arrivée.
- Place disque vérifiée avant d'écrire, sur le contenu non compressé, réductions comptées deux fois.
- Chaque tuile de chaque niveau est relue.

Lecture ailleurs (essayé) : darktable 5.6.2 lit un TIFF tuilé classique, pas un BigTIFF tuilé.

## Enregistrer sur l'original

`original.enregistrer` écrit l'image modifiée dans le format du fichier, sous le même nom. L'écriture est celle de la copie (`copie.verifier_demande`, `copie.preparer`) ; les contrôles de fichier sont ceux d'« Accélérer » (`acceleration.exiger_fichier`, attributs, partages SMB).

Ordre des pas, et état du disque après un arrêt à ce pas (`a` : nom du fichier) :

| Pas | `a` | `a.depoli-original` | `a_original` | À l'ouverture suivante |
|---|---|---|---|---|
| provisoire créé, écrit, attributs repris, relu et comparé | original | | | provisoire retiré après une heure |
| témoin `.a.depoli-enregistrement` | original | | | témoin retiré après une heure |
| original sous le nom de garde | absent | original | | original remis sous `a` |
| fichier neuf sous `a`, relu en place | neuf | original | | « Terminer » : la garde devient `a_original` |
| case « Garder » : garde renommée | neuf | | original | rien |
| case décochée : garde supprimée | neuf | | | rien |

Un échec à tout pas remet l'original sous son nom. Deux noms d'un même fichier ne sont tenus pour tels, et l'un retiré, qu'avec même numéro, même taille, même date et au moins deux liens (`remplacement.double_nom`) : des partages SMB rendent des numéros peu fiables. La preuve du lot « Accélérer » (le fichier neuf contient tous les octets de l'original) ne vaut pas ici : le témoin vide posé avant le premier renommage fait que « Terminer » nomme l'original au lieu de le supprimer, et `acceleration.terminer` refuse une garde marquée. Sans témoin, sa preuve échoue (octets et date différents) et les deux fichiers restent. Le provisoire a le nom de celui d'« Accélérer » : une seule des deux écritures à la fois sur un fichier, entre deux fenêtres aussi.

- Date de modification : celle de l'écriture, et non celle de l'original comme pour « Accélérer » : les sauvegardes et synchronisations comparent taille et date. Droits, propriétaire, attributs étendus et ACL sont repris ; `<nom>_original.<ext>` garde sa date.
- Preuve : pixels relus du disque comparés à ceux attendus (JPEG recompressé : dimensions, canaux, profil, décodage), puis le fichier en place relu et comparé (SHA-256) au fichier prouvé.
- Refus : voir `original.empeche` (d'après l'image : formats non réécrits, valeurs converties, plusieurs pages, profondeur non conservée, extension en désaccord ; image ou cadre qui ne se lit pas d'un bloc : pas d'écriture par morceaux ni d'ouverture rapide sur l'original) et `original.examiner` (d'après le fichier : pyramide ou image annexe, canal supplémentaire autre qu'un alpha, palette ou transparence par couleur d'un PNG, et les refus de fichier et de disque d'« Accélérer »).
- Après l'écriture : cache du chemin oublié, image relue ; quand elle arrive (`Navigation.au_repos`, `Vue.au_repos`), la pose à l'écran devient la pose courante composée avec l'inverse de la pose écrite (ce qui a été tourné pendant l'écriture reste, une fois) et des tons écrits reviennent au neutre, même changés entre-temps ; cadre écrit effacé, cadre non écrit reporté sous la pose écrite.
- Métadonnées perdues (`inventaire.py`, et `formats_copie.pertes` pour ce qui dépend du format) : nommées dans le dialogue, pour une copie aussi. Non détaillées : HEIF, AVIF, GIF, PSD, XCF et formats anciens.

## Accélérer l'ouverture d'un fichier

Le fichier neuf est écrit sous `.<nom>.depoli-acceleration.partiel` :

1. attributs de l'original posés et contrôlés sur le fichier vide, essai d'un renommage : un refus ne coûte aucune copie ;
2. octets de l'original, à leur place (en-tête laissé à zéro), avec leur SHA-256 ;
3. tuiles des niveaux (512, deflate, prédicteur, boutisme et configuration des plans de la page), calculées comme celles d'une copie (`copie._Reductions`) ;
4. un SubIFD par niveau (`NewSubfileType` 1), puis un répertoire principal : entrées d'origine brutes, plus la balise 330, triées ; page suivante inchangée ;
5. en-tête, en dernier ; `fsync` ; attributs ; fermeture du descripteur d'écriture, réouverture en lecture seule, attributs repris et contrôlés.

Disques admis (`acceleration.DISQUES`) : systèmes de fichiers Linux locaux et partages SMB (`cifs`). Les autres sont refusés avant toute écriture, « Terminer » compris : NTFS ou un autre partage peut porter des données que Linux ne montre pas (flux nommés). Un partage SMB en donne la liste (`systeme.flux_nommes`, ioctl `CIFS_QUERY_INFO`) : fichier qui en porte, ou liste illisible, refus. Le nombre de noms du fichier est aussi demandé au serveur (`systeme.liens_smb`), le client pouvant garder l'ancien. Les deux sont relus juste avant le premier renommage et juste avant la suppression de l'original.

Attributs : propriétaire, droits, attributs étendus listés (ACL POSIX comprises), date de modification, attributs `chattr` (comparés). Sur un partage SMB, lus par leur nom car non listés : `system.cifs_ntsd`, `system.cifs_acl`, `user.cifs.creationtime`, `user.cifs.dosattrib` (ou `smb3`), posés dans cet ordre, seulement s'ils diffèrent. Sur un partage, 2 s avant de contrôler (fermeture différée, attributs gardés par le client).

Preuve, avant remplacement : le fichier neuf relu du disque (position d'origine rétablie, SHA-256 de la première partie égale à celle de l'original relu ; suite égale à ce qui a été écrit), entrées du répertoire, pixels de la pleine définition, chaque tuile de chaque niveau, attributs.

Remplacement (`remplacement.remplacer`) : original inchangé (contenu daté, droits, attributs) ; il est renommé `<nom>.depoli-original` ; le fichier neuf prend le nom ; il est relu en place, ainsi que l'original gardé ; alors seulement l'original est supprimé. Les renommages refusent un nom pris (`renameat2`, à défaut `link` puis `unlink`). Tout échec remet l'original sous son nom.

Verrou (`flock`) : facultatif. S'il empêche un second descripteur de lire (SMB : verrou obligatoire) ou s'il est refusé, l'opération continue sans ; aucune garantie ne repose sur lui.

À la liste d'un dossier :

- `*.depoli-original` dont le nom est libre : il le reprend, après 3 s et sans verrou d'écriture en cours ;
- nom pris : la garde est nommée, avec « Terminer » (`acceleration.terminer`) : octets, entrées, pages ajoutées, attributs, aucun programme qui écrit ; alors seulement la garde est supprimée. Deux noms d'un même fichier : le nom de garde est retiré ;
- provisoire : retiré (`remplacement.nettoyer`) si l'original ou sa garde est là, sans verrou ni programme d'ici qui le tienne, inchangé depuis une heure et entre deux regards.

Au début d'une accélération, le provisoire d'un essai interrompu est retiré aussitôt sur un disque local, après une heure sur un partage.

Refus avant écriture : hors Linux, lien symbolique ou physique, fichier ou dossier protégé (attribut DOS lecture seule compris), garde présente, fichier tenu en écriture par un programme de la machine (`/proc`, revérifié avant le remplacement et avant la suppression), plusieurs pages, balise 330, structure inattendue (valeur hors du fichier, balise répétée), format non géré, canaux supplémentaires, JPEG YCbCr, image de moins d'une tuile, mémoire, plus de 4 Gio en TIFF classique (sur la taille au plus des niveaux), place libre, attribut non reproductible, disque sans renommage exclusif.

## Très gros fichiers

- Fichier de plus de 256 Mio : aperçu marqué « Aperçu », puis l'image complète. Il n'est pas préchargé comme voisine.
- TIFF tuilé ou pyramidal plus grand que le budget de mémoire (quart de la mémoire, 8 Gio au plus) : lu par zones.
- Zones écrêtées et histogramme : si les niveaux exacts tiennent dans le budget, ils sont calculés à l'ouverture avec eux. Sinon rien ne se lance seul ; à la demande (panneau Infos), un passage sur le fichier donne l'histogramme de toutes les valeurs et des marques réduites 2^k fois par maximum (256 Mio au plus). Au 1:1, les zones écrêtées viennent des valeurs de la fenêtre ; entre le 1:1 et 1:2^k, elles sont peintes par blocs de 2^k pixels, et la légende le dit.
- Image qui ne tient pas dans la mémoire disponible, sans tuiles ni pyramide : message chiffré (taille, cause, mémoire nécessaire et disponible). La copie à ouverture rapide reste proposée, sauf segments de plus de 1 Gio ou quart de tour.
- Grande bande non compressée (plus de 1024 lignes) : lue ligne par ligne.

## Tests

`tests/` suit le même découpage (`lecture/`, `interface/`, le reste à la racine). `conftest.py` porte les fabriques de fenêtre et de fichiers, `fabrique.py` et `fabrique_rti.py` les images de synthèse. `faux_github.py` remplace HTTPS : aucun test ne contacte le réseau. `test_installation.py` exécute `installer.sh` dans un dossier personnel jetable (pip remplacé). `test_durees.py` se lance sur une machine au repos (`pytest -s tests/test_durees.py`).
