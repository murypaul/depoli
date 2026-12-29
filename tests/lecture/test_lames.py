"""E21.5 : SVS et NDPI par zones, avec les niveaux du fichier. Lames fabriquées : voir ce qui n'est pas prouvé."""
import io
import struct

import numpy as np
import pytest
import tifffile
from fabrique import lisse
from PIL import Image

from depoli import copie, textes
from depoli.lecture import erreurs, fichier, zones

L, H = 4608, 1024


def svs(chemin, a, compression='zlib'):
    """Comme Aperio : pleine définition tuilée, vignette en bandes, niveau au quart tuilé, étiquette."""
    options = dict(photometric='rgb', compression=compression, metadata=None)
    with tifffile.TiffWriter(chemin) as t:
        t.write(a, tile=(256, 256), description='Aperio Image Library v12.0\n4608x1024', **options)
        t.write(a[::8, ::8], rowsperstrip=16, **options)
        t.write(a[::4, ::4], tile=(256, 256), description='Aperio quart', **options)
        t.write(a[:64, :64] // 2, subfiletype=1, **options)


def attendre(image, x0, y0, x1, y1):
    valeurs = image.zone(x0, y0, x1, y1)
    for cle in image.a_lire():
        image.lire_segment(cle)
    return image.zone(x0, y0, x1, y1) if valeurs is None else valeurs


def test_e21_5_svs_par_zones_et_niveaux(tmp_path):
    a = lisse(H, L, dtype=np.uint8)
    svs(tmp_path / 'a.svs', a)
    image = fichier.charger(tmp_path / 'a.svs')
    assert isinstance(image, zones.ImageZones)
    assert (image.largeur, image.hauteur, image.pages, image.format) == (L, H, 1, 'SVS')
    assert sorted(image.plans) == [0, 2]    # ni la vignette ni l'étiquette
    np.testing.assert_array_equal(image.fond, a[::4, ::4])
    np.testing.assert_array_equal(attendre(image, 1000, 500, 1100, 560), a[500:560, 1000:1100])
    assert image.empeche_copie() == ''


def test_e21_5_petite_lame_en_entier(tmp_path):
    a = lisse(600, 800, dtype=np.uint8)
    svs(tmp_path / 'p.svs', a)
    image = fichier.charger(tmp_path / 'p.svs')
    np.testing.assert_array_equal(image.valeurs, a)
    assert image.pages == 1 and not copie.empeche(image)


def test_e21_5_aperio_ycbcr_refuse(tmp_path):
    a = lisse(H, L, dtype=np.uint8)
    svs(tmp_path / 'a.svs', a)
    octets = bytearray((tmp_path / 'a.svs').read_bytes())
    with tifffile.TiffFile(tmp_path / 'a.svs') as tif:
        place = tif.pages.first.tags[259].valueoffset
    struct.pack_into('<H', octets, place, 33003)
    (tmp_path / 'b.svs').write_bytes(bytes(octets))
    with pytest.raises(erreurs.Illisible, match=textes.APERIO_YCBC):
        fichier.charger(tmp_path / 'b.svs')


def jpeg_a_reprises(a):
    """(JPEG à marqueurs de reprise, positions des intervalles comme les donne le NDPI)."""
    flux = io.BytesIO()
    Image.fromarray(a).save(flux, 'JPEG', quality=92, subsampling=0, restart_marker_blocks=48)
    octets = flux.getvalue()
    debut = octets.index(b'\xff\xda')
    debut += 2 + struct.unpack_from('>H', octets, debut + 2)[0]
    positions = [debut]
    for k in range(debut, len(octets) - 2):
        if octets[k] == 0xff and 0xd0 <= octets[k + 1] <= 0xd7:
            positions.append(k + 2)
    return octets, positions


def ndpi(chemin, niveaux):
    """Une page par niveau, JPEG en une bande, tags 65420 (NDPI), 65421 (grossissement), 65426 (McuStarts)."""
    corps = bytearray(b'II*\0' + bytes(8))
    precedent = 4    # place de la position du répertoire suivant
    for k, a in enumerate(niveaux):
        octets, positions = jpeg_a_reprises(a)
        bande = len(corps)
        corps += octets + bytes(len(octets) % 2)
        h, w, _ = a.shape
        entrees = [(256, 4, [w]), (257, 4, [h]), (258, 3, [8, 8, 8]), (259, 3, [7]), (262, 3, [6]),
                   (271, 2, b'Hamamatsu\0'), (273, 4, [bande]), (277, 3, [3]), (278, 4, [h]), (279, 4, [len(octets)]),
                   (65420, 4, [1]),
                   (65421, 11, [20.0 / 4 ** k]), (65426, 4, positions)]
        debut = len(corps)
        apres = debut + 2 + 12 * len(entrees) + 8 + 4 * len(entrees)    # suivant sur 8 octets, poids forts
        tete, suite = b'', b''
        for code, genre, v in entrees:
            format_ = {3: 'H', 4: 'I', 11: 'f'}.get(genre)
            donnees = v if genre == 2 else struct.pack('<' + format_ * len(v), *v)
            if len(donnees) <= 4:
                valeur = donnees.ljust(4, b'\0')
            else:
                valeur = struct.pack('<I', apres + len(suite))
                suite += donnees + bytes(len(donnees) % 2)
            tete += struct.pack('<HHI', code, genre, len(v)) + valeur
        corps += struct.pack('<H', len(entrees)) + tete + bytes(8) + bytes(4 * len(entrees)) + suite
        struct.pack_into('<I', corps, precedent, debut)
        precedent = debut + 2 + 12 * len(entrees)
    chemin.write_bytes(bytes(corps))


def test_e21_5_ndpi_par_intervalles_de_reprise(tmp_path):
    a = lisse(H, L, dtype=np.uint8)
    reduit = a[::4, ::4]
    ndpi(tmp_path / 'a.ndpi', [a, reduit])
    image = fichier.charger(tmp_path / 'a.ndpi')
    assert isinstance(image, zones.ImageZones) and image.format == 'NDPI' and image.pages == 1
    assert image.plans[0].tuile and sorted(image.plans) == [0, 2]
    # second décodeur : Pillow sur le JPEG entier
    entier = [np.array(Image.open(io.BytesIO(jpeg_a_reprises(x)[0]))).astype(int) for x in (a, reduit)]
    lu = attendre(image, 1000, 500, 1400, 700).astype(int)
    assert np.abs(lu - entier[0][500:700, 1000:1400]).max() <= 2
    assert np.abs(image.fond.astype(int) - entier[1]).max() <= 2


@pytest.mark.parametrize('nom', ['svs', 'ndpi'])
def test_e21_5_tronque(tmp_path, nom):
    a = lisse(H, L, dtype=np.uint8)
    chemin = tmp_path / f'a.{nom}'
    svs(chemin, a) if nom == 'svs' else ndpi(chemin, [a, a[::4, ::4]])
    entier = chemin.read_bytes()
    for n in (8, 100, len(entier) // 3, len(entier) - 500):
        chemin.write_bytes(entier[:n])
        try:
            image = fichier.charger(chemin)
            if isinstance(image, zones.ImageZones):
                attendre(image, 0, 0, 64, 64)
        except (erreurs.Illisible, OSError, ValueError) as e:    # à la lecture d'une zone : le fil le signale
            assert str(e)
