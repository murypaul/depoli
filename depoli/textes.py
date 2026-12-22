"""Tous les textes à l'écran (règle 15)."""
APPLICATION = 'Dépoli'
QUITTER = 'Quitter'

DEPOSER = 'Déposer une image'
OUVRIR_BOUTON = 'Ouvrir…'
OUVRIR = 'Ouvrir'
OUVRIR_TOUCHE = 'Ouvrir (Ctrl+O)'
TITRE_OUVRIR = 'Ouvrir une image'
FILTRE = 'Images (*.tif *.tiff *.jpg *.jpeg *.png *.nef);;Tous les fichiers (*)'
PLEIN_ECRAN = 'Plein écran'
PLEIN_ECRAN_TOUCHE = 'Plein écran (F)'
PRECEDENTE = 'Image précédente'
SUIVANTE = 'Image suivante'
UN = '1:1'
UN_TOUCHE = '1:1 (1)'
AJUSTER = 'Ajuster'
AJUSTER_TOUCHE = 'Image entière (Ctrl+0)'

MENU_UN, MENU_ENTIERE = '1:1', 'Image entière'
COMPARER_AVEC, CHANGER_IMAGE = 'Comparer avec…', "Changer d'image…"
COPIER, DOSSIER = 'Copier le chemin', 'Ouvrir le dossier'

COMPARER = 'Comparer'
COMPARER_BULLE = 'Comparer (C)'
COTE_A_COTE = 'Côte à côte'
RIDEAU = 'Rideau'
CHOISIR_FICHIER = 'Choisir un fichier…'
CHANGER = 'Changer…'
REMPLACER = 'Remplacer {}'
COMPARER_DEUX = 'Comparer les deux images'

LECTURE = 'Lecture en cours'
APERCU = 'Aperçu'
APERCU_NEF = 'Aperçu JPEG du NEF'
PIXEL_NEF = 'Aperçu JPEG : {}'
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
FLOTTANT = 'Flottant non géré'
UN_BIT = '1 bit non géré'
PROFONDEUR = '{} bits non géré'
FORMAT = 'Format non géré'
DEFECTUEUX = 'Fichier défectueux : {}'
TRONQUE = 'données manquantes'
INTROUVABLE = 'Fichier introuvable'
REFUSE = 'Accès refusé'
MEMOIRE = 'Mémoire insuffisante'
TROP_GRAND = 'Image de {} Go, mémoire disponible {} Go'
NEF_SANS_APERCU = 'NEF sans aperçu JPEG en pleine définition'

TOURNER_GAUCHE = 'Tourner à gauche'
TOURNER_DROITE = 'Tourner à droite'
RETOURNER_H = 'Retourner horizontalement'
RETOURNER_V = 'Retourner verticalement'
AVEC_TOUCHE = '{} ({})'
EXPOSITION = 'Exposition'
CONTRASTE = 'Contraste'
IL = '{} IL'
NEGATIF = 'Négatif'
GRIS = 'Gris'
GRIS_BULLE = 'Luminance seule (M)'
GRILLE = 'Grille'
GARDER = 'Garder'
GARDER_BULLE = "Zoom, position et réglages conservés d'une image à l'autre (K)"
COLONNES = 'Colonnes'
RANGEES = 'Rangées'
UNE_DE_MOINS = '{} : une de moins'
UNE_DE_PLUS = '{} : une de plus'
MODIFIE = 'Affichage modifié'
RETABLIR = 'Rétablir'
RETABLIR_BULLE = 'Rétablir (Retour arrière)'

INFOS = 'Infos'
INFOS_BULLE = 'Infos (I)'
INFORMATIONS = 'Informations'
HISTOGRAMME = 'Histogramme'
ECRETEES = 'Zones écrêtées'
LEGENDE_ECRETEES = 'Écrêté : hautes lumières en rouge, ombres en bleu'
CALCUL = 'Calcul en cours'
HISTOGRAMME_ABSENT = 'Histogramme indisponible : mémoire'
ECRETEES_ABSENTES = 'Zones écrêtées indisponibles en réduction : mémoire'
FICHIER = 'Fichier'
DIMENSIONS = 'Dimensions'
DEFINITION = 'Définition'
MPX = '{} Mpx'
PROFONDEUR_LIGNE = 'Profondeur'
PAR_CANAL = '{} bits par canal'
FORMAT_LIGNE = 'Format'
FORMAT_NEF = 'NEF (aperçu JPEG)'
PROFIL_APPAREIL = '{} (réglage de l\'appareil)'
COMPRESSION = 'Compression'
POIDS = 'Poids'
MO = '{} Mo'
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

RACCOURCIS = 'Raccourcis'
RACCOURCIS_BULLE = 'Raccourcis (F1)'
FERMER = 'Fermer'
TOUCHES = (
    ('Image suivante, précédente', 'Droite, Gauche'),
    ('Première, dernière', 'Début, Fin'),
    ('1:1 au pointeur, puis image entière', 'clic, 1'),
    ('Image entière', 'Ctrl+0, 0'),
    ('Zoom', 'molette, + et -'),
    ('Déplacement', 'glisser, Maj+flèches'),
    ('Rotation à droite, à gauche', 'R, Maj+R'),
    ('Retournement horizontal', 'H'),
    ('Retournement vertical', 'V'),
    ('Négatif', 'N'),
    ('Nuances de gris', 'M'),
    ("Rétablir l'affichage", 'Retour arrière'),
    ('Grille', 'G'),
    ('Garder zoom et réglages', 'K'),
    ('Comparer, fermer la comparaison', 'C'),
    ('Informations', 'I'),
    ('Fond gris moyen, fond sombre', 'B'),
    ('Ouvrir', 'Ctrl+O'),
    ('Menu', 'clic droit, Maj+F10'),
    ('Plein écran', 'F, F11'),
    ('Raccourcis', 'F1'),
    ('Fermer', 'Échap'),
)
