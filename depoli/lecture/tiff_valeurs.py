"""TIFF dont les valeurs ne s'affichent pas telles quelles : profondeurs autres que 8 et 16 bits non signés,
palette, CMJN, Lab. Lus en entier."""
import os

import numpy as np

from depoli import couleur, noyau, textes
from depoli.lecture import conversion, etalement, memoire
from depoli.lecture.erreurs import Illisible
from depoli.lecture.origine import Origine

PEU = (1, 2, 4)    # bits des petites profondeurs
LABS = ('CIELAB', 'ICCLAB')
MODES = ('MINISBLACK', 'MINISWHITE', 'RGB', 'PALETTE', 'SEPARATED', *LABS)


def concerne(page):
    return (page.photometric.name in ('PALETTE', 'SEPARATED', 'ITULAB', *LABS) or page.sampleformat != 1
            or page.bitspersample not in (8, 16))


def _profondeur(page):
    bits = page.bitspersample
    if page.sampleformat == 3:
        return textes.BITS_FLOTTANTS.format(bits)
    if page.sampleformat == 2:
        return textes.BITS_SIGNES.format(bits)
    return textes.BIT if bits == 1 else textes.BITS.format(bits)


def _controler(page):
    photo, bits, genre = page.photometric.name, page.bitspersample, page.sampleformat
    if photo not in MODES and not (photo == 'YCBCR' and page.compression.name in ('JPEG', 'OJPEG')):
        raise Illisible(textes.LAB if 'LAB' in photo else textes.FORMAT)
    if page.imagedepth != 1:
        raise Illisible(textes.FORMAT)
    entier = genre == 1 and bits in (*PEU, 8, 16)
    if photo in ('PALETTE', 'SEPARATED', *LABS):
        admis = entier and (photo == 'PALETTE' or bits in (8, 16))
    else:
        admis = (entier or genre == 1 and bits in (32, 64) or genre == 2 and bits in (8, 16, 32, 64)
                 or genre == 3 and bits in (16, 32, 64))
    if not admis:
        raise Illisible(textes.PROFONDEUR.format(bits))


def _lire(page):
    """(h, w, canaux) du fichier, petits-boutistes du processeur."""
    a = page.asarray(squeeze=False, maxworkers=noyau.FILS)    # (plans, z, h, w, contigus)
    if page.planarconfig == 2 and a.shape[0] > 1:
        a = np.moveaxis(a[:, 0, :, :, 0], 0, -1)
    else:
        a = a[0, 0]
    if a.dtype == bool:
        a = a.astype(np.uint8)
    return np.ascontiguousarray(a, a.dtype.newbyteorder('='))


def decoder(tif, couleurs_de, annule):
    """Comme formats.decoder, huit éléments : le dernier dit les valeurs du fichier, ou None.

    couleurs_de(page) : (canaux de couleur, alpha)."""
    from depoli.lecture.formats import canaux_montres, en_tete

    page = tif.pages.first
    _controler(page)
    couleurs, alpha = couleurs_de(page)
    photo, bits = page.photometric.name, page.bitspersample
    pixels = page.imagewidth * page.imagelength
    taille = page.dtype.itemsize if page.dtype is not None else 1
    memoire.exiger(memoire.besoin(page.imagewidth, page.imagelength, couleurs + bool(alpha), 2)
                   + pixels * page.samplesperpixel * taille * 3, annule)
    a = _lire(page)[:, :, :couleurs + bool(alpha)]
    a = np.ascontiguousarray(a)
    orientation, icc, genre = en_tete(page)
    if mention := canaux_montres(page, couleurs + bool(alpha)):
        genre = (*genre, mention)
    inverse = photo == 'MINISWHITE'
    nom_icc = _nom(icc)
    origine = None

    if photo == 'PALETTE':
        table = page.colormap
        if table is None or table.shape[0] != 3 or a.max(initial=0) >= table.shape[1]:
            raise Illisible(textes.DEFECTUEUX.format(textes.DONNEES))
        table = np.asarray(table).T
        if (table == (table >> 8) * 257).all() or table.max() < 256:    # couleurs sur 8 bits
            table = (table >> 8 if table.max() >= 256 else table).astype(np.uint8)
        else:
            table = table.astype(np.uint16)
        ecran = table[a[:, :, 0]]
        if alpha:
            pas = np.iinfo(ecran.dtype).max // ((1 << bits) - 1)
            ecran = np.dstack([ecran, a[:, :, -1].astype(ecran.dtype) * pas])
        origine = Origine(a, _profondeur(page), textes.PALETTE, nom_icc, (textes.INDICE,),
                          textes.COPIE_PALETTE, mesure=False, converti=True)
        return np.ascontiguousarray(ecran), orientation, icc, len(tif.pages), alpha, False, genre, origine

    if photo == 'SEPARATED':
        if couleurs != 4 or page.tags.valueof(332, 1) != 1:
            raise Illisible(textes.ENCRES)
        ecran, mention, nom = conversion.cmjn(a[:, :, :4], icc, annule)
        if alpha:
            ecran = np.dstack([ecran, _echelle(a[:, :, -1], ecran.dtype)])
        origine = Origine(a, _profondeur(page), mention, nom_icc, textes.NOMS_CMJN, textes.COPIE_CMJN,
                          converti=True, echelle=None)
        return (np.ascontiguousarray(ecran), orientation, couleur.SRGB, len(tif.pages), alpha, False, genre,
                origine)

    if photo in LABS:
        icc_lab = photo == 'ICCLAB'
        ecran = conversion.lab(a[:, :, :3], icc_lab, annule)
        if alpha:
            ecran = np.dstack([ecran, _echelle(a[:, :, -1], ecran.dtype)])
        origine = Origine(a, _profondeur(page), textes.LAB_CONVERTI, nom_icc, textes.NOMS_LAB, textes.COPIE_LAB,
                          converti=True, echelle=None, lire=lambda v: conversion.lab_reel(v, icc_lab))
        return (np.ascontiguousarray(ecran), orientation, couleur.SRGB, len(tif.pages), alpha, False, genre,
                origine)

    if page.sampleformat == 1 and bits in (*PEU, 8, 16):
        if bits in PEU:    # sur 8 bits par répétition des bits : la valeur se retrouve par décalage
            a = (a.astype(np.uint8) * (255 // ((1 << bits) - 1)))
            genre = (*genre, bits)
        return a, orientation, icc, len(tif.pages), alpha, inverse, genre, None

    e = etalement.etaler(a, alpha, annule)
    identite = (e.bas, e.haut) == (0.0, 1.0)
    if alpha == 1 and not identite:
        raise Illisible(textes.ALPHA_ASSOCIE)
    mention = textes.ETALE.format(textes.nombre(e.bas), textes.nombre(e.haut))
    if e.nan:
        mention += textes.NON_NUMERIQUES.format(e.nan)
    if e.infinis:
        mention += textes.NON_FINIS.format(e.infinis)
    ecran = e.ecran
    if inverse:    # le blanc au bas de l'étalement, comme un blanc à zéro
        ecran = ecran.copy()
        ecran[:, :, :couleurs] = 65535 - ecran[:, :, :couleurs]
    # un profil ne vaut que pour les valeurs telles quelles
    origine = Origine(a, _profondeur(page), mention, nom_icc, echelle=(e.bas, e.haut))
    return ecran, orientation, icc if identite else None, len(tif.pages), alpha, False, genre, origine


def _echelle(a, dtype):
    """Canal d'une profondeur entière porté à une autre."""
    if a.dtype == dtype:
        return a
    return np.rint(a * (np.iinfo(dtype).max / np.iinfo(a.dtype).max)).astype(dtype)


def _nom(icc):
    if not icc:
        return ''
    try:
        return couleur.lire_profil(bytes(icc)).nom
    except couleur.ProfilIllisible:
        return textes.PROFIL_ILLISIBLE


def lire_fichier(chemin, couleurs_de, annule):
    """(décodage, signature) d'un TIFF long, lu par son chemin."""
    import tifffile

    etat = os.stat(chemin)
    with tifffile.TiffFile(chemin) as tif:
        return decoder(tif, couleurs_de, annule), (etat.st_mtime_ns, etat.st_size)
