"""Enregistrer sur l'original (lot 24) : l'image modifiée prend sa place et son nom, dans son format.

Le fichier neuf est écrit à côté par la mécanique de copie.py, relu et prouvé ; alors seulement remplacement.py
le met à la place de l'original. Celui-ci prend le nom `<nom>_original.<ext>` ou, à la demande, est supprimé.
L'original n'est ouvert qu'en lecture."""
import os
import struct
import sys
from typing import NamedTuple

from depoli import acceleration, copie, formats_copie, remplacement, rendu, textes
from depoli.copie import Echec
from depoli.lecture import formats, zones
from depoli.lecture.erreurs import Annule, Illisible, verifier
from depoli.orientation import DROIT

JALON = lambda nom: None    # noqa: E731 ; les tests y coupent l'opération à chaque étape


class Examen(NamedTuple):
    """Ce qui est su de l'original avant toute écriture."""
    chemin: str
    etat: os.stat_result
    attributs: dict
    drapeaux: int
    mentions: list    # ce qui ne sera pas repris


class Resultat(NamedTuple):
    chemin: str
    conserve: str       # l'original gardé, ou None
    avant: tuple        # (date, taille) de l'original
    apres: tuple        # (date, taille) du fichier neuf
    pose: tuple         # ce qui a été écrit
    reglages: object    # ou None
    cadre: object       # ou None


def empeche(image):
    """Cause qui interdit d'écrire sur l'original de cette image, d'après elle seule, ou '' (E24.7)."""
    if image is None or image.apercu:
        return textes.COPIE_ATTENDRE
    if getattr(image, 'calculee', False):
        return textes.ORIGINAL_RTI
    if image.vectoriel:
        return textes.ORIGINAL_DESSIN
    if image.apercu_appareil:
        return textes.ORIGINAL_BRUT.format(image.apercu_appareil)
    if image.origine:
        return textes.ORIGINAL_VALEURS
    cle = formats_copie.de_l_original(image)
    if cle is None:
        return textes.ORIGINAL_FORMAT.format(image.format)
    if image.pages > 1:
        return textes.PLUSIEURS_PAGES
    if image.bits != image.bits_tableau:
        return textes.ORIGINAL_PROFONDEUR.format(image.bits)
    if formats_copie.du_nom(image.chemin) != cle:
        return textes.ORIGINAL_EXTENSION.format(textes.FORMATS[cle])
    return ''


def _tiff(chemin):
    import tifffile

    with tifffile.TiffFile(chemin) as tif:
        page = tif.pages.first
        if len(tif.pages) != 1 or page.is_imagej and (tif.imagej_metadata or {}).get('images', 1) > 1:
            raise Echec(textes.PLUSIEURS_PAGES)
        if 330 in page.tags or formats.niveaux_fichier(tif):
            raise Echec(textes.PYRAMIDE)
        formats.refuser_brut(tif)
        if page.photometric.name == 'YCBCR':
            raise Echec(textes.YCBCR)
        if page.photometric.name not in ('RGB', 'MINISBLACK', 'MINISWHITE') or page.bitspersample not in (8, 16) \
                or page.sampleformat != 1 or page.imagedepth != 1:
            raise Echec(textes.ORIGINAL_VALEURS)
        alphas = [int(v) for v in page.extrasamples]    # 1, 2 : associé ou non ; 0 : autre chose qu'un alpha
        couleurs = 3 if page.photometric.name == 'RGB' else 1
        if alphas not in ([], [1], [2]) or page.samplesperpixel != couleurs + len(alphas):
            raise Echec(textes.CANAUX_PYRAMIDE)


def _png(fd):
    """Palette, transparence par couleur et profondeurs de moins de 8 bits : le fichier neuf serait converti."""
    tete = os.pread(fd, 33, 0)
    if len(tete) < 33:
        raise Echec(textes.STRUCTURE)
    bits, genre = tete[24], tete[25]
    if genre == 3:
        raise Echec(textes.ORIGINAL_PALETTE)
    if bits < 8:
        raise Echec(textes.ORIGINAL_PROFONDEUR.format(bits))
    position = 8
    while len(bloc := os.pread(fd, 8, position)) == 8:
        taille, nom = struct.unpack('>I4s', bloc)
        if nom == b'tRNS':
            raise Echec(textes.ORIGINAL_TRANSPARENCE)
        if nom == b'IDAT':
            return
        position += 12 + taille


def _contenu(chemin):
    """Ce que le contenu du fichier interdit, que l'image lue ne dit pas. Lève Echec."""
    def lire(fd, etat):
        tete = os.pread(fd, 8, 0)
        if tete[:4] in formats.SIGNATURES_TIFF:
            try:
                _tiff(chemin)
            except (Echec, OSError):
                raise
            except Exception as e:
                raise Echec(textes.STRUCTURE) from e
        elif tete == b'\x89PNG\r\n\x1a\n':
            _png(fd)

    return lire


def examiner(chemin):
    """Refus (E24.7) qui tiennent au fichier et à son disque, sans rien écrire. Lève Echec."""
    if not sys.platform.startswith('linux'):
        raise Echec(textes.LINUX)
    chemin = os.path.abspath(chemin)
    try:
        etat, _, attributs, drapeaux = acceleration.exiger_fichier(chemin, _contenu(chemin))
        acceleration.exiger_modifiable(attributs)
        nom = os.fsencode(os.path.basename(chemin))
        if max(len(nom + os.fsencode(remplacement.GARDE)),
               len(os.fsencode(os.path.basename(remplacement.marque_de(chemin))))) > 255:
            raise Echec(textes.NOM_TROP_LONG)
    except FileNotFoundError as e:
        raise Echec(textes.INTROUVABLE) from e
    except OSError as e:
        raise Echec(copie.cause(e)) from e
    return Examen(chemin, etat, attributs, drapeaux, acceleration.mentions_de(chemin, etat, attributs))


def exiger_nom(chemin):
    """Refus si l'original gardé n'aurait pas de nom."""
    try:
        nom = remplacement.nom_libre(chemin)
    except OSError as e:
        raise Echec(copie.cause(e)) from e
    if len(os.fsencode(os.path.basename(nom))) > 255:
        raise Echec(textes.NOM_TROP_LONG)


def enregistrer(image, pose=DROIT, reglages=None, cadre=None, qualite=formats_copie.QUALITE, garder=True,
                annule=None):
    """Écrit l'image modifiée à la place de son fichier, dans son format. Rend un Resultat.

    garder : l'original prend le nom `_original` ; sinon il est supprimé, la confirmation étant à la charge de
    l'appelant. Lève Echec (cause à afficher) ou Annule : l'original est alors sous son nom, ou, si le message le
    dit, sous le nom de garde."""
    fd = chemin = provisoire = neuf = None
    try:
        refus = empeche(image)
        if refus:
            raise Echec(refus)
        cle = formats_copie.de_l_original(image)
        if pose == DROIT and cadre is None and (reglages is None or reglages == rendu.NEUTRE):
            raise Echec(textes.RIEN_A_ENREGISTRER)
        reglages, cadre = copie.verifier_demande(cle, image, pose, reglages, cadre, False)
        if isinstance(image, zones.HorsMemoire) and not image.tient(cadre):
            raise Echec(textes.FORMAT_GRAND)
        copie._intact(image)
        examen = examiner(image.chemin)
        chemin = examen.chemin
        if garder:
            exiger_nom(chemin)
        provisoire = remplacement.partiel_de(chemin)
        try:
            fd = acceleration.creer_provisoire(provisoire)    # le même que pour le lot 17 : un seul à la fois
        except Echec as e:
            raise Echec(textes.ECRITURE_EN_COURS) from e
        neuf = os.fstat(fd)
        JALON('provisoire')
        with copie.reouvrir(provisoire) as f:    # avant que les droits de l'original soient posés
            if not os.path.samestat(os.fstat(f.fileno()), neuf):
                raise Echec(textes.VERIFICATION)
            acceleration.reprendre_attributs(fd, examen, dater=False)    # fichier vide : un refus n'a rien coûté
            acceleration.essayer_renommage(provisoire)
            ecrire, relire = copie.preparer(cle, image, os.path.dirname(chemin), pose, reglages, annule, False,
                                            lambda part: None, cadre, qualite)
            ecrire(f)
            f.flush()
            os.fsync(f.fileno())
        JALON('ecrit')
        acceleration.reprendre_attributs(fd, examen, dater=False)    # l'écriture retire des droits (suid)
        os.fsync(fd)
        ecriture, fd = fd, None
        fd = acceleration.rouvrir(ecriture, provisoire)
        acceleration.reprendre_attributs(fd, examen, dater=False)
        JALON('attributs')
        acceleration.du_disque(fd)    # la relecture vient du disque
        relire(provisoire)
        acceleration.controler_attributs(fd, examen, dater=False)
        copie._intact(image)
        taille = os.fstat(fd).st_size
        prouve = acceleration.somme_de(fd, 0, taille, annule, lambda: None)
        lue = _somme_original(examen, annule)
        JALON('preuve')

        def inchange():
            verifier(annule)    # dernière annulation possible
            acceleration.inchange_depuis(examen, chemin)

        def controler():
            if not os.path.samestat(os.lstat(chemin), os.fstat(fd)):
                raise Echec(textes.VERIFICATION)
            acceleration.laisser_le_partage(chemin)
            _relire_en_place(chemin, taille, prouve)
            acceleration.controler_attributs(fd, examen, dater=False)
            acceleration.inchange_depuis(examen, remplacement.garde_de(chemin), lue)

        conserve = remplacement.remplacer(chemin, provisoire, examen.etat, inchange, controler, JALON, modifie=True,
                                        garder=garder)
        etat = os.fstat(fd)
        return Resultat(chemin, conserve, image.signature, (etat.st_mtime_ns, etat.st_size), pose, reglages, cadre)
    except (Echec, Annule):
        raise
    except remplacement.Garde as e:
        raise Echec(str(e)) from e
    except Illisible as e:
        raise Echec(str(e)) from e
    except OSError as e:
        raise Echec(copie.cause(e)) from e
    except MemoryError as e:
        raise Echec(textes.MEMOIRE) from e
    except Exception as e:
        raise Echec(f'{type(e).__name__} : {e}'[:200]) from e
    finally:
        if neuf is not None:
            acceleration.retirer_provisoire(chemin, provisoire, neuf)
        if fd is not None:
            os.close(fd)


def _somme_original(examen, annule):
    fd = os.open(examen.chemin, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        return acceleration.somme_de(fd, 0, examen.etat.st_size, annule, lambda: None)
    finally:
        os.close(fd)


def _relire_en_place(chemin, taille, prouve):
    """Le fichier sous le nom de l'original, relu du disque, est celui qui a été prouvé."""
    fd = os.open(chemin, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        acceleration.du_disque(fd)
        if os.fstat(fd).st_size != taille or acceleration.somme_de(fd, 0, taille, None, lambda: None) != prouve:
            raise Echec(textes.VERIFICATION)
    finally:
        os.close(fd)


def concerne(garde):
    """Vrai si ce nom de garde vient d'un enregistrement sur l'original interrompu."""
    return remplacement.marquee(garde[:-len(remplacement.GARDE)])


def terminer(garde):
    """E24.10 : un original resté à côté de l'image modifiée prend son nom `_original` ; rend ce nom. Il n'est
    jamais supprimé : seul un double nom du même fichier est retiré."""
    chemin = garde[:-len(remplacement.GARDE)]
    try:
        g, x = os.lstat(garde), os.lstat(chemin)
        if remplacement.en_cours(chemin) or remplacement.en_cours(remplacement.partiel_de(chemin)):
            raise Echec(textes.ECRITURE_EN_COURS)
        if remplacement.double_nom(g, x):    # l'original est resté en place
            remplacement.retirer_garde(garde, lambda: None)
            nom = chemin
        else:
            nom = remplacement.nommer_original(garde, chemin)
        remplacement.demarquer(chemin)
    except OSError as e:
        raise Echec(copie.cause(e)) from e
    return nom
