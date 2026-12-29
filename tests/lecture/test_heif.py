"""HEIC et HEIF (E13.1) : valeurs, profondeur, orientation, profils, image principale, refus, copie."""
import struct
import threading

import fabrique
import numpy as np
import pillow_heif
import pytest
import tifffile
from conftest import empreinte
from PIL import Image

from depoli import copie, couleur, rendu, systeme, textes
from depoli.interface.infos import lignes
from depoli.lecture import dossier, fichier
from depoli.lecture.erreurs import Annule, Illisible

SANS_PERTE = dict(quality=-1, chroma=444, matrix_coefficients=0)


def heif(chemin, a, profondeur=8, mode=None, **options):
    """a : (h, w) ou (h, w, c), codes dans la profondeur voulue."""
    canaux = 1 if a.ndim == 2 else a.shape[2]
    mode = mode or {1: 'L', 2: 'LA', 3: 'RGB', 4: 'RGBA'}[canaux]
    if profondeur > 8:
        a, mode = a.astype(np.uint16) << (16 - profondeur), f'{mode};16'
    image = pillow_heif.from_bytes(mode, (a.shape[1], a.shape[0]), np.ascontiguousarray(a).tobytes())
    pillow_heif.options.SAVE_HDR_TO_12_BIT = profondeur == 12
    try:
        image.save(chemin, **(dict(quality=-1) if canaux < 3 else SANS_PERTE) | options)
    finally:
        pillow_heif.options.SAVE_HDR_TO_12_BIT = False
    return chemin


def motif(h=32, w=48):
    """Sans symétrie : chaque orientation donne une image différente."""
    a = np.full((h, w, 3), 40, np.uint8)
    a[:8, :16] = 250, 0, 0
    a[:16, -8:] = 0, 250, 0
    a[-4:, :24] = 0, 0, 250
    return a


@pytest.mark.parametrize('suffixe', ['heic', 'HEIF'])
def test_e13_01_8_bits(tmp_path, suffixe):
    a = fabrique.hasard(40, 60)
    chemin = heif(tmp_path / f'a.{suffixe}', a)
    avant = empreinte(chemin)
    image = fichier.charger(chemin)
    assert image.bits == 8 and image.valeurs.dtype == np.uint8 and np.array_equal(image.valeurs, a)
    assert (image.format, image.compression, image.pages) == ('HEIF', 'HEVC', 1)
    assert not image.sans_profil and not image.approchee and image.profil.nom == 'sRGB'
    assert empreinte(chemin) == avant and str(chemin) in dossier.lister(chemin)


@pytest.mark.parametrize('profondeur', [10, 12])
def test_e13_01_10_et_12_bits(tmp_path, profondeur):
    maxi = (1 << profondeur) - 1
    a = fabrique.hasard(40, 60, 3, np.uint16) >> (16 - profondeur)
    a[0, 0] = maxi
    chemin = heif(tmp_path / 'a.heic', a, profondeur)
    image = fichier.charger(chemin)
    assert image.bits == profondeur and image.valeurs.dtype == np.uint16
    assert image.valeurs.max() == 65535    # le blanc du fichier reste le blanc
    for i, j in ((0, 0), (7, 3), (59, 39)):
        assert image.valeur(i, j) == a[j, i].tolist()
    # sans perte : la copie (16 bits) rend les codes du fichier
    sortie = tifffile.imread(copie.enregistrer(image, tmp_path / 'c.tif'))
    assert sortie.dtype == np.uint16 and np.array_equal(sortie >> (16 - profondeur), a)


def test_e13_01_gris_et_alpha(tmp_path):
    a = fabrique.hasard(40, 60, 1)[:, :, 0]
    image = fichier.charger(heif(tmp_path / 'g.heic', a))
    assert image.valeurs.shape == (40, 60, 1) and np.array_equal(image.valeurs[:, :, 0], a)
    assert not image.approchee
    a = fabrique.hasard(40, 60, 4)
    image = fichier.charger(heif(tmp_path / 'a.heic', a))
    assert np.array_equal(image.valeurs, a) and not image.premul
    image = fichier.charger(heif(tmp_path / 'p.heic', a, mode='RGBa'))
    assert np.array_equal(image.valeurs, a) and image.premul
    assert tifffile.TiffFile(copie.enregistrer(image, tmp_path / 'p.tif')).pages.first.extrasamples == (1,)


def _attendu(a, orientation):
    return {1: a, 2: a[:, ::-1], 3: a[::-1, ::-1], 4: a[::-1], 5: a.swapaxes(0, 1), 6: np.rot90(a, -1),
            7: np.rot90(a, 2).swapaxes(0, 1), 8: np.rot90(a)}[orientation]


@pytest.mark.parametrize('orientation', range(1, 9))
def test_e13_01_orientation_une_seule_fois(tmp_path, orientation):
    """L'encodeur écrit irot et imir, et garde l'orientation dans l'EXIF : les deux redisent la même chose."""
    exif = Image.Exif()
    exif[274] = orientation
    chemin = heif(tmp_path / 'o.heic', motif(), exif=exif.tobytes())
    lu = pillow_heif.open_heif(chemin)
    relu = Image.Exif()
    relu.load(lu.info['exif'])
    assert relu.get(274) == orientation
    image = fichier.charger(chemin)
    assert np.array_equal(image.valeurs, _attendu(motif(), orientation)) and image.orientation == 1


def test_e13_01_exif_seul_non_applique(tmp_path):
    """Sans irot ni imir, l'orientation de l'EXIF est informative (norme HEIF) : les pixels sont debout."""
    exif = Image.Exif()
    exif[274] = 1
    chemin = heif(tmp_path / 'e.heic', motif(), exif=exif.tobytes())
    octets = chemin.read_bytes()
    entree = struct.pack('>HHIH', 274, 3, 1, 1)
    assert octets.count(entree) == 1
    chemin.write_bytes(octets.replace(entree, struct.pack('>HHIH', 274, 3, 1, 6)))
    assert np.array_equal(fichier.charger(chemin).valeurs, motif())


def test_e13_01_profils(tmp_path):
    a = fabrique.hasard(40, 60)
    adobe = fabrique.profil('adobe')
    image = fichier.charger(heif(tmp_path / 'i.heic', a, icc_profile=adobe))
    assert image.profil.nom == 'adobe' and image.profil.octets == adobe and not image.approchee

    def nclx(nom, primaires, transfert):
        return fichier.charger(heif(tmp_path / nom, a, color_primaries=primaires,
                                    transfer_characteristics=transfert, matrix_coefficients=0))

    p3 = nclx('p3.heic', 12, 13)
    assert p3.profil.nom == 'Display P3' and not p3.approchee and not p3.sans_profil
    relu = couleur.lire_profil(p3.profil.octets)    # l'ICC fabriqué pour la copie dit la même chose
    assert np.allclose(relu.matrice, p3.profil.matrice, atol=1e-4)
    x = np.linspace(0, 1, 64)
    assert np.allclose(relu.courbes[0](x), couleur.SRGB.courbes[0](x), atol=1e-4)
    with tifffile.TiffFile(copie.enregistrer(p3, tmp_path / 'p3.tif')) as t:
        assert t.pages.first.tags.valueof(34675) == p3.profil.octets
    with pytest.raises(Illisible, match='PQ'):    # E21.6 : refusée, et non plus « approchée »
        nclx('pq.heic', 9, 16)
    rien = nclx('rien.heic', 2, 2)
    assert rien.sans_profil and not rien.approchee


def test_e13_01_image_principale_seule(tmp_path):
    petit, grand = motif(16, 24), motif(32, 48)
    images = pillow_heif.from_bytes('RGB', (24, 16), petit.tobytes())
    images.add_frombytes('RGB', (48, 32), grand.tobytes())
    images.save(tmp_path / 'm.heic', primary_index=1, thumbnails=[16], **SANS_PERTE)
    image = fichier.charger(tmp_path / 'm.heic')
    assert np.array_equal(image.valeurs, grand) and image.pages == 2


@pytest.mark.parametrize('contenu', ['tronque', 'entete', 'faux', 'autre'])
def test_e13_01_fichier_refuse(tmp_path, contenu):
    entier = heif(tmp_path / 'a.heic', fabrique.hasard(200, 300)).read_bytes()
    octets = {'tronque': entier[:len(entier) // 2], 'entete': entier[:40], 'faux': b'pas une image',
              'autre': b'\0\0\0\x18ftypisom' + bytes(12)}[contenu]
    chemin = tmp_path / 'b.heic'
    chemin.write_bytes(octets)
    with pytest.raises(Illisible) as e:
        fichier.charger(chemin)
    assert len(str(e.value)) < 60 and 'Error' not in str(e.value)


def test_e13_01_grille_tronquee(tmp_path):
    """En tuiles, comme les fichiers d'iPhone : la fin manquante ne doit pas sortir en tuiles vertes."""
    entier = heif(tmp_path / 'g.heic', fabrique.hasard(1024, 1024), tile_size=256).read_bytes()
    assert np.array_equal(fichier.charger(tmp_path / 'g.heic').valeurs, fabrique.hasard(1024, 1024))
    for part in (.999, .75):
        (tmp_path / 't.heic').write_bytes(entier[:int(len(entier) * part)])
        with pytest.raises(Illisible) as e:
            fichier.charger(tmp_path / 't.heic')
        assert textes.TRONQUE in str(e.value)


def test_e13_01_memoire_avant_decodage(tmp_path, monkeypatch):
    chemin = heif(tmp_path / 'a.heic', fabrique.hasard(200, 300))
    monkeypatch.setattr(systeme, 'memoire_disponible', lambda: 0)
    decodes = []
    monkeypatch.setattr(pillow_heif.HeifImage, 'load', lambda self: decodes.append(1))
    with pytest.raises(Illisible) as e:
        fichier.charger(chemin)
    assert str(e.value).startswith(textes.TROP_GRAND[:8]) and not decodes


def test_e13_01_annulation(tmp_path):
    chemin = heif(tmp_path / 'a.heic', fabrique.hasard(20, 30))
    annule = threading.Event()
    annule.set()
    with pytest.raises(Annule):
        fichier.charger(chemin, annule)


def test_e13_01_copie_et_infos(tmp_path):
    exif = Image.Exif()
    exif[271], exif[272], exif[282], exif[283], exif[296] = 'Marque', 'Modèle', 300.0, 300.0, 2
    exif[274] = 6
    adobe = fabrique.profil('adobe')
    chemin = heif(tmp_path / 'a.heic', motif(), exif=exif.tobytes(), icc_profile=adobe)
    image = fichier.charger(chemin)
    infos = dict(lignes(image, rendu.Ecran()))
    assert infos['Format'] == 'HEIF' and infos['Compression'] == 'HEVC' and infos['Profondeur'] == '8 bits par canal'
    assert infos['Profil du fichier'] == 'adobe (incorporé)' and infos['Résolution'] == '300 ppp'
    sortie = copie.enregistrer(image, tmp_path / 'c.tif')
    with tifffile.TiffFile(sortie) as t:
        page = t.pages.first
        assert np.array_equal(page.asarray(), np.rot90(motif(), -1))
        assert page.tags.valueof(274) == 1 and page.tags.valueof(34675) == adobe
        assert page.tags.valueof(271) == 'Marque'
