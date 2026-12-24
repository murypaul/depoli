"""E18.13 : BMP. Fichiers composés ici octet par octet ; référence indépendante du décodeur."""
import struct

import fabrique
import numpy as np
import pytest
from PIL import Image

from depoli import copie, textes
from depoli.lecture import dossier, fichier, prise
from depoli.lecture.erreurs import Illisible


def bmp(chemin, rangees, bits, largeur, hauteur, entete=40, compression=0, palette=b'', masques=(), suite=b'',
        ppm=(0, 0), couleurs=0):
    """rangees : octets des pixels, dans l'ordre du fichier."""
    if entete == 12:
        tete = struct.pack('<IHHHH', 12, largeur, abs(hauteur), 1, bits)
    else:
        tete = struct.pack('<IiiHHIIiiII', entete, largeur, hauteur, 1, bits, compression, len(rangees), *ppm,
                           couleurs, 0)
        tete += struct.pack(f'<{len(masques)}I', *masques) + suite
        tete = tete.ljust(entete, b'\0')
    debut = 14 + len(tete) + len(palette)
    chemin.write_bytes(struct.pack('<2sIII', b'BM', debut + len(rangees), 0, debut) + tete + palette + rangees)
    return chemin


def lignes(a):
    """Rangées complétées à quatre octets, celle du bas d'abord."""
    a = a.reshape(len(a), -1)
    octets = a.view(np.uint8).reshape(len(a), -1)
    return np.pad(octets, ((0, 0), (0, -octets.shape[1] % 4)))[::-1].tobytes()


def etendre(v, bits):
    return np.floor(v * 255 / ((1 << bits) - 1) + .5).astype(np.uint8)


@pytest.mark.parametrize('largeur', [1, 2, 3, 4, 7, 32, 33])
@pytest.mark.parametrize('sens', [1, -1])
def test_e18_13_24_bits(tmp_path, largeur, sens):
    a = fabrique.hasard(5, largeur)
    octets = lignes(a[::sens, :, ::-1].copy())
    i = fichier.charger(bmp(tmp_path / 'a.bmp', octets, 24, largeur, 5 * sens, ppm=(3937, 7874)))
    assert np.array_equal(i.valeurs, a) and i.format == 'BMP' and i.compression == 'Aucune' and i.sans_profil
    assert i.resolution == pytest.approx((100, 200), abs=.01) and i.bits == 8


@pytest.mark.parametrize('bits', [1, 4, 8])
@pytest.mark.parametrize('entete', [12, 40, 124])
@pytest.mark.parametrize('largeur', [1, 5, 8, 31, 40])
def test_e18_13_palette(tmp_path, bits, entete, largeur):
    n = 1 << bits
    palette = fabrique.hasard(1, n, 3, graine=2)[0]
    indices = np.random.default_rng(1).integers(0, n, (6, largeur), np.uint8)
    motifs = ((indices[:, :, None] >> np.arange(bits)[::-1]) & 1).reshape(6, -1)
    octets = lignes(np.packbits(motifs, axis=1))
    table = b''.join(bytes(c[::-1]) + b'\0' * (entete != 12) for c in palette)
    i = fichier.charger(bmp(tmp_path / 'a.bmp', octets, bits, largeur, 6, entete, palette=table))
    assert np.array_equal(i.valeurs, palette[indices])


def test_e18_13_palette_courte_et_grise(tmp_path):
    """Deux gris déclarés sur 8 bits : un seul canal, et les indices restent lus sur 8 bits."""
    indices = np.random.default_rng(1).integers(0, 2, (6, 9), np.uint8)
    chemin = bmp(tmp_path / 'a.bmp', lignes(indices), 8, 9, 6, palette=b'\0\0\0\0\xff\xff\xff\0', couleurs=2)
    i = fichier.charger(chemin)
    assert np.array_equal(i.valeurs[:, :, 0], indices * 255) and i.valeurs.shape[2] == 1


@pytest.mark.parametrize('masques,largeurs', [((), (5, 5, 5)), ((0x7c00, 0x3e0, 0x1f), (5, 5, 5)),
                                              ((0xf800, 0x7e0, 0x1f), (5, 6, 5))])
def test_e18_13_16_bits(tmp_path, masques, largeurs):
    """Le maximum reste le maximum ; les valeurs montrées sont celles du fichier quand les canaux ont même largeur."""
    canaux = [np.random.default_rng(k).integers(0, 1 << n, (7, 33), np.uint16) for k, n in enumerate(largeurs)]
    canaux[0][0, 0] = 31
    mots = canaux[0] << (largeurs[1] + largeurs[2]) | canaux[1] << largeurs[2] | canaux[2]
    i = fichier.charger(bmp(tmp_path / 'a.bmp', lignes(mots), 16, 33, 7, masques=masques, compression=3 * bool(masques),
                            entete=40 if not masques else 56, suite=b'\0\0\0\0'))
    assert np.array_equal(i.valeurs, np.dstack([etendre(c, n) for c, n in zip(canaux, largeurs, strict=True)]))
    assert i.valeurs[0, 0, 0] == 255
    if len(set(largeurs)) == 1:
        assert i.bits == 5
        assert all(i.valeur(x, y) == [int(c[y, x]) for c in canaux] for x in range(33) for y in range(7))
    else:
        assert i.bits == 8


def test_e18_13_masques_apres_un_petit_en_tete(tmp_path):
    a = fabrique.hasard(4, 5)
    mots = a[:, :, 0].astype(np.uint32) | a[:, :, 1].astype(np.uint32) << 8 | a[:, :, 2].astype(np.uint32) << 16
    masques = struct.pack('<III', 0xff, 0xff00, 0xff0000)
    i = fichier.charger(bmp(tmp_path / 'a.bmp', lignes(mots), 32, 5, 4, compression=3, palette=masques))
    assert np.array_equal(i.valeurs, a)


def test_e18_13_alpha_seulement_declare(tmp_path):
    a = fabrique.hasard(4, 5, 4)
    octets = lignes(a[:, :, [2, 1, 0, 3]].copy())
    simple = fichier.charger(bmp(tmp_path / 'a.bmp', octets, 32, 5, 4))
    assert np.array_equal(simple.valeurs, a[:, :, :3])    # quatrième octet réservé, pas un alpha
    masques = 0xff0000, 0xff00, 0xff, 0xff000000
    declare = fichier.charger(bmp(tmp_path / 'b.bmp', octets, 32, 5, 4, 108, 3, masques=masques))
    assert np.array_equal(declare.valeurs, a) and not declare.premul
    a[:, :, 3] = 0
    octets = lignes(a[:, :, [2, 1, 0, 3]].copy())
    vide = fichier.charger(bmp(tmp_path / 'c.bmp', octets, 32, 5, 4, 108, 3, masques=masques))
    assert np.array_equal(vide.valeurs, a[:, :, :3])


def test_e18_13_10_bits(tmp_path):
    canaux = [np.random.default_rng(k).integers(0, 1024, (4, 6), np.uint32) for k in range(3)]
    mots = canaux[0] << 20 | canaux[1] << 10 | canaux[2]
    i = fichier.charger(bmp(tmp_path / 'a.bmp', lignes(mots), 32, 6, 4, 56, 3,
                            masques=(1023 << 20, 1023 << 10, 1023, 0)))
    assert i.valeurs.dtype == np.uint16 and i.bits == 10
    assert all(i.valeur(x, y) == [int(c[y, x]) for c in canaux] for x in range(6) for y in range(4))


GRIS = b''.join(bytes((v, v, v, 0)) for v in range(256))
SEIZE = b''.join(bytes((v * 17, v * 17, v * 17, 0)) for v in range(16))


def test_e18_13_rle8(tmp_path):
    code = bytes([3, 7, 0, 3, 10, 11, 12, 0, 0, 0,    # 7 7 7 10 11 12 (et un octet de bourrage), fin de ligne
                  0, 2, 2, 0, 4, 9, 0, 1])            # saut de 2 pixels, 9 9 9 9, fin de l'image
    i = fichier.charger(bmp(tmp_path / 'a.bmp', code, 8, 6, 2, compression=1, palette=GRIS))
    assert i.valeurs[:, :, 0].tolist() == [[0, 0, 9, 9, 9, 9], [7, 7, 7, 10, 11, 12]] and i.compression == 'RLE'


def test_e18_13_rle4(tmp_path):
    code = bytes([5, 0x12, 0, 0, 0, 5, 0x34, 0x56, 0x70, 0, 0, 1])
    i = fichier.charger(bmp(tmp_path / 'a.bmp', code, 4, 5, 2, compression=2, palette=SEIZE))
    assert (i.valeurs[:, :, 0] // 17).tolist() == [[3, 4, 5, 6, 7], [1, 2, 1, 2, 1]]


@pytest.mark.parametrize('code,cause', [([3, 7], textes.TRONQUE), ([0, 9, 1], textes.TRONQUE), ([], textes.TRONQUE),
                                        ([200, 7, 0, 1], textes.DONNEES), ([0, 2, 0, 9, 1, 1], textes.DONNEES)])
def test_e18_13_rle_defectueux(tmp_path, code, cause):
    chemin = bmp(tmp_path / 'a.bmp', bytes(code), 8, 6, 2, compression=1, palette=GRIS)
    with pytest.raises(Illisible, match=cause):
        fichier.charger(chemin)


@pytest.mark.parametrize('garde', [15, 30, 54, 100, -1])
def test_e18_13_incomplet(tmp_path, garde):
    chemin = bmp(tmp_path / 'a.bmp', lignes(fabrique.hasard(20, 20)), 24, 20, 20)
    chemin.write_bytes(chemin.read_bytes()[:garde])
    with pytest.raises(Illisible, match=textes.TRONQUE):
        fichier.charger(chemin)


def test_e18_13_refus(tmp_path):
    octets = lignes(fabrique.hasard(4, 4, 4))
    for nom, options in (('bits', {'bits': 7}), ('jpeg', {'bits': 24, 'compression': 4}),
                         ('entete', {'bits': 24, 'entete': 200}),
                         ('troue', {'bits': 32, 'compression': 3, 'entete': 56, 'masques': (5, 0xff00, 0xff0000, 0)}),
                         ('vide', {'bits': 32, 'compression': 3, 'entete': 56, 'masques': (0, 0, 0, 0)})):
        bits = options.pop('bits')
        with pytest.raises(Illisible, match=textes.FORMAT):
            fichier.charger(bmp(tmp_path / f'{nom}.bmp', octets, bits, 4, 4, **options))


@pytest.mark.parametrize('masques', [(0xff0000, 0x3e0, 0x1f, 0), (0x7c00, 0x3e0, 0x1f, 0x80000000)])
def test_e18_13_masques_hors_du_mot(tmp_path, masques):
    with pytest.raises(Illisible, match=textes.FORMAT):
        fichier.charger(bmp(tmp_path / 'a.bmp', bytes(32), 16, 4, 4, 56, 3, masques=masques))


def test_e18_13_en_tete_long_tronque(tmp_path):
    chemin = bmp(tmp_path / 'a.bmp', bytes(16), 8, 4, 4, 124)
    chemin.write_bytes(chemin.read_bytes()[:90])
    with pytest.raises(Illisible, match=textes.TRONQUE):
        fichier.charger(chemin)


@pytest.mark.parametrize('mode', ['1', 'L', 'P', 'RGB'])
def test_e18_13_ecrit_par_pillow(tmp_path, mode):
    image = Image.fromarray(fabrique.hasard(31, 45)).convert(mode)
    image.save(tmp_path / 'a.bmp', dpi=(300, 300))
    i = fichier.charger(tmp_path / 'a.bmp')
    attendu = np.array(image.convert('L' if mode in '1L' else 'RGB'))
    assert np.array_equal(i.valeurs.squeeze(), attendu) and i.resolution == pytest.approx((300, 300), abs=.02)


def test_e18_13_profil_declare(tmp_path):
    octets, profil = lignes(fabrique.hasard(4, 4)), fabrique.profil('adobe')
    suite = b'\0' * 16 + struct.pack('<I', 0x73524742)
    i = fichier.charger(bmp(tmp_path / 'a.bmp', octets, 24, 4, 4, 124, suite=suite))
    assert not i.sans_profil
    suite = (b'\0' * 16 + struct.pack('<I', 0x4d424544) + b'\0' * 48
             + struct.pack('<III', 4, 124 + len(octets), len(profil)))
    chemin = bmp(tmp_path / 'b.bmp', octets, 24, 4, 4, 124, suite=suite)
    chemin.write_bytes(chemin.read_bytes() + profil)
    assert fichier.charger(chemin).profil.octets == profil


def test_e18_13_dossier_infos_et_copie(tmp_path):
    a = fabrique.hasard(20, 30)
    chemin = bmp(tmp_path / 'a.bmp', lignes(a[:, :, ::-1].copy()), 24, 30, 20)
    avant = chemin.read_bytes()
    assert dossier.lister(chemin) == [str(chemin)] and prise.lire(str(chemin)) == []
    sortie = copie.enregistrer(fichier.charger(chemin), tmp_path / 'c.tif')
    assert np.array_equal(fichier.charger(sortie).valeurs, a) and chemin.read_bytes() == avant
