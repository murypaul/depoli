"""Images d'un dossier, en tri naturel."""
import os
import re
import unicodedata

EXTENSIONS = ('.tif', '.tiff', '.jpg', '.jpeg', '.png', '.nef')


def _naturel(texte):
    decompose = unicodedata.normalize('NFKD', texte.casefold())
    plat = ''.join(c for c in decompose if not unicodedata.combining(c))
    # re.split alterne texte et chiffres : les types se correspondent d'un nom à l'autre
    return [(len(p.lstrip('0')), p.lstrip('0')) if i % 2 else p for i, p in enumerate(re.split(r'([0-9]+)', plat))]


def cle(nom):
    """Clé de tri d'un nom de fichier : radical, puis extension, puis nom exact (ordre total)."""
    radical, extension = os.path.splitext(nom)
    return _naturel(radical), _naturel(extension), nom


def lister(chemin):
    """Chemins des images du dossier de `chemin`, triés ; `chemin` y figure toujours."""
    dossier, nom = os.path.split(os.path.abspath(chemin))
    noms = set()
    try:
        with os.scandir(dossier) as entrees:
            for e in entrees:
                if not e.name.startswith('.') and e.name.lower().endswith(EXTENSIONS) and not e.is_dir():
                    noms.add(e.name)
    except OSError:
        pass
    noms.add(nom)
    return [os.path.join(dossier, n) for n in sorted(noms, key=cle)]
