"""Appels système sans Qt : mémoire disponible, renommage sans remplacement."""
import ctypes
import errno
import os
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
