"""Tous les textes à l'écran, et l'écriture des nombres.

Règles : courts, ils nomment l'action et la touche ; une infobulle ne redit pas un libellé."""
APPLICATION = 'Dépoli'
QUITTER = 'Quitter'

DEPOSER = 'Déposer une image'
OUVRIR_BOUTON = 'Ouvrir…'
OUVRIR = 'Ouvrir'
OUVRIR_TOUCHE = 'Ouvrir (Ctrl+O)'
TITRE_OUVRIR = 'Ouvrir une image'
FILTRE = ('Images et RTI (*.tif *.tiff *.btf *.tf8 *.jpg *.jpeg *.jpe *.jfif *.png *.apng *.heic *.heif *.bmp *.nef '
          '*.dng *.cr2 *.cr3 *.arw *.raf *.orf *.rw2 *.exr *.fits *.fit *.fts *.svs *.ndpi *.psd *.psb *.xcf *.svg '
          '*.svgz *.webp *.avif *.jxl *.gif *.jp2 *.j2k *.jpx *.j2c *.tga *.pcx *.ppm *.pgm *.pbm *.ico *.ptm *.rti '
          '*.hsh info.json);;Tous les fichiers (*)')
PLEIN_ECRAN = 'Plein écran'
PLEIN_ECRAN_TOUCHE = 'Plein écran (F)'
PRECEDENTE = 'Image précédente'
SUIVANTE = 'Image suivante'
UN = '1:1'
UN_BULLE = '1'
ENTIERE_BULLE = 'Ctrl+0'

MENU_UN, MENU_ENTIERE = UN, 'Image entière'
COMPARER_AVEC, CHANGER_IMAGE = 'Comparer avec…', "Changer d'image…"
COPIER, DOSSIER = 'Copier le chemin', 'Ouvrir le dossier'

COMPARER = 'Comparer'
COMPARER_BULLE = 'C'
COTE_A_COTE = 'Côte à côte'
RIDEAU = 'Rideau'
RIDEAU_HORIZONTAL = 'Rideau horizontal'
LIER = 'Lier les réglages'
LIER_BULLE = 'Maj+L'
CHOISIR_FICHIER = 'Choisir un fichier…'
CHANGER = 'Changer…'
REMPLACER = 'Remplacer {}'
COMPARER_DEUX = 'Comparer les deux images'

LECTURE = 'Lecture en cours'
APERCU = 'Aperçu'
APERCU_APPAREIL = "Aperçu de l'appareil"
APERCU_DIMENSIONS = "Aperçu de l'appareil : {} × {}, brut {} × {}"
PIXEL_APERCU = 'Aperçu : {}'
SANS_PROFIL = 'Sans profil : sRGB supposé'
ECRAN_SANS_PROFIL = 'Écran sans profil'
APPROCHEE = 'Couleur approchée'
BITS = '{} bits'
PAGES = '{} pages'
PIXEL_GRIS = 'x {}, y {} : {}'
PIXEL_RVB = 'x {}, y {} : R {} V {} B {}'
ALPHA = ' A {}'

ILLISIBLE = '{}\n{}'
CMJN = 'CMJN non géré'
LAB = 'Lab non géré'
UN_BIT = '1 bit non géré'
FLOTTANT = 'Flottant non géré'
PALETTE_REFUSEE = 'Palette non gérée'
PROFONDEUR = '{} bits non géré'
FORMAT = 'Format non géré'
DEFECTUEUX = 'Fichier défectueux : {}'
TRONQUE = 'données manquantes'
DONNEES = 'données illisibles'
INTROUVABLE = 'Fichier introuvable'
REFUSE = 'Accès refusé'
MEMOIRE = 'Mémoire insuffisante'
TROP_GRAND = 'Image de {} Go, mémoire disponible {} Go'
TROP_GRAND_TIFF = 'Image de {} × {} pixels, {}\nMémoire nécessaire : {} Go, disponible : {} Go'
SANS_TUILES = 'TIFF sans tuiles ni pyramide'
BANDES_HAUTES = 'TIFF en bandes de {} lignes'
RAPIDE_AFFICHE = "Une copie avec « Ouverture rapide » s'affiche"
BANDES_TROP_GRANDES = 'Ouverture rapide impossible : bandes compressées trop grandes'
ROTATION_BANDES = "Ouverture rapide impossible : quart de tour d'un fichier en bandes"
SANS_APERCU = '{} sans aperçu utilisable'
CANAUX_MONTRES = '{} canaux sur {} montrés'
JXL_TRANSPOSE = 'Couleurs transposées en BT.2100'
EXR_VARIANTE = 'EXR à plusieurs parties, profond ou entier non géré'
EXR_SOUS_ECHANTILLONNE = 'EXR en luminance et chrominance non géré'
EXR_LINEAIRE = 'Lumière linéaire'
EXR_CANAL = 'canal {}'
EXR_FENETRE = 'fenêtre de données seule'
ALPHA_NON_APPLIQUE = 'alpha non appliqué'
COPIE_EXR = 'EXR montré en partie : pas de copie'
EXR_COMPRESSIONS = {b'\0': 'Aucune', b'\1': 'RLE', b'\2': 'ZIPS', b'\3': 'ZIP', b'\4': 'PIZ', b'\5': 'PXR24',
                    b'\6': 'B44', b'\7': 'B44A', b'\x08': 'DWAA', b'\t': 'DWAB'}
FITS_COMPRESSE = 'FITS compressé non géré'
FITS_SANS_IMAGE = 'FITS sans image'
FITS_ECHELLE = 'valeurs mises à l’échelle'
APERIO_YCBC = 'JPEG 2000 d’Aperio en YCbCr non géré'
PSD_SANS_APLATIE = '{} sans image aplatie enregistrée'
PSD_TRANSPARENCE = 'Transparence montrée sur blanc'
COPIE_TRANSPARENCE = '{} avec transparence : pas de copie'
BICHROMIE = 'Bichromie montrée en gris'
DESSIN = 'dessin vectoriel'
SVG_COMPLEXE = 'SVG trop lourd ou trop complexe'
SVG_SANS_TAILLE = 'SVG sans dimensions utilisables'
REFERENCES_IGNOREES = 'Références externes ignorées : {}'
COPIE_DESSIN = 'Dessin vectoriel : pas de copie'
PIPETTE_DESSIN = 'Pipette indisponible pour un dessin vectoriel'
HISTOGRAMME_DESSIN = 'Histogramme indisponible pour un dessin vectoriel'
XCF_PRECISION = 'XCF en précision linéaire, flottante ou 32 bits non géré'
XCF_MODE = 'XCF : mode de fusion {} non géré'
XCF_GROUPES = 'XCF à groupes de calques non géré'
XCF_SELECTION = 'XCF à sélection flottante ou calques écrêtés non géré'
XCF_VIDE = 'XCF sans calque visible'
XCF_COMPOSE = 'Calques composés : {}'
COPIE_XCF = 'XCF : calques composés, pas de copie'
COPIE_FITS = 'FITS mis à l’échelle : pas de copie'
VIGNETTE = 'Première page : vignette de {} × {}\nImage de {} × {} non lue'
HDR = 'Image HDR ({}) non gérée'
RECADRAGE = 'AVIF recadré (clap) non géré'
ENCRES = 'Encres autres que CMJN non gérées'
ALPHA_ASSOCIE = 'Alpha associé et valeurs hors de 0 à 1 non géré'

BIT = '1 bit'
BITS_FLOTTANTS = '{} bits flottants'
BITS_SIGNES = '{} bits signés'
MAXIMUM = 'maximum {}'
ETALE = 'Affiché de {} à {}'
NON_NUMERIQUES = ', NaN : {} en noir'
NON_FINIS = ', infinis : {}'
CMJN_PROFIL = 'CMJN converti par son profil'
CMJN_SIMPLE = 'CMJN : conversion simple, sans profil'
LAB_CONVERTI = 'Lab converti en sRGB'
PALETTE = 'Palette'
INDICE = 'indice'
NOMS_CMJN = ('C', 'M', 'J', 'N')
NOMS_LAB = ('L*', 'a*', 'b*')
PIXEL_CANAUX = 'x {}, y {} : {}'
PROFIL_ILLISIBLE = 'Illisible'
PROFIL_AUCUN = 'Aucun'
PROFIL_NON_APPLIQUE = '{} (non appliqué)'
DIFF_ETALEMENTS = 'Différence impossible : étalements différents'
STATISTIQUES_CONVERTIES = 'Histogramme et écrêtage indisponibles : valeurs converties pour l’écran'
LAB_ORIGINE = 'L*a*b* : non calculé sur des valeurs converties'
PIPETTE_PALETTE = 'Pipette indisponible pour une palette'
NON_NUMERIQUES_EXCLUS = 'NaN et infinis non comptés : {}'
TONS_CONVERTIS = 'Valeurs converties pour l’écran : tons non enregistrables'
COPIE_PALETTE = 'Palette : pas de copie'
COPIE_CMJN = 'CMJN : pas de copie'
COPIE_LAB = 'Lab : pas de copie'
COPIE_MAXIMUM = 'Valeur maximale propre au fichier : pas de copie'

TOURNER_GAUCHE = 'Tourner à gauche'
TOURNER_DROITE = 'Tourner à droite'
RETOURNER_H = 'Retourner horizontalement'
RETOURNER_V = 'Retourner verticalement'
AVEC_TOUCHE = '{} ({})'
EXPOSITION = 'Exposition'
CONTRASTE = 'Contraste'
REMETTRE = 'Clic : remettre à {}'
IL = '{} IL'
NEGATIF = 'Négatif'
NEGATIF_BULLE = 'N'
GRIS = 'Gris'
GRIS_BULLE = 'Luminance seule (M)'
GRILLE = 'Grille'
GRILLE_BULLE = 'G'
GARDER = 'Garder'
GARDER_BULLE = "Zoom, position et réglages gardés d'une image à l'autre (K)"
COLONNES = 'Colonnes'
RANGEES = 'Rangées'
UNE_DE_MOINS = '{} : une de moins'
UNE_DE_PLUS = '{} : une de plus'
MODIFIE = 'Affichage modifié'
RETABLIR = 'Rétablir'
RETABLIR_BULLE = 'Retour arrière'

COPIE = 'Enregistrer une copie'
COPIE_MENU = 'Enregistrer une copie…'
COPIE_ROTATION = 'Rotation et retournement'
COPIE_TONS = 'Exposition, contraste, négatif, gris'
COPIE_RECALCULEES = 'Valeurs des pixels recalculées'
RAPIDE = 'Ouverture rapide (tuiles et pyramide)'
RAPIDE_TIFF = 'Ouverture rapide : TIFF seulement'
PLACE = 'Place nécessaire : {} Go au plus, libre : {} Go'
TONS_IMPOSSIBLES = 'Profil non calculable : tons non enregistrables'
COPIE_FICHIER = 'Fichier : {}'
FORMATS = {'tif': 'TIFF', 'png': 'PNG', 'jxl': 'JPEG XL', 'jp2': 'JPEG 2000', 'webp': 'WebP', 'jpg': 'JPEG'}
FORMAT = 'Format'
QUALITE = 'Qualité'
MODIFICATIONS = 'Modifications à écrire'
COPIE_FORMAT = '{} {}, {}'    # format, profondeur, compression
SANS_PERTE, AVEC_PERTE, SANS_RECOMPRESSION = 'sans perte', 'avec perte', 'sans recompression'
REDUITS = '{} bits réduits à 8 bits'
TONS_8_BITS = 'Tons recalculés, arrondis sur 8 bits'
RECOMPRESSE = 'JPEG recompressé'
NON_REPRIS = 'Non repris : {}'
METADONNEES_LECTURE = 'Lecture des métadonnées'
PROFIL_ICC = 'profil ICC'
FORMAT_REFUS = '{} : {}'    # formats, cause
FORMAT_ORIGINE = 'Valeurs propres au fichier'
FORMAT_INVERSE = 'Gris inversé (blanc = 0)'
FORMAT_GRIS = 'Pas d’image en gris'
FORMAT_ALPHA = 'Pas d’alpha'
FORMAT_ASSOCIE = 'Pas d’alpha associé'
FORMAT_COTE = '{} px de côté au plus'
FORMAT_GRAND = 'Image trop grande'
EXTENSION = 'Extension inconnue'
EXIF_PLEIN = 'EXIF trop plein pour y écrire l’orientation'
RAPIDE_ORIGINE = 'Ouverture rapide impossible pour ces valeurs'
COPIE_PAGE = 'Page 1 sur {} seulement'
COPIE_CHANGER = 'Changer…'
COPIE_ANNULER = 'Annuler'
COPIE_VALIDER = 'Enregistrer la copie'
COPIE_CHOISIR = 'Choisir'
NOM_COPIE = '{}_copie'
FILTRE_COPIE = '{} ({})'    # format, motifs
COPIE_EN_COURS = 'Enregistrement en cours'
COPIE_AVANCE = 'Enregistrement : {} %'
COPIE_FAITE = 'Copie enregistrée : {}'
COPIE_ECHEC = 'Copie non enregistrée : {}'
SANS_MODIFICATION = 'Aucune modification'
ROTATIONS = {
    (0, -1, 1, 0): 'Rotation de 90° à droite', (0, 1, -1, 0): 'Rotation de 90° à gauche',
    (-1, 0, 0, -1): 'Rotation de 180°', (-1, 0, 0, 1): 'Retournement horizontal',
    (1, 0, 0, -1): 'Retournement vertical', (0, 1, 1, 0): 'Rotation de 90° à droite, retournement horizontal',
    (0, -1, -1, 0): 'Rotation de 90° à gauche, retournement horizontal',
}
RESUME_EXPOSITION = 'exposition {}'
RESUME_CONTRASTE = 'contraste {:+d}'
RESUME_NEGATIF = 'négatif'
RESUME_GRIS = 'gris'
COPIE_ATTENDRE = 'Image en cours de lecture'
COPIE_APERCU = "{} : aperçu de l'appareil, pas de copie"
NOM_PRIS = 'Ce nom existe déjà'
DISQUE_PLEIN = 'Disque plein'
LECTURE_SEULE = 'Dossier en lecture seule'
DOSSIER_ABSENT = 'Dossier introuvable'
NOM_TROP_LONG = 'Nom trop long'
TROP_GROS_DISQUE = 'Fichier trop gros pour ce disque'
ORIGINAL_ABSENT = 'Original introuvable'
ORIGINAL_CHANGE = 'Original modifié depuis son ouverture'
ORIGINAL = 'Original : {}'
METADONNEES = 'Métadonnées de l\'original illisibles'
CANAUX = 'Canaux supplémentaires : copie impossible'
VERIFICATION = 'Relecture différente de l\'image'
DOSSIER_SANS_GARANTIE = 'Ce disque ne garantit pas l\'écriture sans écrasement'

ACCELERER = "Accélérer l'ouverture de ce fichier"
ACCELERER_MENU = ACCELERER + '…'
ACCELERER_NOTE = 'Le fichier sera remplacé : pixels identiques, fichier différent'
ACCELERER_SOMME = 'Sa somme de contrôle change'
ACCELERER_AJOUT = 'Pyramide ajoutée : {} au plus'
ACCELERER_VALIDER = 'Remplacer le fichier'
ACCELERER_EN_COURS = 'Accélération de {}'
ACCELERER_AVANCE = 'Accélération de {} : {} %'
ACCELERE = 'Ouverture accélérée : {}'
ACCELERE_ANNULE = 'Accélération annulée : {}'
ACCELERE_ECHEC = 'Ouverture non accélérée, {} : {}'
ACCELERER_DOSSIER = 'Accélérer des fichiers du dossier'
ACCELERER_DOSSIER_MENU = ACCELERER_DOSSIER + '…'
ACCELERER_NOTES = 'Les fichiers cochés seront remplacés : pixels identiques, fichiers différents'
ACCELERER_SOMMES = 'Leur somme de contrôle change'
ACCELERER_VALIDER_PLUSIEURS = 'Remplacer les fichiers'
ACCELERER_AJOUTS = 'Pyramides ajoutées : {} au plus'
TOUT_COCHER = 'Tout cocher'
EXAMEN_DOSSIER = 'Examen du dossier…'
AUCUN_A_ACCELERER = 'Aucun fichier à accélérer dans ce dossier'
ACCELERER_RANG = '{} / {} : '
ACCELERE_UN = '{} fichier accéléré sur {}'
ACCELERES = '{} fichiers accélérés sur {}'
ACCELERATION_ARRETEE = ', accélération annulée'
ACCELERE_LIGNE = '{} : {}'
ANNULE = 'annulé'
ET_UN_AUTRE = 'et {} autre'
ET_AUTRES = 'et {} autres'
CONTINUER = 'Continuer'
TERMINER = 'Terminer'
VERIFIER_EN_COURS = 'Vérification de {}'
VERIFIER_AVANCE = 'Vérification de {} : {} %'
ORIGINAL_SUPPRIME = 'Original supprimé : {}'
ORIGINAL_CONSERVE = 'Original conservé, {} : {}'
DIFFERENTS = "Le fichier en place ne contient pas tout l'original"
ATTRIBUTS_DIFFERENTS = 'Attributs différents'
ARRETER_FERMER = 'Arrêter et fermer'
ORIGINAL_REMIS = 'Original remis en place : {}'
ORIGINAL_GARDE = 'Original gardé à côté : {}'
CREATION = 'Date de création non reprise'
PROPRIETAIRE = 'Propriétaire non repris'
LINUX = 'Sous Linux seulement'
LIEN = 'Lien symbolique'
LIENS = 'Fichier à plusieurs liens'
DISQUE = 'Conservation complète non garantie sur ce disque'
FLUX = 'Données annexes de Windows ou macOS : conservation impossible'
PROTEGE = 'Fichier ou dossier protégé'
GARDE_PRESENTE = '{} existe déjà'
PLUSIEURS_PAGES = 'Plusieurs pages'
DEJA_SUBIFD = 'Balise SubIFD déjà présente'
STRUCTURE = 'Structure TIFF inattendue'
YCBCR = 'Couleurs JPEG YCbCr'
CANAUX_PYRAMIDE = 'Canaux supplémentaires'
BANDES = 'Bandes compressées trop grandes'
PETITE = 'Image trop petite'
QUATRE_GIO = 'TIFF classique : plus de 4 Gio avec la pyramide'
ATTRIBUTS = 'Attributs du fichier non reproductibles'
PREUVE = "Relecture différente de l'original"
DEJA_EN_COURS = 'Accélération déjà en cours'
OUVERT_AILLEURS = 'Fichier ouvert en écriture par un autre programme'

ANALYSE = 'Analyse'
ANALYSE_BULLE = 'A'
DECORRELEES = 'Couleurs décorrélées'
REMESURER = 'Remesurer'
GRIS_SANS_EFFET = 'Image grise : sans effet'
CONTRASTE_LOCAL = 'Contraste local'
NOMS_CANAUX = ('Rouge', 'Vert', 'Bleu')
LOUPE = 'Loupe : L maintenue'
PIPETTE = 'Pipette'
ZONE_PX = '{} × {} px'
ZONE_PETITE, ZONE_GRANDE = 'Pipette : zone plus petite', 'Pipette : zone plus grande'
FIGER = 'Figer : Maj+clic'
LIBERER = 'Figée : Maj+clic pour libérer'
ZONE_PLACE = 'x {}, y {} : {} px, {}'
CANAL_MESURE = '{} {} ± {}'
NOMS_MESURE = ('R', 'V', 'B')
GRIS_MESURE = 'Gris'
LAB_D50 = 'L* {}   a* {}   b* {} (D50)'
LAB_PROFIL = 'L*a*b* : profil non calculable'
LAB_ALPHA = 'L*a*b* : couleurs multipliées par l\'alpha'
SRGB_SUPPOSE = 'sRGB supposé'
ALPHA_EXCLU = 'Alpha non compté'
PIPETTE_RTI = 'Pipette indisponible pour un RTI'
COPIER_VALEURS = 'Copier les valeurs'
COPIER_VUE = 'Copier la vue'
VUE_COPIEE = 'Vue copiée : {} × {} px, sRGB'
OUVRIR_AVEC = 'Ouvrir avec…'
AUCUNE_APPLICATION = 'Aucune application'
APPLICATION_ECHEC = 'Application non lancée : {}'
REGLE = 'Règle'
LONGUEUR = 'Longueur en mm'
ETALONNER = 'Étalonner'
NON_ETALONNE = 'Non étalonnée'
ETALONNE = 'Étalonnée sur cette image'
PX = '{} px'
MM = '{} mm ({} px)'
BASCULE = 'Bascule'
BASCULE_BULLE = 'X'
DIFFERENCE = 'Différence'
FACTEUR = '× {}'
MOINS_AMPLIFIE, PLUS_AMPLIFIE = 'Différence : amplification moindre', 'Différence : amplification plus forte'
DIFF_TAILLES = 'Différence impossible : tailles différentes\n{} × {} et {} × {}'
TAILLES_DIFFERENTES = 'Tailles différentes : même position relative'
MENTION_DECORRELEES = 'Fausses couleurs : décorrélées'
MENTION_LOCAL = 'Contraste local'
MENTION_CANAL = 'Canal {} seul'
MENTION_DIFFERENCE = 'Différence × {}'
COPIE_OUTILS = "Outils d'analyse non enregistrés"

ROGNER = 'Rogner'
ROGNER_BULLE = 'X'
ROGNAGE_ENTREE = 'Entrée'
ROGNAGE_CHAMPS = {'x': 'Gauche', 'y': 'Haut', 'largeur': 'Largeur', 'hauteur': 'Hauteur'}
ROGNAGE_RETIRER = 'Retirer le cadre'
ROGNAGE_TRACER = 'Glisser : tracer le cadre'
ROGNAGE_SAISIR = 'Cadre : valeurs à saisir'
ROGNAGE_VUE = 'Espace + glisser : déplacer la vue'
ROGNAGE_HORS = "Cadre hors de l'image"
ROGNAGE_RTI = 'RTI : pas de rognage'
COPIE_ROGNER = 'Rogner ({} × {})'
COPIE_DIMENSIONS = '{} × {} px'
NOM_ROGNAGE = '{}_rognage'
RESUME_ROGNAGE = 'rognage'
RECALER = 'Recaler'
DECALAGE = '{} ; {} px   {}°'
PIVOTS = ('-0,1', '-0,01', '+0,01', '+0,1')
PIVOTS_NOMS = ('Tourner de -0,1 degré', 'Tourner de -0,01 degré', 'Tourner de +0,01 degré', 'Tourner de +0,1 degré')
RECALER_CONSIGNE = 'Glisser ou flèches : déplacer.\nMaj + flèche : 10 pixels'
RECALAGE_ANNULER = 'Annuler le recalage'
MENTION_RECALEES = 'Images recalées'
MENTION_REECHANTILLONNEES = 'Images recalées, rééchantillonnées'

INFOS = 'Infos'
INFOS_BULLE = 'I'
HISTOGRAMME = 'Histogramme'
ECRETEES = 'Zones écrêtées'
LEGENDE_ECRETEES = 'Écrêté : hautes lumières en rouge, ombres en bleu'
CALCUL = 'Calcul en cours'
CALCUL_AVANCE = 'Calcul : {} %'
NON_CALCULE = 'Non calculé'
CALCULER = 'Calculer sur tout le fichier'
ANNULER_CALCUL = 'Annuler le calcul'
ECRETEES_NON_CALCULEES = 'Écrêtage en réduction : non calculé (Infos)'
ECRETEES_CALCUL = 'Écrêtage en réduction : calcul {} %'
LEGENDE_BLOCS = 'Écrêté : hautes lumières en rouge, ombres en bleu, par blocs de {} px'
HISTOGRAMME_ABSENT = 'Histogramme indisponible : mémoire'
ECRETEES_ABSENTES = 'Zones écrêtées indisponibles en réduction : mémoire'
FICHIER = 'Fichier'
DIMENSIONS = 'Dimensions'
DEFINITION = 'Définition'
MPX = '{} Mpx'
PROFONDEUR_LIGNE = 'Profondeur'
PAR_CANAL = '{} bits par canal'
FORMAT_LIGNE = 'Format'
FORMAT_APERCU = "{} (aperçu de l'appareil)"
PROFIL_APPAREIL = '{} (réglage de l\'appareil)'
COMPRESSION = 'Compression'
POIDS = 'Poids'
MO = '{} Mo'
GO = '{} Go'
PROFIL_FICHIER = 'Profil du fichier'
PROFIL_INCORPORE = '{} (incorporé)'
PROFIL_SUPPOSE = 'sRGB (supposé)'
PROFIL_ECRAN = "Profil de l'écran"
PROFIL_SOURCE = '{} ({})'
SANS_PROFIL_ECRAN = 'Aucun : sRGB supposé'
RESOLUTION = 'Résolution'
PPP = '{} ppp'
IMPRESSION = "Taille d'impression"
CM = '{} × {} cm'
PRISE = 'Prise de vue'
PRISE_LECTURE = 'Lecture en cours'
PRISE_AUCUNE = 'Rien dans le fichier'
PRISE_ILLISIBLE = 'Métadonnées illisibles'
PRISE_ILLISIBLE_DE = PRISE_ILLISIBLE + ' : {}'
DIFFERENTE = '≠ {}'    # Infos : ligne dont la valeur change d'une image à l'autre
COPIER_VALEUR = 'Cliquer pour copier'
VALEUR_COPIEE = 'Valeur copiée'
PRISE_DATE = 'Date'
PRISE_NUMERISATION = 'Numérisation'
PRISE_AUTEUR = 'Auteur'
PRISE_DROITS = 'Droits'
PRISE_APPAREIL = 'Appareil'
PRISE_OBJECTIF = 'Objectif'
PRISE_FOCALE = 'Focale'
PRISE_VITESSE = 'Vitesse'
PRISE_OUVERTURE = 'Ouverture'
PRISE_ISO = 'ISO'
PRISE_LOGICIEL = 'Logiciel'
PRISE_MM = '{} mm'
PRISE_SECONDES = '{} s'

RACCOURCIS = 'Raccourcis'
FERMER = 'Fermer'
TOUCHES = (
    ('Image suivante, précédente', 'Droite, Gauche'),
    ('Première, dernière', 'Début, Fin'),
    ('1:1 au pointeur, puis image entière', 'clic, 1'),
    ('Image entière', 'Ctrl+0, 0'),
    ('Zoom', 'molette, + et -'),
    ('Déplacement', 'glisser, Maj+flèches'),
    ('Tourner à droite, à gauche', 'R, Maj+R'),
    ('Retourner horizontalement', 'H'),
    ('Retourner verticalement', 'V'),
    ('Négatif', 'N'),
    ('Gris', 'M'),
    ("Rétablir l'affichage", 'Retour arrière'),
    ('RTI : lumière', 'Ctrl+glisser'),
    ('RTI : lumière, disque au clavier', 'flèches'),
    ('RTI : lumière de face', 'double-clic sur le disque'),
    ('Grille', 'G'),
    ('Garder zoom et réglages', 'K'),
    ('Comparer, fermer la comparaison', 'C'),
    ('Comparaison : lier les réglages', 'Maj+L'),
    ('Comparaison : bascule', 'X'),
    ('Rogner', 'X'),
    ('Rognage : cadre, valider', 'flèches, Entrée'),
    ('Rognage : déplacer la vue', 'Espace+glisser'),
    ('Recalage : déplacer l\'image', 'glisser, flèches, Maj+flèches'),
    ('Analyse', 'A'),
    ('Loupe 1:1', 'L maintenue'),
    ('Pipette : figer, libérer', 'Maj+clic'),
    ('Copier la vue', 'Ctrl+C'),
    ('Infos', 'I'),
    ('Fond gris moyen, fond sombre', 'B'),
    ('Ouvrir', 'Ctrl+O'),
    ('Menu', 'clic droit, Maj+F10'),
    ('Plein écran', 'F, F11'),
    ('Raccourcis', 'F1'),
    ('Fermer', 'Échap'),
)

LUMIERE = 'Lumière'
LUMIERE_BULLE = "Ctrl+glisser sur l'image ; double-clic : de face"
AZIMUT, HAUTEUR, DEGRES = 'Azimut', 'Hauteur', '{}°'
RENDUS = {'naturel': 'Naturel', 'reflets': 'Reflets', 'relief': 'Relief'}
FORCE = 'Force des reflets'
MEME_IMAGE = 'Même image'
DIRECTION = 'Lumière : azimut {}°, hauteur {}°'
MENTION_REFLETS = 'Reflets renforcés'
MENTION_RELIEF = 'Relief : normales en fausses couleurs'
PIXEL_CALCULE = 'Calculé : {}'
VARIANTE = 'RTI non géré : {}'
VERSION_PTM = 'version de PTM'
PTM_TRANSFORME = 'PTM JPEG avec transformation de plans'
RTI_AUTRE = 'base autre que HSH'
RTI_CANAUX = '{} canaux'
RTI_TERMES = 'HSH à {} termes'
PLANS = '{} à {} plans'
PAS_RTI = '{} : ni PTM ni HSH'
PAS_RELIGHT = 'info.json : pas un RTI Relight'
PROJET_RELIGHT = 'Projet RelightLab, sans image : ouvrir le RTI exporté depuis RelightLab'
DOSSIER_SANS_RTI = 'Dossier sans info.json de Relight'
EN_TETE = 'en-tête'
DIMENSIONS_ABSURDES = 'dimensions'
INFO_ABSURDE = 'info.json incomplet ou incohérent'
PLAN_ABSENT = '{} absent'
PLAN_AUTRE = 'plan JPEG d\'une autre taille'
AUCUNE = 'Aucune'
VARIANTE_LIGNE = 'Variante'
COEFFICIENTS = 'Coefficients'
PAR_CANAL_RTI = '{} par canal'
PAR_LUMINANCE = '{} de luminance, couleur fixe'
AU_TOTAL = '{} plans'
HISTOGRAMME_RTI = 'Indisponible pour un RTI'
ECRETEES_RTI = 'Zones écrêtées indisponibles pour un RTI'
COPIE_RTI = 'RTI : valeurs calculées, rendu {}'

AIDE = 'Aide'
APROPOS = 'À propos de Dépoli'
VERSION = 'Version {}'
LICENCE = 'Licence GPL-3.0-or-later'
ADRESSE = 'github.com/murypaul/depoli'

MAJ_MENU = 'Rechercher une mise à jour…'
MAJ_TITRE = 'Mise à jour'
MAJ_RECHERCHE = 'Recherche en cours'
MAJ_A_JOUR = 'Dépoli est à jour ({})'
MAJ_DISPONIBLE = 'Version {} disponible (installée : {})'
MAJ_BOUTON = 'Mettre à jour'
MAJ_PAGE = 'Page de la version'
MAJ_TELECHARGEMENT = 'Téléchargement : {} %'
MAJ_INSTALLATION = 'Installation en cours'
MAJ_FAITE = "Version {} installée. Elle s'ouvrira au prochain lancement."
MAJ_ECHEC = 'Mise à jour non installée : {}'
MAJ_AUCUNE = 'Aucune version publiée'
MAJ_HORS_LIGNE = 'Pas de connexion'
MAJ_DELAI = 'Délai dépassé'
MAJ_LIMITE = 'Limite de GitHub atteinte : réessayer plus tard'
MAJ_HTTP = 'GitHub a répondu {}'
MAJ_CERTIFICAT = 'Certificat refusé'
MAJ_INJOIGNABLE = 'GitHub injoignable'
MAJ_REPONSE = 'Réponse inattendue de GitHub'
MAJ_ADRESSE = 'Adresse refusée : {}'
MAJ_SANS_ARCHIVE = 'Archive absente de cette version'
MAJ_SANS_SOMME = 'Somme SHA-256 absente : archive refusée'
MAJ_SOMME = 'Somme SHA-256 différente : archive refusée'
MAJ_TROP_GROSSE = 'Archive trop grosse'
MAJ_INCOMPLETE = 'Archive incomplète'
MAJ_CONTENU = 'Contenu inattendu : archive refusée'
MAJ_INSTALLATEUR = '{}\nJournal : {}'


def longueur(px, mm_par_px=None):
    """Longueur de la règle : en pixels du fichier, précédée des mm si l'image est étalonnée."""
    pixels = f'{px:.0f}' if abs(px - round(px)) < .05 else decimal(px)
    return PX.format(pixels) if mm_par_px is None else MM.format(decimal(px * mm_par_px, '.2f'), pixels)


def decimal(x, forme='.1f'):
    """Nombre à virgule."""
    return f'{x:{forme}}'.replace('.', ',')


def nombre(x):
    """Valeur lue dans un fichier : entière, ou à six chiffres significatifs."""
    if isinstance(x, int):
        return str(x)
    if x != x:
        return 'NaN'
    if x in (float('inf'), float('-inf')):
        return '+inf' if x > 0 else '-inf'
    return f'{x:.6g}'.replace('.', ',')
