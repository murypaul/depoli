"""Lot 20 : bruts et vignettes (E20.1), profondeurs et palette (E20.5), CMJN et Lab (E20.6), copie (E20.7)."""
import io

import numpy as np
import pytest
import reference
import tifffile
from PIL import Image, ImageCms

from depoli import copie, textes
from depoli.lecture import erreurs, fichier


def charger(chemin):
    return fichier.charger(chemin)


def cause(chemin):
    with pytest.raises(erreurs.Illisible) as e:
        charger(chemin)
    return str(e.value)


def brut(chemin, vignette=True):
    """Comme un DNG : vignette en première page, brut en SubIFD."""
    v = np.zeros((120, 160, 3), 'u1') + 90
    c = np.zeros((300, 400), 'u2') + 500
    with tifffile.TiffWriter(chemin) as t:
        t.write(v, photometric='rgb', subfiletype=1, subifds=1, extratags=[(50706, 1, 4, b'\1\4\0\0', True)])
        t.write(c, photometric=32803, subfiletype=0,
                extratags=[(33421, 3, 2, (2, 2), True), (33422, 1, 4, b'\0\1\1\2', True)])


@pytest.mark.parametrize('direct', [False, True])
def test_e20_1_brut_refuse(tmp_path, monkeypatch, direct):
    if direct:
        monkeypatch.setattr(fichier, 'DIRECT', 0)
    brut(tmp_path / 'a.tif')
    assert cause(tmp_path / 'a.tif') == textes.SANS_APERCU.format('DNG')
    assert fichier.decrire(str(tmp_path / 'a.tif')) == (None, None)    # ni aperçu ni zones


def test_e20_1_vignette_en_premiere_page(tmp_path):
    v, grande = np.zeros((60, 80, 3), 'u1'), np.ones((600, 800, 3), 'u1')
    with tifffile.TiffWriter(tmp_path / 's.tif') as t:
        t.write(v, photometric='rgb', subifds=1)
        t.write(grande, photometric='rgb')
    with tifffile.TiffWriter(tmp_path / 'p.tif') as t:
        t.write(v, photometric='rgb', subfiletype=1)
        t.write(grande, photometric='rgb')
    for nom in ('s.tif', 'p.tif'):
        assert cause(tmp_path / nom) == textes.VIGNETTE.format(80, 60, 800, 600)


def test_e20_1_pyramide_et_pages_ordinaires(tmp_path):
    grande = np.ones((600, 800), 'u1')
    with tifffile.TiffWriter(tmp_path / 'p.tif') as t:
        t.write(grande, subifds=1)
        t.write(grande[::2, ::2], subfiletype=1)
    with tifffile.TiffWriter(tmp_path / 'm.tif') as t:    # deux pages : la seconde plus grande, sans marque
        t.write(grande[::2, ::2], metadata=None)
        t.write(grande, metadata=None)
    assert charger(tmp_path / 'p.tif').largeur == 800
    image = charger(tmp_path / 'm.tif')
    assert image.largeur == 400 and image.pages == 2


# E20.5
def hasard(forme, bas, haut, dtype):
    a = np.random.default_rng(5).uniform(bas, haut, forme)
    return a.astype(dtype)


@pytest.mark.parametrize('dtype, bas, haut', [
    ('float16', -3, 40), ('float32', -1000, 1000), ('float64', 1e-3, 5e3), ('int16', -3000, 3000),
    ('int8', -100, 100), ('int32', -10**8, 10**8), ('uint32', 0, 4e9), ('float32', 0, 1)])
@pytest.mark.parametrize('c', [1, 3])
def test_e20_5_etalement(ecrire, dtype, bas, haut, c):
    a = hasard((40, 50, c), bas, haut, dtype)
    chemin = ecrire('a.tif', a[..., 0] if c == 1 else a)
    image = charger(chemin)
    lo, hi = float(a.min()), float(a.max())
    if lo >= 0 and hi <= 1:
        lo, hi = 0.0, 1.0
    attendu = np.floor((a.astype(np.float64) - lo) / (hi - lo) * 65535 + .5)
    assert np.abs(image.valeurs - attendu).max() <= 1
    assert image.origine.mention == textes.ETALE.format(textes.nombre(lo), textes.nombre(hi))
    assert image.valeur(7, 3) == a[3, 7].tolist()
    assert np.array_equal(image.zone(2, 3, 9, 11), a[3:11, 2:9])


def test_e20_5_nan_et_infinis_a_part(ecrire):
    a = np.linspace(2, 10, 100, dtype=np.float32).reshape(10, 10)
    a[0, 1], a[0, 2], a[0, 3] = np.nan, np.inf, -np.inf
    image = charger(ecrire('n.tif', a))
    assert image.origine.echelle == (2.0, 10.0)
    assert image.valeurs[0, 1, 0] == 0 and image.valeurs[0, 2, 0] == 65535 and image.valeurs[0, 3, 0] == 0
    assert textes.NON_NUMERIQUES.format(1) in image.origine.mention
    assert textes.NON_FINIS.format(2) in image.origine.mention
    assert np.isnan(image.valeur(1, 0)[0])


def test_e20_5_constante_et_tout_nan(ecrire):
    assert charger(ecrire('c.tif', np.full((8, 8), 7, np.float32))).origine.echelle == (7.0, 7.0)
    assert charger(ecrire('t.tif', np.full((8, 8), np.nan, np.float32))).valeurs.max() == 0


@pytest.mark.parametrize('bits', [1, 2, 4])
@pytest.mark.parametrize('photometric', ['minisblack', 'miniswhite'])
def test_e20_5_petites_profondeurs(ecrire, bits, photometric):
    a = hasard((40, 50), 0, (1 << bits) - .01, 'uint8')
    options = dict(photometric=photometric, bitspersample=bits) if bits > 1 else dict(photometric=photometric)
    image = charger(ecrire('a.tif', a.astype(bool) if bits == 1 else a, **options))
    assert image.bits == bits and image.origine is None
    assert image.valeur(9, 4) == [a[4, 9]]
    assert np.array_equal(image.valeurs[..., 0], a * (255 // ((1 << bits) - 1)))


@pytest.mark.parametrize('dtype', ['uint8', 'uint16'])
def test_e20_5_palette(ecrire, dtype):
    n = 256 if dtype == 'uint8' else 65536
    indices = hasard((40, 50), 0, n - 1, dtype)
    table = np.random.default_rng(2).integers(0, 65536, (3, n)).astype(np.uint16)
    image = charger(ecrire('p.tif', indices, photometric='palette', colormap=table))
    assert np.array_equal(image.valeurs, np.moveaxis(table[:, indices], 0, -1))
    assert image.valeur(3, 2) == [indices[2, 3]]
    assert copie.empeche(image) == textes.COPIE_PALETTE


# E20.6
def test_e20_6_cmjn_sans_profil(ecrire):
    a = hasard((40, 50, 4), 0, 255, 'uint8')
    image = charger(ecrire('c.tif', a, photometric='separated', extrasamples=None))
    attendu = np.floor((255 - a[..., :3].astype(float)) * (255 - a[..., 3:].astype(float)) / 255 + .5)
    assert np.abs(image.valeurs - attendu).max() <= 1
    assert image.origine.mention == textes.CMJN_SIMPLE and image.valeur(1, 2) == a[2, 1].tolist()
    assert copie.empeche(image) == textes.COPIE_CMJN


def profil_cmjn():
    """Un profil CMJN du système, s'il y en a un."""
    from pathlib import Path

    for dossier in ('/usr/share/color/icc', '/usr/share/color/icc/ghostscript'):
        for p in sorted(Path(dossier).rglob('*.ic[cm]')):
            octets = p.read_bytes()
            if octets[16:20] == b'CMYK':
                return octets
    pytest.skip('aucun profil CMJN sur cette machine')


def test_e20_6_cmjn_par_son_profil(ecrire):
    icc = profil_cmjn()
    a = hasard((20, 30, 4), 0, 255, 'uint8')
    image = charger(ecrire('c.tif', a, icc_=icc, photometric='separated', extrasamples=None))
    t = ImageCms.buildTransform(ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile('sRGB'), 'CMYK',
                                'RGB', ImageCms.Intent.RELATIVE_COLORIMETRIC)
    attendu = np.array(ImageCms.applyTransform(Image.frombytes('CMYK', (30, 20), a.tobytes()), t))
    assert np.array_equal(image.valeurs, attendu) and image.origine.mention == textes.CMJN_PROFIL


@pytest.mark.parametrize('adobe', [True, False])
def test_e20_6_cmjn_jpeg(tmp_path, adobe):
    encres = np.zeros((32, 32, 4), np.uint8)
    encres[:, :] = (200, 30, 90, 10)
    flux = io.BytesIO()
    Image.frombytes('CMYK', (32, 32), encres.tobytes()).save(flux, 'JPEG', quality=100)
    octets = flux.getvalue()
    if not adobe:    # sans marque Adobe, les valeurs écrites sont les encres : imagecodecs les rend telles
        import imagecodecs

        octets = imagecodecs.jpeg8_encode(encres, level=100, colorspace='CMYK', outcolorspace='CMYK')
        assert b'Adobe' in octets
        i = octets.index(b'Adobe') - 4
        octets = octets[:i] + octets[i + 2 + int.from_bytes(octets[i + 2:i + 4], 'big'):]
    (tmp_path / 'c.jpg').write_bytes(octets)
    image = charger(tmp_path / 'c.jpg')
    assert np.abs(image.origine.valeurs.astype(int) - encres).max() <= 2
    attendu = (255 - encres[0, 0, :3].astype(float)) * (255 - encres[0, 0, 3]) / 255
    assert np.abs(image.valeurs.astype(float) - attendu).max() <= 3


@pytest.mark.parametrize('dtype', ['uint8', 'uint16'])
def test_e20_6_lab(ecrire, dtype):
    rvb = np.random.default_rng(3).integers(20, 230, (20, 30, 3)) / 255
    xyz = reference.matrice('srgb') @ np.where(rvb <= .04045, rvb / 12.92, ((rvb + .055) / 1.055) ** 2.4)[..., None]
    t = xyz[..., 0] / np.array(reference.D50)
    f = np.where(t > (6 / 29) ** 3, np.cbrt(t), t * (29 / 6) ** 2 / 3 + 4 / 29)
    lab = np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)
    maxi, pas = np.iinfo(dtype).max, 1 if dtype == 'uint8' else 256
    codes = np.empty(lab.shape, dtype)    # en 8 bits, a* et b* au pas de 1 : écart plus grand
    codes[..., 0] = np.rint(lab[..., 0] * maxi / 100)
    codes[..., 1:] = np.rint(lab[..., 1:] * pas).astype(np.int64) % (maxi + 1)
    image = charger(ecrire('l.tif', codes, photometric='cielab'))
    assert np.abs(image.valeurs / 65535 - rvb).max() < (.035 if dtype == 'uint8' else .002)
    assert np.abs(np.array(image.valeur(4, 6)) - lab[6, 4]).max() < 1
    assert image.origine.mention == textes.LAB_CONVERTI


# E20.7
@pytest.mark.parametrize('dtype, c', [('float16', 1), ('float32', 3), ('float64', 1), ('int16', 1), ('int32', 3),
                                      ('uint32', 1)])
@pytest.mark.parametrize('cadre', [None, (3, 4, 20, 10)])
def test_e20_7_copie_les_valeurs_du_fichier(ecrire, tmp_path, dtype, c, cadre):
    a = hasard((40, 50, c), 0, 1000, dtype)
    if dtype.startswith('float'):
        a[0, 0], a[5, 5] = np.nan, np.inf
    image = charger(ecrire('a.tif', a[..., 0] if c == 1 else a))
    sortie = copie.enregistrer(image, str(tmp_path / 'b.tif'), cadre=cadre)
    relu = tifffile.imread(sortie)
    x, y, w, h = cadre or (0, 0, 50, 40)
    attendu = a[y:y + h, x:x + w]
    assert relu.dtype == attendu.dtype
    assert relu.tobytes() == attendu.tobytes()
    assert not copie.tons_possibles(image) and not copie.rapide_possible(image)


def test_e20_7_copie_refuse_l_ouverture_rapide(ecrire, tmp_path):
    image = charger(ecrire('a.tif', np.zeros((40, 50), np.float32)))
    with pytest.raises(copie.Echec, match=textes.RAPIDE_ORIGINE):
        copie.enregistrer(image, str(tmp_path / 'b.tif'), rapide=True)


@pytest.mark.parametrize('nom, format_', [('a.webp', 'WEBP'), ('a.avif', 'AVIF'), ('a.gif', 'GIF'),
                                          ('a.tga', 'TGA'), ('a.pcx', 'PCX'), ('a.ppm', 'PPM'), ('a.ico', 'ICO'),
                                          ('a.jp2', 'JPEG2000'), ('a.jxl', None)])
def test_e20_7_copie_des_formats_courants(tmp_path, nom, format_):
    a = np.random.default_rng(1).integers(0, 256, (48, 48, 3)).astype(np.uint8)
    if format_ is None:
        import imagecodecs

        (tmp_path / nom).write_bytes(imagecodecs.jpegxl_encode(a, lossless=True, usecontainer=True))
    else:
        Image.fromarray(a).save(tmp_path / nom, format_)
    image = charger(tmp_path / nom)
    sortie = copie.enregistrer(image, str(tmp_path / 'b.tif'))
    assert np.array_equal(tifffile.imread(sortie)[..., :3], image.valeurs[..., :3])


# E20.8
@pytest.mark.parametrize('a, options', [
    (np.zeros((200, 200), np.float32) + .5, {}), (np.zeros((200, 200, 4), np.uint8), dict(photometric='separated',
                                                                                         extrasamples=None)),
    (np.zeros((200, 200), bool), {})])
def test_e20_8_tronque(tmp_path, a, options):
    chemin = tmp_path / 'a.tif'
    tifffile.imwrite(chemin, a, **options)
    octets = chemin.read_bytes()
    for reste in (len(octets) * 2 // 3, 100, 8):
        chemin.write_bytes(octets[:reste])
        assert cause(chemin)


def test_e20_8_long_fichier_flottant(tmp_path, monkeypatch):
    monkeypatch.setattr(fichier, 'DIRECT', 0)
    a = np.random.default_rng(1).random((300, 400)).astype(np.float32)
    tifffile.imwrite(tmp_path / 'f.tif', a)
    image = charger(tmp_path / 'f.tif')
    assert image.valeur(5, 6) == [a[6, 5]]
    assert fichier.decrire(str(tmp_path / 'f.tif')) == (None, None)
