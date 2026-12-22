"""Profils ICC et images d'essai."""
import struct

import imagecodecs
import numpy as np
import reference
import tifffile
from PIL import Image


def _s15(v):
    return struct.pack('>i', round(v * 65536))


def _courbe(courbe):
    genre, v = courbe
    if genre == 'para':
        fonction, p = v
        return b'para' + bytes(4) + struct.pack('>HH', fonction, 0) + b''.join(map(_s15, p))
    valeurs = [] if v is None else ([round(v * 256)] if np.isscalar(v) else list(v))
    bloc = b'curv' + bytes(4) + struct.pack(f'>I{len(valeurs)}H', len(valeurs), *valeurs)
    return bloc + bytes(-len(bloc) % 4)


def icc(nom, matrice=None, courbe=('curv', None), gris=False, table=False):
    """Profil ICC à matrice (ou gris). table : ajoute une balise A2B0 (profil déclaré à tables)."""
    texte = nom.encode('utf-16-be')
    balises = {b'desc': b'mluc' + bytes(4) + struct.pack('>II2s2sII', 1, 12, b'fr', b'FR', len(texte), 28) + texte}
    if gris:
        balises[b'kTRC'] = _courbe(courbe)
    else:
        for i, s in enumerate((b'rXYZ', b'gXYZ', b'bXYZ')):
            balises[s] = b'XYZ ' + bytes(4) + b''.join(map(_s15, matrice[:, i]))
        for s in (b'rTRC', b'gTRC', b'bTRC'):
            balises[s] = _courbe(courbe)
    if table:
        balises[b'A2B0'] = b'mft2' + bytes(60)
    debut = 132 + 12 * len(balises)
    index, corps = b'', b''
    for s, bloc in balises.items():
        index += s + struct.pack('>II', debut + len(corps), len(bloc))
        corps += bloc + bytes(-len(bloc) % 4)
    total = debut + len(corps)
    tete = bytearray(128)
    tete[0:4] = struct.pack('>I', total)
    tete[8:12] = struct.pack('>I', 0x04300000)
    tete[12:24] = b'mntr' + (b'GRAY' if gris else b'RGB ') + b'XYZ '
    tete[36:40] = b'acsp'
    tete[68:80] = b''.join(map(_s15, reference.D50))
    return bytes(tete) + struct.pack('>I', len(balises)) + index + corps


def profil(espace):
    """Octets d'un des profils de la référence."""
    e = reference.ESPACES[espace]
    return icc(espace, reference.matrice(espace), e['balise'])


def damier(h, w, maxi=255, dtype=np.uint8):
    a = np.zeros((h, w), dtype)
    a[::2, ::2] = a[1::2, 1::2] = maxi
    return np.dstack([a] * 3)


def coordonnees(h, w):
    """Image où chaque pixel code sa position : R = x, V = y, B = poids forts (w, h <= 4096)."""
    y, x = np.mgrid[0:h, 0:w]
    return np.dstack([x % 256, y % 256, (x // 256) * 16 + y // 256]).astype(np.uint8)


def hasard(h, w, nc=3, dtype=np.uint8, graine=0):
    return np.random.default_rng(graine).integers(0, np.iinfo(dtype).max, (h, w, nc), dtype, endpoint=True)


def ecrire(chemin, a, icc_=None, orientation=None, **options):
    """TIFF, JPEG ou PNG selon l'extension. a : (h, w) ou (h, w, c)."""
    a = a[:, :, 0] if a.ndim == 3 and a.shape[2] == 1 else a
    suffixe = chemin.suffix.lower()
    if suffixe in ('.tif', '.tiff'):
        nc = 1 if a.ndim == 2 else a.shape[2]
        options.setdefault('photometric', 'minisblack' if nc <= 2 else 'rgb')
        if nc in (2, 4):
            options.setdefault('extrasamples', ['unassalpha'])
        etiquettes = [(274, 'H', 1, orientation, True)] if orientation else []
        if options.get('planarconfig') == 'separate':
            a = np.moveaxis(a, -1, 0)
        tifffile.imwrite(chemin, a, iccprofile=icc_, extratags=etiquettes, **options)
        return chemin
    exif = Image.Exif()
    if orientation:
        exif[274] = orientation
    if suffixe == '.png':
        if a.dtype == np.uint16 or orientation is None:
            chemin.write_bytes(imagecodecs.png_encode(a))
            if icc_:
                chemin.write_bytes(_iccp(chemin.read_bytes(), icc_))
        else:
            Image.fromarray(a).save(chemin, icc_profile=icc_, exif=exif, **options)
    else:
        options.setdefault('quality', 100)
        options.setdefault('subsampling', 0)
        Image.fromarray(a).save(chemin, icc_profile=icc_, exif=exif, **options)
    return chemin


def _iccp(png, icc_):
    import zlib

    donnees = b'iCCP' + b'essai\0\0' + zlib.compress(icc_)
    bloc = struct.pack('>I', len(donnees) - 4) + donnees + struct.pack('>I', zlib.crc32(donnees))
    return png[:33] + bloc + png[33:]    # après IHDR


def icc_tables(nom, matrice):
    """Profil RVB à tables (lut16, A2B0 et B2A0) : courbes sRGB et primaires `matrice`."""
    x = np.linspace(0, 1, 4096)
    identite = np.linspace(0, 1, 2)

    def lut(m, entree, grille, sortie):
        tete = b'mft2' + bytes(4) + bytes([3, 3, 2, 0]) + b''.join(map(_s15, m.ravel()))
        tete += struct.pack('>HH', len(entree), len(sortie))
        valeurs = np.concatenate([np.tile(entree, 3), grille.ravel(), np.tile(sortie, 3)])
        return tete + np.rint(np.clip(valeurs, 0, 1) * 65535).astype('>u2').tobytes()

    coins = np.array([[r, g, b] for r in (0, 1) for g in (0, 1) for b in (0, 1)], float)
    codage = 32768 / 65535    # XYZ en u1Fixed15
    a2b = lut(np.eye(3), _srgb_vers_lineaire(x), coins @ matrice.T * codage, identite)
    b2a = lut(np.linalg.inv(matrice) / codage, identite, coins, _lineaire_vers_srgb(x))
    base = icc(nom, matrice, reference.SRGB_PARA)
    n = struct.unpack_from('>I', base, 128)[0]
    balises = {}
    for k in range(n):
        s, debut, taille = struct.unpack_from('>4sII', base, 132 + 12 * k)
        if s == b'desc':
            balises[s] = base[debut:debut + taille]
    balises |= {b'wtpt': b'XYZ ' + bytes(4) + b''.join(map(_s15, reference.D50)), b'A2B0': a2b, b'B2A0': b2a}
    debut = 132 + 12 * len(balises)
    index, corps = b'', b''
    for s, bloc in balises.items():
        index += s + struct.pack('>II', debut + len(corps), len(bloc))
        corps += bloc + bytes(-len(bloc) % 4)
    return struct.pack('>I', debut + len(corps)) + base[4:128] + struct.pack('>I', len(balises)) + index + corps


def _srgb_vers_lineaire(x):
    return reference.ESPACES['srgb']['courbe'][0](x)


def _lineaire_vers_srgb(y):
    return reference.ESPACES['srgb']['courbe'][1](y)


def lisse(h, w, nc=3, dtype=np.uint16):
    """Dégradés et bruit : toute erreur de position ou de niveau se voit."""
    y, x = np.mgrid[0:h, 0:w]
    m = np.iinfo(dtype).max
    bruit = np.random.default_rng(1).integers(0, m // 8, (h, w), dtype)
    plans = [(x * m // w * 7 // 8), (y * m // h * 7 // 8), ((x + y) % 97 * m // 110), (x * 3 + y) % (m + 1)]
    return np.dstack([p.astype(dtype) + (bruit if i < 3 else 0) for i, p in enumerate(plans[:nc])]).astype(dtype)


def pyramide(chemin, a, reduits=2, tuile=128, orientation=None, faux=True, espace='adobe'):
    """TIFF tuilé avec ses niveaux en SubIFD. faux : niveaux enregistrés différents de la réduction exacte."""
    options = dict(tile=(tuile, tuile), compression='deflate', predictor=True, photometric='rgb')
    if a.shape[2] == 4:
        options['extrasamples'] = ['unassalpha']
    with tifffile.TiffWriter(chemin) as t:
        t.write(a, subifds=reduits, iccprofile=profil(espace),
                extratags=[(274, 'H', 1, orientation, True)] if orientation else [], **options)
        petit = a
        for _ in range(reduits):
            petit = petit[::2, ::2]
            t.write(petit // 2 if faux else petit, subfiletype=1, **options)
    return chemin
