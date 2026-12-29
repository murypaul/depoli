"""E21.6 : JPEG XL transposé, PNG et HEIF HDR, canaux supplémentaires d'un TIFF."""
import shutil
import struct
import subprocess
import zlib

import imagecodecs
import numpy as np
import pytest
import tifffile
from fabrique import hasard, lisse, profil
from PIL import Image

from depoli import textes
from depoli.lecture import erreurs, fichier


def png_cicp(chemin, a, primaires, transfert):
    octets = imagecodecs.png_encode(a)
    bloc = bytes([primaires, transfert, 0, 1])
    cicp = struct.pack('>I4s', 4, b'cICP') + bloc + struct.pack('>I', zlib.crc32(b'cICP' + bloc))
    chemin.write_bytes(octets[:33] + cicp + octets[33:])
    return chemin


@pytest.mark.parametrize(('transfert', 'nom'), [(16, 'PQ'), (18, 'HLG')])
def test_e21_6_png_hdr_refuse(tmp_path, transfert, nom):
    with pytest.raises(erreurs.Illisible, match=nom):
        fichier.charger(png_cicp(tmp_path / 'a.png', hasard(20, 30), 9, transfert))


def test_e21_6_png_cicp_ordinaire(tmp_path):
    a = hasard(20, 30)
    image = fichier.charger(png_cicp(tmp_path / 'a.png', a, 12, 13))
    assert image.profil.nom == 'Display P3'
    np.testing.assert_array_equal(image.valeurs, a)


@pytest.mark.parametrize(('transfert', 'nom'), [(16, 'PQ'), (18, 'HLG')])
def test_e21_6_heif_hdr_refuse(tmp_path, transfert, nom):
    import pillow_heif

    a = lisse(64, 64, dtype=np.uint16)
    image = pillow_heif.from_bytes(mode='RGB;16', size=(64, 64), data=a.tobytes())
    image.save(tmp_path / 'a.heic', quality=90, matrix_coefficients=9, color_primaries=9,
               transfer_characteristics=transfert)
    with pytest.raises(erreurs.Illisible, match=nom):
        fichier.charger(tmp_path / 'a.heic')


@pytest.mark.parametrize(('options', 'attendu'), [(['-d', '0.5'], textes.JXL_TRANSPOSE), (['-d', '0'], '')])
def test_e21_6_jxl_transpose_le_dit(tmp_path, options, attendu):
    cjxl = shutil.which('cjxl')
    if not cjxl:
        pytest.skip('cjxl absent')
    Image.fromarray(lisse(96, 128, dtype=np.uint8)).save(tmp_path / 'a.png', icc_profile=profil('adobe'))
    subprocess.run([cjxl, str(tmp_path / 'a.png'), str(tmp_path / 'a.jxl'), *options], check=True,
                   capture_output=True)
    assert fichier.charger(tmp_path / 'a.jxl').mention == attendu


@pytest.mark.parametrize('options', [{}, {'tile': (64, 64)}])
@pytest.mark.parametrize('direct', [False, True])
def test_e21_6_tiff_canaux_montres(tmp_path, monkeypatch, direct, options):
    if direct:
        monkeypatch.setattr(fichier, 'DIRECT', 0)
    a = hasard(80, 90, 5)
    tifffile.imwrite(tmp_path / 'a.tif', a, photometric='rgb', planarconfig='contig', **options)
    image = fichier.charger(tmp_path / 'a.tif')
    assert image.mention == textes.CANAUX_MONTRES.format(3, 5)
    np.testing.assert_array_equal(image.valeurs, a[:, :, :3])


def test_e21_6_tiff_sans_canal_de_plus(tmp_path):
    tifffile.imwrite(tmp_path / 'a.tif', hasard(30, 30, 4), photometric='rgb', extrasamples=['unassalpha'])
    assert fichier.charger(tmp_path / 'a.tif').mention == ''


def test_e21_6_tiff_flottant_canaux(tmp_path):
    a = np.random.default_rng(1).random((20, 30, 5)).astype('f4')
    tifffile.imwrite(tmp_path / 'a.tif', a, photometric='rgb', planarconfig='contig')
    assert textes.CANAUX_MONTRES.format(3, 5) == fichier.charger(tmp_path / 'a.tif').mention
