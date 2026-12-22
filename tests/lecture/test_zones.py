"""TIFF lu par zones : mêmes pixels qu'en entier."""
import threading
import time

import numpy as np
import pytest
from conftest import GRAND, pret
from fabrique import lisse, pyramide
from PySide6.QtCore import QPointF, Qt
from PySide6.QtWidgets import QApplication

from depoli import rendu, systeme, textes
from depoli.interface.vue import COTE, RIDEAU
from depoli.lecture import memoire, zones
from depoli.orientation import DROITE, MIROIR_H


@pytest.fixture
def grande(tmp_path):
    a = lisse(900, 1300)
    a[500, 700] = 65535    # un seul pixel écrêté en hautes lumières
    a[40:60, 40:60] = 0
    return pyramide(tmp_path / 'p.tif', a), a


@pytest.fixture
def par_zones(monkeypatch):
    for nom, valeur in (('FOND_MAXI', 256), ('MARGE', 32), ('BANDE', 64)):
        monkeypatch.setattr(zones, nom, valeur)










def memes_pixels(a, b):
    ta, tb = a.vue.composer(), b.vue.composer()
    assert len(ta) == len(tb)
    for x, y in zip(ta, tb, strict=True):
        np.testing.assert_array_equal(x, y)


def paire(fenetre, qtbot, chemin, budget=8_000_000):
    """La même image lue par zones et entière."""
    z, e = fenetre(chemin, budget=budget), fenetre(chemin, budget=GRAND)
    pret(qtbot, z)
    pret(qtbot, e)
    assert isinstance(z.vue.image, zones.ImageZones) and not isinstance(e.vue.image, zones.ImageZones)
    return z, e


def test_memes_pixels_qu_en_entier(fenetre, qtbot, par_zones, grande):
    z, e = paire(fenetre, qtbot, grande[0])
    image = z.vue.image
    assert (image.largeur, image.hauteur, image.bits) == (1300, 900, 16)
    assert image.exacts is not None
    for action in (lambda w: None,
                   lambda w: w.vue.un_pour_un(),
                   lambda w: w.vue.deplacer(-500, -320),
                   lambda w: w.vue.deplacer(2000, 2000),
                   lambda w: w.vue.tourner(DROITE),
                   lambda w: w.vue.tourner(MIROIR_H),
                   lambda w: w.vue.deplacer(137, -211),
                   lambda w: w.vue.zoomer(.66),
                   lambda w: w.vue.zoomer(.55),
                   lambda w: w.vue.zoomer(.5),
                   lambda w: w.vue.zoomer(5),
                   lambda w: w.vue.regler(exposition=1.3, contraste=40, negatif=True),
                   lambda w: w.vue.tout(),
                   lambda w: w.vue.retablir()):
        action(z)
        action(e)
        pret(qtbot, z)
        memes_pixels(z, e)
    assert image.octets < e.vue.image.valeurs.nbytes    # jamais l'image entière en mémoire


@pytest.mark.parametrize(('mode', 'horizontal'), [(COTE, False), (RIDEAU, False), (RIDEAU, True)])
def test_en_comparaison(fenetre, qtbot, par_zones, grande, tmp_path, mode, horizontal):
    autre = pyramide(tmp_path / 'q.tif', lisse(600, 700))
    z, e = paire(fenetre, qtbot, grande[0])
    for w in (z, e):
        w.comparer(str(autre))
        w.disposer(mode)
        w.vue.coucher(horizontal)
        pret(qtbot, w)
        w.vue.un_pour_un()
        w.vue.deplacer(-90, 60)
    pret(qtbot, z)
    pret(qtbot, e)
    memes_pixels(z, e)
    for w in (z, e):
        w.vue.tout()
    pret(qtbot, z)
    memes_pixels(z, e)


def test_pointeur(fenetre, qtbot, par_zones, grande):
    chemin, a = grande
    z, e = paire(fenetre, qtbot, chemin)
    for w in (z, e):
        w.vue.tout()
    pret(qtbot, z)
    for pos in (QPointF(200, 150), QPointF(400, 250), QPointF(600, 340)):
        attendu = e.vue.lire(pos)
        assert attendu['valeurs'] == [int(v) for v in a[attendu['y'], attendu['x']]]
        lu = z.vue.lire(pos)    # en image entière, le segment sous le pointeur n'est pas encore lu
        if lu is None:
            qtbot.waitUntil(lambda: not z.navigation.lecteur.occupe())
            lu = z.vue.lire(pos)
        assert lu == attendu


def test_ecretage_et_histogramme(fenetre, qtbot, par_zones, grande):
    z, e = paire(fenetre, qtbot, grande[0])
    for w in (z, e):
        w.basculer_infos()
        w.ecreter()
        pret(qtbot, w)
    np.testing.assert_array_equal(z.vue.image.histogramme, e.vue.image.histogramme)
    memes_pixels(z, e)
    assert rendu.LUMIERES in z.vue.composer()[0]    # le pixel unique se voit en image entière
    assert z.etat.legende.complet == textes.LEGENDE_ECRETEES
    for w in (z, e):
        w.vue.un_pour_un()
    pret(qtbot, z)
    memes_pixels(z, e)


@pytest.mark.parametrize('orientation', [3, 6, 8])
def test_orientation(fenetre, qtbot, par_zones, tmp_path, orientation):
    chemin = pyramide(tmp_path / 'o.tif', lisse(900, 1300), orientation=orientation)
    z, e = paire(fenetre, qtbot, chemin)
    for action in (lambda w: w.vue.un_pour_un(), lambda w: w.vue.deplacer(300, 250), lambda w: w.vue.tout()):
        action(z)
        action(e)
        pret(qtbot, z)
        memes_pixels(z, e)


def test_niveaux_du_fichier_signales(fenetre, qtbot, par_zones, grande, monkeypatch):
    """Tant que les niveaux exacts ne sont pas calculés, les niveaux du fichier sont montrés : « Aperçu »."""
    monkeypatch.setattr(zones.ImageZones, 'calculer', lambda self, annule: None)
    z = fenetre(grande[0], budget=8_000_000)
    pret(qtbot, z)
    z.vue.un_pour_un()
    z.vue.zoomer(.4)
    pret(qtbot, z)
    assert textes.APERCU in z.etat.mentions.text()
    z.vue.un_pour_un()
    pret(qtbot, z)
    assert textes.APERCU not in z.etat.mentions.text()    # au 1:1, les pixels sont ceux du fichier


def test_lecture_en_cours_sans_trou(fenetre, qtbot, par_zones, grande, monkeypatch):
    ouvrir, vraie = threading.Event(), zones.ImageZones.lire_segment
    fils = []

    def lente(image, cle):
        fils.append(threading.current_thread())
        ouvrir.wait(5)
        vraie(image, cle)

    monkeypatch.setattr(zones.ImageZones, 'lire_segment', lente)
    monkeypatch.setattr(zones.ImageZones, 'calculer', lambda self, annule: None)
    z = fenetre(grande[0], budget=8_000_000)
    z.vue.un_pour_un()
    tampon = z.vue.composer()[0]
    QApplication.processEvents()
    qtbot.waitUntil(lambda: textes.LECTURE in z.etat.mentions.text())
    assert not (tampon == 0xff000000).any()
    assert len(np.unique(tampon)) > 1000    # le niveau grossier, pas un aplat
    assert z.vue.lire(QPointF(400, 300)) is None    # aucune valeur tant que le segment n'est pas lu
    ouvrir.set()
    pret(qtbot, z)
    assert textes.LECTURE not in z.etat.mentions.text()
    assert z.vue.lire(QPointF(400, 300))['valeurs']
    assert fils and threading.main_thread() not in fils


def test_tuile_sans_pyramide(fenetre, qtbot, par_zones, tmp_path):
    chemin = pyramide(tmp_path / 't.tif', lisse(900, 1300), reduits=0)
    z, e = paire(fenetre, qtbot, chemin)
    for action in (lambda w: w.vue.tout(), lambda w: w.vue.un_pour_un()):
        action(z)
        action(e)
        pret(qtbot, z)
        memes_pixels(z, e)


def test_memoire_du_calcul_insuffisante(fenetre, qtbot, par_zones, grande, monkeypatch):
    z = fenetre(grande[0], budget=2_000_000)
    pret(qtbot, z)
    monkeypatch.setattr(systeme, 'memoire_disponible', lambda: memoire.RESERVE + 1000)
    z.basculer_infos()
    z.ecreter()
    pret(qtbot, z)
    assert z.vue.image.indisponible and z.vue.image.histogramme is None
    assert z.infos.histogramme.attente == textes.HISTOGRAMME_ABSENT
    assert z.etat.legende.complet == textes.ECRETEES_ABSENTES


def test_sous_le_budget_en_entier(fenetre, par_zones, grande):
    assert not isinstance(fenetre(grande[0], budget=GRAND).vue.image, zones.ImageZones)


def test_segment_defectueux(fenetre, qtbot, par_zones, grande):
    import tifffile

    chemin = grande[0]
    with tifffile.TiffFile(chemin) as t:
        positions, tailles = t.pages.first.dataoffsets, t.pages.first.databytecounts
    with open(chemin, 'r+b') as f:
        for p, n in zip(positions, tailles, strict=True):
            f.seek(p)
            f.write(b'\xff' * n)
    z = fenetre(chemin, budget=8_000_000)
    qtbot.waitUntil(lambda: z.vue.image is None and z.vue.message.startswith('p.tif'), timeout=5000)
    assert textes.DEFECTUEUX.format('').strip() in z.vue.message


def test_un_pour_un_sous_200_ms(fenetre, qtbot, par_zones, tmp_path):
    chemin = pyramide(tmp_path / 'r.tif', lisse(2400, 3200), tuile=512)
    z = fenetre(budget=30_000_000, taille=(1920, 1080))
    z.ouvrir(str(chemin))
    pret(qtbot, z)
    debut = time.perf_counter()
    z.vue.un_pour_un()
    while z.vue.composer() and z.vue.image.etat[0]:
        QApplication.processEvents()
        assert time.perf_counter() - debut < 5
        time.sleep(.001)
    z.vue.repaint()
    ms = (time.perf_counter() - debut) * 1000
    print(f'écran neuf au 1:1 : {ms:.0f} ms')
    assert ms < 200


def test_la_meme_des_deux_cotes(fenetre, qtbot, par_zones, grande):
    """Au rideau, les deux côtés d'une même image lisent des segments différents : aucun n'est oublié."""
    z = fenetre(grande[0], budget=8_000_000, taille=(801, 601))
    z.comparer(grande[0])
    z.disposer(RIDEAU)
    z.vue.un_pour_un()
    pret(qtbot, z)
    z.vue.deplacer(400, 200)
    pret(qtbot, z)


def calculer(qtbot, w):
    qtbot.mouseClick(w.infos.calcul, Qt.LeftButton)
    pret(qtbot, w)


def test_e12_02_rien_ne_se_lance_seul(fenetre, qtbot, par_zones, grande):
    z = fenetre(grande[0], budget=2_000_000)
    pret(qtbot, z)
    z.basculer_infos()
    pret(qtbot, z)
    image = z.vue.image
    assert not image.complet and image.histogramme is None and image.marques is None
    assert z.infos.histogramme.attente == textes.NON_CALCULE
    assert z.infos.calcul.isVisible() and z.infos.calcul.text() == textes.CALCULER


@pytest.mark.parametrize('orientation', [1, 3, 6])
def test_e12_02_histogramme_exact_et_aucun_pixel_perdu(fenetre, qtbot, par_zones, tmp_path, orientation):
    a = lisse(900, 1300) // 2 + 1000    # ni 0 ni maximum ailleurs qu'aux deux pixels posés
    a[501, 703], a[899, 0] = 65535, 0
    chemin = pyramide(tmp_path / 'p.tif', a, orientation=orientation)
    z = fenetre(chemin, budget=2_000_000)
    z.basculer_infos()
    pret(qtbot, z)
    calculer(qtbot, z)
    image = z.vue.image
    attendu = [np.bincount(a[..., c].ravel() >> 8, minlength=256) for c in range(3)]
    np.testing.assert_array_equal(image.histogramme, attendu)
    assert image.exacts is None and not z.infos.calcul.isVisible()
    bloc = next(k for k, m in enumerate(image.marques) if m is not None)
    assert bloc >= 1
    z.ecreter()
    for action in (z.vue.tout, lambda: z.vue.zoomer(2), z.vue.un_pour_un):
        action()
        x, y = (703.5, 501.5)
        u, v = z.vue.vers_vue(*orientes(orientation, x, y), 0)
        if not z.vue.ajuste:
            z.vue._placer(z.vue.zoom(), u, v, 0)
        pret(qtbot, z)
        tampon = z.vue.composer()[0]
        (ox, oy), e = z.vue.origine(), z.vue.zoom()
        assert tampon[int(oy + e * v), int(ox + e * u)] == rendu.LUMIERES


def orientes(orientation, x, y):
    """Point du fichier vers le repère des pixels affichés."""
    return {1: (x, y), 3: (1300 - x, 900 - y), 6: (900 - y, x)}[orientation]


def test_e12_02_legende_par_blocs(fenetre, qtbot, par_zones, grande, monkeypatch):
    monkeypatch.setattr(zones, 'MARQUES_MAXI', 30_000)
    z = fenetre(grande[0], budget=2_000_000)
    z.ecreter()    # les demander lance le calcul
    pret(qtbot, z)
    bloc = 1 << next(k for k, m in enumerate(z.vue.image.marques) if m is not None)
    assert bloc == 4
    z.vue.un_pour_un()
    z.vue.zoomer(.4)    # entre 1:1 et la réduction des marques : par blocs, et l'écran le dit
    pret(qtbot, z)
    assert z.etat.legende.complet == textes.LEGENDE_BLOCS.format(4)
    for action in (z.vue.un_pour_un, lambda: z.vue.zoomer(.1)):
        action()
        pret(qtbot, z)
        assert z.etat.legende.complet == textes.LEGENDE_ECRETEES


def test_e12_02_avancement_et_annulation(fenetre, qtbot, par_zones, grande, monkeypatch):
    ouvrir, vraie = threading.Event(), zones.ImageZones._blocs

    def lente(image, largeur, hauteur, annule):
        for k, bloc in enumerate(vraie(image, largeur, hauteur, annule)):
            yield bloc
            if k == 2:
                ouvrir.wait(5)

    monkeypatch.setattr(zones.ImageZones, '_blocs', lente)
    z = fenetre(grande[0], budget=2_000_000)
    z.basculer_infos()
    pret(qtbot, z)
    image = z.vue.image
    qtbot.mouseClick(z.infos.calcul, Qt.LeftButton)
    qtbot.waitUntil(lambda: image.avancement > 0 and z.infos.calcul.text() == textes.ANNULER_CALCUL)
    qtbot.waitUntil(lambda: z.infos.histogramme.attente == textes.CALCUL_AVANCE.format(image.avancement))
    z.vue.un_pour_un()    # la fenêtre répond pendant le calcul
    z.vue.composer()
    qtbot.mouseClick(z.infos.calcul, Qt.LeftButton)
    ouvrir.set()
    qtbot.waitUntil(lambda: not z.navigation.analyse.occupe())
    assert image.histogramme is None and image.marques is None and not image.demandee
    assert z.infos.histogramme.attente == textes.NON_CALCULE
    calculer(qtbot, z)    # et se relance
    assert image.histogramme is not None
