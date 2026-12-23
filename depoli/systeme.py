"""Appels système sans Qt : mémoire disponible, renommage sans remplacement, attributs d'un fichier."""
import ctypes
import errno
import os
import struct
import sys


def memoire_totale():
    """Octets de mémoire de la machine."""
    if sys.platform == 'win32':
        return _etat_windows().total
    try:
        return os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES')
    except (AttributeError, OSError, ValueError):
        return 16 << 30    # inconnue


def _etat_windows():
    class Etat(ctypes.Structure):
        _fields_ = [('taille', ctypes.c_ulong), ('charge', ctypes.c_ulong),
                    *((n, ctypes.c_ulonglong) for n in ('total', 'libre', 't2', 'l2', 't3', 'l3', 'l4'))]

    etat = Etat(taille=ctypes.sizeof(Etat))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(etat))
    return etat


def memoire_disponible():
    """Octets qu'un programme peut encore prendre sans pousser le système à échanger."""
    if sys.platform == 'win32':
        return _etat_windows().libre
    try:
        with open('/proc/meminfo') as f:
            for ligne in f:
                if ligne.startswith('MemAvailable:'):
                    return int(ligne.split()[1]) * 1024
    except OSError:
        pass
    return 1 << 62    # inconnue : ne rien refuser


def renommer_sans_remplacer(source, destination):
    """Renomme ; lève FileExistsError si `destination` existe, OSError si le système ne sait pas le garantir."""
    if sys.platform == 'win32':
        os.rename(source, destination)    # ne remplace jamais sous Windows
        return
    libc = ctypes.CDLL(None, use_errno=True)
    if not hasattr(libc, 'renameat2'):
        raise OSError(errno.ENOSYS, os.strerror(errno.ENOSYS))
    a_cote, sans_remplacer = -100, 1    # AT_FDCWD, RENAME_NOREPLACE
    if libc.renameat2(a_cote, os.fsencode(source), a_cote, os.fsencode(destination), sans_remplacer):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def date_creation(chemin):
    """Vrai si le système de fichiers garde une date de création pour ce fichier (Linux : statx)."""
    libc = ctypes.CDLL(None, use_errno=True)
    if not sys.platform.startswith('linux') or not hasattr(libc, 'statx'):
        return True    # dans le doute, la confirmation la nomme
    tampon = ctypes.create_string_buffer(256)    # struct statx ; son premier champ dit ce qui est rendu
    a_cote, sans_suivre, btime = -100, 0x100, 0x800
    if libc.statx(a_cote, os.fsencode(chemin), sans_suivre, btime, tampon):
        return True
    return bool(int.from_bytes(tampon.raw[:4], sys.byteorder) & btime)


def drapeaux(fd):
    """Attributs posés par chattr (nodump, sans copie à l'écriture…), sans ceux qui ne disent que le rangement des
    données ; 0 si le système de fichiers n'en a pas."""
    import fcntl

    try:
        lus = fcntl.ioctl(fd, 0x80086601 if ctypes.sizeof(ctypes.c_long) == 8 else 0x80046601, bytes(8))
    except OSError:
        return 0
    rangement = 0x1000 | 0x40000 | 0x80000 | 0x10000000    # index, gros fichier, étendues, données dans l'inode
    return int.from_bytes(lus[:4], sys.byteorder) & ~rangement


def _demander_smb(fd, classe):
    """Réponse du serveur d'un partage SMB sur ce fichier, sans la mémoire du client (ioctl CIFS_QUERY_INFO)."""
    import fcntl

    place, tete = 16384, struct.calcsize('<6I')
    tampon = bytearray(struct.pack('<6I', 1, classe, 0, 0, place, 0) + bytes(place))
    fcntl.ioctl(fd, 0xc018cf07, tampon, True)
    lus = struct.unpack_from('<6I', tampon)[4]
    return bytes(tampon[tete:tete + min(lus, place)])


def liens_smb(fd):
    """Nombre de noms de ce fichier d'un partage SMB (FileStandardInformation) : celui de fstat peut être ancien."""
    reponse = _demander_smb(fd, 5)
    if len(reponse) < 22:
        raise OSError(errno.EIO, 'nombre de liens illisible')
    return struct.unpack_from('<I', reponse, 16)[0]


def flux_nommes(fd):
    """Noms des flux nommés de Windows que porte ce fichier d'un partage SMB, demandés au serveur
    (FileStreamInformation). Lève OSError sans réponse, ou si la liste est tronquée."""
    liste, noms, debut = _demander_smb(fd, 22), [], 0
    while True:
        if debut + 24 > len(liste):
            raise OSError(errno.EIO, 'liste des flux illisible')
        suivant, long = struct.unpack_from('<II', liste, debut)
        if debut + 24 + long > len(liste):
            raise OSError(errno.EIO, 'liste des flux illisible')
        noms.append(liste[debut + 24:debut + 24 + long].decode('utf-16le', 'replace'))
        if not suivant:
            break
        debut += suivant
    if '::$DATA' not in noms:    # tout fichier a ce flux, son contenu : sans lui, la réponse n'est pas la bonne
        raise OSError(errno.EIO, 'liste des flux illisible')
    return [nom for nom in noms if nom != '::$DATA']


def ouvert_ici(etat, ecriture=True):
    """Vrai si un programme de cette machine, dont on voit les descripteurs, tient ce fichier ouvert (Linux : /proc).
    ecriture : seulement en écriture ; ce qu'il écrirait après un remplacement serait perdu."""
    try:
        processus = [p for p in os.listdir('/proc') if p.isdigit()]
    except OSError:
        return False
    for p in processus:
        try:
            descripteurs = os.listdir(f'/proc/{p}/fd')
        except OSError:    # processus d'un autre compte, ou fini
            continue
        for d in descripteurs:
            try:
                vu = os.stat(f'/proc/{p}/fd/{d}')
                if (vu.st_dev, vu.st_ino) != (etat.st_dev, etat.st_ino):
                    continue
                if not ecriture:
                    return True
                with open(f'/proc/{p}/fdinfo/{d}') as f:
                    drapeaux_ = next(int(x.split()[1], 8) for x in f if x.startswith('flags:'))
            except (OSError, StopIteration, ValueError):
                continue
            if drapeaux_ & os.O_ACCMODE:    # écriture, ou lecture et écriture
                return True
    return False


def genre_disque(chemin):
    """Système de fichiers de ce chemin, tel que Linux le nomme ; '' s'il est inconnu."""
    try:
        chemin = os.path.realpath(chemin)
        with open('/proc/mounts') as f:
            montages = [ligne.split()[1:3] for ligne in f]
    except OSError:
        return ''
    meilleur, genre = '', ''
    for point, type_ in montages:    # le dernier montage le plus profond l'emporte
        point = point.encode().decode('unicode_escape')
        if (chemin == point or chemin.startswith(point.rstrip('/') + '/')) and len(point) >= len(meilleur):
            meilleur, genre = point, type_
    return genre


def partage(chemin):
    """Vrai si ce chemin est sur un partage réseau, qu'une autre machine peut écrire (dans le doute aussi)."""
    genre = genre_disque(chemin)
    return genre.startswith(('cifs', 'smb', 'nfs', 'fuse', '9p', 'ceph', 'afs')) or not genre
