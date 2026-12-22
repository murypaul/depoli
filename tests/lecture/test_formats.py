"""Lecture des TIFF, PNG et JPEG : formes, refus, orientation."""
import fabrique
import numpy as np
import pytest
from PIL import Image

from depoli import textes
from depoli.lecture import erreurs, fichier


@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
@pytest.mark.parametrize('nc', [1, 2, 3, 4])
@pytest.mark.parametrize('planaire', ['contig', 'separate'])
def test_tiff_formes(ecrire, dtype, nc, planaire):
    if planaire == 'separate' and nc == 1:
        pytest.skip('sans objet')
    a = fabrique.hasard(61, 47, nc, dtype)
    image = fichier.charger(ecrire('a.tif', a, planarconfig=planaire))
    assert image.valeurs.dtype == dtype
    assert np.array_equal(image.valeurs, a)


@pytest.mark.parametrize('options', [
    dict(compression=None), dict(compression='lzw'), dict(compression='deflate'), dict(compression='zstd'),
    dict(compression='deflate', predictor=True), dict(compression='deflate', rowsperstrip=1),
    dict(compression='lzw', tile=(64, 64)), dict(bigtiff=True), dict(byteorder='>'),
    dict(compression='zstd', tile=(32, 48), planarconfig='separate')])
@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
def test_tiff_compressions(ecrire, options, dtype):
    a = fabrique.hasard(150, 130, 3, dtype)
    assert np.array_equal(fichier.charger(ecrire('a.tif', a, **options)).valeurs, a)


@pytest.mark.parametrize('photometrie', ['rgb', 'ycbcr'])
def test_tiff_jpeg(ecrire, photometrie):
    y, x = np.mgrid[0:128, 0:160]
    a = np.dstack([x, y, x + y // 2]).astype(np.uint8)
    chemin = ecrire('a.tif', a, compression='jpeg', photometric=photometrie, tile=(64, 64),
                    compressionargs={'level': 100})
    autre_lecteur = np.array(Image.open(chemin)).astype(int)
    assert np.abs(fichier.charger(chemin).valeurs - autre_lecteur).max() <= 2


@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
@pytest.mark.parametrize('nc', [1, 2, 3, 4])
def test_png(ecrire, dtype, nc):
    a = fabrique.hasard(40, 30, nc, dtype)
    image = fichier.charger(ecrire('a.png', a))
    assert image.valeurs.dtype == dtype and np.array_equal(image.valeurs, a)


def test_png_palette(tmp_path):
    im = Image.new('P', (8, 4), 1)
    im.putpalette([0, 0, 0, 10, 20, 30])
    im.save(tmp_path / 'p.png')
    assert fichier.charger(tmp_path / 'p.png').valeurs[0, 0].tolist() == [10, 20, 30]


@pytest.mark.parametrize('nc', [1, 3])
def test_jpeg(ecrire, nc):
    a = np.full((33, 57, nc), 90, np.uint8)
    image = fichier.charger(ecrire('a.jpg', a))
    assert image.valeurs.shape == (33, 57, nc) and np.abs(image.valeurs.astype(int) - 90).max() <= 1


def test_pages_et_pyramide(tmp_path):
    import tifffile

    pleine = fabrique.hasard(120, 160)
    with tifffile.TiffWriter(tmp_path / 'p.tif') as t:
        t.write(pleine, photometric='rgb', subifds=1)
        t.write(pleine[::2, ::2], photometric='rgb', subfiletype=1)
        t.write(fabrique.hasard(10, 10), photometric='rgb')
        t.write(fabrique.hasard(12, 12), photometric='rgb')
    image = fichier.charger(tmp_path / 'p.tif')
    assert np.array_equal(image.valeurs, pleine) and image.pages == 3


def _cause(chemin):
    with pytest.raises(erreurs.Illisible) as e:
        fichier.charger(chemin)
    return str(e.value)


@pytest.mark.parametrize('nom, a, options, cause', [
    ('cmjn.tif', np.zeros((8, 8, 4), np.uint8), dict(photometric='separated', extrasamples=None), textes.CMJN),
    ('f.tif', np.zeros((8, 8, 3), np.float32), dict(photometric='rgb'), textes.FLOTTANT),
    ('lab.tif', np.zeros((8, 8, 3), np.uint8), dict(photometric='cielab'), textes.LAB),
    ('un.tif', np.zeros((8, 8), bool), dict(), textes.UN_BIT),
    ('u32.tif', np.zeros((8, 8), np.uint32), dict(), textes.PROFONDEUR.format(32))])
def test_non_gere(ecrire, nom, a, options, cause):
    assert _cause(ecrire(nom, a, **options)) == cause


def test_cmjn_jpeg_et_un_bit_png(tmp_path):
    Image.new('CMYK', (8, 8)).save(tmp_path / 'c.jpg')
    Image.new('1', (8, 8)).save(tmp_path / 'u.png')
    assert _cause(tmp_path / 'c.jpg') == textes.CMJN
    assert _cause(tmp_path / 'u.png') == textes.UN_BIT


@pytest.mark.parametrize('nom, options', [
    ('a.tif', dict()), ('a.tif', dict(compression='deflate', rowsperstrip=4)), ('a.tif', dict(compression='lzw')),
    ('a.jpg', dict()), ('a.png', dict())])
def test_tronque(tmp_path, nom, options):
    chemin = tmp_path / nom
    fabrique.ecrire(chemin, fabrique.hasard(200, 200), **options)
    octets = chemin.read_bytes()
    for reste in (len(octets) * 2 // 3, 100, 8, 0):
        chemin.write_bytes(octets[:reste])
        assert _cause(chemin)


def test_corrompu_absent_inconnu(tmp_path):
    chemin = tmp_path / 'a.tif'
    fabrique.ecrire(chemin, fabrique.hasard(200, 200), compression='deflate')
    octets = bytearray(chemin.read_bytes())
    octets[400:2000] = bytes(1600)
    chemin.write_bytes(octets)
    assert _cause(chemin).startswith('Fichier défectueux')
    (tmp_path / 'x.jpg').write_text('pas une image')
    assert _cause(tmp_path / 'x.jpg') == textes.FORMAT
    assert _cause(tmp_path / 'absent.tif') == textes.INTROUVABLE


def _droite(a, o):
    """Orientation EXIF, définie par le bord qui devient la première ligne et la première colonne."""
    return {1: a, 2: np.fliplr(a), 3: np.rot90(a, 2), 4: np.flipud(a), 5: a.swapaxes(0, 1),
            6: np.rot90(a, -1), 7: np.rot90(a, 2).swapaxes(0, 1), 8: np.rot90(a, 1)}[o]


@pytest.mark.parametrize('o', range(1, 9))
@pytest.mark.parametrize('extension', ['tif', 'jpg'])
def test_orientation(ecrire, o, extension):
    a = np.zeros((32, 48, 3), np.uint8)
    a[:16, :24] = (250, 0, 0)
    a[:16, 24:] = (0, 250, 0)
    a[16:, :24] = (0, 0, 250)
    image = fichier.charger(ecrire(f'o.{extension}', a, orientation=o))
    assert image.orientation == o
    assert image.valeurs.shape == _droite(a, o).shape
    assert np.abs(image.valeurs.astype(int) - _droite(a, o)).max() <= 3


@pytest.mark.parametrize('o', range(1, 9))
def test_coordonnees_du_fichier(ecrire, o):
    a = fabrique.coordonnees(5, 7)
    image = fichier.charger(ecrire('o.tif', a, orientation=o))
    for y in range(image.hauteur):
        for x in range(image.largeur):
            fx, fy = image.coordonnees_fichier(x, y)
            assert np.array_equal(image.valeurs[y, x], a[fy, fx])
