"""E21.3 : PSD et PSB. Comparés au tableau écrit, et à Pillow là où il les lit."""
import struct

import numpy as np
import pytest
import tifffile
from fabrique import profil
from fabrique_formats import psd
from PIL import Image

from depoli import copie, textes
from depoli.lecture import balises, erreurs, fichier


def plans_(c, h, w, dtype='u1', maxi=None):
    rng = np.random.default_rng(3)
    if dtype == 'f4':
        return rng.random((c, h, w)).astype('f4')
    maxi = maxi or np.iinfo(dtype).max
    a = rng.integers(0, maxi, (c, h, w), dtype, endpoint=True)
    a[:, :h // 2] = a[:, :h // 2, :1]    # des répétitions, pour PackBits
    return a


def cause(chemin):
    with pytest.raises(erreurs.Illisible) as e:
        fichier.charger(chemin)
    return str(e.value)


@pytest.mark.parametrize('gros', [False, True])
@pytest.mark.parametrize('compression', [0, 1, 2, 3])
@pytest.mark.parametrize('profondeur, dtype', [(8, 'u1'), (16, 'u2'), (32, 'f4')])
def test_e21_3_rvb_toutes_formes(tmp_path, gros, compression, profondeur, dtype):
    plans = plans_(3, 11, 300, dtype)
    chemin = psd(tmp_path / f'a.{"psb" if gros else "psd"}', plans, profondeur=profondeur, compression=compression,
                 gros=gros)
    image = fichier.charger(chemin)
    valeurs = image.origine.valeurs if image.origine else image.valeurs
    np.testing.assert_array_equal(valeurs, np.moveaxis(plans, 0, -1))
    assert image.format == ('PSB' if gros else 'PSD')
    if profondeur == 8 and not gros and compression < 2:    # second décodeur
        np.testing.assert_array_equal(np.array(Image.open(chemin).convert('RGB')), image.valeurs)


@pytest.mark.parametrize('compression', [0, 1])
def test_e21_3_gris_bitmap_indexe_cmjn_lab(tmp_path, compression):
    gris = plans_(1, 9, 20)
    image = fichier.charger(psd(tmp_path / 'g.psd', gris, mode=1, compression=compression))
    np.testing.assert_array_equal(image.valeurs[..., 0], gris[0])
    bits = np.packbits(plans_(1, 9, 20, maxi=1).astype(bool), axis=2)
    image = fichier.charger(psd(tmp_path / 'b.psd', (bits, 20), mode=0, profondeur=1, compression=compression))
    np.testing.assert_array_equal(image.valeurs[..., 0], 255 * (1 - np.unpackbits(bits[0], axis=1)[:, :20]))
    assert image.bits == 1
    palette = plans_(3, 1, 256).reshape(3, 256)
    image = fichier.charger(psd(tmp_path / 'i.psd', gris, mode=2, compression=compression, palette=palette.tobytes()))
    np.testing.assert_array_equal(image.valeurs, palette.T[gris[0]])
    assert copie.empeche(image) == textes.COPIE_PALETTE and image.valeur(3, 4) == [gris[0, 4, 3]]
    encres = plans_(4, 9, 20)
    image = fichier.charger(psd(tmp_path / 'c.psd', encres, mode=4, compression=compression))
    np.testing.assert_array_equal(image.origine.valeurs, np.moveaxis(255 - encres, 0, -1))
    assert textes.CMJN_SIMPLE in image.origine.mention and copie.empeche(image) == textes.COPIE_CMJN
    lab = plans_(3, 9, 20)
    image = fichier.charger(psd(tmp_path / 'l.psd', lab, mode=9, compression=compression))
    L, ab_a, ab_b = (int(v) for v in lab[:, 0, 0])
    assert image.valeur(0, 0) == pytest.approx([L * 100 / 255, ab_a - 128, ab_b - 128])


def test_e21_3_profil_resolution_copie_et_metadonnees(tmp_path):
    plans = plans_(3, 9, 20)
    resolution = struct.pack('>IHHIHH', 300 << 16, 1, 1, 300 << 16, 1, 1)
    xmp = b'<x:xmpmeta xmlns:x="adobe:ns:meta/"/>'
    chemin = psd(tmp_path / 'a.psd', plans, icc=profil('adobe'), ressources=[(1005, resolution), (1060, xmp)])
    image = fichier.charger(chemin)
    assert image.profil.octets == profil('adobe') and image.resolution == (300, 300)
    assert balises.lire(str(chemin)).principal[700][2] == xmp
    copie.enregistrer(image, tmp_path / 'c.tif')
    with tifffile.TiffFile(tmp_path / 'c.tif') as t:
        np.testing.assert_array_equal(t.asarray(), np.moveaxis(plans, 0, -1))
        assert t.pages.first.tags[34675].value == profil('adobe') and 700 in t.pages.first.tags


def test_e21_3_transparence_et_canaux(tmp_path):
    plans = plans_(5, 9, 20)
    image = fichier.charger(psd(tmp_path / 'a.psd', plans, transparence=True))
    assert image.valeurs.shape[2] == 3
    np.testing.assert_array_equal(image.valeurs, np.moveaxis(plans[:3], 0, -1))
    mention = image.origine.mention
    assert textes.PSD_TRANSPARENCE in mention and textes.CANAUX_MONTRES.format(3, 4) in mention
    assert copie.empeche(image) == textes.COPIE_TRANSPARENCE.format('PSD')
    image = fichier.charger(psd(tmp_path / 'b.psd', plans_(4, 9, 20)))    # un masque, pas de transparence
    assert image.mention == textes.CANAUX_MONTRES.format(3, 4) and not image.origine


def test_e21_3_sans_image_aplatie(tmp_path):
    assert cause(psd(tmp_path / 'a.psd', plans_(3, 9, 20), fusionnee=False)) == textes.PSD_SANS_APLATIE.format('PSD')


@pytest.mark.parametrize('compression', [0, 1, 2])
def test_e21_3_tronque_et_abime(tmp_path, compression):
    chemin = psd(tmp_path / 'a.psd', plans_(3, 40, 50), compression=compression)
    entier = chemin.read_bytes()
    for n in (4, 20, 30, 60, len(entier) // 2, len(entier) - 8):
        chemin.write_bytes(entier[:n])
        assert cause(chemin)
    rng = np.random.default_rng(2)
    for _ in range(80):
        abime = bytearray(entier)
        for k in rng.integers(4, min(len(abime), 120), 3):
            abime[k] = rng.integers(0, 256)
        chemin.write_bytes(bytes(abime))
        try:
            fichier.charger(chemin)
        except erreurs.Illisible as e:
            assert str(e)
