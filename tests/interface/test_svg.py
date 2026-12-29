"""E21.4 : SVG dessiné à l'échelle de l'affichage, sans accès au réseau ni à d'autres fichiers."""
import base64
import gzip
import io
import socket

import numpy as np
import pytest
from conftest import pret
from fabrique import damier
from PIL import Image
from PySide6.QtCore import QByteArray, QPointF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from depoli import copie, rendu, textes
from depoli.lecture import dossier, erreurs, fichier, vectoriel
from outils import touche

ENTETE = '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '


def svg(chemin, corps, taille='width="200" height="100"'):
    chemin.write_text(f'{ENTETE}{taille}>{corps}</svg>')
    return chemin


def cause(chemin):
    with pytest.raises(erreurs.Illisible) as e:
        fichier.charger(chemin)
    return str(e.value)


def png(couleur, taille=(20, 20)):
    flux = io.BytesIO()
    Image.new('RGB', taille, couleur).save(flux, 'PNG')
    return flux.getvalue()


def test_e21_4_dimensions_et_etat(qapp, tmp_path):
    chemin = svg(tmp_path / 'a.svg', '<rect width="50" height="100" fill="#ff0000"/>')
    image = fichier.charger(chemin)
    assert image.vectoriel and (image.largeur, image.hauteur) == (200, 100)
    assert image.dire_profondeur() == textes.DESSIN and image.valeur(1, 1) is None
    assert copie.empeche(image) == textes.COPIE_DESSIN
    assert str(chemin) in dossier.lister(str(chemin)) and '*.svg' in textes.FILTRE
    (tmp_path / 'b.svgz').write_bytes(gzip.compress(chemin.read_bytes()))
    assert fichier.charger(tmp_path / 'b.svgz').compression == 'gzip'
    (tmp_path / 'c.txt').write_bytes(chemin.read_bytes())    # au contenu
    assert fichier.charger(tmp_path / 'c.txt').vectoriel


def test_e21_4_net_a_tout_zoom(qapp, tmp_path):
    """Au zoom 40, le bord d'un disque tient sur un pixel d'écran : le dessin est retracé, pas agrandi."""
    image = fichier.charger(svg(tmp_path / 'a.svg', '<rect width="200" height="100" fill="white"/>'
                                '<rect x="100" width="100" height="100" fill="black"/>'))
    ecran = rendu.Ecran()
    a = [1 / 40, 0, 99.0, 0, 1 / 40, 50]
    rendu.rendre(image, ecran, a, 80, 40, 128)
    assert image.approche
    for cle in image.a_lire():
        image.lire_segment(cle)
    tampon = rendu.rendre(image, ecran, a, 80, 40, 128)
    assert not image.approche
    gris = tampon & 255
    assert set(np.unique(gris[:, :40])) == {255} and set(np.unique(gris[:, 40:])) == {0}


FUITES = [
    '<image width="200" height="100" xlink:href="{rouge}"/>',
    '<image width="200" height="100" href="{rouge}"/>',
    '<image width="200" height="100" xlink:href="file://{rouge}"/>',
    '<image width="200" height="100" xlink:href="rouge.png"/>',
    '<image width="200" height="100" xlink:href="data:image/svg+xml;base64,{interne}"/>',
    '<image width="200" height="100" xlink:href="  {rouge}  "/>',
    '<foreignObject><image width="200" height="100" href="{rouge}"/></foreignObject>'
    '<image width="200" height="100" xlink:href="http://127.0.0.1:{port}/x.png"/>',
]


@pytest.mark.parametrize('modele', FUITES)
def test_e21_4_aucune_reference_externe(qapp, tmp_path, monkeypatch, modele):
    (tmp_path / 'rouge.png').write_bytes(png((255, 0, 0)))
    interne = base64.b64encode((ENTETE + 'width="20" height="20"><image width="20" height="20" xlink:href="'
                                f'{tmp_path}/rouge.png"/></svg>').encode()).decode()
    ecoute = socket.socket()
    ecoute.bind(('127.0.0.1', 0))
    ecoute.listen()
    ecoute.setblocking(False)
    monkeypatch.chdir(tmp_path)    # un nom relatif se résoudrait ici
    corps = modele.format(rouge=tmp_path / 'rouge.png', interne=interne, port=ecoute.getsockname()[1])
    image = fichier.charger(svg(tmp_path / 'a.svg', corps))
    assert not image.fond.any()
    assert image.mention.startswith(textes.REFERENCES_IGNOREES.split('{')[0])
    assert str(tmp_path).encode() not in image.donnees and b'http://127' not in image.donnees
    with pytest.raises(BlockingIOError):
        ecoute.accept()
    ecoute.close()


def test_e21_4_qtsvg_seul_lirait_le_fichier(qapp, tmp_path):
    """Ce que la réécriture empêche est réel."""
    (tmp_path / 'rouge.png').write_bytes(png((255, 0, 0)))
    octets = (ENTETE + f'width="20" height="20"><image width="20" height="20" xlink:href="{tmp_path}/rouge.png"/>'
              '</svg>').encode()
    image = QImage(20, 20, QImage.Format_RGBA8888)
    image.fill(0)
    p = QPainter(image)
    QSvgRenderer(QByteArray(octets)).render(p)
    p.end()
    assert image.pixelColor(10, 10).red() == 255


def test_e21_4_image_incluse_et_styles(qapp, tmp_path):
    inclus = base64.b64encode(png((0, 255, 0))).decode()
    image = fichier.charger(svg(tmp_path / 'a.svg', f'<image width="200" height="100" preserveAspectRatio="none" '
                                                    f'xlink:href="data:image/png;base64,{inclus}"/>'))
    assert image.fond[50, 100].tolist() == [0, 255, 0, 255] and not image.mention
    corps = ('<style>@import url("http://exemple.invalid/a.css"); .a{fill:url(http://exemple.invalid/b)}</style>'
             '<defs><linearGradient id="g"><stop stop-color="blue"/></linearGradient></defs>'
             '<rect width="200" height="100" fill="url(#g)"/>')
    image = fichier.charger(svg(tmp_path / 'b.svg', corps))
    assert b'invalid' not in image.donnees and image.fond[50, 100].tolist() == [0, 0, 255, 255]


def test_e21_4_bornes(qapp, tmp_path, monkeypatch):
    bombe = '<g id="a0"><rect width="1" height="1"/></g>' + ''.join(
        f'<g id="a{k}">' + f'<use xlink:href="#a{k - 1}"/>' * 10 + '</g>' for k in range(1, 9))
    assert cause(svg(tmp_path / 'a.svg', bombe)) == textes.SVG_COMPLEXE
    assert cause(svg(tmp_path / 'b.svg', '<g id="x"><use xlink:href="#x"/></g>')) == textes.SVG_COMPLEXE
    assert cause(svg(tmp_path / 'c.svg', '<g>' * 500 + '</g>' * 500)) == textes.SVG_COMPLEXE
    entites = '<!ENTITY a "aaaaaaaaaa">' + ''.join(
        f'<!ENTITY {n} "{f"&{p};" * 10}">' for p, n in zip('abcdefgh', 'bcdefghi', strict=True))
    (tmp_path / 'd.svg').write_text(f'<!DOCTYPE svg [{entites}]>{ENTETE}width="9" height="9"><text>&i;</text></svg>')
    assert cause(tmp_path / 'd.svg')
    (tmp_path / 'e.svgz').write_bytes(gzip.compress(b' ' * (vectoriel.OCTETS_MAXI + 100)))
    assert cause(tmp_path / 'e.svgz') == textes.SVG_COMPLEXE
    assert cause(svg(tmp_path / 'f.svg', '', taille='width="9000000" height="9"'))
    assert cause(svg(tmp_path / 'g.svg', '<rect', taille=''))
    entier = svg(tmp_path / 'h.svg', '<rect width="9" height="9"/>').read_bytes()
    for n in (0, 4, 30, len(entier) - 3):
        (tmp_path / 'i.svg').write_bytes(entier[:n])
        assert cause(tmp_path / 'i.svg')


def test_e21_4_dans_la_fenetre(fenetre, qtbot, tmp_path, ecrire):
    ecrire('z.png', damier(40, 60))
    chemin = svg(tmp_path / 'a.svg', '<circle cx="12" cy="12" r="10" fill="black"/>', 'width="24" height="24"')
    w = fenetre(chemin)
    image = w.vue.image
    assert image.vectoriel and w.vue.zoom() > 5    # agrandi à la fenêtre
    qtbot.waitUntil(lambda: not image.a_lire() and not image.etat[0])
    w.vue.actualiser()
    w.vue.pointeur = QPointF(w.vue.width() / 2, w.vue.height() / 2)
    w.vue.actualiser()
    assert not w.etat.pixel.text()
    assert textes.DESSIN in w.etat.dimensions.text()
    w.vue.zoomer(4)
    qtbot.waitUntil(lambda: not image.a_lire())
    w.vue.un_pour_un()
    w.basculer_infos()
    assert dict(w.infos.lignes)[textes.PROFONDEUR_LIGNE] == textes.DESSIN
    assert w.infos.histogramme is not None and not w.infos.ecretees.isEnabled()
    assert not w.vue.rognage.possible()
    w.vue.contraster(50)
    w.vue.decorreler(True)
    w.vue.actualiser()
    touche(w, Qt.Key_Right)
    pret(qtbot, w)
    assert not w.vue.image.vectoriel


def test_e21_4_en_comparaison(fenetre, qtbot, tmp_path, ecrire):
    ecrire('b.png', damier(100, 200))
    chemin = svg(tmp_path / 'a.svg', '<rect width="200" height="100" fill="white"/>')
    w = fenetre(chemin)
    w.comparer(str(tmp_path / 'b.png'))
    w.vue.disposer('difference')
    pret(qtbot, w)
    qtbot.waitUntil(lambda: None not in w.vue.images)
    dessin = next(i for i in w.vue.images if i.vectoriel)
    qtbot.waitUntil(lambda: not dessin.a_lire())
    w.vue.actualiser()
    assert w.vue.composer()
