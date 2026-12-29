"""CMJN et Lab vers sRGB, pour l'écran. Les valeurs du fichier restent à part (origine.py)."""
import io

import numpy as np
from PIL import Image

from depoli import couleur, textes
from depoli.lecture.erreurs import verifier

LIGNES = 256


def _profil_cmjn(icc):
    """(transformation lcms vers sRGB, nom) d'un profil CMJN utilisable, ou (None, '')."""
    from PIL import ImageCms

    if not icc or bytes(icc[16:20]) != b'CMYK':
        return None, ''
    try:
        source = ImageCms.ImageCmsProfile(io.BytesIO(bytes(icc)))
        t = ImageCms.buildTransform(source, ImageCms.createProfile('sRGB'), 'CMYK', 'RGB',
                                    ImageCms.Intent.RELATIVE_COLORIMETRIC)
        return t, ImageCms.getProfileDescription(source).strip()
    except (ImageCms.PyCMSError, OSError, ValueError):
        return None, ''


def cmjn(encres, icc, annule=None):
    """(sRVB, mention, nom du profil) d'encres (h, w, 4) sur 8 ou 16 bits, 0 : sans encre.

    Sans profil CMJN utilisable : R = (1 - C) (1 - N)."""
    h, w, _ = encres.shape
    t, nom = _profil_cmjn(icc)
    maxi = np.iinfo(encres.dtype).max
    rvb = np.empty((h, w, 3), np.uint8 if t else encres.dtype)
    for y in range(0, h, LIGNES):
        verifier(annule)
        bande = encres[y:y + LIGNES]
        if t:
            from PIL import ImageCms

            if bande.dtype == np.uint16:    # lcms : 8 bits en CMJN
                bande = ((bande.astype(np.uint32) + 128) // 257).astype(np.uint8)
            image = Image.frombuffer('CMYK', (w, bande.shape[0]), np.ascontiguousarray(bande), 'raw', 'CMYK', 0, 1)
            rvb[y:y + LIGNES] = np.asarray(ImageCms.applyTransform(image, t))
        else:
            reste = maxi - bande.astype(np.uint64)
            rvb[y:y + LIGNES] = (reste[:, :, :3] * reste[:, :, 3:] + maxi // 2) // maxi
    return rvb, textes.CMJN_PROFIL if t else textes.CMJN_SIMPLE, nom


def lab_reel(a, icc_lab):
    """L* (0 à 100), a*, b* des codes du fichier. icc_lab : a* et b* décalés de la moitié, sinon signés."""
    maxi = np.iinfo(a.dtype).max
    sortie = np.empty(a.shape, np.float64)
    sortie[..., 0] = a[..., 0] * (100 / maxi)
    milieu, pas = (maxi + 1) // 2, 1 if a.dtype == np.uint8 else 256
    ab = a[..., 1:3].astype(np.int64)
    sortie[..., 1:3] = (ab - milieu if icc_lab else np.where(ab >= milieu, ab - maxi - 1, ab)) / pas
    if a.shape[-1] > 3:
        sortie[..., 3:] = a[..., 3:]
    return sortie


def lab(valeurs, icc_lab, annule=None):
    """sRVB sur 16 bits d'un Lab (h, w, 3), blanc D50."""
    h, w, _ = valeurs.shape
    vers_rvb = np.linalg.inv(couleur.SRGB.matrice)
    rvb = np.empty((h, w, 3), np.uint16)
    for y in range(0, h, LIGNES):
        verifier(annule)
        v = lab_reel(valeurs[y:y + LIGNES], icc_lab)
        fy = (v[..., 0] + 16) / 116
        f = np.stack([fy + v[..., 1] / 500, fy, fy - v[..., 2] / 200], -1)
        xyz = np.where(f > 6 / 29, f ** 3, 3 * (6 / 29) ** 2 * (f - 4 / 29)) * couleur.D50
        lineaire = np.clip(xyz @ vers_rvb.T, 0, 1)
        rvb[y:y + LIGNES] = np.rint(np.clip(couleur.srgb_code(lineaire), 0, 1) * 65535)
    return rvb
