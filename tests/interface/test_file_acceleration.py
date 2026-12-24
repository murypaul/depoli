"""Accélérer plusieurs fichiers à la suite : choix dans le dossier, file, bilan (E18.10 à E18.12)."""
import hashlib
import os
import threading

import fabrique
import numpy as np
import pytest
import tifffile
from conftest import attendre
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication

from depoli import acceleration, remplacement, systeme, textes
from depoli.interface import menus
from depoli.lecture import fichier

NOMS = ['a.tif', 'b.tif', 'c.tif']


@pytest.fixture(autouse=True)
def _petit(monkeypatch):
    monkeypatch.setattr(fichier, 'LONG', 1 << 20)
    monkeypatch.setattr(remplacement, 'ATTENTE', 0)
    monkeypatch.setattr(acceleration, 'JEUNE', 0)
    # parcourt tous les descripteurs de la machine à chaque fichier (secondes sur un poste chargé) ; le moteur a
    # ses propres tests
    monkeypatch.setattr(systeme, 'ouvert_ici', lambda *a, **k: False)


def sha(chemin):
    return hashlib.sha256(chemin.read_bytes()).hexdigest()


def pyramide(chemin):
    with tifffile.TiffFile(chemin) as tif:
        return bool(tif.pages.first.pages)


def garde_ses_octets(avant, chemin):
    """Tous les octets d'origine à leur place, sauf la position du premier répertoire (E17.4)."""
    apres = chemin.read_bytes()
    return len(apres) > len(avant) and apres[:4] == avant[:4] and apres[8:len(avant)] == avant[8:]


@pytest.fixture
def dossier(tmp_path):
    chemins = [tmp_path / n for n in NOMS]
    for i, c in enumerate(chemins):
        tifffile.imwrite(c, fabrique.coordonnees(700, 900) + np.uint16(i))
    return chemins


@pytest.fixture
def retenu(monkeypatch):
    """Arrête chaque fichier dont le nom est dans `ou` après sa copie, jusqu'à `continuer`."""
    atteint, continuer, ou, ordre = threading.Event(), threading.Event(), {'a.tif'}, []
    accelerer = acceleration.accelerer
    courant = []

    def suivre(chemin, *a):
        courant[:] = [os.path.basename(chemin)]
        ordre.append(courant[0])
        return accelerer(chemin, *a)

    def jalon(nom):
        if nom == 'copie' and courant[0] in ou:
            atteint.set()
            assert continuer.wait(20)

    monkeypatch.setattr(acceleration, 'accelerer', suivre)
    monkeypatch.setattr(acceleration, 'JALON', jalon)
    yield atteint, continuer, ou, ordre
    continuer.set()


def entrees(w):
    return {a.text(): a for a in menus.menu_image(w, QPoint(5, 5)).actions()}


def ouvrir(fenetre, qtbot, chemin):
    w = fenetre(chemin)
    qtbot.waitUntil(lambda: len(w.navigation.images) >= len(list(chemin.parent.glob('*.tif'))), timeout=5000)
    return w


def choix(qtbot, w):
    w.acceleration.choisir()
    d = w.acceleration.dialogue
    qtbot.waitUntil(lambda: d.etat.text() != textes.EXAMEN_DOSSIER, timeout=10000)
    return d


def tout_lancer(qtbot, w):
    d = choix(qtbot, w)
    d.tout.click()
    d.valider.click()


def fini(qtbot, w):
    qtbot.waitUntil(lambda: not w.acceleration.occupe(), timeout=30000)
    QApplication.processEvents()


def avis(w):
    return w.flottants.avis.texte.text()


def test_e18_10_menu_et_dialogue_rien_de_coche(fenetre, qtbot, dossier):
    a, b, c = dossier
    os.link(c, c.parent / 'autre.lien')
    w = ouvrir(fenetre, qtbot, a)
    libelles = list(entrees(w))
    assert libelles[libelles.index(textes.ACCELERER_MENU) + 1] == textes.ACCELERER_DOSSIER_MENU
    d = choix(qtbot, w)
    assert [os.path.basename(x) for _, x, _ in d.cases] == NOMS
    assert not d.coches() and not d.valider.isEnabled() and d.focusWidget() is d.annuler
    assert [case.isEnabled() for case, _, _ in d.cases] == [True, True, False]
    assert textes.LIENS in [x.text() for x in d.findChildren(type(d.total))]
    d.cases[0][0].setChecked(True)
    un = d.total.text()
    assert d.valider.isEnabled() and un.startswith(textes.ACCELERER_AJOUTS.split('{')[0])
    d.tout.click()
    assert [os.path.basename(x) for x in d.coches()] == ['a.tif', 'b.tif'] and d.total.text() != un
    qtbot.keyClick(d.cases[0][0], Qt.Key_Return)    # Entrée depuis une case n'écrit rien
    assert not d.isVisible() and not w.acceleration.occupe()
    assert not any(pyramide(x) for x in dossier)


def test_e18_10_menu_d_apres_les_noms_et_dossier_sans_candidat(fenetre, qtbot, tmp_path):
    petit = tmp_path / 'p.tif'
    tifffile.imwrite(petit, fabrique.hasard(20, 30))
    fabrique.ecrire(tmp_path / 'q.png', fabrique.hasard(20, 30))
    w = fenetre(petit)
    attendre(qtbot, w)
    assert textes.ACCELERER_DOSSIER_MENU not in entrees(w)
    tifffile.imwrite(tmp_path / 'r.tiff', fabrique.hasard(20, 30))
    w.navigation.relister(str(petit))
    qtbot.waitUntil(lambda: textes.ACCELERER_DOSSIER_MENU in entrees(w), timeout=5000)
    assert textes.ACCELERER_MENU not in entrees(w)
    d = choix(qtbot, w)
    assert d.etat.text() == textes.AUCUN_A_ACCELERER and not d.valider.isEnabled() and not d.tout.isEnabled()


def test_e18_10_examen_hors_du_fil_de_l_interface_arrete_a_la_fermeture(fenetre, qtbot, dossier, monkeypatch):
    a = dossier[0]
    w = ouvrir(fenetre, qtbot, a)
    examiner, vus = acceleration.examiner, []
    atteint, continuer = threading.Event(), threading.Event()

    def lent(chemin):
        vus.append((os.path.basename(chemin), threading.current_thread() is threading.main_thread()))
        atteint.set()
        assert continuer.wait(20)
        return examiner(chemin)

    monkeypatch.setattr(acceleration, 'examiner', lent)
    avant = set(threading.enumerate())
    w.acceleration.choisir()    # rend la main alors que l'examen est bloqué
    d = w.acceleration.dialogue
    assert atteint.wait(10) and d.etat.text() == textes.EXAMEN_DOSSIER and not d.tout.isEnabled()
    fil, = set(threading.enumerate()) - avant
    d.annuler.click()
    continuer.set()
    fil.join(10)
    assert not fil.is_alive()
    QApplication.processEvents()
    assert vus == [('a.tif', False)] and not d.cases
    continuer.clear()    # puis fermer la fenêtre pendant l'examen
    atteint.clear()
    avant = set(threading.enumerate())
    w.acceleration.choisir()
    d = w.acceleration.dialogue
    fil, = set(threading.enumerate()) - avant
    assert atteint.wait(10)
    w.close()
    continuer.set()
    fil.join(10)
    QApplication.processEvents()
    assert not w.isVisible() and not fil.is_alive() and not d.cases and len(vus) == 2


def test_e18_10_fichier_disparu_pendant_l_examen(fenetre, qtbot, dossier):
    a, b, _ = dossier
    w = ouvrir(fenetre, qtbot, a)
    b.unlink()
    assert [os.path.basename(x) for _, x, _ in choix(qtbot, w).cases] == ['a.tif', 'c.tif']


def test_e18_11_trois_a_la_suite_dans_l_ordre(fenetre, qtbot, dossier, retenu):
    atteint, continuer, _, ordre = retenu
    avant = [c.read_bytes() for c in dossier]
    w = ouvrir(fenetre, qtbot, dossier[0])
    copies = []
    w.acceleration.change.connect(lambda: copies.append((w.acceleration.occupe(), w.copies.possible())))
    tout_lancer(qtbot, w)
    assert atteint.wait(10)
    qtbot.waitUntil(lambda: avis(w).startswith('1 / 3 : ' + textes.ACCELERER_AVANCE.split('{')[0]), timeout=5000)
    continuer.set()
    fini(qtbot, w)
    assert ordre == NOMS
    assert all(garde_ses_octets(o, c) and pyramide(c) for o, c in zip(avant, dossier, strict=True))
    assert avis(w) == textes.ACCELERES.format(3, 3)
    assert copies[-1] == (False, True) and all(c == (True, False) for c in copies[:-1])
    assert sorted(os.listdir(dossier[0].parent)) == NOMS


def test_e18_11_aucune_copie_entre_deux_fichiers(fenetre, qtbot, dossier, retenu):
    _, continuer, ou, _ = retenu
    ou.clear()
    w = ouvrir(fenetre, qtbot, dossier[0])
    d = choix(qtbot, w)
    d.tout.click()
    d.valider.click()
    w.acceleration._fil.join()    # premier fil fini, son issue pas encore traitée
    assert w.acceleration.occupe() and w.acceleration.en_marche() and not w.copies.possible()
    w.close()
    assert w.isVisible() and w.acceleration.fermeture.isVisible()
    w.acceleration.fermeture.annuler.click()
    fini(qtbot, w)


def test_e18_11_un_echec_passe_au_suivant(fenetre, qtbot, dossier, monkeypatch):
    a, b, c = dossier
    avant = [x.read_bytes() for x in dossier]
    accelerer = acceleration.accelerer

    def echouer(chemin, *x):
        if chemin.endswith('b.tif'):
            raise acceleration.Echec(textes.DISQUE_PLEIN)
        return accelerer(chemin, *x)

    monkeypatch.setattr(acceleration, 'accelerer', echouer)
    w = ouvrir(fenetre, qtbot, a)
    tout_lancer(qtbot, w)
    fini(qtbot, w)
    assert b.read_bytes() == avant[1] and garde_ses_octets(avant[0], a) and garde_ses_octets(avant[2], c)
    assert avis(w) == '\n'.join([textes.ACCELERES.format(2, 3),
                                 textes.ACCELERE_LIGNE.format('b.tif', textes.DISQUE_PLEIN)])
    assert sorted(os.listdir(a.parent)) == NOMS


def test_e18_11_disparu_et_refuse_avant_son_tour(fenetre, qtbot, dossier, retenu):
    a, b, c = dossier
    atteint, continuer, _, _ = retenu
    w = ouvrir(fenetre, qtbot, a)
    tout_lancer(qtbot, w)
    assert atteint.wait(10)
    b.unlink()
    os.link(c, c.parent / 'double')
    avant = sha(c)
    continuer.set()
    fini(qtbot, w)
    lignes = avis(w).split('\n')
    assert lignes[0] == textes.ACCELERE_UN.format(1, 3)
    assert lignes[1] == textes.ACCELERE_LIGNE.format('b.tif', textes.INTROUVABLE)
    assert lignes[2] == textes.ACCELERE_LIGNE.format('c.tif', textes.LIENS) and sha(c) == avant


def test_e18_11_bilan_quatre_lignes_au_plus(fenetre, qtbot, tmp_path, monkeypatch):
    for i in range(7):
        tifffile.imwrite(tmp_path / f'{i}.tif', fabrique.coordonnees(700, 900))

    def echouer(chemin, *x):
        raise acceleration.Echec('non')

    monkeypatch.setattr(acceleration, 'accelerer', echouer)
    w = ouvrir(fenetre, qtbot, tmp_path / '0.tif')
    tout_lancer(qtbot, w)
    fini(qtbot, w)
    assert avis(w).split('\n') == [textes.ACCELERE_UN.format(0, 7), *[f'{i}.tif : non' for i in range(4)],
                                   textes.ET_AUTRES.format(3)]


def test_e18_11_original_garde_dit_avec_le_bilan(fenetre, qtbot, dossier, monkeypatch):
    a = dossier[0]
    garde = f'{a}.depoli-original'
    retirer = os.unlink

    def refus(chemin, *x, **k):
        if str(chemin) == garde:
            raise PermissionError(13, 'non')
        return retirer(chemin, *x, **k)

    monkeypatch.setattr(os, 'unlink', refus)
    w = ouvrir(fenetre, qtbot, a)
    tout_lancer(qtbot, w)
    fini(qtbot, w)
    assert avis(w) == '\n'.join([textes.ACCELERES.format(3, 3), textes.ORIGINAL_GARDE.format('a.tif.depoli-original')])
    assert w.flottants.avis.terminer.isVisibleTo(w.flottants.avis)


def test_e18_12_ajout_pendant_une_acceleration_et_doublon(fenetre, qtbot, dossier, retenu):
    a, b, _ = dossier
    atteint, continuer, _, ordre = retenu
    w = ouvrir(fenetre, qtbot, a)
    w.acceleration.ouvrir()
    w.acceleration.dialogue.valider.click()
    assert atteint.wait(10)
    assert not entrees(w)[textes.ACCELERER_MENU].isEnabled()    # déjà en cours
    w.ouvrir(str(b))
    attendre(qtbot, w)
    assert entrees(w)[textes.ACCELERER_MENU].isEnabled()
    w.acceleration.ouvrir()
    d = w.acceleration.dialogue
    assert d.valider.text() == textes.ACCELERER_VALIDER and d.focusWidget() is d.annuler
    d.valider.click()
    assert avis(w).startswith('1 / 2 : ')
    assert not entrees(w)[textes.ACCELERER_MENU].isEnabled()    # déjà en attente
    w.acceleration._lancer(str(b), str(a))
    w.acceleration.ouvrir()
    assert w.acceleration.dialogue is d
    liste = choix(qtbot, w)
    assert [os.path.basename(x) for _, x, _ in liste.cases] == ['c.tif']
    liste.cases[0][0].setChecked(True)
    liste.valider.click()
    assert avis(w).startswith('1 / 3 : ')
    continuer.set()
    fini(qtbot, w)
    assert ordre == NOMS and all(pyramide(x) for x in dossier) and avis(w) == textes.ACCELERES.format(3, 3)


def test_e18_12_annuler_arrete_et_vide_la_file(fenetre, qtbot, dossier, retenu):
    a, b, c = dossier
    atteint, continuer, ou, ordre = retenu
    ou.clear()
    ou.add('b.tif')
    avant = [x.read_bytes() for x in dossier]
    w = ouvrir(fenetre, qtbot, a)
    tout_lancer(qtbot, w)
    qtbot.waitUntil(atteint.is_set, timeout=10000)
    w.flottants.avis.annuler.click()
    continuer.set()
    fini(qtbot, w)
    assert ordre == ['a.tif', 'b.tif'] and garde_ses_octets(avant[0], a)
    assert (b.read_bytes(), c.read_bytes()) == (avant[1], avant[2]) and sorted(os.listdir(a.parent)) == NOMS
    assert avis(w).split('\n') == [textes.ACCELERE_UN.format(1, 3) + textes.ACCELERATION_ARRETEE,
                                   textes.ACCELERE_LIGNE.format('b.tif', textes.ANNULE),
                                   textes.ACCELERE_LIGNE.format('c.tif', textes.ANNULE)]
    w.ouvrir(str(c))    # la suite d'après repart de un
    attendre(qtbot, w)
    w.acceleration.ouvrir()
    w.acceleration.dialogue.valider.click()
    fini(qtbot, w)
    assert avis(w) == textes.ACCELERE.format('c.tif')


def test_e18_12_repris_apres_une_annulation(fenetre, qtbot, dossier, retenu):
    """Un fichier annulé puis remis dans la file avant la fin : compté une fois, nommé seulement s'il manque."""
    a, b, c = dossier
    atteint, continuer, _, _ = retenu
    w = ouvrir(fenetre, qtbot, a)
    tout_lancer(qtbot, w)
    assert atteint.wait(10)
    w.acceleration.annuler()
    w.acceleration._lancer(str(b))
    continuer.set()
    fini(qtbot, w)
    assert pyramide(b) and not pyramide(a) and not pyramide(c)
    assert avis(w).split('\n') == [textes.ACCELERE_UN.format(1, 3),
                                   textes.ACCELERE_LIGNE.format('a.tif', textes.ANNULE),
                                   textes.ACCELERE_LIGNE.format('c.tif', textes.ANNULE)]


def test_e18_12_issue_de_terminer_dite_malgre_l_annulation(fenetre, qtbot, dossier, monkeypatch):
    a, b, _ = dossier
    atteint, continuer = threading.Event(), threading.Event()

    def terminer(garde, *x):
        atteint.set()
        assert continuer.wait(20)

    monkeypatch.setattr(acceleration, 'terminer', terminer)
    w = ouvrir(fenetre, qtbot, a)
    w.acceleration._a_terminer = [f'{a}.depoli-original']
    w.acceleration.terminer()
    assert atteint.wait(10)
    w.acceleration._lancer(str(b))
    w.acceleration.annuler()
    continuer.set()
    fini(qtbot, w)
    assert avis(w).split('\n') == [textes.ORIGINAL_SUPPRIME.format('a.tif.depoli-original'),
                                   textes.ACCELERE_UN.format(0, 1) + textes.ACCELERATION_ARRETEE,
                                   textes.ACCELERE_LIGNE.format('b.tif', textes.ANNULE)]
    assert not pyramide(b)


def test_nom_a_balises_montre_tel_quel(fenetre, qtbot, dossier):
    a = dossier[0]
    nom = '<b>gras & co.tif'
    a.rename(a.parent / nom)
    w = ouvrir(fenetre, qtbot, dossier[1])
    d = choix(qtbot, w)
    case = next(case for case, x, _ in d.cases if os.path.basename(x) == nom)
    assert case.toolTip() == '<qt>&lt;b&gt;gras &amp; co.tif</qt>'
    assert w.flottants.avis.texte.textFormat() == Qt.PlainText


def test_e18_12_fermeture_pendant_la_file(fenetre, qtbot, dossier, retenu):
    atteint, continuer, _, ordre = retenu
    avant = [sha(x) for x in dossier]
    w = ouvrir(fenetre, qtbot, dossier[0])
    tout_lancer(qtbot, w)
    assert atteint.wait(10)
    w.close()
    d = w.acceleration.fermeture
    assert w.isVisible() and d.isVisible() and d.focusWidget() is d.annuler
    threading.Timer(.2, continuer.set).start()
    d.valider.click()
    QApplication.processEvents()
    assert not w.isVisible() and ordre == ['a.tif'] and not w.acceleration.occupe()
    assert [sha(x) for x in dossier] == avant and sorted(os.listdir(dossier[0].parent)) == NOMS
