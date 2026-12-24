"""Copie à ouverture rapide : tuiles et pyramide, écrites morceau par morceau (E12.3, E12.5)."""
import os
import shutil
import threading
from collections import namedtuple

import fabrique
import numpy as np
import pytest
import reference
import tifffile
from conftest import GRAND, attendre, pret

from depoli import copie, rendu, systeme, textes
from depoli.lecture import erreurs, fichier, memoire, segments, zones
from depoli.orientation import DROITE, GAUCHE, MIROIR_H, MIROIR_V, orienter, poser
from outils import fichiers_de, ralentir


@pytest.fixture(autouse=True)
def petites_tuiles(monkeypatch):
    monkeypatch.setattr(copie, 'TUILE', 64)


def pages(chemin):
    """(pleine définition, réductions, page principale) relues sans le code testé."""
    with tifffile.TiffFile(chemin) as t:
        assert len(t.pages) == 1    # les réductions sont en SubIFD, pas en pages à part
        premiere = t.pages.first
        assert premiere.is_tiled and all(p.is_tiled and p.subfiletype == 1 for p in premiere.pages or ())
        return premiere.asarray(), [p.asarray() for p in premiere.pages or ()], premiere.tags


def lecture_impossible(chemin):
    """La description que reçoit la copie quand le fichier ne s'affiche pas."""
    with pytest.raises(erreurs.TropGrand) as e:
        fichier.charger(chemin)
    return e.value.image


@pytest.fixture
def sans_place(monkeypatch):
    """Mémoire juste suffisante pour la copie, pas pour afficher une image de 2000 x 3000 en 16 bits."""
    monkeypatch.setattr(systeme, 'memoire_disponible', lambda: memoire.RESERVE + 20_000_000)
    monkeypatch.setattr(fichier, 'DIRECT', 0)


DISPOSITIONS = {
    'lignes': {'rowsperstrip': 1, 'compression': 'deflate', 'predictor': True},
    'bandes': {'rowsperstrip': 100, 'compression': 'deflate'},
    'tuiles': {'tile': (128, 128), 'compression': 'deflate'},
    'une_bande': {},    # non compressé, tout en une bande
    'une_bande_grand_boutiste': {'byteorder': '>'},
}


@pytest.mark.parametrize('disposition', DISPOSITIONS)
def test_e12_05_identique_au_pixel_pres(ecrire, tmp_path, disposition):
    a = fabrique.lisse(300, 517)
    source = ecrire('a.tif', a, icc_=fabrique.profil('adobe'), **DISPOSITIONS[disposition])
    sortie = copie.enregistrer(fichier.charger(source), tmp_path / 'c.tif', rapide=True)
    pleine, reduites, balises = pages(sortie)
    np.testing.assert_array_equal(pleine, a)
    assert [r.shape[:2] for r in reduites] == [(150, 259), (75, 130), (38, 65), (19, 33)]
    assert balises.valueof(34675) == fabrique.profil('adobe') and balises.valueof(274) == 1
    assert fichiers_de(tmp_path) == ['a.tif', 'c.tif']


@pytest.mark.parametrize('nom', ['srgb', 'adobe', 'rec2020'])
@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
def test_e12_05_reductions_en_lumiere_lineaire(ecrire, tmp_path, nom, dtype):
    """Damier noir et blanc : la moitié de la lumière, pas la moitié du code."""
    maxi = np.iinfo(dtype).max
    a = np.zeros((256, 256, 3), dtype)
    a[::2, ::2] = a[1::2, 1::2] = maxi
    a[:, 128:] = fabrique.hasard(256, 128, dtype=dtype)
    source = ecrire('a.tif', a, icc_=fabrique.profil(nom))
    _, reduites, _ = pages(copie.enregistrer(fichier.charger(source), tmp_path / 'c.tif', rapide=True))
    courbe, inverse = reference.ESPACES[nom]['courbe']
    lineaire = courbe(a / maxi)
    for reduite in reduites[:2]:
        h, w = lineaire.shape[:2]
        lineaire = lineaire.reshape(h // 2, 2, w // 2, 2, 3).mean((1, 3))
        attendu = inverse(lineaire) * maxi
        assert np.abs(reduite - attendu).max() <= (1 if dtype == np.uint8 else 8)
    demi = inverse(np.array(.5)) * maxi
    assert abs(int(reduites[0][0, 0, 0]) - demi) <= 1


def test_e12_05_alpha_non_associe(ecrire, tmp_path):
    """La couleur d'un pixel transparent ne salit pas ses voisins réduits."""
    a = np.zeros((128, 128, 4), np.uint8)
    a[::2] = 200, 100, 50, 255
    a[1::2] = 0, 255, 0, 0
    source = ecrire('a.tif', a)
    pleine, reduites, _ = pages(copie.enregistrer(fichier.charger(source), tmp_path / 'c.tif', rapide=True))
    np.testing.assert_array_equal(pleine, a)
    assert np.abs(reduites[0].astype(int) - [200, 100, 50, 128]).max() <= 1


@pytest.mark.parametrize('pose', [DROITE, MIROIR_H, MIROIR_V, (-1, 0, 0, -1)])
@pytest.mark.parametrize('orientation', [1, 3, 6])
def test_e12_05_pose_et_orientation_depuis_le_fichier(ecrire, tmp_path, pose, orientation):
    """Fichier hors mémoire, en tuiles : quarts de tour et retournements par morceaux."""
    a = fabrique.lisse(300, 517)
    source = ecrire('a.tif', a, orientation=orientation, tile=(64, 64))
    image = fichier.charger(source, annule=budget(20_000))
    assert isinstance(image, zones.ImageZones)
    pleine, _, _ = pages(copie.enregistrer(image, tmp_path / 'c.tif', pose, rapide=True))
    np.testing.assert_array_equal(pleine, poser(orienter(a, orientation), pose))


@pytest.mark.parametrize('pose', [DROITE, GAUCHE, MIROIR_H, MIROIR_V, (-1, 0, 0, -1), (0, 1, 1, 0), (0, -1, -1, 0)])
@pytest.mark.parametrize('nc', [1, 3, 4])
def test_e12_05_niveaux_d_une_copie_pivotee(ecrire, tmp_path, pose, nc):
    """Chaque niveau réduit est celui de la copie droite, pivoté. Côtés pairs jusqu'au dernier niveau."""
    image = fichier.charger(ecrire('a.tif', fabrique.hasard(1024, 2048, nc)))
    droite = pages(copie.enregistrer(image, tmp_path / 'd.tif', rapide=True))[1]
    pivotee = pages(copie.enregistrer(image, tmp_path / 'p.tif', pose, rapide=True))[1]
    assert len(droite) == len(pivotee) >= 2
    for a, b in zip(droite, pivotee, strict=True):
        a, b = (x.reshape(*x.shape[:2], -1).astype(int) for x in (a, b))
        assert np.abs(poser(a, pose) - b).max() <= 1


def budget(octets):
    suivi = threading.Event()
    suivi.budget = octets
    return suivi


@pytest.mark.parametrize('disposition', DISPOSITIONS)
def test_e12_05_depuis_un_fichier_plus_grand_que_la_memoire(ecrire, tmp_path, monkeypatch, sans_place, disposition):
    a = fabrique.lisse(2000, 3000)
    source = ecrire('a.tif', a, **DISPOSITIONS[disposition])
    if disposition == 'tuiles':    # tuilé sans pyramide : il s'affiche, lu par zones
        image = fichier.charger(source)
    else:
        image = lecture_impossible(source)
    lues, vraie = [], segments.Plan.lire

    def lire(plan, fd, x0, y0, x1, y1, *reste):
        lues.append((y1 - y0) * (x1 - x0))
        return vraie(plan, fd, x0, y0, x1, y1, *reste)

    monkeypatch.setattr(segments.Plan, 'lire', lire)
    sortie = copie.enregistrer(image, tmp_path / 'c.tif', rapide=True)
    np.testing.assert_array_equal(pages(sortie)[0], a)
    assert len(lues) > 1 and max(lues) < 2000 * 3000 // 3    # jamais l'image entière


def test_e12_05_tons_comme_la_copie_ordinaire(ecrire, tmp_path):
    source = ecrire('a.tif', fabrique.lisse(300, 517), icc_=fabrique.profil('adobe'))
    reglages = rendu.Reglages(exposition=.7, contraste=20, negatif=True)
    image = fichier.charger(source)
    ordinaire = copie.enregistrer(image, tmp_path / 'o.tif', DROITE, reglages)
    rapide = copie.enregistrer(image, tmp_path / 'r.tif', DROITE, reglages, rapide=True)
    np.testing.assert_array_equal(pages(rapide)[0], tifffile.imread(ordinaire))


def test_e12_05_gris_et_metadonnees(ecrire, tmp_path):
    a = fabrique.hasard(200, 300, 1, np.uint16)
    source = tmp_path / 'a.tif'
    tifffile.imwrite(source, a[:, :, 0], resolution=(400, 400), resolutionunit='INCH',
                     extratags=[(315, 's', 0, 'Auteur', True)])
    pleine, reduites, balises = pages(copie.enregistrer(fichier.charger(source), tmp_path / 'c.tif', rapide=True))
    np.testing.assert_array_equal(pleine, a[:, :, 0])
    assert balises.valueof(315) == 'Auteur' and balises.valueof(282) == (400, 1) and reduites[-1].ndim == 2


def test_e12_05_bandes_compressees_trop_grandes(ecrire, sans_place, monkeypatch):
    monkeypatch.setattr(zones, 'SEGMENT_MAXI', 1000)
    source = ecrire('a.tif', fabrique.lisse(2000, 3000), compression='deflate', rowsperstrip=2000)
    with pytest.raises(erreurs.TropGrand, match=textes.BANDES_TROP_GRANDES) as e:
        fichier.charger(source)
    assert e.value.image is None


def test_e12_05_quart_de_tour_en_bandes_refuse(ecrire, sans_place):
    """Refus dit dès le message : aucune copie n'est proposée."""
    source = ecrire('a.tif', fabrique.lisse(2000, 3000), orientation=6, rowsperstrip=1, compression='deflate')
    with pytest.raises(erreurs.TropGrand, match=textes.ROTATION_BANDES) as e:
        fichier.charger(source)
    assert e.value.image is None


def test_e12_05_place_verifiee_avant_d_ecrire(ecrire, tmp_path, monkeypatch):
    source = ecrire('a.tif', fabrique.hasard(1000, 1000))
    Usage = namedtuple('Usage', 'total used free')
    monkeypatch.setattr(shutil, 'disk_usage', lambda d: Usage(0, 0, 2_000_000))
    monkeypatch.setattr(copie, '_ecrire_tuiles', None)    # rien ne s'écrit
    with pytest.raises(copie.Echec, match=r'^Place nécessaire : 0,0 Go au plus, libre : 0,0 Go$'):
        copie.enregistrer(fichier.charger(source), tmp_path / 'c.tif', rapide=True)
    assert fichiers_de(tmp_path) == ['a.tif']


@pytest.mark.parametrize('quand', [1, 40, 'relecture'])
def test_e12_05_annulation_nettoie(ecrire, tmp_path, monkeypatch, quand):
    source = ecrire('a.tif', fabrique.hasard(1000, 1000))
    annule, parts = threading.Event(), []

    def avancer(part):
        parts.append(part)
        if quand == 'relecture' and part > .8:
            annule.set()

    if quand != 'relecture':
        ralentir(monkeypatch, annule.set, quand)
    with pytest.raises(erreurs.Annule):
        copie.enregistrer(fichier.charger(source), tmp_path / 'c.tif', annule=annule, rapide=True, avancer=avancer)
    assert fichiers_de(tmp_path) == ['a.tif'] and parts == sorted(parts)


def test_e12_05_relecture_de_controle(ecrire, tmp_path, monkeypatch):
    source = ecrire('a.tif', fabrique.hasard(300, 300))
    vraie = segments.Plan.lire_segment

    def abimee(plan, fd, k):
        bloc, *reste = vraie(plan, fd, k)
        return (bloc ^ 1 if plan.largeur < 300 else bloc), *reste    # une réduction relue de travers

    monkeypatch.setattr(segments.Plan, 'lire_segment', abimee)
    image = fichier.charger(source)
    with pytest.raises(copie.Echec, match=textes.VERIFICATION):
        copie.enregistrer(image, tmp_path / 'c.tif', rapide=True)
    assert fichiers_de(tmp_path) == ['a.tif']


def test_e12_05_jamais_d_ecrasement(ecrire, tmp_path):
    source = ecrire('a.tif', fabrique.hasard(100, 100))
    image = fichier.charger(source)
    with pytest.raises(copie.Echec, match=textes.NOM_PRIS):
        copie.enregistrer(image, source, rapide=True)


def test_e12_05_la_copie_s_ouvre_par_zones(fenetre, qtbot, ecrire, tmp_path, monkeypatch):
    a = fabrique.lisse(900, 1300)
    source = ecrire('a.tif', a)
    sortie = copie.enregistrer(fichier.charger(source), tmp_path / 'c.tif', rapide=True)
    w = fenetre(sortie, budget=1_000_000)
    pret(qtbot, w)
    assert isinstance(w.vue.image, zones.ImageZones) and sorted(w.vue.image.plans) == [0, 1, 2, 3, 4, 5]


# dans la fenêtre
def test_e12_03_message_et_copie_sans_affichage(fenetre, qtbot, ecrire, tmp_path, sans_place):
    a = fabrique.lisse(2000, 3000)
    source = ecrire('a.tif', a, rowsperstrip=1, compression='deflate')
    w = fenetre(source)
    assert w.vue.image is None
    lignes = w.vue.message.split('\n')
    assert lignes[:2] == ['a.tif', 'Image de 3000 × 2000 pixels, TIFF sans tuiles ni pyramide']
    assert lignes[2].startswith('Mémoire nécessaire : 0,0 Go, disponible : 0,0 Go')
    assert lignes[3] == textes.RAPIDE_AFFICHE
    assert w.flottants.b_rapide.isVisible() and w.copies.possible()
    w.flottants.b_rapide.click()
    d = w.copies.dialogue
    assert d.c_rapide.isChecked() and not d.c_rapide.isEnabled() and not d.c_rotation.isEnabled()
    d.destination = str(tmp_path / 'c.tif')
    d._dire()
    d.accept()
    qtbot.waitUntil(lambda: not w.copies.ecriture.occupe(), timeout=10000)
    np.testing.assert_array_equal(pages(tmp_path / 'c.tif')[0], a)
    assert w.flottants.avis.texte.text() == textes.COPIE_FAITE.format('c.tif')


def test_e12_05_option_du_dialogue_et_avancement(fenetre, qtbot, ecrire, tmp_path):
    source = ecrire('a.tif', fabrique.hasard(600, 800))
    w = fenetre(source, budget=GRAND)
    attendre(qtbot, w)
    w.copies.ouvrir()
    d = w.copies.dialogue
    assert d.c_rapide.isEnabled() and not d.c_rapide.isChecked() and not w.flottants.b_rapide.isVisible()
    d.c_rapide.setChecked(True)
    d.destination = str(tmp_path / 'c.tif')
    d._dire()
    vus = []
    w.copies.ecriture.avance.connect(vus.append)
    d.accept()
    qtbot.waitUntil(lambda: not w.copies.ecriture.occupe() and os.path.exists(d.destination), timeout=10000)
    assert len(vus) > 3 and vus == sorted(vus)
    assert pages(tmp_path / 'c.tif')[1]
