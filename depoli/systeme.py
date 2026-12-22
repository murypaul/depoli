"""Tout ce qui dépend du système : profil d'écran, ouverture du dossier, codes des touches."""
import ctypes
import errno
import os
import sys

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication

# Touches 1 et 0 par position : rangée des chiffres, puis pavé numérique
if sys.platform == 'win32':
    CODES_UN, CODES_ZERO, PAVE = {0x02, 0x4F}, {0x0B, 0x52}, {0x4F, 0x52}
else:    # X11 et Wayland : codes XKB
    CODES_UN, CODES_ZERO, PAVE = {10, 87}, {19, 90}, {87, 90}


def memoire_disponible():
    """Octets qu'un programme peut encore prendre sans pousser le système à échanger."""
    if sys.platform == 'win32':
        class Etat(ctypes.Structure):
            _fields_ = [('taille', ctypes.c_ulong), ('charge', ctypes.c_ulong),
                        *((n, ctypes.c_ulonglong) for n in ('total', 'libre', 't2', 'l2', 't3', 'l3', 'l4'))]

        etat = Etat(taille=ctypes.sizeof(Etat))
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(etat))
        return etat.libre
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


def profil_ecran(ecran):
    """(octets du profil ICC de l'écran Qt, source : 'colord' ou 'X11'), ou None."""
    if not sys.platform.startswith('linux'):
        return None
    for source, chercher in (('colord', _profil_colord), ('X11', _profil_x11)):
        octets = chercher(ecran)
        if octets:
            return octets, source
    return None


def _profil_colord(ecran):
    """Octets du profil ICC que colord associe à l'écran Qt, ou None."""
    try:
        from PySide6.QtDBus import QDBusConnection, QDBusInterface

        bus = QDBusConnection.systemBus()
        service = 'org.freedesktop.ColorManager'

        def appeler(chemin, interface, methode, *args):
            i = QDBusInterface(service, chemin, interface, bus)
            i.setTimeout(2000)
            r = i.call(methode, *args).arguments()
            return r[0] if r else None

        appareil = appeler('/org/freedesktop/ColorManager', service, 'FindDeviceByProperty',
                           'XRANDR_name', ecran.name())
        if not hasattr(appareil, 'path'):
            return None
        profil = appeler(appareil.path(), service + '.Device', 'GetProfileForQualifiers', ['*'])
        if not hasattr(profil, 'path'):
            return None
        valeur = appeler(profil.path(), 'org.freedesktop.DBus.Properties', 'Get', service + '.Profile', 'Filename')
        fichier = valeur.variant() if hasattr(valeur, 'variant') else valeur
        with open(fichier, 'rb') as f:
            return f.read()
    except (ImportError, OSError, TypeError, AttributeError):
        return None


def _profil_x11(ecran):
    """Propriété _ICC_PROFILE (puis _ICC_PROFILE_1...) de la fenêtre racine."""
    if QGuiApplication.platformName() != 'xcb':
        return None
    try:
        x = ctypes.CDLL('libX11.so.6')
        rang = QGuiApplication.screens().index(ecran)
    except (OSError, ValueError):
        return None
    pointeur, n = ctypes.c_void_p, ctypes.c_ulong
    x.XOpenDisplay.restype = pointeur
    x.XDefaultRootWindow.argtypes = [pointeur]
    x.XDefaultRootWindow.restype = x.XInternAtom.restype = n
    x.XInternAtom.argtypes = [pointeur, ctypes.c_char_p, ctypes.c_int]
    x.XGetWindowProperty.argtypes = [pointeur, n, n, ctypes.c_long, ctypes.c_long, ctypes.c_int, n,
                                     *[pointeur] * 5]
    x.XFree.argtypes = x.XCloseDisplay.argtypes = [pointeur]
    ecran_x = x.XOpenDisplay(None)
    if not ecran_x:
        return None
    try:
        nom = f'_ICC_PROFILE_{rang}' if rang else '_ICC_PROFILE'
        atome = x.XInternAtom(ecran_x, nom.encode(), 1)
        if not atome:
            return None
        genre, forme, nombre, reste, donnees = n(), ctypes.c_int(), n(), n(), pointeur()
        echec = x.XGetWindowProperty(ecran_x, x.XDefaultRootWindow(ecran_x), atome, 0, 1 << 22, 0, 0,
                                     *map(ctypes.byref, (genre, forme, nombre, reste, donnees)))
        if echec or not donnees:
            return None
        octets = ctypes.string_at(donnees, nombre.value) if forme.value == 8 else None
        x.XFree(donnees)
        return octets
    finally:
        x.XCloseDisplay(ecran_x)


def ouvrir_dossier(chemin):
    QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(os.path.abspath(chemin))))
