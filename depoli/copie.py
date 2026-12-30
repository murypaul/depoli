"""Enregistrer une copie : un nouveau fichier, au format que dit son extension.

Le TIFF s'écrit ici, les autres formats dans formats_copie.py. Fichier provisoire créé en exclusivité dans le
dossier d'arrivée, relu, puis mis en place sans jamais écraser. Aucun chemin existant n'est ouvert en écriture.

Autres écrivains de fichiers d'images : acceleration.py et original.py, qui écrivent de la même façon un fichier
neuf (original.py par la mécanique d'ici), et remplacement.py, seul à remplacer un fichier de l'opérateur."""
import errno
import math
import os
import secrets
import shutil
import struct
import tempfile
import unicodedata
import zlib
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace

import imagecodecs
import numpy as np
import tifffile

from depoli import cadre as cadres
from depoli import couleur, formats_copie, noyau, rendu, systeme, textes
from depoli.conteneurs import Echec
from depoli.lecture import balises, memoire, segments, zones
from depoli.lecture.dossier import INFO
from depoli.lecture.erreurs import Annule, Illisible, verifier
from depoli.orientation import DROIT, couchee, orienter, poser

BANDE = 1 << 20          # octets visés par bande du fichier écrit
NIVEAU = 6               # deflate
TUILE = 512              # côté des tuiles d'une copie à ouverture rapide
PROVISOIRE = '.{}.depoli-{}.partiel'


def empeche(image):
    """Cause qui interdit la copie de cette image, ou ''."""
    if image is None or image.apercu:
        return textes.COPIE_ATTENDRE
    if image.vectoriel:
        return textes.COPIE_DESSIN
    if image.origine and image.origine.copie:
        return image.origine.copie
    return textes.COPIE_APERCU.format(image.apercu_appareil) if image.apercu_appareil else ''


def tons_possibles(image):
    """Les tons se recalculent dans l'espace du fichier : il faut ses courbes et sa matrice."""
    return not image.approchee and not image.origine


def rapide_possible(image):
    """Les niveaux réduits se calculent sur des codes : pas sur des valeurs étalées."""
    return not image.origine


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


def proposer(source, modele=None, ext='.tif'):
    """`<nom>_copie.<ext>` à côté de l'original, numéroté si ce nom est pris ; modele : autre gabarit que
    NOM_COPIE."""
    dossier, fichier = os.path.split(os.path.abspath(source))
    if fichier.lower() == INFO:    # Relight : la copie va à côté du dossier, pas parmi ses plans
        dossier, radical = os.path.split(dossier)
    else:
        radical = os.path.splitext(fichier)[0]
    radical = (modele or textes.NOM_COPIE).format(radical)
    try:
        pris = set(map(_plat, os.listdir(dossier)))    # listé une fois : un dossier du NAS peut être long
    except OSError:
        pris = set()
    candidat, n = radical + ext, 1
    while _plat(candidat) in pris:
        n += 1
        candidat = f'{radical}_{n}{ext}'
    return os.path.join(dossier, candidat)


def nommer(chemin, cle):
    """Chemin tapé et son format : celui de son extension, sinon l'extension du format `cle` est ajoutée."""
    tape = formats_copie.du_nom(chemin)
    return (chemin, tape) if tape else (chemin + formats_copie.EXTENSIONS[cle][0], cle)


def cause(e):
    """Cause courte d'une erreur du système."""
    connues = {errno.ENOSPC: textes.DISQUE_PLEIN, errno.EDQUOT: textes.DISQUE_PLEIN, errno.EACCES: textes.REFUSE,
               errno.EPERM: textes.REFUSE, errno.EROFS: textes.LECTURE_SEULE, errno.ENOENT: textes.DOSSIER_ABSENT,
               errno.ENAMETOOLONG: textes.NOM_TROP_LONG, errno.EFBIG: textes.TROP_GROS_DISQUE}
    return connues.get(e.errno) or e.strerror or str(e)


def reouvrir(provisoire):
    """Un fichier neuf déjà créé, rouvert pour y écrire, sans le tronquer."""
    return open(provisoire, 'r+b')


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


def _pixels(image, cadre, annule):
    """Valeurs du fichier, orientées, pleine définition ; celles du cadre seul, s'il y en a un."""
    if not isinstance(image, zones.HorsMemoire):
        if cadre is None:
            return image.valeurs
        x, y, largeur, hauteur = cadre
        return image.valeurs[y:y + hauteur, x:x + largeur]
    plan = image.plans[0]
    x, y, largeur, hauteur = cadre or (0, 0, image.largeur, image.hauteur)
    if cadre is not None and image.segment_trop_grand():
        raise Echec(textes.BANDES_TROP_GRANDES)
    memoire.exiger(image.besoin(cadre))
    boite = image.boite_fichier(x, y, x + largeur, y + hauteur)
    with _ouvert(image.chemin) as fd:
        return orienter(plan.lire(fd, *boite, annule), image.orientation)


@contextmanager
def _ouvert(chemin):
    fd = os.open(chemin, os.O_RDONLY)
    try:
        yield fd
    finally:
        os.close(fd)


def _inverses(courbes):
    """Courbes inverses : de la racine de la lumière (65536 entrées) au code, de 0 à 1."""
    x = np.linspace(0, 1, 1 << 20)
    racines = np.linspace(0, 1, 65536) ** 2
    return np.array([np.interp(racines, np.maximum.accumulate(c(x)), x) for c in courbes])


def tonalite(image, reglages, inverse=False, assoc=False, huit=False):
    """Fonction qui recalcule une bande (h, w, c) : négatif, gris, exposition, contraste, comme à l'écran.

    Rend des codes de 16 bits : dans un canal sombre, un pas de code Adobe RGB 8 bits vaut jusqu'à 13 niveaux d'écran.
    Espace du profil du fichier ; contraste sur les codes sRGB. inverse : codes à lire à l'envers (le blanc
    vaut 0), la sortie est alors à l'endroit. huit : codes de 8 bits, arrondis une seule fois.
    """
    codes = np.linspace(0, 1, 1 << image.bits_tableau)
    if inverse:
        codes = 1 - codes
    il = np.array([c(codes) for c in image.profil.courbes])
    if reglages.negatif:
        il = couleur.SRGB.courbes[0](1 - np.clip(couleur.srgb_code(il), 0, 1))
    ol = _inverses(image.profil.courbes)
    k = couleur.facteur_contraste(reglages.contraste) if reglages.contraste else 1.0
    vers = np.linalg.solve(couleur.SRGB.matrice, image.matrice)
    lum = couleur.luminance(image.matrice) if reglages.gris else None
    retour = np.linalg.inv(vers)
    gain = 2.0 ** reglages.exposition
    # un fil par appel : les bandes sont déjà calculées en parallèle
    if huit:
        return lambda bande: noyau.copier(bande, assoc, il, lum, gain, k, vers, retour, ol, fils=1, maxi=255)
    return lambda bande: noyau.copier(bande, assoc, il, lum, gain, k, vers, retour, ol, fils=1)


def profondeur(image, tons):
    """Bits par canal d'une copie TIFF ; tons : recalculés ou non (voir tonalite)."""
    return 16 if tons else image.bits_tableau


def _resolution(image, source, pose):
    """(x, y, unité TIFF) à écrire, ou None : valeurs d'origine si le fichier les a dans ses balises, sinon celle
    lue."""
    transpose = not pose[0]
    bruts = [source.principal.get(b) for b in (282, 283)]
    if all(e and e[0] == 5 and e[1] == 1 for e in bruts):
        fractions = [struct.unpack('<II', e[2]) for e in bruts]
        if couchee(image.orientation) != transpose:    # JPEG et PNG compris
            fractions.reverse()
        return (*fractions, source.nombre(296, 2))
    if image.resolution:
        x, y = image.resolution[::-1] if transpose else image.resolution
        return x, y, 2
    return None


def _canaux_entiers(image, source):
    if image.format == 'TIFF' and source.nombre(277, 1) != image.valeurs.shape[2]:
        raise Echec(textes.CANAUX)


def _champs(image, source, pose, reglages, rogne=False):
    """Ce que la page TIFF reçoit, hors pixels."""
    canaux = image.valeurs.shape[2]
    tiff = image.format == 'TIFF'
    _canaux_entiers(image, source)
    inverse = tiff and source.nombre(262) == 0    # MINISWHITE
    alpha = []
    if canaux in (2, 4):
        genre = source.nombre(338, 2) if tiff else 1 if image.premul else 2
        alpha = [genre]
    photometrie = 'rgb' if canaux >= 3 else 'miniswhite' if inverse and reglages is None else 'minisblack'
    champs = {'photometric': photometrie, 'planarconfig': 'contig'}
    if alpha:
        champs['extrasamples'] = alpha

    lue = _resolution(image, source, pose)
    if lue:
        x, y, unite = lue
        champs['resolution'] = x, y
        champs['resolutionunit'] = unite
    extratags = [(274, 3, 1, 1, True)]
    for balise, (genre, nombre, valeur) in sorted(source.reprises(rogne).items()):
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


def _sous_repertoires(f, source, rogne=False):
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
    exif = balises.EXIF_LAISSEES + (balises.EXIF_ROGNEES if rogne else ())
    for balise, repertoire, laissees in ((balises.EXIF, source.exif, exif), (balises.GPS, source.gps, ())):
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


def _predit(dtype):
    """Le prédicteur horizontal ne vaut que pour des entiers."""
    return dtype.kind in 'ui'


def _compresser(b):
    """Prédicteur horizontal (différence avec le pixel de gauche), puis deflate."""
    if not _predit(b.dtype):
        return imagecodecs.zlib_encode(np.ascontiguousarray(b), NIVEAU)
    ecart = b.copy()
    ecart[:, 1:] -= b[:, :-1]
    return imagecodecs.zlib_encode(ecart, NIVEAU)


def _ecrire(f, a, dtype, transformer, champs, icc, annule):
    """Écrit la page, bandes compressées en parallèle ; rend la somme de contrôle de chaque bande.

    dtype : type écrit, celui de `a` sauf si `transformer` en change."""
    h, w, c = a.shape
    rangees = max(1, BANDE // (w * c * dtype.itemsize))
    sommes = []

    def bande(y):
        verifier(annule)
        b = np.ascontiguousarray(a[y:y + rangees])
        if transformer:
            b = transformer(b)
        return zlib.crc32(b), _compresser(b)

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

    gros = h * w * c * dtype.itemsize > 3_900_000_000
    flux = compressees()
    try:
        with tifffile.TiffWriter(f, bigtiff=gros, byteorder='<') as tif:
            tif.write(flux, shape=(h, w, c) if c > 1 else (h, w), dtype=dtype, rowsperstrip=rangees,
                      compression='adobe_deflate', predictor=_predit(dtype), iccprofile=icc, metadata=None,
                      software=False, **champs)
    finally:
        flux.close()
    return sommes


# copie à ouverture rapide : tuiles et pyramide, écrites au fil de la lecture
def _morceaux(image, pose, cadre, annule):
    """((h, w, c) écrits, type, blocs de rangées dans l'ordre d'écriture)."""
    if isinstance(image, zones.HorsMemoire):
        if image.empeche_copie(pose, cadre):
            raise Echec(image.empeche_copie(pose, cadre))
        plan = image.plans[0]
        travers = image.en_travers(pose)
        if not travers or plan.tuile:
            return _lus(image, plan, pose, plan.sw if travers else plan.sh, cadre, annule)
    a = poser(_pixels(image, cadre, annule), pose)
    return a.shape, a.dtype, (a[y:y + TUILE] for y in range(0, len(a), TUILE))


def _lus(image, plan, pose, pas, cadre, annule):
    """Comme _morceaux, lu dans le fichier. pas : rangées d'un segment dans le sens de l'écriture."""
    p, _, r, s = pose
    x0, y0, W, H = cadre or (0, 0, image.largeur, image.hauteur)
    h, w = (H, W) if p else (W, H)
    haut = pas * math.ceil(TUILE / pas)    # des segments entiers, pour ne les décoder qu'une fois
    memoire.exiger(3 * min(haut, h) * w * plan.canaux * plan.dtype.itemsize)

    def blocs(fd):
        for y in range(0, h, haut):
            verifier(annule)
            fin = min(y + haut, h)
            # la bande écrite, dans le repère du cadre, affiché
            if p:
                boite = (0, y, W, fin) if s == 1 else (0, H - fin, W, H - y)
            else:
                boite = (y, 0, fin, H) if r == 1 else (W - fin, 0, W - y, H)
            g, t, d, b = boite
            lu = plan.lire(fd, *image.boite_fichier(x0 + g, y0 + t, x0 + d, y0 + b), annule)
            yield poser(orienter(lu, image.orientation), pose)

    def ouverts():
        with _ouvert(image.chemin) as fd:
            yield from blocs(fd)

    return (h, w, plan.canaux), plan.dtype, ouverts()


def _rangees(blocs):
    """Redécoupe des blocs de rangées en rangées de tuiles (TUILE lignes, moins pour la dernière)."""
    reste = None
    for bloc in blocs:
        if reste is not None:
            bloc = np.concatenate([reste, bloc])
        entier = len(bloc) - len(bloc) % TUILE
        for y in range(0, entier, TUILE):
            yield bloc[y:y + TUILE]
        reste = bloc[entier:].copy() if entier < len(bloc) else None
    if reste is not None:
        yield reste


def _tuiles(rangee, ouvriers, annule):
    """(somme de contrôle, octets compressés) de chaque tuile d'une rangée."""
    def tuile(x):
        verifier(annule)
        lue = np.ascontiguousarray(rangee[:, x:x + TUILE])
        h, w, c = lue.shape
        if (h, w) == (TUILE, TUILE):
            return zlib.crc32(lue), _compresser(lue)
        entiere = np.zeros((TUILE, TUILE, c), lue.dtype)
        entiere[:h, :w] = lue
        return zlib.crc32(lue), _compresser(entiere)

    return ouvriers.map(tuile, range(0, rangee.shape[1], TUILE))


class _Reductions:
    """Niveaux réduits de la pyramide : moyennes 2x2 en lumière linéaire, gardées compressées dans `reserve`."""

    def __init__(self, image, dtype, inverse, assoc, niveaux, reserve, ouvriers, annule):
        courbes = (image.profil if tons_possibles(image) else couleur.SRGB).courbes
        self.il = couleur.table_fichier(courbes, dtype.itemsize * 8, inverse)
        maxi = np.iinfo(dtype).max
        codes = np.rint(_inverses(courbes) * maxi)
        self.retour = (maxi - codes if inverse else codes).astype(dtype)
        self.assoc, self.dtype = assoc, dtype
        self.reserve, self.ouvriers, self.annule = reserve, ouvriers, annule
        self.attente = [[] for _ in range(niveaux)]
        self.places = [[] for _ in range(niveaux)]
        self.sommes = [[] for _ in range(niveaux)]

    def ajouter(self, rangee):
        """Une rangée de la pleine définition."""
        if self.attente:
            self._recevoir(0, noyau.moitie(rangee, self.il, self.assoc))

    def _recevoir(self, m, bloc):
        self.attente[m].append(bloc)
        if sum(map(len, self.attente[m])) >= TUILE:
            self._vider(m)

    def _vider(self, m):
        bloc = np.concatenate(self.attente[m])
        self.attente[m] = []
        self._deposer(m, self._codes(bloc))
        if m + 1 < len(self.attente):
            self._recevoir(m + 1, noyau.moitie(bloc, couleur.TABLE_NIVEAUX, True))

    def _deposer(self, m, codes):
        """Garde les tuiles d'une rangée du niveau m + 1."""
        for somme, octets in _tuiles(codes, self.ouvriers, self.annule):
            self.places[m].append((self.reserve.seek(0, os.SEEK_END), len(octets)))
            self.reserve.write(octets)
            self.sommes[m].append(somme)

    def _codes(self, bloc):
        """Racine de la lumière, multipliée par l'alpha, vers les codes du fichier."""
        nc = bloc.shape[2]
        alpha = nc in (2, 4)
        d = np.empty(bloc.shape, self.dtype)
        for c in range(nc - alpha):
            v = bloc[:, :, c]
            if alpha and not self.assoc:
                part = np.maximum(bloc[:, :, -1], 1).astype(np.float32)
                v = np.minimum(v * np.sqrt(65535 / part) + .5, 65535).astype(np.uint16)
            d[:, :, c] = self.retour[c].take(v)
        if alpha:
            d[:, :, -1] = np.rint(bloc[:, :, -1] * (np.iinfo(self.dtype).max / 65535))
        return d

    def finir(self):
        for m in range(len(self.attente)):
            if self.attente[m]:
                self._vider(m)

    def lire(self, m):
        for position, taille in self.places[m]:
            verifier(self.annule)
            self.reserve.seek(position)
            yield self.reserve.read(taille)


def _niveaux(h, w):
    """(h, w) de la pleine définition et de ses moitiés, jusqu'à tenir dans une tuile."""
    formes = [(h, w)]
    while max(formes[-1]) > TUILE:
        formes.append(tuple((n + 1) // 2 for n in formes[-1]))
    return formes


def _verifier_place(dossier, forme, dtype):
    """Echec si le disque peut manquer : pleine définition et niveaux non compressés, ceux-ci deux fois
    (ils passent par un fichier de réserve)."""
    h, w, c = forme
    pleine, *reduits = (a * b * c * dtype.itemsize for a, b in _niveaux(h, w))
    besoin = (pleine + 2 * sum(reduits)) * 101 // 100 + (1 << 20)
    libre = shutil.disk_usage(dossier).free
    if besoin > libre:
        raise Echec(textes.PLACE.format(textes.decimal(besoin / 1e9), textes.decimal(libre / 1e9)))


def _ecrire_tuiles(f, reserve, image, morceaux, transformer, champs, inverse, icc, annule, avancer):
    """Écrit la pyramide (BigTIFF si besoin) ; rend les formes et les sommes de chaque page.

    morceaux : forme et type écrits, blocs lus."""
    (h, w, c), dtype, blocs = morceaux
    formes = _niveaux(h, w)
    gros = sum(a * b for a, b in formes) * c * dtype.itemsize > 3_900_000_000
    assoc = champs.get('extrasamples') == [1]
    sommes = []
    commun = {'dtype': dtype, 'tile': (TUILE, TUILE), 'compression': 'adobe_deflate', 'predictor': True,
              'metadata': None, 'software': False}

    def forme(a, b):
        return (a, b, c) if c > 1 else (a, b)

    with ThreadPoolExecutor(noyau.FILS) as ouvriers:
        reductions = _Reductions(image, dtype, inverse, assoc, len(formes) - 1, reserve, ouvriers, annule)

        def pleine():
            faites = 0
            for rangee in _rangees(blocs):
                verifier(annule)
                if transformer:
                    rangee = np.concatenate(list(ouvriers.map(transformer, np.array_split(rangee, noyau.FILS))))
                tuiles = list(_tuiles(rangee, ouvriers, annule))
                reductions.ajouter(rangee)    # avant le dernier yield : tifffile ne reprend pas la main après
                faites += len(rangee)
                avancer(.7 * faites / h)
                for somme, octets in tuiles:
                    sommes.append(somme)
                    yield octets

        flux = pleine()
        try:
            with tifffile.TiffWriter(f, bigtiff=gros, byteorder='<') as tif:
                tif.write(flux, shape=forme(h, w), subifds=len(formes) - 1 or None, iccprofile=icc, **commun,
                          **champs)
                reductions.finir()
                page = {n: champs[n] for n in ('photometric', 'planarconfig', 'extrasamples') if n in champs}
                for m, taille in enumerate(formes[1:]):
                    tif.write(reductions.lire(m), shape=forme(*taille), subfiletype=1, **commun, **page)
                    avancer(.7 + .05 * (m + 1) / (len(formes) - 1))
        finally:
            flux.close()
            blocs.close()
    return [(a, b, c) for a, b in formes], [sommes, *reductions.sommes]


def _verifier_copie(chemin, formes, dtype, icc, sommes, annule, avancer):
    """Relit le fichier provisoire : dimensions, profil, orientation et chaque bande ou tuile, de chaque page."""
    try:
        with tifffile.TiffFile(chemin) as tif, ThreadPoolExecutor(noyau.FILS) as ouvriers:
            premiere = tif.pages.first
            pages = [premiere, *(premiere.pages or ())]
            if (len(pages) != len(formes) or premiere.tags.valueof(274) != 1
                    or premiere.tags.valueof(34675) != icc):
                raise Echec(textes.VERIFICATION)
            total, faites = sum(map(len, sommes)), 0
            fd = os.open(chemin, os.O_RDONLY)
            try:
                for page, (h, w, c), attendues in zip(pages, formes, sommes, strict=True):
                    if ((page.imagelength, page.imagewidth, page.samplesperpixel) != (h, w, c)
                            or page.dtype != dtype):
                        raise Echec(textes.VERIFICATION)
                    plan = segments.Plan(page, c)
                    if len(plan) != len(attendues):
                        raise Echec(textes.VERIFICATION)

                    def somme(k, plan=plan):
                        verifier(annule)
                        return zlib.crc32(np.ascontiguousarray(plan.lire_segment(fd, k)[0]))

                    for attendue, lue in zip(attendues, ouvriers.map(somme, range(len(plan))), strict=True):
                        if attendue != lue:
                            raise Echec(textes.VERIFICATION)
                        faites += 1
                        avancer(.75 + .25 * faites / total)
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


def verifier_demande(cle, image, pose, reglages, cadre, rapide):
    """Refus qui tiennent à ce qui est demandé, avant toute lecture ; rend (réglages, cadre) normalisés."""
    if empeche(image):
        raise Echec(empeche(image))
    if reglages is not None and reglages == rendu.NEUTRE:
        reglages = None
    if reglages is not None and not tons_possibles(image):
        raise Echec(textes.TONS_CONVERTIS if image.origine else textes.TONS_IMPOSSIBLES)
    if rapide and cle != 'tif':
        raise Echec(textes.RAPIDE_TIFF)
    if rapide and not rapide_possible(image):
        raise Echec(textes.RAPIDE_ORIGINE)
    if cadre is not None:
        if getattr(image, 'calculee', False):
            raise Echec(textes.ROGNAGE_RTI)
        cadre = cadres.Cadre(*map(int, cadre))
        if not cadres.valable(cadre, image.largeur, image.hauteur):
            raise Echec(textes.ROGNAGE_HORS)
    refus = formats_copie.empeche(cle, image, pose, cadre, reglages is not None)
    if refus:
        raise Echec(refus)
    return reglages, cadre


def preparer(cle, image, dossier, pose, reglages, annule, rapide, avancer, cadre, qualite):
    """(écrire dans le fichier ouvert, relire le fichier écrit) pour une demande vérifiée ; `dossier` : celui
    d'arrivée. Aussi pour l'enregistrement sur l'original (original.py) : une seule mécanique d'écriture."""
    if formats_copie.sans_recompression(cle, image, cadre, reglages is not None):
        return _recopie(image, pose, annule)
    calculee = getattr(image, 'calculee', False)
    if calculee:    # RTI : l'image est calculée ici, sans métadonnées à reprendre
        image = image.figer()
    try:
        source = balises.Balises() if calculee else balises.lire(image.chemin)
    except balises.Illisibles:
        raise Echec(textes.METADONNEES) from None
    # un profil décrit sans ICC (nclx d'un HEIF) est écrit en ICC
    icc = source.icc or image.profil.octets or None
    if cle == 'tif':
        return _tiff(image, source, icc, dossier, pose, reglages, annule, rapide, avancer, cadre)
    return _autre(cle, image, source, icc, pose, reglages, annule, cadre, qualite)


def enregistrer(image, destination, pose=DROIT, reglages=None, annule=None, rapide=False, avancer=None,
                cadre=None, qualite=formats_copie.QUALITE):
    """Écrit la copie de `image` sous `destination`, qui ne doit pas exister ; son extension dit le format.

    pose : rotation et retournement à reporter ; reglages : tons à recalculer, ou None.
    rapide : TIFF en tuiles avec pyramide, écrit morceau par morceau ; avancer(part faite) le suit.
    cadre : partie gardée, (x, y, largeur, hauteur) en pixels de l'image avant la pose (voir cadre.py), ou None.
    qualite : d'un JPEG à compresser.
    Lève Echec (cause à afficher) ou Annule ; dans les deux cas, aucun fichier ne reste.
    """
    destination = os.path.abspath(destination)
    provisoire = None
    if not (rapide and avancer):    # la copie ordinaire ne dit pas d'avancement
        avancer = lambda part: None  # noqa: E731
    try:
        cle = formats_copie.du_nom(destination)
        if cle is None:
            raise Echec(textes.EXTENSION)
        reglages, cadre = verifier_demande(cle, image, pose, reglages, cadre, rapide)
        _intact(image)
        if existe(destination):
            raise Echec(textes.NOM_PRIS)
        ecrire, relire = preparer(cle, image, os.path.dirname(destination), pose, reglages, annule, rapide, avancer,
                                  cadre, qualite)
        _intact(image)    # métadonnées et pixels viennent du même fichier

        dossier, nom = os.path.split(destination)
        chemin = os.path.join(dossier, PROVISOIRE.format(os.path.splitext(nom)[0][:60], secrets.token_hex(4)))
        with open(chemin, 'x+b') as f:    # création exclusive
            provisoire = chemin
            ecrire(f)
            f.flush()
            os.fsync(f.fileno())
        relire(provisoire)
        _intact(image)
        verifier(annule)
        _placer(provisoire, destination)
        return destination
    except (Echec, Annule):
        raise
    except Illisible as e:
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


# Trois écritures, une seule mécanique : chacune rend (écrire dans le fichier ouvert, relire le fichier écrit).
def _tiff(image, source, icc, dossier, pose, reglages, annule, rapide, avancer, cadre):
    if image.origine:    # les valeurs du fichier, pas la copie étalée ; son profil, tel quel
        icc = source.icc or image.origine.icc
        image = replace(image, valeurs=image.origine.valeurs, origine=None)
    champs, inverse = _champs(image, source, pose, reglages, cadre is not None)
    transformer = None
    if reglages is not None:
        assoc = champs.get('extrasamples') == [1]
        transformer = tonalite(image, reglages, inverse, assoc)
    if rapide:
        forme, dtype, blocs = _morceaux(image, pose, cadre, annule)
    else:
        a = poser(_pixels(image, cadre, annule), pose)
        dtype = a.dtype
    dtype = dtype if transformer is None else np.dtype(np.uint16)
    if rapide:
        _verifier_place(dossier, forme, dtype)
    ecrit = []

    def ecrire(f):
        if rapide:
            with tempfile.TemporaryFile(dir=dossier) as reserve:
                formes, sommes = _ecrire_tuiles(f, reserve, image, (forme, dtype, blocs), transformer, champs,
                                                inverse, icc, annule, avancer)
        else:
            formes, sommes = [a.shape], [_ecrire(f, a, dtype, transformer, champs, icc, annule)]
        _sous_repertoires(f, source, cadre is not None)
        ecrit.extend((formes, sommes))

    def relire(chemin):
        formes, sommes = ecrit
        _verifier_copie(chemin, formes, dtype, icc, sommes, annule, avancer)

    return ecrire, relire


def _autre(cle, image, source, icc, pose, reglages, annule, cadre, qualite):
    """PNG, JPEG XL, JPEG 2000, WebP et JPEG : l'image est écrite d'un bloc, en mémoire."""
    _canaux_entiers(image, source)
    garde = cadre or cadres.Cadre(0, 0, image.largeur, image.hauteur)
    formats_copie.exiger(cle, image, garde, reglages is not None, annule)
    canaux = image.valeurs.shape[2]
    premul = canaux in (2, 4) and image.premul
    transformer = None
    if reglages is not None:
        inverse = image.format == 'TIFF' and source.nombre(262) == 0
        transformer = tonalite(image, reglages, inverse, premul, cle in formats_copie.SUR_8_BITS)
    a = formats_copie.pixels(cle, poser(_pixels(image, cadre, annule), pose), transformer, annule)
    resolution = _resolution(image, source, pose)
    porte = []

    def ecrire(f):
        porte.append(formats_copie.ecrire(cle, f, a, source, icc, resolution, cadre is not None, premul, qualite,
                                          annule))

    def relire(chemin):
        formats_copie.verifier_fichier(cle, chemin, a, porte[0], premul, annule)

    return ecrire, relire


def _recopie(image, pose, annule):
    """JPEG vers JPEG, sans recompression."""
    octets, orientation = formats_copie.recopie(image, pose, annule)

    def relire(chemin):
        formats_copie.verifier_recopie(chemin, octets, orientation, annule)

    return (lambda f: f.write(octets)), relire
