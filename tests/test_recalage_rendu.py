"""Lot 18, E18 : rendu sous une rotation fine. Références en numpy, sans appeler le code testé."""
import fabrique
import numpy as np
import pytest

from depoli import noyau, rendu
from depoli.lecture import fichier

L, H = 301, 203
FOND = 0x77
QUARTS = ((1, 0, 0, 1), (0, -1, 1, 0), (-1, 0, 0, -1), (0, 1, -1, 0))


def rvb(tampon):
    return np.stack([(tampon >> d) & 255 for d in (16, 8, 0)], -1).astype(int)


def application(pas, angle, x0=60.0, y0=40.0):
    """Écran vers image : `pas` pixels d'image par pixel d'écran, tourné de `angle` degrés."""
    c, s = np.cos(np.radians(angle)), np.sin(np.radians(angle))
    return [float(v) for v in (pas * c, pas * s, x0, -pas * s, pas * c, y0)]


def centres(a):
    y, x = np.mgrid[0:H, 0:L] + .5
    return a[0] * x + a[1] * y + a[2], a[3] * x + a[4] * y + a[5]


@pytest.fixture
def image(ecrire):
    a = fabrique.hasard(90, 130)
    return fichier.charger(str(ecrire('h.png', a))), a.astype(int)


@pytest.mark.parametrize('angle', (.01, .3, 7, -45, 45))
def test_e18_3_rotation_au_plus_proche_voisin(image, angle):
    charge, a = image
    matrice = application(.25, angle, 20, 30)
    X, Y = centres(matrice)
    dedans = (X >= 0) & (Y >= 0) & (X < 130) & (Y < 90)
    attendu = np.full((H, L, 3), FOND)
    attendu[dedans] = a[Y[dedans].astype(int), X[dedans].astype(int)]
    obtenu = rvb(rendu.rendre(charge, rendu.Ecran(), matrice, L, H, FOND))
    np.testing.assert_array_equal(obtenu, attendu)


@pytest.mark.parametrize('pas', (1.0, 2.0, 3.7))
@pytest.mark.parametrize('reglages', (rendu.NEUTRE, rendu.Reglages(exposition=.7, contraste=20)))
def test_e18_3_chemin_general_egal_au_quart_de_tour(image, pas, reglages):
    """À 90 degrés, le chemin général (zéros remplacés par presque zéro) rend les pixels du chemin des quarts de
    tour, zones écrêtées comprises."""
    charge = image[0]
    charge.marques = None
    marques = (np.random.default_rng(1).integers(0, 30, (90, 130)) == 0).astype(np.uint8) * 2
    exacte = [0.0, -pas, 100.3, pas, 0.0, -3.3]    # aucun bord de case tombant juste, où l'arrondi déciderait
    presque = [6e-17 * pas, -pas, 100.3, pas, 6e-17 * pas, -3.3]
    ecran = rendu.Ecran()
    np.testing.assert_array_equal(rendu.rendre(charge, ecran, presque, L, H, FOND, reglages),
                                  rendu.rendre(charge, ecran, exacte, L, H, FOND, reglages))
    ew, eh = 130, 90
    a, b = (np.full((H, L), 7, np.uint32) for _ in range(2))
    noyau.marquer(marques, exacte, (ew, eh), a, (1, 2))
    noyau.marquer(marques, presque, (ew, eh), b, (1, 2))
    X, Y = centres(exacte)
    dedans = (X >= 0) & (Y >= 0) & (X < ew) & (Y < eh)    # le chemin général ne déborde pas de l'image
    assert (a == 2).any()
    np.testing.assert_array_equal(b[dedans], a[dedans])
    assert (b[~dedans] == 7).all()


def test_e18_4_marques_sous_rotation(image):
    marques = (np.random.default_rng(2).integers(0, 9, (90, 130)) == 0).astype(np.uint8)
    matrice = application(.25, 12, 20, 30)
    tampon = np.zeros((H, L), np.uint32)
    noyau.marquer(marques, matrice, (130, 90), tampon, (5, 6))
    X, Y = centres(matrice)
    dedans = (X >= 0) & (Y >= 0) & (X < 130) & (Y < 90)
    attendu = np.zeros((H, L), np.uint32)
    attendu[dedans] = marques[Y[dedans].astype(int), X[dedans].astype(int)] * 5
    np.testing.assert_array_equal(tampon, attendu)


def test_e18_5_pas_de_demi_definition_sous_rotation_ni_entre_places_differentes(image):
    charge = image[0]
    ecran, f = rendu.Ecran(), rendu.AUCUN
    assert rendu.a_demi(charge, True, 2, f, application(1, 0)) and not rendu.a_demi(charge, True, 2, f,
                                                                                     application(1, .01))
    # places différentes : la différence en mouvement reste celle à pleine définition
    a, b = [1.0, 0.0, -5.0, 0.0, 1.0, -5.0], [1.0, 0.0, -12.0, 0.0, 1.0, -1.0]
    cotes = [(charge, m, rendu.NEUTRE, f) for m in (a, b)]
    np.testing.assert_array_equal(rendu.differer(cotes, ecran, L, H, FOND, 8, vite=True, cran=2),
                                  rendu.differer(cotes, ecran, L, H, FOND, 8))
