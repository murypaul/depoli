"""Menu « ? », fenêtre de mise à jour et « À propos » (E11.4, E11.5)."""
import io
import threading

import faux_github as faux
import pytest
from PySide6.QtCore import Qt

import depoli
from depoli import miseajour, textes
from depoli.interface import bureau
from depoli.interface.miseajour import MiseAJour
from outils import touche


@pytest.fixture(autouse=True)
def version_1_0_0(monkeypatch, tmp_path):
    monkeypatch.setattr('depoli.__version__', '1.0.0')
    monkeypatch.setenv('XDG_STATE_HOME', str(tmp_path / 'etat'))


def boite(fenetre, qtbot, monkeypatch, o, app=None):
    monkeypatch.setattr(miseajour, 'installation', lambda: app)
    w = fenetre()
    d = MiseAJour(w, o)
    w.maj = d
    d.montrer()
    return d


def attendre_phase(qtbot, d, phase):
    qtbot.waitUntil(lambda: d.phase == phase, timeout=5000)


def test_e11_04_menu_du_bouton_aide(fenetre, ecrire, monkeypatch):
    demandes = []
    monkeypatch.setattr(miseajour, 'rechercher', lambda o=None: demandes.append(1) or miseajour.Version('1.0.0', ''))
    w = fenetre()    # sans image, le bouton est sur l'écran d'accueil
    w.accueil.b_aide.click()
    actions = w.dernier_menu.actions()
    assert [(a.text(), a.data()) for a in actions] == [('Raccourcis', 'F1'), ('Rechercher une mise à jour…', ''),
                                                       ('À propos de Dépoli', '')]
    assert w.maj is None and not demandes
    actions[1].trigger()
    assert w.maj.isVisible()
    w.maj.fil.join(5)
    assert demandes == [1]


def test_e11_04_a_propos(fenetre, monkeypatch):
    ouvertes = []
    monkeypatch.setattr(bureau, 'ouvrir_adresse', ouvertes.append)
    w = fenetre()
    w.a_propos()
    assert w.apropos.isVisible() and w.apropos.version.text() == 'Version 1.0.0' and not ouvertes
    w.apropos.adresse.click()
    assert ouvertes == ['https://github.com/murypaul/depoli']


@pytest.mark.parametrize('numero', ['1.0.0', '0.9.0'])
def test_e11_04_a_jour(fenetre, qtbot, monkeypatch, numero):
    d = boite(fenetre, qtbot, monkeypatch, faux.ouvreur(faux.publication(numero))[0])
    assert d.message.text() == textes.MAJ_RECHERCHE
    attendre_phase(qtbot, d, 'connue')
    assert d.message.text() == 'Dépoli est à jour (1.0.0)' and not d.action.isVisible()


def test_e11_04_version_disponible_html_des_notes_en_texte_brut(fenetre, qtbot, monkeypatch, tmp_path):
    notes = '<img src="https://exemple.org/x"><b>gras</b>'
    d = boite(fenetre, qtbot, monkeypatch, faux.ouvreur(faux.publication(notes=notes))[0], app=tmp_path)
    attendre_phase(qtbot, d, 'connue')
    assert d.message.text() == 'Version 1.1.0 disponible (installée : 1.0.0)'
    assert d.notes.toPlainText() == notes and d.action.text() == 'Mettre à jour' and d.action.isVisible()
    assert d.message.textFormat() == Qt.PlainText


def test_e11_04_notes_mises_en_forme_sans_rien_charger(fenetre, qtbot, monkeypatch, tmp_path):
    from PySide6.QtGui import QImage

    image = tmp_path / 'x.png'
    QImage(300, 300, QImage.Format_RGB32).save(str(image))
    ouvertes = []
    monkeypatch.setattr(bureau, 'ouvrir_adresse', ouvertes.append)
    notes = (f'### Ajouté\n\n- **Un** `code`\n- Deux\n\n![i]({image}) '
             '![j](https://exemple.org/x.png) [lien](https://exemple.org)')
    d = boite(fenetre, qtbot, monkeypatch, faux.ouvreur(faux.publication(notes=notes))[0], app=tmp_path)
    attendre_phase(qtbot, d, 'connue')
    document = d.notes.document()
    d.notes.grab()
    lignes = d.notes.toPlainText().splitlines()
    assert lignes[:3] == ['Ajouté', 'Un code', 'Deux'] and 'lien' in lignes[3]
    assert document.begin().blockFormat().headingLevel() == 3 and document.begin().next().textList()
    assert document.size().height() < 250    # aucune image à sa taille
    assert not d.notes.textInteractionFlags() & Qt.LinksAccessibleByMouse and not ouvertes


def test_e11_04_clone_l_adresse_au_lieu_de_la_mise_a_jour(fenetre, qtbot, monkeypatch):
    ouvertes = []
    monkeypatch.setattr(bureau, 'ouvrir_adresse', ouvertes.append)
    d = boite(fenetre, qtbot, monkeypatch, faux.ouvreur(faux.publication())[0])
    attendre_phase(qtbot, d, 'connue')
    assert d.action.text() == textes.MAJ_PAGE and not ouvertes
    assert d.adresse.text() == 'https://github.com/murypaul/depoli/releases/tag/v1.1.0'
    d.action.click()
    assert ouvertes == [d.adresse.text()]


def test_e11_04_echec_de_la_recherche(fenetre, qtbot, monkeypatch):
    o = miseajour.ouvreur(faux.Transport({miseajour.API: (404, {}, b'')}))
    d = boite(fenetre, qtbot, monkeypatch, o)
    attendre_phase(qtbot, d, 'echec')
    assert d.message.text() == 'Aucune version publiée' and not d.action.isVisible()


def test_e11_05_installe_puis_le_dit(fenetre, qtbot, monkeypatch, tmp_path):
    d = boite(fenetre, qtbot, monkeypatch, faux.github(faux.archive())[0], app=tmp_path)
    attendre_phase(qtbot, d, 'connue')
    d.action.click()
    attendre_phase(qtbot, d, 'faite')
    assert d.message.text() == "Version 1.1.0 installée. Elle s'ouvrira au prochain lancement."
    d.reject()
    d.montrer()
    assert d.phase == 'faite'


def test_e11_05_echec_dit_la_cause(fenetre, qtbot, monkeypatch, tmp_path):
    d = boite(fenetre, qtbot, monkeypatch, faux.github(faux.archive(), somme='')[0], app=tmp_path)
    attendre_phase(qtbot, d, 'connue')
    d.action.click()
    attendre_phase(qtbot, d, 'echec')
    assert d.message.text() == textes.MAJ_ECHEC.format(textes.MAJ_SANS_SOMME)


class Retenu(io.BytesIO):
    """Corps de réponse qui attend qu'on le libère."""

    def __init__(self, octets):
        super().__init__(octets)
        self.libre = threading.Event()

    def read1(self, n=-1):
        assert self.libre.wait(5)
        return super().read1(n)


@pytest.mark.parametrize('geste', ['Annuler', 'fermer la boîte', 'fermer la fenêtre'])
def test_e11_05_fermeture_pendant_le_telechargement(fenetre, qtbot, monkeypatch, tmp_path, geste):
    temoin = tmp_path / 'temoin'
    octets = faux.archive(installateur=f'touch {temoin}')
    o, transport = faux.github(octets)
    corps = Retenu(octets)
    transport.routes[faux.CDN] = (200, {}, corps)
    d = boite(fenetre, qtbot, monkeypatch, o, app=tmp_path)
    attendre_phase(qtbot, d, 'connue')
    d.action.click()
    assert d.phase == 'telechargement' and d.action.text() == 'Annuler'
    if geste == 'Annuler':
        d.action.click()
    elif geste == 'fermer la boîte':
        touche(d, Qt.Key_Escape)
        assert not d.isVisible()
    else:
        d.parent().close()
        assert not d.isVisible()
    corps.libre.set()
    d.fil.join(5)
    assert not d.fil.is_alive() and not temoin.exists()
    if geste != 'fermer la fenêtre':
        attendre_phase(qtbot, d, 'connue')
    assert depoli.__version__ == '1.0.0'


def test_e11_05_fermeture_pendant_la_recherche(fenetre, qtbot, monkeypatch):
    corps = Retenu(b'{}')
    o = miseajour.ouvreur(faux.Transport({miseajour.API: (200, {}, corps)}))
    d = boite(fenetre, qtbot, monkeypatch, o)
    d.reject()
    corps.libre.set()
    d.fil.join(5)
    qtbot.wait(20)
    assert d.phase == 'repos' and not d.isVisible()
