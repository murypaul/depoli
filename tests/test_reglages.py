"""E2.2 à E2.5 : tons. La référence (reference.chaine) est écrite à part, en virgule flottante."""
import itertools

import fabrique
import numpy as np
import pytest
import reference

from depoli import lecture, rendu

H, L = 120, 160


def _codes(dtype):
    """Couleurs au hasard, ombres profondes, hautes lumières près du blanc, rampe grise."""
    maxi = np.iinfo(dtype).max
    a = fabrique.hasard(H, L, 3, dtype)
    a[:30] //= 64
    a[30:60] = maxi - a[30:60] // 64
    a[60:70] = np.linspace(0, maxi // 100, L).astype(dtype)[:, None]
    return a


def _sortie(image, ecran, reglages, zoom=1, fond=119):
    k = 1 / zoom
    t = rendu.rendre(image, ecran, [k, 0, 0, 0, k, 0], round(image.largeur * zoom), round(image.hauteur * zoom),
                     fond, reglages)
    return np.dstack([t >> 16 & 255, t >> 8 & 255, t & 255]).astype(int)


REGLAGES = [dict(exposition=4.0), dict(exposition=-4.0), dict(exposition=1.3), dict(negatif=True),
            dict(gris=True), dict(contraste=100), dict(contraste=-100), dict(contraste=35),
            dict(negatif=True, exposition=4.0), dict(negatif=True, exposition=4.0, contraste=100),
            dict(gris=True, exposition=4.0, contraste=45), dict(negatif=True, gris=True, exposition=-1.7),
            dict(negatif=True, gris=True, exposition=4.0, contraste=-60)]


@pytest.mark.parametrize('source,ecran,dtype', [('srgb', 'srgb', np.uint8), ('adobe', 'ecran', np.uint16),
                                                ('rec2020', 'ecran', np.uint16), ('rec2020', 'srgb', np.uint16),
                                                ('srgb', 'ecran', np.uint16)])
def test_e2_05_combinaisons_contre_la_reference(ecrire, source, ecran, dtype):
    codes, maxi = _codes(dtype), np.iinfo(dtype).max
    image = lecture.charger(ecrire('a.tif', codes, icc_=fabrique.profil(source)))
    moniteur = rendu.Ecran(fabrique.profil(ecran))
    pire = 0
    for r, zoom in itertools.product(REGLAGES, (1, .75, .5, .25)):
        attendu = reference.chaine(codes, source, ecran, maxi, zoom, **r)
        ecart = np.abs(_sortie(image, moniteur, rendu.Reglages(**r), zoom) - attendu).max()
        assert ecart <= 2, (r, zoom, ecart)
        pire = max(pire, ecart)
    print(f'E2.5 {source} vers {ecran} : écart maximal {pire:.0f}')


def test_e2_05_pixels_translucides(ecrire):
    """Le réglage s'applique à la couleur de l'image, puis le fond, intact, est composé en lumière."""
    codes = _codes(np.uint16)
    alpha = np.tile(np.linspace(0, 65535, L).astype(np.uint16), (H, 1))
    image = lecture.charger(ecrire('a.tif', np.dstack([codes, alpha]), icc_=fabrique.profil('adobe'),
                                   extrasamples=['unassalpha']))
    moniteur = rendu.Ecran(fabrique.profil('ecran'))
    part = (alpha / 65535)[..., None]
    fond = (119 / 255) ** 2.2
    for r in (dict(exposition=4.0), dict(contraste=60), dict(negatif=True, contraste=-40, exposition=2.0)):
        image_reglee = reference.chaine(codes, 'adobe', 'ecran', 65535, **r) / 255
        attendu = np.rint((part * image_reglee ** 2.2 + (1 - part) * fond) ** (1 / 2.2) * 255)
        obtenu = _sortie(image, moniteur, rendu.Reglages(**r))
        assert np.abs(obtenu - attendu).max() <= 2, r
        assert (obtenu[:, 0] == 119).all()    # transparent : le fond ne change pas


@pytest.mark.parametrize('negatif', [False, True])
@pytest.mark.parametrize('ecran', ['srgb', 'ecran'])
def test_e2_02_un_il_double_la_lumiere(ecrire, negatif, ecran):
    codes = np.full((8, 8, 3), 0, np.uint16)
    codes[:] = 58000 if negatif else 14000
    image = lecture.charger(ecrire('a.tif', codes, icc_=fabrique.profil('srgb')))
    moniteur = rendu.Ecran(fabrique.profil(ecran))
    lumiere = reference.ESPACES[ecran]['courbe'][0]
    un, deux = (lumiere(_sortie(image, moniteur, rendu.Reglages(exposition=e, negatif=negatif))[4, 4, 1] / 255)
                for e in (0.0, 1.0))
    assert deux / un == pytest.approx(2, rel=.05)


@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
def test_e2_03_zero_identique_a_l_absence_de_reglage(ecrire, dtype):
    image = lecture.charger(ecrire('a.tif', _codes(dtype), icc_=fabrique.profil('rec2020')))
    moniteur = rendu.Ecran(fabrique.profil('ecran'))
    a = [1 / .51, 0, -3, 0, 1 / .51, -5]
    sans = rendu.rendre(image, moniteur, a, 90, 70, 119)
    zero = rendu.rendre(image, moniteur, a, 90, 70, 119, rendu.Reglages(0.0, 0, False, False))
    assert np.array_equal(sans, zero)


def test_e2_04_negatif_en_codes_srgb(ecrire):
    codes = np.dstack([np.tile(np.arange(256, dtype=np.uint8), (2, 1))] * 3)
    image = lecture.charger(ecrire('a.png', codes))
    obtenu = _sortie(image, rendu.Ecran(), rendu.Reglages(negatif=True))
    assert np.array_equal(obtenu, 255 - codes.astype(int))


def test_e2_04_nuances_de_gris_en_lumiere_lineaire(ecrire):
    codes = np.array([[[255, 0, 0], [0, 255, 0], [0, 0, 255], [200, 100, 50]]], np.uint8)
    image = lecture.charger(ecrire('a.png', codes))
    obtenu = _sortie(image, rendu.Ecran(), rendu.Reglages(gris=True))
    srgb, inverse = reference.ESPACES['srgb']['courbe']
    attendu = np.rint(inverse(srgb(codes / 255) @ np.array([.2126, .7152, .0722])) * 255)
    assert np.abs(obtenu - attendu[..., None]).max() <= 1
    assert (np.ptp(obtenu, axis=2) == 0).all()


def test_e2_04_negatif_apres_la_reduction(ecrire):
    """Damier à 50 % : la moyenne (188) est prise avant l'inversion, qui donne 67."""
    image = lecture.charger(ecrire('d.png', fabrique.damier(16, 16)))
    obtenu = _sortie(image, rendu.Ecran(), rendu.Reglages(negatif=True), .5)
    assert np.abs(obtenu - 67).max() <= 1


@pytest.mark.parametrize('r', REGLAGES[:4])
def test_e2_05_le_fond_ne_subit_aucun_reglage(ecrire, r):
    image = lecture.charger(ecrire('a.png', fabrique.hasard(20, 20)))
    t = rendu.rendre(image, rendu.Ecran(), [1, 0, -10, 0, 1, -10], 40, 40, 119, rendu.Reglages(**r))
    dehors = np.ones((40, 40), bool)
    dehors[10:30, 10:30] = False
    assert (t[dehors] == 0xff777777).all()
