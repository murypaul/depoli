"""Lecture d'un fichier en image. Appelé hors du fil de l'interface."""
import logging
import os
from typing import NamedTuple

from PIL import Image

from depoli import noyau, systeme, textes
from depoli.lecture import bruts, dossier, formats, memoire, rti_fichiers, segments, tiff_valeurs, vectoriel, zones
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
def _reduite(plans):
    """Rang du niveau du fichier qui sert d'aperçu, ou None."""
    petits = [m for m, p in plans.items() if m and 1024 <= max(p.largeur, p.hauteur) <= 2 * 4096]
    return max(petits) if petits else None


def _sorte(plans):
    """Aperçu que le fichier permet vite : 'pyramide', 'echantillon' (des lignes du fichier) ou None."""
    if _reduite(plans) is not None:
        return 'pyramide'
    plein = plans[0]
    return None if plein.tuile or plein.separe or plein.sh > 64 else 'echantillon'


def _apercu(plans, fd, orientation, annule):
    """(valeurs dans le repère du fichier, ex, ey) affichés, ou None si le fichier n'en permet pas vite."""
    sorte = _sorte(plans)
    if sorte is None:
        return None
    if sorte == 'pyramide':
        m = _reduite(plans)
        p = plans[m]
        memoire.exiger(memoire.besoin(p.largeur, p.hauteur, p.canaux, p.dtype.itemsize), annule)
        return p.lire(fd, 0, 0, p.largeur, p.hauteur, annule), 1 << m, 1 << m
    lignes, colonnes = (3, 4, 6, 7), (2, 3, 7, 8)    # orientations qui retournent les lignes, les colonnes
    a, pas_l, pas_c = plans[0].echantillonner(fd, orientation in lignes, orientation in colonnes, annule)
    return (a, pas_l, pas_c) if couchee(orientation) else (a, pas_c, pas_l)


class Entete(NamedTuple):
    """Ce que dit l'en-tête d'un TIFF ouvert par son chemin ; aucun pixel lu."""
    chemin: str
    taille: int               # octets du fichier
    plans: dict               # {m : Plan de la page réduite 2^m fois}
    profil: bytes
    alpha: int
    inverse: bool
    genre: tuple
    champs: dict              # ceux de Charge


def _entete(tif, chemin, etat):
    page = tif.pages.first
    couleurs, alpha = formats.controler(page, etat.st_size)
    canaux = couleurs + bool(alpha)
    orientation, profil, genre = formats.en_tete(page)
    orientation = valide(orientation)
    plans = {0: segments.Plan(page, canaux)}
    genre_lame = formats.lame(tif)
    for m, reduite in sorted(formats.niveaux_fichier(tif).items()):
        # un niveau de lame en une seule bande se lit d'un bloc s'il est petit
        if formats.decoupee(reduite) or genre_lame and reduite.imagewidth * reduite.imagelength <= 64_000_000:
            formats.controler(reduite, etat.st_size)
            plans[m] = segments.Plan(reduite, canaux)
    format_, compression, resolution = genre
    format_ = genre_lame or format_
    if resolution and couchee(orientation):
        resolution = resolution[::-1]
    champs = dict(orientation=orientation, pages=1 if genre_lame else len(tif.pages), premul=alpha == 1,
                  signature=(etat.st_mtime_ns, etat.st_size), format=format_, compression=compression,
                  resolution=resolution, mention=formats.canaux_montres(page, canaux))
    return Entete(chemin, etat.st_size, plans, profil, alpha, page.photometric.name == 'MINISWHITE', genre, champs)


def _charge_apercu(entete, fd, annule):
    """Aperçu d'un long fichier, en Charge sans niveaux, ou None."""
    orientation = entete.champs['orientation']
    apercu = _apercu(entete.plans, fd, orientation, annule)
    if apercu is None:
        return None
    a, ex, ey = apercu
    taille = (entete.plans[0].largeur, entete.plans[0].hauteur)
    if couchee(orientation):
        taille = taille[::-1]
    image = Charge(entete.chemin, orienter(a, orientation), taille=taille, apercu=(ex, ey), **entete.champs)
    preparer_couleur(image, entete.profil, entete.inverse)
    return image


def decrire(chemin):
    """(Entete, sorte d'aperçu) d'un TIFF, sans lire ses pixels ; (None, None) pour un autre fichier."""
    import tifffile

    etat = os.stat(chemin)
    with open(chemin, 'rb') as f:
        if f.read(4) not in formats.SIGNATURES_TIFF:
            return None, None
    with tifffile.TiffFile(chemin) as tif:
        try:
            if formats.speciale(tif, etat.st_size):    # ni aperçu ni lecture par zones
                return None, None
        except formats.Brut:
            return None, None
        entete = _entete(tif, chemin, etat)
    return entete, _sorte(entete.plans)


def apercevoir(entete, annule=None):
    """L'aperçu seul d'un long fichier : seuls ses segments sont lus."""
    fd = os.open(entete.chemin, os.O_RDONLY)
    try:
        return _charge_apercu(entete, fd, annule)
    finally:
        os.close(fd)


def _tiff_direct(chemin, annule):
    """TIFF ouvert par son chemin : par zones s'il dépasse le budget, sinon entier avec aperçu."""
    import tifffile

    etat = os.stat(chemin)
    with tifffile.TiffFile(chemin) as tif:
        page = tif.pages.first
        if formats.speciale(tif, etat.st_size):
            decodage = tiff_valeurs.decoder(tif, formats.couleurs_alpha, annule)
            return _construire(chemin, decodage, (etat.st_mtime_ns, etat.st_size), annule)
        zonable = formats.zonable(tif, etat.st_size, annule)
        entete = _entete(tif, chemin, etat)
        canaux = entete.plans[0].canaux
        orientation = entete.champs['orientation']
        besoin = memoire.besoin(page.imagewidth, page.imagelength, canaux, page.bitspersample // 8)
        if orientation != 1:
            besoin += page.imagewidth * page.imagelength * canaux * page.bitspersample // 8
    plans, champs, profil, inverse = entete.plans, entete.champs, entete.profil, entete.inverse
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
            image = _charge_apercu(entete, fd, annule)
            if image is not None:
                publier(image)
        plein = plans[0]
        a = plein.lire(fd, 0, 0, plein.largeur, plein.hauteur, annule)
    finally:
        os.close(fd)
    genre = (champs['format'], *entete.genre[1:], *((champs['mention'],) if champs['mention'] else ()))
    return construire(chemin, a, orientation, profil, champs['pages'], entete.alpha, inverse, genre,
                      champs['signature'], annule)


def _construire(chemin, decodage, signature, annule):
    a, orientation, profil, pages, alpha, inverse, genre, *origine = decodage
    return construire(chemin, a, orientation, profil, pages, alpha, inverse, genre, signature, annule, *origine)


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
    with open(chemin, 'rb') as f:
        entete = f.read(32)
        taille = os.fstat(f.fileno()).st_size
    if vectoriel.reconnaitre(entete, chemin):
        return vectoriel.lire(chemin, annule)
    if bruts.reconnaitre(entete, chemin):
        return bruts.lire(chemin, annule)
    try:
        return _lire_image(chemin, entete[:4], taille, annule)
    except formats.Brut:    # un brut sous un autre nom
        return bruts.lire(chemin, annule)


def _lire_image(chemin, tete, taille, annule):
    # une lame s'ouvre par son chemin, quelle que soit sa taille : tifffile y reconnaît un NDPI à son nom
    if tete in formats.SIGNATURES_TIFF and (taille >= DIRECT or chemin.lower().endswith(('.svs', '.ndpi'))):
        return _tiff_direct(chemin, annule)
    if taille >= LONG:
        memoire.exiger(taille, annule)    # le fichier entier passe en mémoire avant d'être décodé
    donnees, signature = _lire_octets(chemin, annule)
    try:
        decodage = formats.decoder(donnees, annule, chemin)
    except formats.ParZones:
        return _tiff_direct(chemin, annule)
    del donnees
    return _construire(chemin, decodage, signature, annule)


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
