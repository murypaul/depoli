"""E21.3 : XCF. Les fichiers sont écrits par GIMP, sans écran, et comparés à sa propre fusion des calques."""
import os
import shutil
import struct
import subprocess

import numpy as np
import pytest
from PIL import Image

from depoli import copie, textes
from depoli.lecture import erreurs, fichier

pytestmark = pytest.mark.skipif(not shutil.which('gimp-console'), reason='gimp-console absent')

L, H = 150, 90
NORMAL, ANCIEN, MULTIPLIER = 28, 0, 30
# nom : (mode de l'image, précision, [(largeur, hauteur, x, y, opacité, mode, couleur, masque)] du fond au dessus)


def _plein(mode, couleur, masque=False):
    return (L, H, 0, 0, 100, mode, couleur, masque)


def _haut(opacite, mode, couleur):
    return (80, 50, 40, 20, opacite, mode, couleur, False)


BLEU, JAUNE = (30, 90, 200), (220, 200, 40)
CAS = {
    'normal': (0, 150, [_plein(NORMAL, BLEU), _haut(60, NORMAL, JAUNE),
                        (70, 70, -10, -5, 45, NORMAL, (10, 250, 30), False)]),
    'ancien': (0, 150, [_plein(ANCIEN, BLEU), _haut(60, ANCIEN, JAUNE)]),
    'transparent': (0, 150, [(100, 60, 0, 0, 50, NORMAL, (200, 30, 40), False), _haut(70, NORMAL, (20, 100, 240))]),
    'masque': (0, 150, [_plein(NORMAL, BLEU), _plein(NORMAL, (240, 240, 240), True)]),
    'gris': (1, 150, [_plein(NORMAL, (60, 60, 60)), _haut(40, NORMAL, (230, 230, 230))]),
    'seize': (0, 250, [_plein(NORMAL, BLEU), _haut(60, NORMAL, JAUNE)]),
    'produit': (0, 150, [_plein(NORMAL, BLEU), _haut(100, MULTIPLIER, JAUNE)]),
}


def _script(dossier, nom):
    base, precision, calques = CAS[nom]
    s = f'(let* ((img (car (gimp-image-new-with-precision {L} {H} {base} {precision}))))'
    for k, (w, h, x, y, opacite, mode, couleur, masque) in enumerate(calques):
        applique = ('(let* ((m (car (gimp-layer-create-mask l 0)))) (gimp-layer-add-mask l m)'
                    ' (gimp-edit-blend m 0 0 0 100 0 0 FALSE FALSE 1 0 TRUE 0 0 150 0))' if masque else '')
        s += (f'(let* ((l (car (gimp-layer-new img {w} {h} {1 if base == 0 else 3} "c{k}" {opacite} {mode}))))'
              f' (gimp-image-insert-layer img l 0 0) (gimp-layer-set-offsets l {x} {y})'
              f" (gimp-context-set-background '({' '.join(map(str, couleur))})) (gimp-drawable-fill l 1)"
              f" (gimp-context-set-foreground '(0 0 0)) (gimp-context-set-background '(255 255 255)) {applique})")
    return (s + f'(gimp-xcf-save 1 img (car (gimp-image-get-active-layer img)) "{dossier}/{nom}.xcf" "x")'
            ' (let* ((p (car (gimp-image-duplicate img))) (l (car (gimp-image-merge-visible-layers p 1))))'
            f' (gimp-layer-resize-to-image-size l) (file-png-save-defaults 1 p l "{dossier}/{nom}.png" "x")))')


@pytest.fixture(scope='module')
def gimp(tmp_path_factory):
    dossier = tmp_path_factory.mktemp('xcf')
    env = {k: v for k, v in os.environ.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY')}
    env['GIMP2_DIRECTORY'] = str(dossier / 'reglages')
    scripts = [x for nom in CAS for x in ('-b', _script(dossier, nom))]
    subprocess.run(['gimp-console', '-idf', *scripts, '-b', '(gimp-quit 0)'], env=env, capture_output=True,
                   timeout=300)
    return dossier


@pytest.mark.parametrize('nom', [n for n in CAS if n != 'produit'])
def test_e21_3_xcf_comme_gimp(gimp, nom):
    image = fichier.charger(gimp / f'{nom}.xcf')
    reference = np.array(Image.open(gimp / f'{nom}.png'))
    reference = reference[..., None] if reference.ndim == 2 else reference
    valeurs = image.origine.valeurs.astype(int)
    if valeurs.max() > 255 and reference.dtype == np.uint8:
        valeurs = np.rint(valeurs / 257).astype(int)
    if reference.shape[2] == valeurs.shape[2] + 1:    # alpha plein, que GIMP garde
        assert (reference[..., -1] == 255).all()
        reference = reference[..., :-1]
    assert valeurs.shape == reference.shape
    visibles = reference[..., -1] > 0 if reference.shape[2] in (2, 4) else np.ones((H, L), bool)
    assert np.abs(valeurs - reference)[visibles].max() <= 1
    assert image.origine.mention == textes.XCF_COMPOSE.format(len(CAS[nom][2]))
    assert copie.empeche(image) == textes.COPIE_XCF


def test_e21_3_xcf_autre_mode_refuse(gimp):
    with pytest.raises(erreurs.Illisible) as e:
        fichier.charger(gimp / 'produit.xcf')
    assert str(e.value) == textes.XCF_MODE.format(MULTIPLIER)


@pytest.mark.parametrize('espace', [3, 4])
def test_e21_3_xcf_autre_espace_de_fusion_refuse(gimp, tmp_path, espace):
    entier = (gimp / 'normal.xcf').read_bytes()
    entete = struct.pack('>II', 36, 4)    # espace de composition du calque
    k = entier.index(entete) + len(entete)
    (tmp_path / 'a.xcf').write_bytes(entier[:k] + struct.pack('>i', espace) + entier[k + 4:])
    with pytest.raises(erreurs.Illisible) as e:
        fichier.charger(tmp_path / 'a.xcf')
    assert str(e.value) == textes.XCF_MODE.format(NORMAL)


def test_e21_3_xcf_tronque_et_abime(gimp, tmp_path):
    entier = (gimp / 'normal.xcf').read_bytes()
    rng = np.random.default_rng(2)
    # la fin du fichier ne porte que des niveaux réduits factices : couper plus haut
    essais = [entier[:n] for n in (9, 20, 60, 200, len(entier) // 2, len(entier) - 120)]
    for _ in range(80):
        abime = bytearray(entier)
        for k in rng.integers(9, len(abime), 4):
            abime[k] = rng.integers(0, 256)
        essais.append(bytes(abime))
    for n, contenu in enumerate(essais):
        (tmp_path / 'a.xcf').write_bytes(contenu)
        try:
            fichier.charger(tmp_path / 'a.xcf')
        except erreurs.Illisible as e:
            assert str(e)
        else:
            assert n >= 6, 'un fichier tronqué s’est ouvert'
