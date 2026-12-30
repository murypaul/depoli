"""Images d'un dossier, en tri naturel."""
import os
import re
import unicodedata

from depoli.remplacement import GARDE, SUFFIXE_MARQUE, SUFFIXE_PARTIEL

EXTENSIONS_RTI = ('.ptm', '.rti', '.hsh')
EXTENSIONS_COURANTES = ('.webp', '.avif', '.jxl', '.gif', '.jp2', '.j2k', '.jpx', '.j2c')
EXTENSIONS_ANCIENNES = ('.tga', '.pcx', '.ppm', '.pgm', '.pbm', '.ico')
EXTENSIONS_BRUTES = ('.nef', '.dng', '.cr2', '.cr3', '.arw', '.raf', '.orf', '.rw2')
EXTENSIONS_SCIENCE = ('.exr', '.fits', '.fit', '.fts', '.svs', '.ndpi', '.psd', '.psb', '.xcf', '.svg', '.svgz')
EXTENSIONS = ('.tif', '.tiff', '.btf', '.tf8', '.jpg', '.jpeg', '.jpe', '.jfif', '.png', '.apng', '.heic', '.heif',
              '.bmp', *EXTENSIONS_BRUTES, *EXTENSIONS_COURANTES, *EXTENSIONS_ANCIENNES, *EXTENSIONS_SCIENCE,
              *EXTENSIONS_RTI)
INFO = 'info.json'    # un RTI Relight : le dossier entier, ouvert par ce fichier


def nom(chemin):
    """Nom à l'écran : celui du dossier pour un Relight."""
    base = os.path.basename(chemin)
    return os.path.basename(os.path.dirname(os.path.abspath(chemin))) if base.lower() == INFO else base


def _naturel(texte):
    decompose = unicodedata.normalize('NFKD', texte.casefold())
    plat = ''.join(c for c in decompose if not unicodedata.combining(c))
    # re.split alterne texte et chiffres : les types se correspondent d'un nom à l'autre
    return [(len(p.lstrip('0')), p.lstrip('0')) if i % 2 else p for i, p in enumerate(re.split(r'([0-9]+)', plat))]


def cle(nom):
    """Clé de tri d'un nom de fichier : radical, puis extension, puis nom exact (ordre total)."""
    radical, extension = os.path.splitext(nom)
    return _naturel(radical), _naturel(extension), nom


def lister(chemin, gardes=None):
    """Chemins des images du dossier de `chemin`, triés ; `chemin` y figure toujours.

    gardes : liste qui reçoit ce qu'un remplacement interrompu a pu laisser, originaux sous leur nom de garde et
    fichiers provisoires (remplacement.py)."""
    dossier, fichier = os.path.split(os.path.abspath(chemin))
    if fichier.lower() == INFO:    # ses voisins sont ses propres plans
        return [os.path.join(dossier, fichier)]
    noms = set()
    try:
        with os.scandir(dossier) as entrees:
            for e in entrees:
                if gardes is not None and e.name.endswith((GARDE, SUFFIXE_PARTIEL, SUFFIXE_MARQUE)) and not e.is_dir():
                    gardes.append(e.path)
                if not e.name.startswith('.') and e.name.lower().endswith(EXTENSIONS) and not e.is_dir():
                    noms.add(e.name)
    except OSError:
        pass
    noms.add(fichier)
    return [os.path.join(dossier, n) for n in sorted(noms, key=cle)]


def info_dans(dossier):
    """Chemin de l'info.json d'un dossier, casse indifférente, ou None."""
    try:
        noms = sorted(n for n in os.listdir(dossier) if n.lower() == INFO)
    except OSError:
        return None
    return os.path.join(dossier, noms[0]) if noms else None
