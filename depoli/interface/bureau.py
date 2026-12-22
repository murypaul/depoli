"""Ce qui dépend du système et de Qt : profil d'écran, ouverture du dossier et du navigateur, codes des touches."""
import ctypes
import os
import sys

from PySide6.QtCore import QMimeDatabase, QProcess, QProcessEnvironment, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon

from depoli import applications

# Touches 1 et 0 par position : rangée des chiffres, puis pavé numérique
if sys.platform == 'win32':
    CODES_UN, CODES_ZERO, PAVE = {0x02, 0x4F}, {0x0B, 0x52}, {0x4F, 0x52}
else:    # X11 et Wayland : codes XKB
    CODES_UN, CODES_ZERO, PAVE = {10, 87}, {19, 90}, {87, 90}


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


def ouvrir_adresse(adresse):
    """Page web, dans le navigateur."""
    QDesktopServices.openUrl(QUrl(adresse))


def ouvrir_dossier(chemin):
    QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(os.path.abspath(chemin))))


def applications_pour(chemin):
    """Applications du système pour ce fichier. Le type vient de la base du bureau (shared-mime-info), par le
    nom : le fichier n'est pas lu."""
    base = QMimeDatabase()
    mime = base.mimeTypeForFile(chemin, QMimeDatabase.MatchExtension)
    if mime.isDefault():
        return []
    return applications.pour([mime.name(), *(t for t in mime.allAncestors() if t != 'application/octet-stream')])


def icone_application(nom):
    """Icône d'une application : chemin, thème d'icônes, ou /usr/share/pixmaps."""
    if os.path.isabs(nom):
        return QIcon(nom)
    chemins = QIcon.themeSearchPaths()    # sans thème de bureau, Qt ne cherche pas dans les dossiers du système
    ajouts = [c for c in (os.path.join(d, 'icons') for d in applications.dossiers_donnees()) if c not in chemins]
    if ajouts:
        QIcon.setThemeSearchPaths(chemins + ajouts)
    if not QIcon.fallbackThemeName():
        QIcon.setFallbackThemeName('hicolor')
    icone = QIcon.fromTheme(nom)
    if icone.isNull():
        for extension in ('.png', '.svg', '.xpm'):
            fichier = os.path.join('/usr/share/pixmaps', nom + extension)
            if os.path.isfile(fichier):
                return QIcon(fichier)
    return icone


def lancer(application, chemin):
    """Lance l'application, détachée, avec le fichier ; faux si elle ne démarre pas."""
    mots = applications.commande(application, chemin)
    if not mots:
        return False
    env = QProcessEnvironment()
    racine = os.path.dirname(os.path.dirname(os.path.realpath(applications.__file__)))
    for cle, valeur in applications.environnement(os.environ, racine).items():
        env.insert(cle, valeur)
    processus = QProcess()
    processus.setProgram(mots[0])
    processus.setArguments(mots[1:])
    processus.setProcessEnvironment(env)
    processus.setWorkingDirectory(application.dossier if os.path.isdir(application.dossier)
                                  else os.path.dirname(os.path.abspath(chemin)))
    return processus.startDetached()
