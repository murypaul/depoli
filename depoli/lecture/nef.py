"""NEF : l'aperçu JPEG que l'appareil a mis dans le fichier."""
import io
import os
import struct

from depoli import couleur, textes
from depoli.lecture import balises, formats
from depoli.lecture.charge import construire
from depoli.lecture.erreurs import Illisible, verifier


def _espace_nikon(note):
    """Espace de couleur réglé sur l'appareil (balise 0x001E des notes Nikon) : 1 sRGB, 2 Adobe RGB."""
    try:
        note = bytes(note)
        if not note.startswith(b'Nikon\0'):
            return None
        tiff = io.BytesIO(note[10:])    # les notes Nikon sont une petite structure TIFF
        entree = balises.repertoire(tiff, *balises.entete(tiff)).get(0x1e)
    except (balises.Illisibles, struct.error, TypeError):
        return None
    return int.from_bytes(entree[2][:2], 'little') if entree else None


def _un(valeur):
    return valeur[0] if isinstance(valeur, tuple) else valeur


def lire(chemin, annule):
    """Aperçu JPEG intégré en pleine définition ; l'orientation est celle du NEF, pas celle du JPEG."""
    import tifffile

    etat = os.stat(chemin)
    with tifffile.TiffFile(chemin) as tif:
        page = tif.pages.first
        apercus, brut = [], 0
        for p in [page, *(page.pages or ())]:
            if p.photometric is not None and p.photometric.name == 'CFA':
                brut = max(brut, p.imagewidth)
            position, longueur = _un(p.tags.valueof(513)), _un(p.tags.valueof(514))
            if position and longueur and position + longueur <= etat.st_size:
                apercus.append((p.imagewidth, position, longueur))
        largeur, position, longueur = max(apercus, default=(0, 0, 0))
        if not apercus or largeur < .9 * brut:
            raise Illisible(textes.NEF_SANS_APERCU)
        orientation = page.tags.valueof(274, 1)
        exif = page.tags.valueof(34665) or {}
        espace = _espace_nikon(exif.get('MakerNote', b''))
        tif.filehandle.seek(position)
        octets = tif.filehandle.read(longueur)
    verifier(annule)
    flux = formats.Flux(octets)
    flux.annule = annule
    a, _, profil, _, _, _, (_, compression, _), *origine = formats.jpeg(flux, annule)    # orientation du JPEG ignorée
    if origine:    # un aperçu CMJN n'est pas un aperçu d'appareil
        raise Illisible(textes.NEF_SANS_APERCU)
    profil = {1: couleur.SRGB, 2: couleur.ADOBE_RGB}.get(espace, profil)
    image = construire(chemin, a, orientation, profil, 1, 0, False, ('NEF', compression, None),
                   (etat.st_mtime_ns, etat.st_size), annule)
    image.nef = True
    return image
