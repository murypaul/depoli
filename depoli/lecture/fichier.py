"""Lecture d'un fichier en image. Appelé hors du fil de l'interface."""
import logging
import os

from PIL import Image

from depoli import noyau, systeme, textes
from depoli.lecture import dossier, formats, memoire, nef, rti_fichiers, segments, zones
from depoli.lecture.charge import Charge, construire, preparer_couleur
from depoli.lecture.erreurs import Annule, Illisible, TropGrand, verifier
from depoli.orientation import couchee, orienter, valide

Image.MAX_IMAGE_PIXELS = None
logging.getLogger('tifffile').setLevel(logging.CRITICAL)


LONG = 256 << 20          # octets : au-delà, aperçu d'abord, et pas de préchargement
DIRECT = 48 << 20         # octets : au-delà, un TIFF se décode pendant qu'il se lit


def _lire_octets(chemin, annule):
    with open(chemin, 'rb', buffering=0) as f:
        etat = os.fstat(f.fileno())
        tampon = bytearray(etat.st_size)
        vue, lu = memoryview(tampon), 0
        while lu < len(tampon):
            verifier(annule)
            n = f.readinto(vue[lu:lu + segments.TRANCHE])
            if not n:
                break
            lu += n
    del vue
    del tampon[lu:]
    return tampon, (etat.st_mtime_ns, etat.st_size)


# TIFF long à lire ou plus grand que le budget : page par page, sans tout lire d'abord
def _apercu(plans, fd, orientation, annule):
    """(valeurs dans le repère du fichier, ex, ey) affichés, ou None si le fichier n'en permet pas vite."""
    plein = plans[0]
    petits = [m for m, p in plans.items() if m and 1024 <= max(p.largeur, p.hauteur) <= 2 * 4096]
    if petits:
        m = max(petits)
        p = plans[m]
        return p.lire(fd, 0, 0, p.largeur, p.hauteur, annule), 1 << m, 1 << m
    if plein.tuile or plein.separe or plein.sh > 64:
        return None
    lignes, colonnes = (3, 4, 6, 7), (2, 3, 7, 8)    # orientations qui retournent les lignes, les colonnes
    a, pas_l, pas_c = plein.echantillonner(fd, orientation in lignes, orientation in colonnes, annule)
    return (a, pas_l, pas_c) if couchee(orientation) else (a, pas_c, pas_l)


def _tiff_direct(chemin, annule):
    """TIFF ouvert par son chemin : par zones s'il dépasse le budget, sinon entier avec aperçu."""
    import tifffile

    etat = os.stat(chemin)
    signature = (etat.st_mtime_ns, etat.st_size)
    with tifffile.TiffFile(chemin) as tif:
        page = tif.pages.first
        pages = len(tif.pages)
        zonable = formats.zonable(tif, etat.st_size, annule)
        couleurs, alpha = formats.controler(page, etat.st_size)
        canaux = couleurs + bool(alpha)
        orientation, profil, genre = formats.en_tete(page)
        orientation = valide(orientation)
        inverse = page.photometric.name == 'MINISWHITE'
        besoin = memoire.besoin(page.imagewidth, page.imagelength, canaux, page.bitspersample // 8)
        if orientation != 1:
            besoin += page.imagewidth * page.imagelength * canaux * page.bitspersample // 8
        plans = {0: segments.Plan(page, canaux)}
        for m, reduite in sorted(formats.niveaux_fichier(tif).items()):
            if formats.decoupee(reduite):
                formats.controler(reduite, etat.st_size)
                plans[m] = segments.Plan(reduite, canaux)
    format_, compression, resolution = genre
    if resolution and couchee(orientation):
        resolution = resolution[::-1]
    champs = dict(orientation=orientation, pages=pages, premul=alpha == 1, signature=signature, format=format_,
                  compression=compression, resolution=resolution)
    if zonable:
        image = zones.ImageZones(chemin, plans, formats.budget(annule), annule, **champs)
        preparer_couleur(image, profil, inverse)
        return image
    try:
        memoire.exiger(besoin, annule)
    except Illisible:
        image = zones.HorsMemoire(chemin, {0: plans[0]}, **champs)
        preparer_couleur(image, profil, inverse)
        raise _trop_grand(image, besoin, len(plans) > 1) from None
    fd = os.open(chemin, os.O_RDONLY)
    try:
        publier = getattr(annule, 'publier', None)
        if publier and etat.st_size >= LONG:
            apercu = _apercu(plans, fd, orientation, annule)
            if apercu:
                a, ex, ey = apercu
                taille = (plans[0].largeur, plans[0].hauteur)
                if couchee(orientation):
                    taille = taille[::-1]
                image = Charge(chemin, orienter(a, orientation), taille=taille, apercu=(ex, ey), **champs)
                preparer_couleur(image, profil, inverse)
                publier(image)
        plein = plans[0]
        a = plein.lire(fd, 0, 0, plein.largeur, plein.hauteur, annule)
    finally:
        os.close(fd)
    return construire(chemin, a, orientation, profil, pages, alpha, inverse, genre, signature, annule)


def _trop_grand(image, besoin, pyramide):
    """TropGrand : taille, cause, mémoire, et la copie à ouverture rapide si elle est possible."""
    plan = image.plans[0]
    cause = textes.BANDES_HAUTES.format(plan.sh) if pyramide else textes.SANS_TUILES
    disponible = max(systeme.memoire_disponible() - memoire.RESERVE, 0)
    message = textes.TROP_GRAND_TIFF.format(image.largeur, image.hauteur, cause, textes.decimal(besoin / 1e9),
                                            textes.decimal(disponible / 1e9))
    empechee = image.empeche_copie()
    return TropGrand(f'{message}\n{empechee or textes.RAPIDE_AFFICHE}', None if empechee else image)


def _lire(chemin, annule):
    if os.path.isdir(chemin):
        raise Illisible(textes.DOSSIER_SANS_RTI)
    if chemin.lower().endswith(dossier.EXTENSIONS_RTI) or os.path.basename(chemin).lower() == dossier.INFO:
        return rti_fichiers.charger(chemin, annule)
    if chemin.lower().endswith('.relight'):
        raise Illisible(textes.PROJET_RELIGHT)
    if chemin.lower().endswith('.nef'):
        return nef.lire(chemin, annule)
    with open(chemin, 'rb') as f:
        tete = f.read(4)
        taille = os.fstat(f.fileno()).st_size
    if taille >= DIRECT and tete in formats.SIGNATURES_TIFF:
        return _tiff_direct(chemin, annule)
    if taille >= LONG:
        memoire.exiger(taille, annule)    # le fichier entier passe en mémoire avant d'être décodé
    donnees, signature = _lire_octets(chemin, annule)
    try:
        a, orientation, profil, pages, alpha, inverse, genre = formats.decoder(donnees, annule)
    except formats.ParZones:
        return _tiff_direct(chemin, annule)
    del donnees
    return construire(chemin, a, orientation, profil, pages, alpha, inverse, genre, signature, annule)


def charger(chemin, annule=None):
    """Charge une image. Lève Illisible (cause à afficher) ou Annule.

    annule : un Event ; il peut porter `budget` (octets), `publier(apercu)` et `liberer()`.
    """
    try:
        return _lire(str(chemin), annule)
    except (Illisible, Annule, noyau.NoyauAbsent):
        raise
    except FileNotFoundError as e:
        raise Illisible(textes.INTROUVABLE) from e
    except IsADirectoryError as e:
        raise Illisible(textes.FORMAT) from e
    except PermissionError as e:
        raise Illisible(textes.REFUSE) from e
    except MemoryError as e:
        raise Illisible(textes.MEMOIRE) from e
    except OSError as e:
        verifier(annule)
        raise Illisible(textes.DEFECTUEUX.format(e.strerror or e)) from e
    except Exception as e:
        verifier(annule)    # un décodeur peut envelopper l'interruption
        raise Illisible(textes.DEFECTUEUX.format(f'{type(e).__name__} : {e}'[:200])) from e
