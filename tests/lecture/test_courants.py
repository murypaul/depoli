"""Lot 20 : WebP, AVIF, JPEG XL, JPEG 2000, GIF, TGA, PCX, PNM, ICO.

Sans perte, la référence est le tableau d'origine."""
import io
import shutil
import struct
import subprocess

import fabrique
import imagecodecs
import numpy as np
import pytest
from PIL import Image

from depoli import textes
from depoli.lecture import dossier, erreurs, fichier


def hasard(c, maxi=255, dtype=np.uint8, forme=(48, 60)):
    a = np.random.default_rng(c).integers(0, maxi + 1, (*forme, c)).astype(dtype)
    return a[:, :, 0] if c == 1 else a


def plan(a):
    return a[:, :, None] if a.ndim == 2 else a


def charger(tmp_path, nom, octets):
    chemin = tmp_path / nom
    chemin.write_bytes(octets)
    return fichier.charger(chemin)


def cause(tmp_path, nom, octets):
    with pytest.raises(erreurs.Illisible) as e:
        charger(tmp_path, nom, octets)
    return str(e.value)


def pil(a, format_, **options):
    flux = io.BytesIO()
    (a if isinstance(a, Image.Image) else Image.fromarray(a)).save(flux, format_, **options)
    return flux.getvalue()


def lus(image):
    """Valeurs du fichier, dans sa profondeur."""
    return image.valeurs >> (image.bits_tableau - image.bits)


@pytest.mark.parametrize('nom, c', [('a.webp', 3), ('a.webp', 4)])
def test_e20_2_webp_sans_perte(tmp_path, nom, c):
    a = hasard(c)
    octets = pil(a, 'WEBP', lossless=True, exact=True)
    image = charger(tmp_path, nom, octets)
    assert np.array_equal(image.valeurs, a) and image.bits == 8 and image.format == 'WebP'


@pytest.mark.parametrize('c, bits', [(3, 8), (4, 8), (3, 10), (4, 10), (3, 12), (1, 8), (1, 12)])
def test_e20_2_avif_sans_perte(tmp_path, c, bits):
    a = hasard(c, (1 << bits) - 1, np.uint16 if bits > 8 else np.uint8)
    octets = imagecodecs.avif_encode(a, level=100, bitspersample=bits)
    image = charger(tmp_path, 'a.avif', octets)
    assert image.bits == bits and image.bits_tableau == (16 if bits > 8 else 8)
    assert np.array_equal(lus(image), plan(a))
    if bits > 8:    # le maximum reste le maximum
        assert image.valeurs.max() > 65000


@pytest.mark.parametrize('c, bits', [(1, 8), (3, 8), (4, 8), (1, 16), (3, 16), (4, 16), (3, 10), (3, 12)])
def test_e20_2_jpeg_xl_sans_perte(tmp_path, c, bits):
    a = hasard(c, (1 << bits) - 1, np.uint16 if bits > 8 else np.uint8)
    octets = imagecodecs.jpegxl_encode(a, lossless=True, bitspersample=bits,
                                       photometric='gray' if c <= 2 else 'rgb')
    image = charger(tmp_path, 'a.jxl', octets)
    assert image.bits == bits and np.array_equal(lus(image), plan(a))


@pytest.mark.parametrize('nom, format_', [('a.jp2', 'jp2'), ('a.j2k', 'j2k'), ('a.jpx', 'jp2'), ('a.j2c', 'j2k')])
@pytest.mark.parametrize('c, bits', [(1, 8), (3, 8), (4, 8), (1, 16), (3, 12), (3, 10)])
def test_e20_2_jpeg_2000_sans_perte(tmp_path, nom, format_, c, bits):
    a = hasard(c, (1 << bits) - 1, np.uint16 if bits > 8 else np.uint8)
    octets = imagecodecs.jpeg2k_encode(a, codecformat=format_, reversible=True, bitspersample=bits, level=0)
    image = charger(tmp_path, nom, octets)
    assert image.bits == bits and np.array_equal(lus(image), plan(a))


@pytest.mark.parametrize('format_, nom', [('WEBP', 'a.webp'), ('AVIF', 'a.avif'), ('PNG', 'a.apng'),
                                          ('GIF', 'a.gif')])
def test_e20_3_animation_premiere_image_et_nombre(tmp_path, format_, nom):
    un = np.full((32, 40, 3), (255, 0, 0), np.uint8)
    deux = np.full((32, 40, 3), (0, 0, 255), np.uint8)
    options = dict(save_all=True, append_images=[Image.fromarray(deux), Image.fromarray(un // 2)])
    if format_ == 'WEBP':
        options['lossless'] = True
    if format_ == 'AVIF':
        options['quality'] = 100
    image = charger(tmp_path, nom, pil(un, format_, **options))
    assert image.pages == 3
    assert np.abs(image.valeurs.astype(int)[..., :3] - un).max() <= (2 if format_ == 'AVIF' else 0)


def test_e20_3_jpeg_xl_anime(tmp_path):
    a = np.stack([hasard(3, forme=(16, 20)), 255 - hasard(3, forme=(16, 20)), hasard(3, forme=(16, 20))])
    image = charger(tmp_path, 'a.jxl', imagecodecs.jpegxl_encode(a, lossless=True, photometric='rgb'))
    assert image.pages == 3 and np.array_equal(image.valeurs, a[0])


def test_e20_2_gif_palette_transparence_et_gris(tmp_path):
    a = np.arange(48 * 60).reshape(48, 60).astype(np.uint8)
    im = Image.fromarray(a, 'P')
    palette = np.random.default_rng(1).integers(0, 256, (256, 3)).astype(np.uint8)
    im.putpalette(palette.tobytes())
    image = charger(tmp_path, 'p.gif', pil(im, 'GIF', optimize=False))
    assert np.array_equal(image.valeurs, palette[a])
    transparent = charger(tmp_path, 't.gif', pil(im, 'GIF', transparency=7, optimize=False))
    assert np.array_equal(transparent.valeurs[..., 3], np.where(a == 7, 0, 255))


@pytest.mark.parametrize('nom, format_, options', [
    ('a.webp', 'WEBP', dict(lossless=True)), ('a.avif', 'AVIF', dict(quality=100))])
def test_e20_2_orientation_et_profil(tmp_path, nom, format_, options):
    a = np.zeros((32, 48, 3), np.uint8)
    a[:8, :16] = 255
    exif = Image.Exif()
    exif[274] = 6
    icc = fabrique.profil('adobe')
    image = charger(tmp_path, nom, pil(a, format_, exif=exif, icc_profile=icc, **options))
    assert (image.largeur, image.hauteur) == (32, 48) and image.orientation == 6
    assert image.profil.octets == icc and not image.approchee
    # quart de tour à droite : le coin haut gauche passe en haut à droite
    assert image.valeurs[2, 29, 0] > 250 and image.valeurs[2, 2, 0] < 5


@pytest.mark.parametrize('encoder, nom', [
    (lambda a, icc: imagecodecs.jpeg2k_encode(a, codecformat='jp2', level=0, reversible=True), 'a.jp2'),
    (lambda a, icc: imagecodecs.jpegxl_encode(a, lossless=True), 'a.jxl')])
def test_e20_2_sans_profil_incorpore(tmp_path, encoder, nom):
    image = charger(tmp_path, nom, encoder(hasard(3), None))
    assert image.profil.nom.startswith('sRGB') and not image.approchee


@pytest.mark.parametrize('transfert, courbe', [(16, 'PQ'), (18, 'HLG')])
def test_e20_2_hdr_refuse(tmp_path, transfert, courbe):
    a = hasard(3, 1023, np.uint16)
    avif = imagecodecs.avif_encode(a, bitspersample=10, primaries=9, transfer=transfert, matrix=9)
    assert cause(tmp_path, 'a.avif', avif) == textes.HDR.format(courbe)
    jxl = imagecodecs.jpegxl_encode(a, bitspersample=10, photometric='rgb', transfer=transfert, primaries=9)
    assert cause(tmp_path, 'a.jxl', jxl) == textes.HDR.format(courbe)


def test_e20_2_reconnu_par_le_contenu_et_navigation(tmp_path):
    a = hasard(3)
    for k, ext in enumerate(dossier.EXTENSIONS_COURANTES + dossier.EXTENSIONS_ANCIENNES):
        (tmp_path / f'{k}{ext}').write_bytes(b'')
    assert len(dossier.lister(str(tmp_path / '0.webp'))) == len(
        dossier.EXTENSIONS_COURANTES + dossier.EXTENSIONS_ANCIENNES)
    image = charger(tmp_path, 'faux.jpg', pil(a, 'WEBP', lossless=True))
    assert np.array_equal(image.valeurs, a)


def test_e20_2_jpeg_xl_a_pertes_d_un_profil_large(tmp_path):
    """Sans les primaires demandées, libjxl rendrait ces pixels en sRGB linéaire sur 8 bits."""
    cjxl = shutil.which('cjxl')
    if not cjxl:
        pytest.skip('cjxl absent')
    y, x = np.mgrid[0:96, 0:128]
    a = np.dstack([x * 2, y * 2, x + y]).astype(np.uint8)
    Image.fromarray(a).save(tmp_path / 'a.png', icc_profile=fabrique.profil('adobe'))
    subprocess.run([cjxl, str(tmp_path / 'a.png'), str(tmp_path / 'a.jxl'), '-d', '0.5'], check=True,
                   capture_output=True)
    image = fichier.charger(tmp_path / 'a.jxl')
    assert image.bits == 16 and not image.approchee and '202' in image.profil.nom


# E20.4
@pytest.mark.parametrize('c, options', [(1, {}), (3, {}), (4, {}), (3, dict(compression='tga_rle')),
                                        (3, dict(orientation=1)), (3, dict(orientation=-1))])
def test_e20_4_tga(tmp_path, c, options):
    a = hasard(c)
    image = charger(tmp_path, 'a.tga', pil(a, 'TGA', **options))
    assert np.array_equal(image.valeurs, plan(a)) and image.format == 'TGA'


def test_e20_4_tga_quatrieme_octet_non_declare(tmp_path):
    a = hasard(3)
    entete = struct.pack('<BBBHHBHHHHBB', 0, 0, 2, 0, 0, 0, 0, 0, 60, 48, 32, 0x20)
    octets = entete + np.dstack([a[..., ::-1], np.zeros((48, 60), np.uint8)]).tobytes()
    assert np.array_equal(charger(tmp_path, 'a.tga', octets).valeurs, a)


def test_e20_4_tga_droite_a_gauche(tmp_path):
    a = hasard(3)
    entete = struct.pack('<BBBHHBHHHHBB', 0, 0, 2, 0, 0, 0, 0, 0, 60, 48, 24, 0x30)
    assert np.array_equal(charger(tmp_path, 'a.tga', entete + a[:, ::-1, ::-1].tobytes()).valeurs, a)


@pytest.mark.parametrize('c', [1, 3])
def test_e20_4_pcx(tmp_path, c):
    a = hasard(c)
    image = charger(tmp_path, 'a.pcx', pil(a, 'PCX'))
    assert np.array_equal(image.valeurs, plan(a))


@pytest.mark.parametrize('genre, c, maxi', [
    (2, 1, 255), (3, 3, 255), (5, 1, 255), (6, 3, 255), (2, 1, 65535), (3, 3, 65535), (5, 1, 65535),
    (6, 3, 65535), (5, 1, 1023), (6, 3, 4095), (6, 3, 15)])
def test_e20_4_pgm_ppm(tmp_path, genre, c, maxi):
    a = hasard(c, maxi, np.uint16 if maxi > 255 else np.uint8)
    tete = f'P{genre}\n# essai\n60 48\n{maxi}\n'.encode()
    corps = (' '.join(map(str, a.ravel())) + '\n').encode() if genre < 4 else a.astype(
        '>u2' if maxi > 255 else 'u1').tobytes()
    image = charger(tmp_path, 'a.ppm', tete + corps)
    assert image.bits == maxi.bit_length() and np.array_equal(lus(image), plan(a))
    assert image.valeur(3, 2) == plan(a)[2, 3].tolist()


@pytest.mark.parametrize('genre', [1, 4])
@pytest.mark.parametrize('blancs', [True, False])
def test_e20_4_pbm(tmp_path, genre, blancs):
    noir = hasard(1, 1)    # 1 : noir
    if genre == 1:
        corps = (' ' if blancs else '').join(map(str, noir.ravel())).encode() + b'\n'
    else:
        corps = np.packbits(noir, axis=1).tobytes()
    image = charger(tmp_path, 'a.pbm', f'P{genre}\n60 48\n'.encode() + corps)
    assert image.bits == 1 and np.array_equal(lus(image)[..., 0], 1 - noir)
    assert np.array_equal(image.valeurs[..., 0], (1 - noir) * 255)


def test_e20_4_maximum_quelconque(tmp_path):
    a = hasard(1, 100)
    image = charger(tmp_path, 'a.pgm', b'P5 60 48 100\n' + a.tobytes())
    assert image.valeur(5, 4) == [a[4, 5]]
    assert np.array_equal(image.valeurs[..., 0], np.floor(a / 100 * 255 + .5))
    assert image.origine.mention == textes.ETALE.format(0, 100)


def test_e20_3_ico_la_plus_grande(tmp_path):
    grande = hasard(4, forme=(64, 64))
    grande[..., 3] = 255
    octets = pil(grande, 'ICO', sizes=[(16, 16), (64, 64), (32, 32)])
    image = charger(tmp_path, 'a.ico', octets)
    assert (image.largeur, image.hauteur, image.pages) == (64, 64, 3)
    assert np.array_equal(image.valeurs, grande)


def test_e20_4_ico_en_bmp(tmp_path):
    a = hasard(4, forme=(32, 32))
    a[..., 3] = 255
    image = charger(tmp_path, 'a.ico', pil(a, 'ICO', sizes=[(32, 32)], bitmap_format='bmp'))
    assert np.array_equal(image.valeurs, a)


# E20.8
def _exemples():
    a = hasard(3, forme=(120, 160))
    yield 'a.webp', pil(a, 'WEBP', lossless=True)
    yield 'p.webp', pil(a, 'WEBP')
    yield 'a.avif', imagecodecs.avif_encode(a)
    yield 'a.jxl', imagecodecs.jpegxl_encode(a)
    yield 's.jxl', imagecodecs.jpegxl_encode(a, lossless=True, usecontainer=True)
    yield 'a.jp2', imagecodecs.jpeg2k_encode(a, codecformat='jp2')
    yield 'a.j2k', imagecodecs.jpeg2k_encode(a, codecformat='j2k')
    yield 'a.gif', pil(a, 'GIF')
    yield 'a.tga', pil(a, 'TGA')
    yield 'r.tga', pil(a, 'TGA', compression='tga_rle')
    yield 'a.pcx', pil(a, 'PCX')
    yield 'g.pcx', pil(a[..., 0], 'PCX')
    yield 'a.ppm', pil(a, 'PPM')
    yield 't.pgm', b'P2 160 120 255\n' + ' '.join(map(str, a[..., 0].ravel())).encode() + b'\n'
    yield 'a.ico', pil(a, 'ICO')


@pytest.mark.parametrize('nom, octets', list(_exemples()), ids=lambda v: v if isinstance(v, str) else '')
def test_e20_8_tronque_ou_abime(tmp_path, nom, octets):
    entiere = charger(tmp_path, nom, octets).valeurs.copy()
    n = len(octets)
    for reste in (n - 2, n - n // 10, n * 2 // 3, n // 3, 40, 13, 4):
        try:
            image = charger(tmp_path, nom, octets[:reste])
        except erreurs.Illisible:
            continue
        # ce qui s'ouvre encore doit être l'image entière (seule une fin sans pixels manquait)
        assert np.array_equal(image.valeurs, entiere), (nom, reste, n)
    abime = bytearray(octets)
    abime[n // 4:n // 2] = bytes(n // 2 - n // 4)
    try:
        charger(tmp_path, nom, abime)    # un message ou une image, jamais un arrêt
    except erreurs.Illisible:
        pass


def test_e20_8_dimensions_demesurees(tmp_path):
    grand = 60000
    for nom, octets in (('a.ppm', f'P6 {grand} {grand} 65535\n'.encode()),
                        ('a.gif', b'GIF89a' + struct.pack('<HHBBB', grand, grand, 0, 0, 0) + b';'),
                        ('a.tga', struct.pack('<BBBHHBHHHHBB', 0, 0, 2, 0, 0, 0, 0, 0, grand, grand, 24, 0)
                         + b'\0' * 99 + b'TRUEVISION-XFILE.\0'),
                        ('a.j2k', b'\xff\x4f\xff\x51' + struct.pack('>HHIIIIIIIIH', 47, 0, grand * 4, grand * 4, 0,
                                                                    0, grand, grand, 0, 0, 3) + b'\x07\1\1' * 3)):
        message = cause(tmp_path, nom, octets)
        assert message.startswith(('Image de', 'Fichier défectueux')), (nom, message)


def test_e20_8_avif_non_gere_non_dit_defectueux(tmp_path):
    octets = struct.pack('>I4s4sI4s', 20, b'ftyp', b'avif', 0, b'avif') + struct.pack('>I4s', 8, b'free')
    assert cause(tmp_path, 'a.avif', octets) == textes.FORMAT
