"""Tout ce qui dépend du système : profil d'écran, ouverture du dossier, codes des touches."""
import os
import sys

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

# Touches 1 et 0 par position : rangée des chiffres, puis pavé numérique
if sys.platform == 'win32':
    CODES_UN, CODES_ZERO, PAVE = {0x02, 0x4F}, {0x0B, 0x52}, {0x4F, 0x52}
else:    # X11 et Wayland : codes XKB
    CODES_UN, CODES_ZERO, PAVE = {10, 87}, {19, 90}, {87, 90}


def profil_ecran(ecran):
    """Octets du profil ICC que colord associe à l'écran Qt, ou None."""
    if not sys.platform.startswith('linux'):
        return None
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


def ouvrir_dossier(chemin):
    QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(os.path.abspath(chemin))))
