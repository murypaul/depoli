"""Lecture des fichiers RTI contre des références écrites d'après les formats."""
import json

import fabrique_rti as f
import numpy as np
import pytest
from conftest import empreinte
from fabrique_rti import H, W, fabriquer

from depoli import systeme
from depoli.lecture import erreurs, fichier, memoire

LUMIERES = [(0.0, 0.0), (.5, .3), (-.6, -.4), (.1, -.9), (1.0, 0.0)]






VARIANTES = ['ptm-lrgb', 'ptm-lrgb-1.1', 'ptm-rgb', 'ptm-jpeg', 'hsh-ordre1', 'hsh-ordre2', 'hsh-ordre3',
             'relight-ptm-rgb', 'relight-ptm-lrgb', 'relight-hsh-rgb', 'relight-hsh-lrgb', 'relight-rbf-mycc']


@pytest.mark.parametrize('variante', VARIANTES)
def test_formats(tmp_path, variante):
    chemin, reference = fabriquer(tmp_path, variante)
    avant = empreinte(chemin)
    image = fichier.charger(chemin)
    assert (image.largeur, image.hauteur) == (W, H) and image.sans_profil
    for lumiere in LUMIERES:
        rendu = image.calculer(0, (0, 0, W, H), lumiere).astype(int)
        attendu = reference(lumiere)
        ecart = np.abs(rendu - attendu)
        assert ecart.max() <= 2, (lumiere, ecart.max(), np.argwhere(ecart > 2)[:3])
    assert image.eclairer((.5, .3)).valeur(7, 5) == list(image.calculer(0, (0, 0, W, H), (.5, .3))[5, 7])
    assert attendu.std() > 5    # la référence n'est pas une image unie
    assert empreinte(chemin) == avant


def _messages(tmp_path):
    bon = tmp_path / 'bon.ptm'
    f.ecrire_ptm(bon, f.aleatoire(6, H, W), np.zeros((H, W, 3), np.uint8))
    hsh = tmp_path / 'bon.rti'
    f.ecrire_hsh(hsh, f.aleatoire(27, H, W).reshape(3, 9, H, W))
    octets, rt = bon.read_bytes(), hsh.read_bytes()
    dims = f'{W}\n{H}\n'.encode()
    cas = {'tronque.ptm': octets[:-100], 'enorme.ptm': octets.replace(dims, b'100000\n100000\n'),
           'absurde.ptm': octets.replace(dims, b'-4\n30\n'), 'mots.ptm': octets.replace(dims, b'abc\n30\n'),
           'vide.ptm': b'', 'autre.ptm': b'PTM_1.2\nPTM_FORMAT_LUM\n3\n3\n', 'tete.rti': rt[:30],
           'tronque.rti': rt[:-1], 'enorme.rti': rt.replace(f'{W} {H} 3'.encode(), b'99999 99999 3'),
           'sh.rti': rt.replace(b'synthese\n3\n', b'synthese\n4\n'), 'seize.rti': rt.replace(b'9 2 1', b'16 2 1'),
           'binaire.hsh': bytes(range(256)) * 10}
    for nom, contenu in cas.items():
        (tmp_path / nom).write_bytes(contenu)
    f.relight(tmp_path / 'r', f.aleatoire(9, H, W), 'ptm', 'lrgb')
    info = json.loads((tmp_path / 'r' / 'info.json').read_text())
    infos = {'pas_relight': '{"nom": "x"}', 'liste': '[1, 2]', 'casse': '{',
             'rbf_rgb': json.dumps(info | {'type': 'rbf', 'colorspace': 'rgb'}),
             'plans': json.dumps(info | {'nplanes': 10**9}),
             'geant': json.dumps(info | {'width': 10**6, 'height': 10**6}),
             'taille': json.dumps(info | {'width': W + 1}),
             'sans_echelle': json.dumps(info | {'materials': []})}
    for nom, texte in infos.items():
        d = tmp_path / nom
        d.mkdir()
        (d / 'info.json').write_text(texte)
        for p in (tmp_path / 'r').glob('plane_*'):
            (d / p.name).write_bytes(p.read_bytes())
    (tmp_path / 'sans_plan').mkdir()
    (tmp_path / 'sans_plan' / 'info.json').write_text(json.dumps(info))
    (tmp_path / 'sans_info').mkdir()
    return [tmp_path / n for n in cas] + [tmp_path / n / 'info.json' for n in [*infos, 'sans_plan']] \
        + [tmp_path / 'sans_info']


def test_defauts_en_message(tmp_path):
    for chemin in _messages(tmp_path):
        with pytest.raises(erreurs.Illisible) as e:
            fichier.charger(chemin)
        cause = str(e.value)
        assert cause and 'Error' not in cause, (chemin, cause)




def test_abandon(tmp_path, ptm):
    import threading

    from depoli.lecture.erreurs import Annule

    annule = threading.Event()
    annule.set()
    with pytest.raises(Annule):
        fichier.charger(ptm[0], annule)


def test_memoire_controlee(tmp_path, ptm, monkeypatch):
    monkeypatch.setattr(systeme, 'memoire_disponible', lambda: memoire.RESERVE + 100)
    with pytest.raises(erreurs.Illisible, match='mémoire disponible'):
        fichier.charger(ptm[0])


def test_projet_relightlab(tmp_path):
    chemin = tmp_path / 'a.relight'
    chemin.write_text('{"application": "RelightLab", "images": []}')
    with pytest.raises(erreurs.Illisible, match='Projet RelightLab'):
        fichier.charger(str(chemin))
