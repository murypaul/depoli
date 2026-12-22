"""Lot 14 : ce que l'allègement maximal change en mouvement, et ce qu'il ne change jamais (E14.1, E14.2)."""
from itertools import count

import fabrique
import fabrique_rti
import numpy as np
import pytest
from conftest import attendre
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication
from test_analyse import couleurs, rendu_exact

from depoli import rendu
from depoli.interface.vue import DIFFERENCE, RIDEAU
from depoli.orientation import DROITE

FOND = 0xff000000 | 0x777777


def freiner(v):
    """Chaque rendu dure une seconde : deux mouvements mènent au dernier cran."""
    tics = count()
    v.finesse.horloge = lambda: float(next(tics))
    for _ in range(6):
        v.deplacer(0, 0)
        v.composer()


def a_l_arret(v):
    v.affiner()
    return [None if t is None else t.copy() for t in v.composer()]


def preparer(v, outil):
    if outil == 'local':
        v.contraster(60)
    elif outil == 'decorrelees':
        v.decorreler(True)
    elif outil == 'reglages':
        v.regler(exposition=.7, contraste=30, negatif=True)
    elif outil == 'ecretage':
        v.ecreter(True)
        v.image.marques = [(np.random.default_rng(0).integers(0, 40, n.shape[:2]) == 0).astype(np.uint8) * 2
                           for n in v.image.niveaux]
    elif outil == 'tourne':
        v.tourner(DROITE)


@pytest.mark.parametrize(('outil', 'zoom'), [
    *((o, z) for o in ('', 'local', 'decorrelees', 'reglages', 'ecretage', 'tourne') for z in (.51, 1)),
    ('', .27), ('local', .27), ('', 3), ('ecretage', 3)])
def test_e14_2_exact_a_l_arret_apres_l_allegement_maximal(fenetre, ecrire, qtbot, outil, zoom):
    w = fenetre(ecrire('a.png', couleurs(1401, 1801, maxi=120)), taille=(1000, 700))
    v = w.vue
    v.zoomer(zoom / v.zoom())
    preparer(v, outil)
    QApplication.processEvents()    # la pastille et les mentions peuvent élargir la fenêtre
    v.composer()
    mesure = v.aides[0].filtres.couleurs
    freiner(v)
    v.deplacer(-7, -3)
    tampon = v.composer()[0].copy()
    assert v._repos.isActive() and (tampon != rendu_exact(v)).any()
    matrice = None if mesure is None else mesure.matrice.copy()
    qtbot.waitUntil(lambda: v._exact and v._tampon is not None, timeout=3000)
    np.testing.assert_array_equal(v.composer()[0], rendu_exact(v))
    assert not v._repos.isActive()
    if mesure is not None:
        np.testing.assert_array_equal(mesure.matrice, matrice)


@pytest.mark.parametrize('pose', ['droit', 'tourne', 'miroir'])
@pytest.mark.parametrize('zoom', [1, 2, 4])
def test_e14_1_l_image_ne_bouge_pas(fenetre, ecrire, zoom, pose):
    """Demi-définition : mêmes bords qu'à l'arrêt ; à un zoom pair, mêmes pixels, où que tombe l'image."""
    w = fenetre(ecrire('a.png', couleurs(401, 503, maxi=120)), taille=(1500, 1100))
    v = w.vue
    v.zoomer(zoom / v.zoom())
    if pose == 'tourne':
        v.tourner(DROITE)
    elif pose == 'miroir':
        v.tourner((-1, 0, 0, 1))
    freiner(v)
    for dx, dy in ((1, 0), (0, 1), (-3, -5)):
        v.deplacer(dx, dy)
        approche, exact = v.composer()[0].copy(), a_l_arret(v)[0]
        np.testing.assert_array_equal(approche == FOND, exact == FOND)
        if zoom > 1:
            np.testing.assert_array_equal(approche, exact)
        else:    # un bloc de 2 x 2 pixels vaut leur moyenne : aucun écart de position
            ecart = np.abs(((approche >> 8) & 255).astype(int) - ((exact >> 8) & 255))
            decale = np.abs(((np.roll(approche, 2, 1) >> 8) & 255).astype(int) - ((exact >> 8) & 255))
            assert ecart.mean() < decale.mean()


@pytest.mark.parametrize('mode', [RIDEAU, DIFFERENCE])
def test_e14_2_meme_image_des_deux_cotes(fenetre, ecrire, mode):
    chemin = ecrire('a.png', couleurs(1400, 1800, maxi=120))
    w = fenetre(chemin, taille=(1000, 700))
    w.comparer(str(chemin))
    v = w.vue
    v.disposer(mode) if mode == RIDEAU else v.superposer(mode)
    v.zoomer(.51 / v.zoom())
    QApplication.processEvents()
    freiner(v)
    v.deplacer(-5, -3)
    v.composer()
    assert v._approche and v._repos.isActive()
    exacts = a_l_arret(v)
    assert not v._approche
    if mode == DIFFERENCE:
        np.testing.assert_array_equal(exacts[v.actif], rendu_exact(v))
    else:
        for k in (0, 1):
            v.actif = k
            np.testing.assert_array_equal(exacts[k], rendu_exact(v)[v.bande(k)[0]:v.bande(k)[1]])


def test_e14_2_copie_valeur_pipette_et_statistiques(fenetre, ecrire):
    w = fenetre(ecrire('a.png', couleurs(1400, 1800, maxi=120)), taille=(1000, 700))
    v = w.vue
    v.zoomer(.51 / v.zoom())
    v.contraster(60)
    QApplication.processEvents()
    v.pointeur = QPointF(400, 300)
    v.affiner()    # le contraste local seul allège déjà le rendu en mouvement
    lu = v.lire(v.pointeur)
    assert lu is not None
    v.pipeter(True)
    visee = v.visee()
    exacte = v.instantane()[0]
    freiner(v)
    releves = []
    v.survol.connect(releves.append)
    v.actualiser()
    v.composer()
    assert v._approche and v.lire(v.pointeur) is None and releves == []    # rien tiré du rendu allégé
    assert v.instantane()[0] == exacte
    assert v.visee() == visee
    v.affiner()
    assert releves[-1] == lu
    v.decorreler(True)    # la mesure rend ce dessin exact, même au dernier cran
    v.composer()
    assert v.aides[0].filtres.couleurs.figee and not v._approche


def test_e14_2_rti(fenetre, qtbot, tmp_path):
    f = fabrique_rti
    h, large = 1400, 1600
    f.ecrire_ptm(tmp_path / 'g.ptm', f.aleatoire(6, h, large), np.moveaxis(f.aleatoire(3, h, large, 2), 0, -1))
    w = fenetre(tmp_path / 'g.ptm', taille=(1000, 700))
    v = w.vue
    for zoom in (.51, 1):
        v.zoomer(zoom / v.zoom())
        v.composer()
        freiner(v)
        v.eclairer(.4, .2)
        tampon = v.composer()[0].copy()
        assert v._approche and (tampon != rendu_exact(v)).any()
        qtbot.waitUntil(lambda: v._exact and v._tampon is not None, timeout=3000)
        np.testing.assert_array_equal(v.composer()[0], rendu_exact(v))


def test_e14_1_un_seul_rendu_exact_apres_le_geste(fenetre, ecrire, qtbot, monkeypatch):
    """Pendant le geste, aucun rendu exact ne s'intercale ; après, un seul."""
    w = fenetre(ecrire('a.png', couleurs(1400, 1800, maxi=120)), taille=(1000, 700))
    v = w.vue
    v.un_pour_un()
    freiner(v)
    faits, calculer = [], v._calculer

    def noter(vite, cran=0):
        faits.append(vite)
        return calculer(vite, cran)

    monkeypatch.setattr(v, '_calculer', noter)
    for _ in range(10):
        v.deplacer(-3, -2)
        v.composer()
    assert faits == [True] * 10
    qtbot.waitUntil(lambda: False in faits, timeout=3000)
    qtbot.wait(250)
    assert faits.count(False) == 1


def test_e14_1_fichier_lu_par_zones_sans_niveaux(fenetre, qtbot, tmp_path):
    """Sans niveaux en mémoire, la demi-définition lirait d'autres segments : elle ne sert pas."""
    w = fenetre(fabrique.pyramide(tmp_path / 'p.tif', fabrique.lisse(1800, 2600)), taille=(1000, 700),
                budget=4_000_000)
    attendre(qtbot, w)
    v = w.vue
    assert v.image.exacts is None and not v.image.reductible
    assert not rendu.a_demi(v.image, True, 2, v.aides[0].filtres)
