"""Remplacer un fichier de l'opérateur, par sa version à ouverture rapide (lot 17) ou par son image modifiée
(lot 24) : le seul endroit qui le fait.

Aucun fichier n'est réécrit ni écrasé. Trois pas, dans le même dossier :
1. l'original prend le nom de garde `<nom>.depoli-original` ;
2. le fichier neuf prend le nom de l'original, puis il est contrôlé en place ;
3. alors seulement l'original gardé est supprimé, après avoir été relu.
Un fichier de l'opérateur n'est supprimé qu'à ce pas 3, ou par `retirer_garde` après la même preuve.
Tout échec avant le pas 3 remet l'original sous son nom. Un arrêt brutal laisse l'original entier, sous son
nom ou sous le nom de garde ; `reprendre` s'en occupe à l'ouverture suivante du dossier.

Image modifiée (`modifie=True`) : le fichier neuf ne contient pas l'original. Un témoin vide,
`.<nom>.depoli-enregistrement`, le dit pendant l'échange : la preuve du lot 17 ne vaut pas, l'original gardé n'est
jamais supprimé après un arrêt. Au pas 3, `garder=True` donne à l'original le nom `<nom>_original.<ext>` au lieu de
le supprimer."""
import errno
import os
import stat
import time
import unicodedata

from depoli import systeme, textes

GARDE = '.depoli-original'
SUFFIXE_PARTIEL = '.depoli-acceleration.partiel'
PARTIEL = '.{}' + SUFFIXE_PARTIEL
SUFFIXE_MARQUE = '.depoli-enregistrement'
NOM_ORIGINAL = '_original'    # ajouté au radical de l'original gardé (E24.2)
AGE = 3600.0     # s sans changement avant qu'un provisoire soit tenu pour abandonné
ATTENTE = 3.0    # s avant de remettre un original : une autre fenêtre ou un autre poste peut être entre deux pas
SANS_RENOMMAGE = (errno.EINVAL, errno.ENOSYS, errno.EOPNOTSUPP, errno.EPERM)


class Garde(Exception):
    """L'original n'a pas pu reprendre son nom : il est entier sous le nom de garde, que le message donne."""


def garde_de(chemin):
    return chemin + GARDE


def partiel_de(chemin):
    dossier, nom = os.path.split(chemin)
    return os.path.join(dossier, PARTIEL.format(nom))


def marque_de(chemin):
    dossier, nom = os.path.split(chemin)
    return os.path.join(dossier, '.' + nom + SUFFIXE_MARQUE)


def marquee(chemin):
    """Vrai si un enregistrement sur l'original s'est interrompu sur ce fichier, ou est en cours."""
    return os.path.lexists(marque_de(chemin))


def marquer(chemin):
    """Pose le témoin, sur le disque avant tout renommage. Lève OSError."""
    try:
        fd = os.open(marque_de(chemin), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return    # reste d'un arrêt
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    synchroniser(os.path.dirname(chemin))


def demarquer(chemin):
    """Retire le témoin, jamais tant que l'original est sous son nom de garde."""
    marque = marque_de(chemin)
    try:
        etat = os.lstat(marque)
        if stat.S_ISREG(etat.st_mode) and not etat.st_size and not os.path.lexists(garde_de(chemin)):
            os.unlink(marque)
    except OSError:
        pass


def noms_originaux(chemin):
    """`<nom>_original.<ext>`, puis numérotés."""
    radical, ext = os.path.splitext(chemin)
    n = 1
    while True:
        yield f'{radical}{NOM_ORIGINAL}{"_" + str(n) if n > 1 else ""}{ext}'
        n += 1


def _pris(chemin):
    """Nom déjà porté, à la casse près (NAS, disques venus de Windows)."""
    if os.path.lexists(chemin):
        return True
    dossier, nom = os.path.split(chemin)
    try:
        vus = os.listdir(dossier or '.')
    except OSError:
        return False
    return _plat(nom) in map(_plat, vus)


def _plat(nom):
    return unicodedata.normalize('NFC', nom).casefold()


def nom_libre(chemin):
    """Le nom que prendrait l'original gardé de `chemin`, à l'instant."""
    return next(n for n in noms_originaux(chemin) if not _pris(n))


def nommer_original(garde, chemin):
    """L'original gardé prend son nom `_original`, sans jamais écraser ; le rend. Lève OSError."""
    for nom in noms_originaux(chemin):
        if _pris(nom):
            continue
        try:
            deplacer(garde, nom)
        except FileExistsError:    # pris entre-temps
            continue
        synchroniser(os.path.dirname(chemin))
        return nom


def deplacer(source, destination):
    """Renomme sans jamais écraser. Lève FileExistsError si le nom est pris, OSError si le disque ne sait ni
    renommer ainsi ni créer de lien."""
    try:
        systeme.renommer_sans_remplacer(source, destination)
        return
    except FileExistsError:
        raise
    except OSError as e:
        if e.errno not in SANS_RENOMMAGE:
            raise
    os.link(source, destination)    # refuse tout nom pris ; l'ancien nom n'est retiré qu'ensuite
    try:
        os.unlink(source)
    except OSError:
        if _est(source, os.lstat(destination)):    # les deux noms disent le même fichier : retirer le nouveau
            os.unlink(destination)
        raise


def synchroniser(dossier):
    """Écrit les noms du dossier sur le disque, là où le système le permet."""
    try:
        fd = os.open(dossier, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def identite(etat):
    """Ce qui fait qu'un fichier est le même, au même contenu."""
    return etat.st_dev, etat.st_ino, etat.st_size, etat.st_mtime_ns


def _est(chemin, etat):
    try:
        return identite(os.lstat(chemin))[:2] == identite(etat)[:2]
    except OSError:
        return False


def double_nom(a, b):
    """Vrai si ces deux os.lstat sont sûrement deux noms d'un même fichier. Le numéro seul ne suffit pas :
    certains partages SMB en rendent de peu fiables."""
    return (os.path.samestat(a, b) and (a.st_size, a.st_mtime_ns) == (b.st_size, b.st_mtime_ns)
            and min(a.st_nlink, b.st_nlink) >= 2)


def remplacer(chemin, provisoire, original, inchange, controler, jalon, modifie=False, garder=False):
    """Met `provisoire` à la place de `chemin`.

    original : os.lstat de `chemin` à sa lecture. inchange() et controler() lèvent une exception : le premier si
    `chemin` n'est plus ce qui a été lu, le second si le fichier en place n'est pas celui qui a été prouvé.
    modifie : le fichier neuf ne contient pas l'original (témoin). garder : l'original prend son nom `_original`,
    rendu. Sinon il est supprimé : rend None, ou le nom de garde s'il n'a pas pu l'être.
    """
    garde = garde_de(chemin)
    nouveau = os.lstat(provisoire)
    dossier = os.path.dirname(chemin)
    inchange()
    if not modifie:
        demarquer(chemin)    # témoin laissé par un arrêt : l'original qui va être gardé contient tout
    try:
        if modifie:
            marquer(chemin)
            jalon('marque')
        jalon('avant_garde')
        try:
            deplacer(chemin, garde)
            synchroniser(dossier)
            jalon('garde')
            if identite(os.lstat(garde)) != identite(original):    # remplacé juste avant le renommage
                raise Garde(textes.ORIGINAL_CHANGE)
            deplacer(provisoire, chemin)
            synchroniser(dossier)
            jalon('place')
            controler()
            jalon('controle')
            if identite(os.lstat(garde)) != identite(original):    # un programme y écrit encore
                raise Garde(textes.ORIGINAL_CHANGE)
            conserve = nommer_original(garde, chemin) if garder else None
        except BaseException as e:
            _remettre(chemin, garde, provisoire, nouveau)
            if isinstance(e, Garde):
                raise Garde(str(e)) from None
            raise
        if garder:
            jalon('nomme')
            return conserve
        try:
            os.unlink(garde)
        except OSError:
            return garde
        synchroniser(dossier)
        jalon('suppression')
        return None
    finally:
        if modifie:
            demarquer(chemin)


def _remettre(chemin, garde, provisoire, nouveau):
    """Après un échec : l'original reprend son nom. Ne supprime rien d'autre que son double nom."""
    if not os.path.lexists(garde):
        return    # jamais déplacé, ou déjà remis par une autre fenêtre
    try:
        if _est(chemin, nouveau):
            deplacer(chemin, provisoire)    # le fichier refusé rend le nom
        if not os.path.lexists(chemin):
            try:
                deplacer(garde, chemin)
            except OSError:
                if not os.path.lexists(garde) and not os.path.lexists(chemin):    # retiré par une autre fenêtre
                    deplacer(provisoire, chemin)    # le nom ne reste pas sans fichier entier
                raise
        elif double_nom(os.lstat(chemin), os.lstat(garde)):    # les deux noms (lien, retrait manqué)
            os.unlink(garde)
    except OSError:
        pass
    if os.path.lexists(garde):
        raise Garde(textes.ORIGINAL_GARDE.format(os.path.basename(garde)))


def verrouiller(fd, chemin):
    """Marque le fichier `chemin`, ouvert par `fd` et non vide, comme en cours d'écriture.

    Lève BlockingIOError s'il l'est déjà ailleurs. Un verrou qui empêcherait de le relire par un autre
    descripteur (partage SMB : verrou obligatoire) est rendu : la sûreté ne dépend pas du verrou."""
    import fcntl

    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e:
        if e.errno in (errno.EAGAIN, errno.EACCES):
            raise BlockingIOError(e.errno, e.strerror) from None
        return False    # ce disque n'a pas de verrous
    try:
        lecteur = os.open(chemin, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            if hasattr(os, 'posix_fadvise'):
                os.posix_fadvise(lecteur, 0, 0, os.POSIX_FADV_DONTNEED)
            os.pread(lecteur, 1, 0)
        finally:
            os.close(lecteur)
    except OSError:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    return True


def en_cours(chemin):
    """Vrai si une écriture en cours tient ce fichier."""
    import fcntl

    try:
        fd = os.open(chemin, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except OSError as e:
        return e.errno in (errno.EAGAIN, errno.EACCES)
    finally:
        os.close(fd)
    return False


def retirer_garde(garde, inchanges):
    """Supprime l'original gardé, sa preuve faite (acceleration.terminer). inchanges() : dernière vérification,
    juste avant."""
    inchanges()
    os.unlink(garde)
    synchroniser(os.path.dirname(garde))


def _abandonne(partiel):
    """Ce qu'on voit d'un provisoire abandonné (inode, taille, date de changement), ou None."""
    try:
        etat = os.lstat(partiel)
    except OSError:
        return None
    if (not stat.S_ISREG(etat.st_mode) or time.time() - etat.st_ctime < AGE or en_cours(partiel)
            or systeme.ouvert_ici(etat, ecriture=False)):
        return None
    return etat.st_dev, etat.st_ino, etat.st_size, etat.st_ctime_ns


def _nettoyer_marque(marque):
    """Témoin laissé sans original sous nom de garde : plus rien à dire."""
    dossier, nom = os.path.split(marque)
    original = nom[1:-len(SUFFIXE_MARQUE)]
    try:
        vieux = time.time() - os.lstat(marque).st_ctime >= AGE
    except OSError:
        return
    if nom.startswith('.') and original and vieux:
        demarquer(os.path.join(dossier, original))


def nettoyer(partiels):
    """Retire les provisoires qu'un arrêt brutal a laissés (E17.14) ; rend ceux retirés.

    Seulement : nom exact du motif, fichier ordinaire, original présent sous son nom ou sous celui de garde,
    aucun verrou ni programme d'ici qui le tienne, rien changé depuis AGE ni entre deux regards."""
    vus = []
    for partiel in partiels:
        if partiel.endswith(SUFFIXE_MARQUE):
            _nettoyer_marque(partiel)
            continue
        dossier, nom = os.path.split(partiel)
        original = nom[1:-len(SUFFIXE_PARTIEL)]
        if not (nom.startswith('.') and nom.endswith(SUFFIXE_PARTIEL) and original):
            continue
        chemin = os.path.join(dossier, original)
        vu = _abandonne(partiel)
        if vu:
            vus.append((partiel, chemin, vu))
    if vus:
        time.sleep(ATTENTE)
    retires = []
    for partiel, chemin, vu in vus:
        if _abandonne(partiel) == vu and (os.path.isfile(chemin) or os.path.isfile(garde_de(chemin))):
            try:
                os.unlink(partiel)
                retires.append(partiel)
            except OSError:
                pass
    return retires


def reprendre(gardes):
    """Originaux restés sous leur nom de garde après un arrêt : (chemins remis en place, gardes à nommer).

    Un original dont le nom est libre le reprend. Si un fichier porte déjà ce nom, rien n'est supprimé ni
    déplacé : la garde est seulement nommée."""
    remis, nommes = [], []
    for garde in gardes:
        chemin = garde[:-len(GARDE)]

        def occupe(chemin=chemin):
            return en_cours(partiel_de(chemin)) or en_cours(chemin)

        if not os.path.basename(chemin) or occupe():
            continue
        if not os.path.lexists(chemin):
            time.sleep(ATTENTE)
            if occupe() or not os.path.lexists(garde):
                continue
            if not os.path.lexists(chemin):
                try:
                    deplacer(garde, chemin)
                    demarquer(chemin)
                    remis.append(chemin)
                except OSError:
                    nommes.append(garde)
                continue
        if os.path.lexists(garde):
            nommes.append(garde)
    return remis, nommes
