"""Enregistrer une copie : le seul module qui écrit un fichier.

Fichier provisoire créé en exclusivité dans le dossier d'arrivée, relu, puis mis en place sans jamais
écraser. Aucun chemin existant n'est ouvert en écriture."""
import errno
import os
import secrets
import struct
import unicodedata
import zlib
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import imagecodecs
import numpy as np
import tifffile

from depoli import balises, couleur, lecture, noyau, rendu, segments, systeme, textes, zones
from depoli.dossier import INFO
from depoli.segments import Annule, verifier

DROIT = (1, 0, 0, 1)
BANDE = 1 << 20          # octets visés par bande du fichier écrit
NIVEAU = 6               # deflate
SUFFIXES = ('.tif', '.tiff')
PROVISOIRE = '.{}.depoli-{}.partiel'


class Echec(Exception):
    """Cause courte, affichable."""


def empeche(image):
    """Cause qui interdit la copie de cette image, ou ''."""
    if image is None or image.apercu:
        return textes.COPIE_ATTENDRE
    return textes.COPIE_NEF if image.nef else ''


def tons_possibles(image):
    """Les tons se recalculent dans l'espace du fichier : il faut ses courbes et sa matrice."""
    return not image.approchee


def _plat(nom):
    return unicodedata.normalize('NFC', nom).casefold()


def existe(chemin):
    """Vrai si le nom est pris, à la casse près, par un fichier, un dossier ou un lien, même cassé."""
    if os.path.lexists(chemin):
        return True
    dossier, nom = os.path.split(os.path.abspath(chemin))
    try:
        return _plat(nom) in map(_plat, os.listdir(dossier))
    except OSError:
        return False


def proposer(source):
    """`<nom>_copie.tif` à côté de l'original, numéroté si ce nom est pris."""
    dossier, fichier = os.path.split(os.path.abspath(source))
    if fichier.lower() == INFO:    # Relight : la copie va à côté du dossier, pas parmi ses plans
        dossier, radical = os.path.split(dossier)
    else:
        radical = os.path.splitext(fichier)[0]
    radical = textes.NOM_COPIE.format(radical)
    try:
        pris = set(map(_plat, os.listdir(dossier)))    # listé une fois : un dossier du NAS peut être long
    except OSError:
        pris = set()
    candidat, n = radical + '.tif', 1
    while _plat(candidat) in pris:
        n += 1
        candidat = f'{radical}_{n}.tif'
    return os.path.join(dossier, candidat)


def en_tiff(chemin):
    return chemin if chemin.lower().endswith(SUFFIXES) else chemin + '.tif'


def cause(e):
    """Cause courte d'une erreur du système."""
    connues = {errno.ENOSPC: textes.DISQUE_PLEIN, errno.EDQUOT: textes.DISQUE_PLEIN, errno.EACCES: textes.REFUSE,
               errno.EPERM: textes.REFUSE, errno.EROFS: textes.LECTURE_SEULE, errno.ENOENT: textes.DOSSIER_ABSENT,
               errno.ENAMETOOLONG: textes.NOM_TROP_LONG, errno.EFBIG: textes.TROP_GROS_DISQUE}
    return connues.get(e.errno) or e.strerror or str(e)


def _intact(image):
    """Lève Echec si l'original n'est plus le fichier qui a été lu."""
    try:
        etat = os.stat(image.chemin)
    except FileNotFoundError:
        raise Echec(textes.ORIGINAL_ABSENT) from None
    except OSError as e:
        raise Echec(textes.ORIGINAL.format(cause(e))) from None
    if (etat.st_mtime_ns, etat.st_size) != image.signature:
        raise Echec(textes.ORIGINAL_CHANGE)


def tourner(a, pose):
    """Pose d'affichage (écran = [[p, q], [r, s]] x image) appliquée à (h, w, c), sans rééchantillonnage."""
    p, q, r, s = pose
    if p:
        return a[::s, ::p]
    return a.swapaxes(0, 1)[::r, ::q]


def _pixels(image, annule):
    """Valeurs du fichier, orientées, pleine définition."""
    if not isinstance(image, zones.ImageZones):
        return image.valeurs
    plan = image.plans[0]
    besoin = plan.largeur * plan.hauteur * plan.canaux * plan.dtype.itemsize
    lecture.exiger(besoin * (2 if image.orientation != 1 else 1))
    return lecture.orienter(plan.lire(image.fd, 0, 0, plan.largeur, plan.hauteur, annule), image.orientation)


def tonalite(image, reglages, inverse=False, assoc=False):
    """Fonction qui recalcule une bande (h, w, c) : négatif, gris, exposition, contraste, comme à l'écran.

    Espace du profil du fichier ; contraste sur les codes sRGB. inverse : codes à lire à l'envers (le blanc
    vaut 0), la sortie est alors à l'endroit.
    """
    codes = np.linspace(0, 1, 1 << image.bits)
    if inverse:
        codes = 1 - codes
    il = np.array([c(codes) for c in image.profil.courbes])
    if reglages.negatif:
        il = couleur.SRGB.courbes[0](1 - np.clip(couleur.srgb_code(il), 0, 1))
    # courbe inverse : racine de la lumière vers code
    x = np.linspace(0, 1, 1 << 20)
    racines = np.linspace(0, 1, 65536) ** 2
    ol = np.array([np.interp(racines, np.maximum.accumulate(c(x)), x) for c in image.profil.courbes])
    k = couleur.facteur_contraste(reglages.contraste) if reglages.contraste else 1.0
    vers = np.linalg.solve(couleur.SRGB.matrice, image.matrice)
    lum = couleur.luminance(image.matrice) if reglages.gris else None
    retour = np.linalg.inv(vers)
    gain = 2.0 ** reglages.exposition
    # un fil par appel : les bandes sont déjà calculées en parallèle
    return lambda bande: noyau.copier(bande, assoc, il, lum, gain, k, vers, retour, ol, fils=1)


def _champs(image, source, pose, reglages):
    """Ce que la page TIFF reçoit, hors pixels."""
    canaux = image.valeurs.shape[2]
    tiff = image.format == 'TIFF'
    if tiff and source.nombre(277, 1) != canaux:
        raise Echec(textes.CANAUX)
    inverse = tiff and source.nombre(262) == 0    # MINISWHITE
    alpha = []
    if canaux in (2, 4):
        genre = source.nombre(338, 2) if tiff else 2
        alpha = [genre]
    photometrie = 'rgb' if canaux >= 3 else 'miniswhite' if inverse and reglages is None else 'minisblack'
    champs = {'photometric': photometrie, 'planarconfig': 'contig'}
    if alpha:
        champs['extrasamples'] = alpha

    # résolution : valeurs d'origine si le fichier les a dans ses balises, sinon celle lue
    transpose = not pose[0]
    bruts = [source.principal.get(b) for b in (282, 283)]
    if all(e and e[0] == 5 and e[1] == 1 for e in bruts):
        fractions = [struct.unpack('<II', e[2]) for e in bruts]
        if (image.orientation in (5, 6, 7, 8)) != transpose:    # JPEG et PNG compris
            fractions.reverse()
        champs['resolution'] = tuple(fractions)
        champs['resolutionunit'] = source.nombre(296, 2)
    elif image.resolution:
        champs['resolution'] = image.resolution[::-1] if transpose else image.resolution
        champs['resolutionunit'] = 2

    extratags = [(274, 3, 1, 1, True)]
    for balise, (genre, nombre, valeur) in sorted(source.reprises().items()):
        if genre == 2:
            valeur = valeur.rstrip(b'\0') + b'\0'
            nombre = len(valeur)
        extratags.append((balise, genre, nombre, _valeur(genre, nombre, valeur), True))
    for balise, repertoire in ((balises.EXIF, source.exif), (balises.GPS, source.gps)):
        if repertoire:
            extratags.append((balise - 1, 4, 1, 0, True))    # tifffile refuse ce code : place renommée après coup
    champs['extratags'] = extratags
    return champs, inverse


def _valeur(genre, nombre, octets):
    """Valeur d'une entrée dans la forme que tifffile écrit telle quelle."""
    if genre in (1, 2, 6, 7):
        return octets
    lettre = {3: 'H', 4: 'I', 5: 'I', 8: 'h', 9: 'i', 10: 'i', 11: 'f', 12: 'd', 13: 'I', 16: 'Q', 17: 'q',
              18: 'Q'}[genre]
    valeurs = struct.unpack(f'<{nombre * (2 if genre in (5, 10) else 1)}{lettre}', octets)
    return valeurs[0] if len(valeurs) == 1 else valeurs


def _sous_repertoires(f, source):
    """Ajoute EXIF et GPS en fin de fichier et écrit leur position dans le répertoire principal."""
    ordre, position, gros = balises.entete(f)
    if ordre != '<':
        raise Echec(textes.VERIFICATION)
    f_nombre, f_entree, f_position, f_compte = ('<Q', '<HHQ8s', '<Q', 8) if gros else ('<H', '<HHI4s', '<I', 2)
    pas = struct.calcsize(f_entree)
    f.seek(position)
    total = struct.unpack(f_nombre, f.read(f_compte))[0]
    table = f.read(total * pas)
    places = {struct.unpack_from('<H', table, k * pas)[0]: position + f_compte + k * pas for k in range(total)}
    for balise, repertoire, laissees in ((balises.EXIF, source.exif, balises.EXIF_LAISSEES),
                                         (balises.GPS, source.gps, ())):
        if not repertoire:
            continue
        entrees = [(b, e) for b, e in sorted(repertoire.items()) if b not in laissees and e[0] <= 12]
        fin = f.seek(0, os.SEEK_END)
        fin += f.write(b'\0' * (fin % 2))
        large = 8 if gros else 4
        dehors = fin + f_compte + len(entrees) * pas + large
        table, donnees = [], bytearray()
        for b, (genre, nombre, valeur) in entrees:
            if len(valeur) > large:
                champ = struct.pack(f_position, dehors + len(donnees))
                donnees += valeur + b'\0' * (len(valeur) % 2)
            else:
                champ = valeur.ljust(large, b'\0')
            table.append(struct.pack(f_entree, b, genre, nombre, champ))
        bloc = struct.pack(f_nombre, len(entrees)) + b''.join(table) + bytes(large) + donnees
        if not gros and fin + len(bloc) >= 1 << 32:
            raise Echec(textes.TROP_GROS_DISQUE)
        f.write(bloc)
        # la place réservée, de code voisin (l'ordre des entrées reste croissant) : code, LONG ou LONG8, position
        f.seek(places[balise - 1])
        f.write(struct.pack('<HHQQ', balise, 16, 1, fin) if gros else struct.pack('<HHII', balise, 4, 1, fin))


def _ecrire(f, a, transformer, champs, icc, annule):
    """Écrit la page, bandes compressées en parallèle ; rend la somme de contrôle de chaque bande."""
    h, w, c = a.shape
    rangees = max(1, BANDE // (w * c * a.dtype.itemsize))
    sommes = []

    def bande(y):
        verifier(annule)
        b = np.ascontiguousarray(a[y:y + rangees])
        if transformer:
            b = transformer(b)
        somme = zlib.crc32(b)
        ecart = b.copy()    # prédicteur horizontal : différence avec le pixel de gauche
        ecart[:, 1:] -= b[:, :-1]
        return somme, imagecodecs.zlib_encode(ecart, NIVEAU)

    def compressees():
        with ThreadPoolExecutor(noyau.FILS) as ouvriers:
            attente, departs = deque(), iter(range(0, h, rangees))
            try:
                while True:
                    for y in departs:
                        attente.append(ouvriers.submit(bande, y))
                        if len(attente) >= 2 * noyau.FILS:
                            break
                    if not attente:
                        return
                    somme, octets = attente.popleft().result()
                    verifier(annule)
                    sommes.append(somme)
                    yield octets
            finally:
                for tache in attente:
                    tache.cancel()

    gros = h * w * c * a.dtype.itemsize > 3_900_000_000
    flux = compressees()
    try:
        with tifffile.TiffWriter(f, bigtiff=gros, byteorder='<') as tif:
            tif.write(flux, shape=(h, w, c) if c > 1 else (h, w), dtype=a.dtype, rowsperstrip=rangees,
                      compression='adobe_deflate', predictor=True, iccprofile=icc, metadata=None,
                      software=False, **champs)
    finally:
        flux.close()
    return sommes


def _verifier_copie(chemin, forme, dtype, icc, sommes, annule):
    """Relit le fichier provisoire : dimensions, profil, orientation et chaque bande."""
    try:
        with tifffile.TiffFile(chemin) as tif, ThreadPoolExecutor(noyau.FILS) as ouvriers:
            page = tif.pages.first
            h, w, c = forme
            if ((page.imagelength, page.imagewidth, page.samplesperpixel) != forme or page.dtype != dtype
                    or page.tags.valueof(274) != 1 or page.tags.valueof(34675) != icc):
                raise Echec(textes.VERIFICATION)
            plan = segments.Plan(page, c)
            if len(plan) != len(sommes):
                raise Echec(textes.VERIFICATION)
            fd = os.open(chemin, os.O_RDONLY)
            try:
                def somme(k):
                    verifier(annule)
                    return zlib.crc32(np.ascontiguousarray(plan.lire_segment(fd, k)[0]))

                for attendue, lue in zip(sommes, ouvriers.map(somme, range(len(sommes))), strict=True):
                    if attendue != lue:
                        raise Echec(textes.VERIFICATION)
            finally:
                os.close(fd)
    except (Echec, Annule, OSError):
        raise
    except Exception as e:    # un décodeur refuse ce qui vient d'être écrit
        verifier(annule)
        raise Echec(textes.VERIFICATION) from e


def _placer(provisoire, destination):
    """Donne au fichier provisoire son nom final, sans jamais écraser."""
    try:
        os.link(provisoire, destination)    # atomique, refuse tout nom pris
        return
    except FileExistsError:
        raise Echec(textes.NOM_PRIS) from None
    except OSError:
        pass    # pas de liens physiques ici (NAS, FAT) : renommage sans remplacement
    try:
        systeme.renommer_sans_remplacer(provisoire, destination)
    except FileExistsError:
        raise Echec(textes.NOM_PRIS) from None
    except OSError as e:
        if e.errno in (errno.EINVAL, errno.ENOSYS, errno.EOPNOTSUPP, errno.EPERM):
            raise Echec(textes.DOSSIER_SANS_GARANTIE) from None
        raise


def enregistrer(image, destination, pose=DROIT, reglages=None, annule=None):
    """Écrit la copie TIFF de `image` sous `destination`, qui ne doit pas exister.

    pose : rotation et retournement à reporter ; reglages : tons à recalculer, ou None.
    Lève Echec (cause à afficher) ou Annule ; dans les deux cas, aucun fichier ne reste.
    """
    destination = os.path.abspath(destination)
    provisoire = None
    try:
        if empeche(image):
            raise Echec(empeche(image))
        if reglages is not None and reglages == rendu.NEUTRE:
            reglages = None
        if reglages is not None and not tons_possibles(image):
            raise Echec(textes.TONS_IMPOSSIBLES)
        _intact(image)
        if existe(destination):
            raise Echec(textes.NOM_PRIS)
        calculee = getattr(image, 'calculee', False)
        if calculee:    # RTI : l'image est calculée ici, sans métadonnées à reprendre
            image = image.figer()
        try:
            source = balises.Balises() if calculee else balises.lire(image.chemin)
        except balises.Illisibles:
            raise Echec(textes.METADONNEES) from None
        champs, inverse = _champs(image, source, pose, reglages)
        transformer = None
        if reglages is not None:
            assoc = champs.get('extrasamples') == [1]
            transformer = tonalite(image, reglages, inverse, assoc)
        a = tourner(_pixels(image, annule), pose)
        _intact(image)    # métadonnées et pixels viennent du même fichier

        dossier, nom = os.path.split(destination)
        chemin = os.path.join(dossier, PROVISOIRE.format(os.path.splitext(nom)[0][:60], secrets.token_hex(4)))
        with open(chemin, 'x+b') as f:    # création exclusive
            provisoire = chemin
            sommes = _ecrire(f, a, transformer, champs, source.icc, annule)
            _sous_repertoires(f, source)
            f.flush()
            os.fsync(f.fileno())
        _verifier_copie(provisoire, a.shape, a.dtype, source.icc, sommes, annule)
        _intact(image)
        verifier(annule)
        _placer(provisoire, destination)
        return destination
    except (Echec, Annule):
        raise
    except lecture.Illisible as e:
        raise Echec(str(e)) from e
    except OSError as e:
        raise Echec(cause(e)) from e
    except MemoryError as e:
        raise Echec(textes.MEMOIRE) from e
    except Exception as e:
        raise Echec(f'{type(e).__name__} : {e}'[:200]) from e
    finally:
        if provisoire is not None and os.path.lexists(provisoire):
            try:
                os.unlink(provisoire)
            except OSError:
                pass
