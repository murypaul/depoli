"""Accélérer l'ouverture d'un TIFF, sur place (lot 17) : une pyramide s'ajoute, rien n'est réécrit.

Le fichier neuf est un fichier provisoire du même dossier : les octets de l'original à leur place, sauf la
position du premier répertoire dans l'en-tête, puis, à la suite, les niveaux réduits (SubIFD en tuiles) et un
répertoire principal qui reprend les entrées d'origine telles quelles, plus la balise 330. Il est relu du disque
et comparé à l'original ; alors seulement remplacement.py le met à sa place. L'original n'est ouvert qu'en
lecture."""
import errno
import hashlib
import math
import os
import shutil
import stat
import sys
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple

import numpy as np

from depoli import copie, noyau, remplacement, systeme, textes, tiff_brut
from depoli.copie import TUILE, Echec
from depoli.lecture import fichier, formats, memoire, segments, zones
from depoli.lecture.charge import preparer_couleur
from depoli.lecture.erreurs import Annule, Illisible, verifier

FILS = max(1, noyau.FILS // 3)    # décodage et compression : le reste est à l'image affichée
BLOC = 4 << 20
MARGE = 16 << 20                  # place libre à laisser en plus
QUATRE_GIO = 1 << 32
DELAI_PARTAGE = 2.0               # s : sur un partage, fermeture différée et attributs gardés en mémoire du client
JEUNE = 1.0                       # s : un provisoire plus récent n'est pas tenu pour abandonné
# partage SMB (E17.13) : ces attributs ne sont pas listés, ils se lisent par leur nom. Chaque ligne : les deux noms
# d'une même chose, dans l'ordre où les reposer (l'ACL avant les attributs DOS, qu'elle pourrait changer).
SMB = (('system.cifs_ntsd', 'system.smb3_ntsd'), ('system.cifs_acl', 'system.smb3_acl'),
       ('user.cifs.creationtime', 'user.smb3.creationtime'), ('user.cifs.dosattrib', 'user.smb3.dosattrib'))
NOMS_SMB = tuple(n for noms in SMB for n in noms)
ABSENT = (errno.ENODATA, errno.EOPNOTSUPP, errno.EPERM, errno.EINVAL)
# disques où tout ce qu'un fichier porte se lit et se repose. Ailleurs (NTFS, exFAT, autres partages), une partie
# peut rester invisible, comme les flux nommés de Windows : refus. Un partage SMB dit s'il y en a : le fichier qui en
# porte est refusé, celui dont la liste ne se lit pas aussi
DISQUES = ('ext2', 'ext3', 'ext4', 'xfs', 'btrfs', 'f2fs', 'tmpfs', 'cifs')
JALON = lambda nom: None    # noqa: E731 ; les tests y coupent l'opération à chaque étape


class Examen(NamedTuple):
    """Ce qui est su avant toute écriture."""
    chemin: str
    etat: os.stat_result          # de l'original
    structure: tiff_brut.Structure
    formes: list                  # (h, w) de la pleine définition et des niveaux
    canaux: int
    ajout: int                    # octets ajoutés au plus
    attributs: dict
    drapeaux: int
    mentions: list                # ce qui ne sera pas repris


_vus = {}    # (chemin, date, taille) -> proposé ou non : le menu ne relit pas l'en-tête à chaque fois


def proposable(chemin):
    """Vrai pour un TIFF de plus de 256 Mio sans pyramide (E17.2). Lit l'en-tête seul."""
    if not chemin or not sys.platform.startswith('linux'):
        return False
    try:
        etat = os.stat(chemin)
        if not stat.S_ISREG(etat.st_mode) or etat.st_size <= fichier.LONG:
            return False
        cle = chemin, etat.st_mtime_ns, etat.st_size
        if cle not in _vus:
            import tifffile

            with open(chemin, 'rb') as f:
                if f.read(4) not in formats.SIGNATURES_TIFF:
                    return False
            with tifffile.TiffFile(chemin) as tif:
                _vus[cle] = not (tif.pages.first.pages or formats.niveaux_fichier(tif))
        return _vus[cle]
    except Exception:    # un fichier illisible n'a rien à accélérer
        return False


def _lire_attributs(fd):
    """{nom: valeur} : les attributs étendus listés (ACL comprises), puis ceux d'un partage SMB, lus par nom."""
    try:
        lus = {nom: os.getxattr(fd, nom) for nom in os.listxattr(fd) if nom not in NOMS_SMB}
    except OSError as e:
        if e.errno not in (errno.EOPNOTSUPP, errno.ENOSYS):
            raise
        lus = {}
    for noms in SMB:
        for nom in noms:
            try:
                lus[nom] = os.getxattr(fd, nom)
                break
            except OSError as e:
                if e.errno not in ABSENT:
                    raise
    return lus


def _attribut(lus, rang):
    """Valeur du rang-ième attribut SMB, ou None."""
    return next((lus[n] for n in SMB[rang] if n in lus), None)


def _borne(formes, canaux, octets):
    """Octets ajoutés au plus : tuiles entières, que deflate n'allonge que de quelques millièmes."""
    total = 1 << 16
    for h, w in formes[1:]:
        tuiles = math.ceil(h / TUILE) * math.ceil(w / TUILE) * canaux
        total += tuiles * (TUILE * TUILE * octets * 1005 // 1000 + 64)
    return total


def _page(chemin, taille):
    """(forme des niveaux, canaux, octets par valeur) de la page ; lève Echec."""
    import tifffile

    try:
        with tifffile.TiffFile(chemin) as tif:
            page = tif.pages.first
            if len(tif.pages) != 1 or (page.is_imagej and (tif.imagej_metadata or {}).get('images', 1) > 1):
                raise Echec(textes.PLUSIEURS_PAGES)
            formats.refuser_brut(tif)
            couleurs, alpha = formats.controler(page, taille)
            canaux = couleurs + bool(alpha)
            if page.photometric.name == 'YCBCR':
                raise Echec(textes.YCBCR)
            if page.samplesperpixel != canaux:
                raise Echec(textes.CANAUX_PYRAMIDE)
            plan = segments.Plan(page, canaux)
            octets = plan.dtype.itemsize
    except Echec:
        raise
    except Illisible as e:
        raise Echec(str(e)) from e
    except OSError:
        raise
    except Exception as e:
        raise Echec(textes.STRUCTURE) from e
    if plan.sh * plan.sw * canaux * octets > zones.SEGMENT_MAXI:
        raise Echec(textes.BANDES)
    formes = copie._niveaux(plan.hauteur, plan.largeur)
    if len(formes) == 1:
        raise Echec(textes.PETITE)
    haut = min(plan.sh * math.ceil(TUILE / plan.sh), plan.hauteur)
    if 3 * haut * plan.largeur * canaux * octets > systeme.memoire_disponible() - memoire.RESERVE:
        raise Echec(textes.MEMOIRE)
    return formes, canaux, octets


def _exiger_disque(chemin):
    if systeme.genre_disque(chemin) not in DISQUES:
        raise Echec(textes.DISQUE)


def _exiger_du_serveur(fd, chemin):
    """Refus si le fichier, sur un partage SMB, porte des flux nommés, que Linux ne sait ni lire ni reposer, ou un
    autre nom. Le serveur est interrogé : le client peut garder d'anciennes réponses."""
    if systeme.genre_disque(chemin) != 'cifs':
        return
    try:
        noms, liens = systeme.flux_nommes(fd), systeme.liens_smb(fd)
    except OSError as e:
        raise Echec(textes.DISQUE) from e
    if noms:
        raise Echec(textes.FLUX)
    if liens != 1:
        raise Echec(textes.LIENS)


def exiger_fichier(chemin, lire):
    """Refus communs à tout remplacement (lots 17 et 24), sans rien écrire. lire(fd, os.lstat) : ce que l'appelant
    contrôle du contenu. Rend (os.lstat, résultat de lire, attributs, drapeaux) ; lève Echec ou OSError."""
    dossier = os.path.dirname(chemin)
    etat = os.lstat(chemin)
    if stat.S_ISLNK(etat.st_mode):
        raise Echec(textes.LIEN)
    if not stat.S_ISREG(etat.st_mode):
        raise Echec(textes.FORMAT)
    if etat.st_nlink > 1:
        raise Echec(textes.LIENS)
    _exiger_disque(chemin)
    if os.path.lexists(remplacement.garde_de(chemin)):
        raise Echec(textes.GARDE_PRESENTE.format(os.path.basename(remplacement.garde_de(chemin))))
    if len(os.fsencode(os.path.basename(remplacement.partiel_de(chemin)) + '.essai')) > 255:
        raise Echec(textes.NOM_TROP_LONG)
    parent = os.stat(dossier)
    colle = parent.st_mode & stat.S_ISVTX and os.geteuid() not in (0, etat.st_uid, parent.st_uid)
    if colle or not etat.st_mode & 0o200 or not os.access(chemin, os.W_OK) \
            or not os.access(dossier, os.W_OK | os.X_OK):
        raise Echec(textes.PROTEGE)
    fd = os.open(chemin, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        _exiger_du_serveur(fd, chemin)
        lu = lire(fd, etat)
        attributs, poses = _lire_attributs(fd), systeme.drapeaux(fd)
    finally:
        os.close(fd)
    if systeme.ouvert_ici(etat):
        raise Echec(textes.OUVERT_AILLEURS)
    return etat, lu, attributs, poses


def exiger_modifiable(attributs):
    dos = _attribut(attributs, 3)
    if dos and dos[0] & 1:    # lecture seule, au sens du partage
        raise Echec(textes.PROTEGE)


def mentions_de(chemin, etat, attributs):
    """Ce qui ne sera pas repris d'un fichier remplacé."""
    # la date de création d'un partage SMB se repose (sinon, refus avant la copie) ; les autres ne se reposent pas
    mentions = [textes.CREATION] if _attribut(attributs, 2) is None and systeme.date_creation(chemin) else []
    if os.geteuid() and (etat.st_uid != os.geteuid() or etat.st_gid not in (os.getegid(), *os.getgroups())):
        mentions.append(textes.PROPRIETAIRE)
    return mentions


def examiner(chemin):
    """Refus (E17.5) et ce qui ne sera pas repris, sans rien écrire. Lève Echec."""
    if not sys.platform.startswith('linux'):
        raise Echec(textes.LINUX)
    chemin = os.path.abspath(chemin)

    def structure_de(fd, etat):
        try:
            return tiff_brut.lire(fd, etat.st_size)
        except tiff_brut.Inattendue:
            raise Echec(textes.STRUCTURE) from None

    try:
        etat, structure, attributs, poses = exiger_fichier(chemin, structure_de)
        if any(structure.suite):
            raise Echec(textes.PLUSIEURS_PAGES)
        if tiff_brut.SUBIFD in structure.entrees:
            raise Echec(textes.DEJA_SUBIFD)
        formes, canaux, octets = _page(chemin, etat.st_size)
        ajout = _borne(formes, canaux, octets)
        if not structure.gros and etat.st_size + ajout >= QUATRE_GIO:
            raise Echec(textes.QUATRE_GIO)
        besoin, libre = etat.st_size + ajout + MARGE, shutil.disk_usage(os.path.dirname(chemin)).free
        if besoin > libre:
            raise Echec(textes.PLACE.format(textes.decimal(besoin / 1e9), textes.decimal(libre / 1e9)))
    except FileNotFoundError as e:
        raise Echec(textes.INTROUVABLE) from e
    except OSError as e:
        raise Echec(copie.cause(e)) from e
    exiger_modifiable(attributs)
    mentions = mentions_de(chemin, etat, attributs)
    return Examen(chemin, etat, structure, formes, canaux, ajout, attributs, poses, mentions)


def _ecrire_a(fd, octets, position):
    vue = memoryview(octets)
    while vue:
        n = os.pwrite(fd, vue, position)
        vue, position = vue[n:], position + n


class _Ajout:
    """Ce qui s'écrit après les octets de l'original : aligné, et sa somme tenue au fil de l'eau."""

    def __init__(self, fd, debut, pas):
        self.fd, self.fin, self.pas = fd, debut, pas
        self.somme = hashlib.sha256()

    def __call__(self, octets):
        """Écrit `octets` à la suite ; rend leur position."""
        vide = bytes(-self.fin % self.pas)
        position = self.fin + len(vide)
        for bloc in (vide, octets):
            _ecrire_a(self.fd, bloc, self.fin)
            self.somme.update(bloc)
            self.fin += len(bloc)
        return position


class _Niveaux(copie._Reductions):
    """Les réductions de copie.py, déposées dans le fichier au fil du calcul, dans son boutisme et par plan."""

    def __init__(self, image, dtype, inverse, assoc, niveaux, ordre, separe, ajout, ouvriers, annule):
        super().__init__(image, dtype, inverse, assoc, niveaux, None, ouvriers, annule)
        self.type_fichier, self.separe, self.ajout = dtype.newbyteorder(ordre), separe, ajout
        plans = lambda: [{} for _ in range(niveaux)]    # noqa: E731
        self.places, self.sommes = plans(), plans()     # {plan: [...]} par niveau

    def _deposer(self, m, codes):
        h, w, c = codes.shape
        for plan, canaux in enumerate([slice(k, k + 1) for k in range(c)] if self.separe else [slice(None)]):
            def tuile(x, canaux=canaux):
                verifier(self.annule)
                lue = np.ascontiguousarray(codes[:, x:x + TUILE, canaux])
                entiere = np.zeros((TUILE, TUILE, lue.shape[2]), lue.dtype)
                entiere[:lue.shape[0], :lue.shape[1]] = lue
                ecart = entiere.copy()    # prédicteur horizontal, puis deflate
                ecart[:, 1:] -= entiere[:, :-1]
                return zlib.crc32(lue), zlib.compress(ecart.astype(self.type_fichier).tobytes(), copie.NIVEAU)

            for somme, octets in self.ouvriers.map(tuile, range(0, w, TUILE)):
                self.places[m].setdefault(plan, []).append((self.ajout(octets), len(octets)))
                self.sommes[m].setdefault(plan, []).append(somme)

    def a_plat(self, valeurs, m):
        """Dans l'ordre des tuiles du TIFF : plan par plan, puis rangée, puis colonne."""
        return [v for plan in sorted(valeurs[m]) for v in valeurs[m][plan]]


def _copier(source, fd, structure, taille, annule, ceder, avancer):
    """Octets de l'original, l'en-tête laissé à zéro pour la fin ; rend leur SHA-256 telle que lue."""
    somme, position = hashlib.sha256(), 0
    while position < taille:
        verifier(annule)
        ceder()
        bloc = os.pread(source, min(BLOC, taille - position), position)
        if not bloc:
            raise Echec(textes.ORIGINAL_CHANGE)
        somme.update(bloc)
        ecrit = bytes(len(structure.entete)) + bloc[len(structure.entete):] if not position else bloc
        if not position and len(bloc) < len(structure.entete):
            raise Echec(textes.STRUCTURE)
        _ecrire_a(fd, ecrit, position)
        position += len(bloc)
        avancer(.15 * position / taille)
    return somme.digest()


def _bandes(plan):
    """Rangées (y0, y1) qui ne coupent aucun segment, d'au moins une tuile."""
    haut = plan.sh * math.ceil(TUILE / plan.sh)
    return [(y, min(y + haut, plan.hauteur)) for y in range(0, plan.hauteur, haut)]


def _pleine(chemin, canaux, annule, ceder):
    """((y0, y1), valeurs) de la pleine définition, telle que le premier répertoire du fichier la décrit."""
    import tifffile

    with tifffile.TiffFile(chemin) as tif:
        plan = segments.Plan(tif.pages.first, canaux)
    fd = os.open(chemin, os.O_RDONLY)
    try:
        for y0, y1 in _bandes(plan):
            verifier(annule)
            ceder()
            lu = plan.lire(fd, 0, y0, plan.largeur, y1, annule, FILS)
            yield (y0, y1), np.ascontiguousarray(lu, plan.dtype)
    finally:
        os.close(fd)


def _ajouter(examen, fd, annule, ceder, avancer):
    """Niveaux puis répertoire principal, à la suite ; rend (ajout, position, sommes de la pleine définition et
    des niveaux)."""
    import tifffile

    chemin, structure = examen.chemin, examen.structure
    ordre, gros = structure.ordre, structure.gros
    entete, _ = fichier.decrire(chemin)
    image = zones.HorsMemoire(chemin, {0: entete.plans[0]}, **entete.champs)
    preparer_couleur(image, entete.profil, entete.inverse)
    with tifffile.TiffFile(chemin) as tif:
        page = tif.pages.first
        photometrie, config = int(page.photometric), int(page.planarconfig)
        alpha = [int(v) for v in page.extrasamples]
    plan = entete.plans[0]
    ajout = _Ajout(fd, examen.etat.st_size, 8 if gros else 2)
    pleines = []
    with ThreadPoolExecutor(FILS) as ouvriers:
        niveaux = _Niveaux(image, plan.dtype, entete.inverse, entete.alpha == 1, len(examen.formes) - 1, ordre,
                           plan.separe, ajout, ouvriers, annule)

        def rangees():
            for (_, y1), valeurs in _pleine(chemin, examen.canaux, annule, ceder):
                pleines.append(zlib.crc32(valeurs))
                yield valeurs
                avancer(.15 + .4 * y1 / plan.hauteur)

        for rangee in copie._rangees(rangees()):
            verifier(annule)
            niveaux.ajouter(rangee)
        niveaux.finir()

    def e(balise, genre, *valeurs):
        return balise, tiff_brut.entree(ordre, gros, balise, genre, valeurs, ajout)

    large = 16 if gros else 4
    repertoires = []
    for m, (h, w) in enumerate(examen.formes[1:]):
        places = niveaux.a_plat(niveaux.places, m)
        entrees = dict([
            e(254, 4, 1), e(256, 4, w), e(257, 4, h), e(258, 3, *[plan.dtype.itemsize * 8] * examen.canaux),
            e(259, 3, 8), e(262, 3, photometrie), e(277, 3, examen.canaux), e(284, 3, config), e(317, 3, 2),
            e(322, 3, TUILE), e(323, 3, TUILE), e(324, large, *[p for p, _ in places]),
            e(325, 4, *[n for _, n in places]), *([e(338, 3, *alpha)] if alpha else [])])
        fin = bytes(8 if gros else 4)
        repertoires.append(ajout(tiff_brut.repertoire(ordre, gros, entrees, fin)))
    entrees = dict(structure.entrees)
    entrees.update([e(tiff_brut.SUBIFD, large, *repertoires)])
    position = ajout(tiff_brut.repertoire(ordre, gros, entrees, structure.suite))
    if not gros and ajout.fin >= QUATRE_GIO:
        raise Echec(textes.QUATRE_GIO)
    return ajout, position, pleines, [niveaux.a_plat(niveaux.sommes, m) for m in range(len(repertoires))]


def du_disque(fd):
    """Oublie les pages gardées en mémoire, pour que la lecture suivante vienne du disque."""
    if hasattr(os, 'posix_fadvise'):
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)


def somme_de(fd, debut, fin, annule, ceder, remplace=b''):
    """SHA-256 des octets [debut, fin[ ; `remplace` tient lieu des premiers."""
    somme, position = hashlib.sha256(), debut
    while position < fin:
        verifier(annule)
        ceder()
        bloc = os.pread(fd, min(BLOC, fin - position), position)
        if not bloc:
            raise Echec(textes.PREUVE)
        if position == 0:
            bloc = remplace + bloc[len(remplace):]
        somme.update(bloc)
        position += len(bloc)
    return somme.digest()


def _controler_octets(chemin, examen, lue, ajout, position, annule, ceder):
    """Chaque octet du fichier neuf, relu : l'original (position d'origine rétablie), puis ce qui a été ajouté,
    et rien d'autre."""
    structure, taille = examen.structure, examen.etat.st_size
    fd = os.open(chemin, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        du_disque(fd)
        forme, place = structure.champ
        entete = os.pread(fd, len(structure.entete), 0)
        if entete != structure.nouvel_entete(position) or os.fstat(fd).st_size != ajout.fin:
            raise Echec(textes.PREUVE)
        retablie = entete[:place] + structure.entete[place:]    # seule la position reprend sa valeur d'origine
        if somme_de(fd, 0, taille, annule, ceder, retablie) != lue:
            raise Echec(textes.PREUVE)
        if somme_de(fd, taille, ajout.fin, annule, ceder) != ajout.somme.digest():
            raise Echec(textes.PREUVE)
    finally:
        os.close(fd)


def _prouver(examen, provisoire, lue, ajout, position, pleines, reduites, annule, ceder, avancer):
    """E17.10 : lève Echec au moindre écart entre le fichier neuf, relu, et l'original, relu."""
    import tifffile

    structure = examen.structure
    _controler_octets(provisoire, examen, lue, ajout, position, annule, ceder)
    avancer(.65)
    fd = os.open(examen.chemin, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        du_disque(fd)
        if os.fstat(fd).st_size != examen.etat.st_size or somme_de(fd, 0, examen.etat.st_size, annule, ceder) != lue:
            raise Echec(textes.ORIGINAL_CHANGE)
    finally:
        os.close(fd)
    avancer(.7)
    fd = os.open(provisoire, os.O_RDONLY)
    try:
        neuf = tiff_brut.lire(fd, ajout.fin)
        entrees = dict(neuf.entrees)
        entrees.pop(tiff_brut.SUBIFD, None)
        if entrees != structure.entrees or neuf.suite != structure.suite or neuf.position != position:
            raise Echec(textes.PREUVE)

        rang = 0
        for (_, y1), valeurs in _pleine(provisoire, examen.canaux, annule, ceder):
            if rang >= len(pleines) or zlib.crc32(valeurs) != pleines[rang]:
                raise Echec(textes.PREUVE)
            rang += 1
            avancer(.7 + .2 * y1 / examen.formes[0][0])
        if rang != len(pleines):
            raise Echec(textes.PREUVE)

        with tifffile.TiffFile(provisoire) as tif, ThreadPoolExecutor(FILS) as ouvriers:
            niveaux = formats.niveaux_fichier(tif)    # repérables comme Dépoli les cherchera
            pages = list(tif.pages.first.pages or ())
            if len(pages) != len(reduites) or not niveaux:
                raise Echec(textes.PREUVE)
            for page, (h, w), attendues in zip(pages, examen.formes[1:], reduites, strict=True):
                plan = segments.Plan(page, examen.canaux)
                if (plan.hauteur, plan.largeur) != (h, w) or len(plan) != len(attendues) or page.subfiletype != 1:
                    raise Echec(textes.PREUVE)

                def somme(k, plan=plan):
                    verifier(annule)
                    bloc = plan.lire_segment(fd, k)[0]
                    return zlib.crc32(np.ascontiguousarray(bloc, plan.dtype))

                ceder()
                if list(ouvriers.map(somme, range(len(plan)))) != attendues:
                    raise Echec(textes.PREUVE)
        avancer(.95)
    except (Echec, Annule, OSError):
        raise
    except Exception as e:    # structure ou décodeur qui refuse ce qui vient d'être écrit
        verifier(annule)
        raise Echec(textes.PREUVE) from e
    finally:
        os.close(fd)


def _poser_attributs(fd, examen, dater=True):
    """Repose, sur le fichier neuf, ce qui diffère de l'original."""
    etat, neuf = examen.etat, os.fstat(fd)
    if (neuf.st_uid, neuf.st_gid) != (etat.st_uid, etat.st_gid):
        for uid, gid in ((etat.st_uid, etat.st_gid), (-1, etat.st_gid)):
            try:
                os.fchown(fd, uid, gid)
                break
            except PermissionError:    # nommé dans la confirmation
                pass
    for nom in _lire_attributs(fd).keys() - examen.attributs.keys() - set(NOMS_SMB):    # hérités du dossier
        os.removexattr(fd, nom)
    if stat.S_IMODE(os.fstat(fd).st_mode) != stat.S_IMODE(etat.st_mode):
        os.fchmod(fd, stat.S_IMODE(etat.st_mode))
    # les attributs listés d'abord, puis ceux du partage dans leur ordre ; chacun n'est posé que s'il diffère encore
    for nom in sorted(examen.attributs, key=lambda n: NOMS_SMB.index(n) + 1 if n in NOMS_SMB else 0):
        if _lire_attributs(fd).get(nom) != examen.attributs[nom]:
            os.setxattr(fd, nom, examen.attributs[nom])
    if dater and os.fstat(fd).st_mtime_ns != etat.st_mtime_ns:
        os.utime(fd, ns=(etat.st_atime_ns, etat.st_mtime_ns))


def reprendre_attributs(fd, examen, dater=True):
    """E17.11 et E17.13 : propriétaire, droits, attributs étendus, ACL, dates ; puis contrôle strict. dater : faux
    pour une image modifiée (lot 24), dont la date est celle de son écriture."""
    try:
        _poser_attributs(fd, examen, dater)
        _poser_attributs(fd, examen, dater)    # une ACL peut avoir changé les droits, et l'inverse
    except OSError as e:
        raise Echec(textes.ATTRIBUTS) from e
    controler_attributs(fd, examen, dater)


def controler_attributs(fd, examen, dater=True):
    etat, neuf = examen.etat, os.fstat(fd)
    garde = textes.PROPRIETAIRE in examen.mentions or (neuf.st_uid, neuf.st_gid) == (etat.st_uid, etat.st_gid)
    date = not dater or neuf.st_mtime_ns == etat.st_mtime_ns
    if (not garde or not date or stat.S_IMODE(neuf.st_mode) != stat.S_IMODE(etat.st_mode)
            or _lire_attributs(fd) != examen.attributs or systeme.drapeaux(fd) != examen.drapeaux):
        raise Echec(textes.ATTRIBUTS)


def inchange_depuis(examen, chemin, lue=None):
    """Lève Echec si l'original, droits et attributs, n'est plus ce qui a été lu.

    lue : sa somme. Donnée pour l'original renommé, juste avant qu'il soit supprimé : son contenu est relu, et sa
    date de changement, que le renommage modifie, n'est plus comparée."""
    etat = examen.etat
    try:
        fd = os.open(chemin, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError as e:
        raise Echec(textes.ORIGINAL.format(copie.cause(e))) from e
    try:
        vu = os.fstat(fd)
        champs = ['st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_mode', 'st_uid', 'st_gid', 'st_nlink']
        if lue is None:
            champs.append('st_ctime_ns')
        if (any(getattr(vu, c) != getattr(etat, c) for c in champs) or _lire_attributs(fd) != examen.attributs
                or systeme.drapeaux(fd) != examen.drapeaux
                or lue is not None and somme_de(fd, 0, etat.st_size, None, lambda: None) != lue):
            raise Echec(textes.ORIGINAL_CHANGE)
        _exiger_du_serveur(fd, chemin)    # posés entre-temps par un autre poste
        if systeme.ouvert_ici(vu):
            raise Echec(textes.OUVERT_AILLEURS)
    finally:
        os.close(fd)


def creer_provisoire(provisoire):
    """Crée le fichier provisoire et le verrouille si le disque le permet. Celui qu'un arrêt brutal a laissé, que
    plus rien n'écrit, est retiré ; sur un partage, où une autre machine peut l'écrire sans verrou, après une heure."""
    if os.path.lexists(provisoire):
        reste = os.lstat(provisoire)
        age = remplacement.AGE if systeme.partage(provisoire) else JEUNE
        if (not stat.S_ISREG(reste.st_mode) or remplacement.en_cours(provisoire)
                or systeme.ouvert_ici(reste, ecriture=False) or time.time() - reste.st_ctime < age):
            raise Echec(textes.DEJA_EN_COURS)
        os.unlink(provisoire)
    try:
        fd = os.open(provisoire, os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        raise Echec(textes.DEJA_EN_COURS) from None
    try:
        _ecrire_a(fd, b'\0', 0)    # le verrou s'essaie sur un fichier non vide ; la copie récrit cet octet
        os.fsync(fd)
        remplacement.verrouiller(fd, provisoire)
    except BlockingIOError:
        os.close(fd)
        raise Echec(textes.DEJA_EN_COURS) from None
    except BaseException:
        _retirer_neuf(provisoire, os.fstat(fd))
        os.close(fd)
        raise
    return fd


def laisser_le_partage(chemin):
    """Attend que le client d'un partage ait fermé pour de bon et oublié les attributs qu'il gardait."""
    if systeme.partage(chemin):
        time.sleep(DELAI_PARTAGE)


def rouvrir(fd, provisoire):
    """Ferme le descripteur d'écriture et rouvre en lecture seule : tout est écrit, le reste ne fait que lire.
    Un serveur peut reposer la date de modification à cette fermeture : elle se contrôle après (E17.13)."""
    ecrit = os.fstat(fd)
    os.close(fd)
    lecture = os.open(provisoire, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        if not os.path.samestat(os.fstat(lecture), ecrit):
            raise Echec(textes.PREUVE)
        laisser_le_partage(provisoire)
        try:
            remplacement.verrouiller(lecture, provisoire)
        except BlockingIOError:    # un partage peut refuser un verrou exclusif en lecture : la sûreté s'en passe
            pass
    except BaseException:
        os.close(lecture)
        raise
    return lecture


def essayer_renommage(provisoire):
    """Refus avant d'écrire si le disque ne sait pas renommer sans écraser."""
    essai = provisoire + '.essai'
    try:
        remplacement.deplacer(provisoire, essai)
    except FileExistsError:
        raise Echec(textes.NOM_PRIS) from None
    except OSError as e:
        raise Echec(textes.DOSSIER_SANS_GARANTIE) from e
    remplacement.deplacer(essai, provisoire)


def _retirer_neuf(provisoire, neuf):
    try:
        if os.path.samestat(os.lstat(provisoire), neuf):
            os.unlink(provisoire)
    except OSError:
        pass


def retirer_provisoire(chemin, provisoire, neuf):
    """Supprime le fichier provisoire, s'il porte encore ce que cette opération a écrit, et seulement si
    l'original est là, sous son nom ou sous celui de garde."""
    if not (os.path.lexists(chemin) or os.path.lexists(remplacement.garde_de(chemin))):
        return
    _retirer_neuf(provisoire, neuf)


def accelerer(chemin_demande, annule=None, avancer=None, ceder=None):
    """Ajoute une pyramide au TIFF `chemin_demande`, à sa place et sous son nom.

    avancer(part faite) suit l'opération ; ceder() est appelé entre deux morceaux et peut attendre que les
    lectures de l'écran soient finies. Rend None, ou le nom de garde de l'original s'il n'a pas pu être
    supprimé. Lève Echec (cause à afficher) ou Annule : l'original est alors sous son nom, ou, si le message le
    dit, sous le nom de garde.
    """
    avancer = avancer or (lambda part: None)
    ceder = ceder or (lambda: None)
    source = fd = chemin = provisoire = neuf = None
    try:
        examen = examiner(chemin_demande)
        chemin, provisoire = examen.chemin, remplacement.partiel_de(examen.chemin)
        source = os.open(chemin, os.O_RDONLY | os.O_NOFOLLOW)
        fd = creer_provisoire(provisoire)
        neuf = os.fstat(fd)
        JALON('provisoire')
        reprendre_attributs(fd, examen)    # sur le fichier vide : un refus n'a encore rien coûté
        essayer_renommage(provisoire)
        lue = _copier(source, fd, examen.structure, examen.etat.st_size, annule, ceder, avancer)
        os.close(source)
        source = None
        JALON('copie')
        ajout, position, pleines, reduites = _ajouter(examen, fd, annule, ceder, avancer)
        JALON('niveaux')
        _ecrire_a(fd, examen.structure.nouvel_entete(position), 0)    # en dernier
        os.fsync(fd)
        JALON('entete')
        reprendre_attributs(fd, examen)
        os.fsync(fd)
        ecriture, fd = fd, None
        fd = rouvrir(ecriture, provisoire)
        reprendre_attributs(fd, examen)    # après la fermeture : la date que le serveur aurait changée
        JALON('attributs')
        _prouver(examen, provisoire, lue, ajout, position, pleines, reduites, annule, ceder, avancer)
        controler_attributs(fd, examen)
        JALON('preuve')

        def inchange():
            verifier(annule)    # dernière annulation possible
            inchange_depuis(examen, chemin)

        def controler():
            if not os.path.samestat(os.lstat(chemin), os.fstat(fd)):
                raise Echec(textes.PREUVE)
            laisser_le_partage(chemin)
            _controler_octets(chemin, examen, lue, ajout, position, None, lambda: None)
            controler_attributs(fd, examen)
            inchange_depuis(examen, remplacement.garde_de(chemin), lue)    # ce qui va être supprimé, relu

        garde = remplacement.remplacer(chemin, provisoire, examen.etat, inchange, controler, JALON)
        avancer(1.0)
        return garde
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
            retirer_provisoire(chemin, provisoire, neuf)
        if fd is not None:
            os.close(fd)
        if source is not None:
            os.close(source)


def terminer(garde, annule=None, avancer=None, ceder=None):
    """E17.14 : un original resté à côté du fichier qui l'a remplacé. La preuve se refait depuis les deux fichiers
    seuls ; au moindre doute, Echec, et les deux restent. Sinon le nom de garde est supprimé."""
    import tifffile

    avancer = avancer or (lambda part: None)
    ceder = ceder or (lambda: None)
    chemin = garde[:-len(remplacement.GARDE)]
    champs = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns', 'st_mode', 'st_uid', 'st_gid', 'st_nlink')

    def vus():
        return [tuple(getattr(os.lstat(c), n) for n in champs) for c in (garde, chemin)]

    fds = []
    try:
        avant = vus()
        g, x = os.lstat(garde), os.lstat(chemin)
        if not (stat.S_ISREG(g.st_mode) and stat.S_ISREG(x.st_mode)):
            raise Echec(textes.LIEN)
        _exiger_disque(chemin)
        if remplacement.marquee(chemin):    # image modifiée : voir original.terminer
            raise Echec(textes.DIFFERENTS)

        def inchanges():
            verifier(annule)
            if vus() != avant:
                raise Echec(textes.ORIGINAL_CHANGE)
            if not os.path.samestat(g, x) and (systeme.ouvert_ici(g) or systeme.ouvert_ici(x)):
                raise Echec(textes.OUVERT_AILLEURS)

        if os.path.samestat(g, x):    # deux noms d'un même fichier : retirer celui de garde suffit
            remplacement.retirer_garde(garde, inchanges)
            return
        inchanges()
        if remplacement.en_cours(chemin) or remplacement.en_cours(remplacement.partiel_de(chemin)):
            raise Echec(textes.DEJA_EN_COURS)
        for c in (garde, chemin):
            fds.append(os.open(c, os.O_RDONLY | os.O_NOFOLLOW))
        fg, fx = fds
        _exiger_du_serveur(fg, garde)
        try:
            vieux, neuf = tiff_brut.lire(fg, g.st_size), tiff_brut.lire(fx, x.st_size)
        except tiff_brut.Inattendue:
            raise Echec(textes.STRUCTURE) from None
        entrees = dict(neuf.entrees)
        if (entrees.pop(tiff_brut.SUBIFD, None) is None or entrees != vieux.entrees or neuf.suite != vieux.suite
                or (neuf.ordre, neuf.gros) != (vieux.ordre, vieux.gros) or x.st_size <= g.st_size):
            raise Echec(textes.DIFFERENTS)
        for fd in fds:
            du_disque(fd)
        _, place = vieux.champ
        tete = os.pread(fx, len(vieux.entete), 0)
        retablie = tete[:place] + vieux.entete[place:]
        originale = somme_de(fg, 0, g.st_size, annule, ceder)
        avancer(.4)
        if somme_de(fx, 0, g.st_size, annule, ceder, retablie) != originale:
            raise Echec(textes.DIFFERENTS)
        avancer(.8)
        try:    # les pages ajoutées se reconnaissent et se lisent
            with tifffile.TiffFile(chemin) as tif:
                pages = list(tif.pages.first.pages or ())
                if len(tif.pages) != 1 or len(formats.niveaux_fichier(tif)) != len(pages) or not pages:
                    raise Echec(textes.DIFFERENTS)
                for page in pages:
                    plan = segments.Plan(page, page.samplesperpixel)
                    for k in range(len(plan)):
                        verifier(annule)
                        ceder()
                        plan.lire_segment(fx, k)
        except (Echec, Annule, OSError):
            raise
        except Exception as e:
            raise Echec(textes.DIFFERENTS) from e
        if (_lire_attributs(fg) != _lire_attributs(fx) or systeme.drapeaux(fg) != systeme.drapeaux(fx)
                or (stat.S_IMODE(g.st_mode), g.st_uid, g.st_gid, g.st_mtime_ns)
                != (stat.S_IMODE(x.st_mode), x.st_uid, x.st_gid, x.st_mtime_ns)):
            raise Echec(textes.ATTRIBUTS_DIFFERENTS)
        _exiger_du_serveur(fg, garde)
        remplacement.retirer_garde(garde, inchanges)
        avancer(1.0)
    except OSError as e:
        raise Echec(copie.cause(e)) from e
    except MemoryError as e:
        raise Echec(textes.MEMOIRE) from e
    finally:
        for fd in fds:
            os.close(fd)
