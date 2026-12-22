"""E1.14 à E1.16 : rendu contre la référence flottante."""
import struct
from pathlib import Path

import fabrique
import numpy as np
import pytest
import reference

from depoli import couleur, lecture, rendu

ESPACES = ['srgb', 'adobe', 'rec2020']
UN = [1, 0, 0, 0, 1, 0]


def _sortie(image, ecran, a=UN, taille=None, fond=119):
    largeur, hauteur = taille or (image.largeur, image.hauteur)
    t = rendu.rendre(image, ecran, a, largeur, hauteur, fond)
    return np.dstack([t >> 16, t >> 8, t]).astype(np.uint8).astype(int)


def _couleurs(maxi, dtype):
    """300 000 couleurs, dont 100 000 dans les ombres, plus une rampe grise."""
    g = np.random.default_rng(1)
    rampe = np.repeat(np.linspace(0, maxi, 4096).astype(dtype)[:, None], 3, 1)
    lot = np.concatenate([g.integers(0, maxi, (200_000, 3), dtype, True),
                          g.integers(0, maxi // 20, (100_000, 3), dtype, True), rampe])
    return lot[:len(lot) // 512 * 512].reshape(-1, 512, 3)


@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
@pytest.mark.parametrize('espace', ESPACES)
def test_e1_15_ecart_a_la_reference(ecrire, espace, dtype):
    maxi = np.iinfo(dtype).max
    a = _couleurs(maxi, dtype)
    image = lecture.charger(ecrire('c.tif', a, icc_=fabrique.profil(espace)))
    ecran = rendu.Ecran(fabrique.profil('ecran'))
    assert not (image.approchee or image.sans_profil or ecran.approchee or ecran.sans_profil)
    ecart = np.abs(_sortie(image, ecran) - reference.rendu(a, espace, 'ecran', maxi))
    assert ecart.max() <= 2


@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
@pytest.mark.parametrize('espace', ESPACES)
def test_e1_15_vue_reduite(ecrire, espace, dtype):
    """Le chemin de la pyramide : aplats réduits de moitié et au quart."""
    maxi = np.iinfo(dtype).max
    teintes = _couleurs(maxi, dtype).reshape(-1, 3)[::-1][:150 * 200 * 2:2].reshape(150, 200, 3)
    a = teintes.repeat(8, 0).repeat(8, 1)
    image = lecture.charger(ecrire('c.tif', a, icc_=fabrique.profil(espace)))
    ecran = rendu.Ecran(fabrique.profil('ecran'))
    for pas in (2, 4, 8):
        grille = (teintes.repeat(8 // pas, 0).repeat(8 // pas, 1) if pas < 8 else teintes)
        sortie = _sortie(image, ecran, [pas, 0, 0, 0, pas, 0], (1600 // pas, 1200 // pas))
        assert rendu.niveau(image, [pas, 0, 0, 0, pas, 0])[0] >= 1
        assert np.abs(sortie - reference.rendu(grille, espace, 'ecran', maxi)).max() <= 2


@pytest.mark.parametrize('espace', ESPACES)
def test_e1_15_courbe_en_table(ecrire, espace):
    """Profil d'écran à courbes en table (curv de 1024 points)."""
    table = ('curv', [round(65535 * (i / 1023) ** 2.2) for i in range(1024)])
    octets = fabrique.icc('table', reference.matrice('ecran'), table)
    a = _couleurs(65535, np.uint16)
    image = lecture.charger(ecrire('c.tif', a, icc_=fabrique.profil(espace)))
    ecart = np.abs(_sortie(image, rendu.Ecran(octets)) - reference.rendu(a, espace, 'ecran', 65535))
    assert ecart.max() <= 2


@pytest.mark.parametrize('nom, espace', [('sRGB', 'srgb'), ('AdobeRGB1998', 'adobe'), ('Rec709', None)])
def test_e1_15_profils_du_systeme(ecrire, nom, espace):
    chemin = Path(f'/usr/share/color/icc/colord/{nom}.icc')
    if not chemin.exists():
        pytest.skip('colord absent')
    profil = couleur.lire_profil(chemin.read_bytes())
    assert profil.exact
    if espace:
        a = _couleurs(65535, np.uint16)
        octets = chemin.read_bytes()
        image = lecture.charger(ecrire('c.tif', a, icc_=octets))
        # la référence reprend les primaires écrites dans le fichier, lues ici sans le code testé
        lin = reference.lineaire(a.astype(float), espace, 65535)
        v = lin @ (np.linalg.inv(reference.matrice('ecran')) @ _primaires(octets)).T
        attendu = np.rint(np.clip(v, 0, 1) ** (1 / 2.2) * 255)
        assert np.abs(_sortie(image, rendu.Ecran(fabrique.profil('ecran'))) - attendu).max() <= 2


def _primaires(octets):
    colonnes = {}
    for k in range(struct.unpack_from('>I', octets, 128)[0]):
        nom, debut, _ = struct.unpack_from('>4sII', octets, 132 + 12 * k)
        colonnes[nom] = np.array(struct.unpack_from('>3i', octets, debut + 8)) / 65536
    return np.column_stack([colonnes[n] for n in (b'rXYZ', b'gXYZ', b'bXYZ')])


def test_e1_15_le_profil_d_ecran_change_la_sortie(ecrire):
    a = fabrique.hasard(20, 20)
    image = lecture.charger(ecrire('c.tif', a, icc_=fabrique.profil('srgb')))
    echange = fabrique.icc('echange', reference.matrice('srgb')[:, [1, 0, 2]], reference.SRGB_PARA)
    assert np.abs(_sortie(image, rendu.Ecran(echange)) - a[:, :, [1, 0, 2]]).max() <= 2
    assert np.array_equal(_sortie(image, rendu.Ecran(fabrique.profil('srgb'))), a)


def test_e1_15_gris(ecrire):
    a = np.arange(65536, dtype=np.uint16).reshape(256, 256)
    octets = fabrique.icc('gris 1,8', courbe=('curv', 1.8), gris=True)
    image = lecture.charger(ecrire('g.tif', a, icc_=octets))
    assert not image.approchee
    # gamma u8Fixed8 : 461/256
    attendu = np.rint((((a / 65535) ** (461 / 256)) ** (1 / 2.2)) * 255)
    sortie = _sortie(image, rendu.Ecran(fabrique.profil('ecran')))
    assert np.abs(sortie - attendu[:, :, None]).max() <= 2


@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
def test_e1_14_damier_a_50_pour_cent(ecrire, dtype):
    maxi = np.iinfo(dtype).max
    image = lecture.charger(ecrire('d.tif', fabrique.damier(1200, 1600, maxi, dtype)))
    ecran = rendu.Ecran()
    assert np.abs(_sortie(image, ecran, [2, 0, 0, 0, 2, 0], (800, 600)) - 188).max() <= 1
    # entre deux niveaux et depuis les niveaux suivants
    for pas in (1.999, 2.5, 4, 7.3):
        sortie = _sortie(image, ecran, [pas, 0, 0, 0, pas, 0], (int(1600 / pas), int(1200 / pas)))
        if pas >= 2:
            assert np.abs(sortie - 188).max() <= 1, pas


@pytest.mark.parametrize('zoom', [1.25, 3, 8.5])
def test_e1_14_plus_proche_voisin(ecrire, zoom):
    a = fabrique.hasard(40, 50)
    image = lecture.charger(ecrire('h.tif', a))
    L, H = int(50 * zoom), int(40 * zoom)
    sortie = _sortie(image, rendu.Ecran(), [1 / zoom, 0, 0, 0, 1 / zoom, 0], (L, H))
    i = ((np.arange(L) + .5) / zoom).astype(int)
    j = ((np.arange(H) + .5) / zoom).astype(int)
    assert np.array_equal(sortie, a[j][:, i])


def test_e1_14_moyenne_de_surface(ecrire):
    a = fabrique.hasard(90, 120)
    image = lecture.charger(ecrire('h.tif', a))
    sortie = _sortie(image, rendu.Ecran(), [1.5, 0, 0, 0, 1.5, 0], (80, 60))
    lin = reference.lineaire(a.astype(float), 'srgb', 255)
    poids = np.zeros((80, 120))
    for k in range(80):
        for i in range(120):
            poids[k, i] = max(0, min(i + 1, 1.5 * (k + 1)) - max(i, 1.5 * k)) / 1.5
    v = np.einsum('li,yic->ylc', poids, np.einsum('kj,jxc->kxc', poids[:60, :90], lin))
    assert np.abs(sortie - np.rint(reference.ESPACES['srgb']['courbe'][1](v) * 255)).max() <= 1


def test_e1_03_alpha_compose_sur_le_fond(ecrire):
    a = np.zeros((600, 600, 4), np.uint8)
    a[:, :300] = (255, 0, 0, 255)
    a[:, 300:] = (0, 255, 0, 0)
    image = lecture.charger(ecrire('a.tif', a))
    for pas, taille in ((1, (600, 600)), (2, (300, 300))):
        s = _sortie(image, rendu.Ecran(), [pas, 0, 0, 0, pas, 0], taille)
        assert s[10, 10].tolist() == [255, 0, 0] and s[10, -10].tolist() == [119, 119, 119]


def test_e1_16_mentions(ecrire):
    a = fabrique.hasard(8, 8)
    assert lecture.charger(ecrire('s.tif', a)).sans_profil
    for nom, options in (('t.tif', dict(icc_=fabrique.icc('t', reference.matrice('srgb'), table=True))),
                         ('i.tif', dict(icc_=b'pas un profil'))):
        image = lecture.charger(ecrire(nom, a, **options))
        assert image.approchee and not image.sans_profil
        assert np.array_equal(image.valeurs, a)
    assert rendu.Ecran(None).sans_profil
    assert rendu.Ecran(b'x' * 200).approchee
    assert rendu.Ecran(fabrique.icc('t', reference.matrice('ecran'), reference.SRGB_PARA, table=True)).approchee


@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
def test_e1_16_fichier_a_tables_converti(ecrire, dtype):
    """Profil à tables : passe par lcms, les valeurs lues restent celles du fichier."""
    maxi = np.iinfo(dtype).max
    a = fabrique.hasard(64, 64, 3, dtype)
    octets = fabrique.icc_tables('tables', reference.matrice('srgb')[:, [1, 0, 2]])
    image = lecture.charger(ecrire('t.tif', a, icc_=octets))
    assert image.approchee and np.array_equal(image.valeurs, a)
    codes = np.rint(a / maxi * 255)
    assert np.abs(_sortie(image, rendu.Ecran()) - codes[:, :, [1, 0, 2]]).max() <= 6


def test_e1_16_ecran_a_tables(ecrire):
    a = np.full((8, 8, 3), (200, 100, 50), np.uint8)
    image = lecture.charger(ecrire('c.tif', a, icc_=fabrique.profil('srgb')))
    ecran = rendu.Ecran(fabrique.icc_tables('ecran tables', reference.matrice('srgb')[:, [1, 0, 2]]))
    assert ecran.approchee
    assert np.abs(_sortie(image, ecran) - a[:, :, [1, 0, 2]]).max() <= 4


def test_e1_16_gris_a_tables_du_systeme(ecrire):
    chemin = Path('/usr/share/color/icc/Gray-CIE_L.icc')
    if not chemin.exists():
        pytest.skip('profil absent')
    a = np.repeat(np.arange(256, dtype=np.uint8)[None], 4, 0)
    image = lecture.charger(ecrire('g.tif', a, icc_=chemin.read_bytes()))
    assert image.approchee
    sortie = _sortie(image, rendu.Ecran())[0, :, 0]
    # le code est la clarté L* : 0 reste noir, 255 blanc, 128 donne environ 119 en sRGB
    assert sortie[0] <= 2 and sortie[255] >= 253 and abs(sortie[128] - 119) <= 3 and np.all(np.diff(sortie) >= 0)
