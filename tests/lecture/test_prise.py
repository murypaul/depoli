"""Prise de vue lue dans l'EXIF, le XMP et l'IPTC (E2.12)."""
import shutil
import subprocess

import fabrique
import numpy as np
import pytest
from PIL import Image

from depoli.lecture import prise
from depoli.lecture.balises import Balises

EXIF = ['-DateTimeOriginal=2025:04:15 09:31:11', '-Artist=Zoé Été', '-Copyright=CC BY', '-Make=Canon',
        '-Model=Canon EOS R5', '-LensModel=RF50mm F1.2 L USM', '-FocalLength=50', '-ExposureTime=1/60',
        '-FNumber=5.6', '-ISO=400', '-Software=Logiciel 1']
ATTENDU = {'Date': '15/04/2025 09:31:11', 'Auteur': 'Zoé Été', 'Droits': 'CC BY', 'Appareil': 'Canon EOS R5',
           'Objectif': 'RF50mm F1.2 L USM', 'Focale': '50 mm', 'Vitesse': '1/60 s', 'Ouverture': 'f/5,6',
           'ISO': '400', 'Logiciel': 'Logiciel 1'}

outil = pytest.mark.skipif(not shutil.which('exiftool'), reason='exiftool absent')


def ecrire(chemin, *options):
    """Fichier sans métadonnée, puis celles d'exiftool."""
    a = fabrique.hasard(20, 30)
    if chemin.suffix == '.heic':
        import pillow_heif

        pillow_heif.from_pillow(Image.fromarray(a)).save(str(chemin))
    else:
        Image.fromarray(a).save(chemin)
    subprocess.run(['exiftool', '-q', '-overwrite_original', *options, str(chemin)], check=True)
    return dict(prise.lire(str(chemin)))


@outil
@pytest.mark.parametrize('nom', ['a.tif', 'a.jpg', 'a.png', 'a.heic'])
def test_e2_12_exif_de_chaque_format(tmp_path, nom):
    assert ecrire(tmp_path / nom, *EXIF) == ATTENDU


@outil
@pytest.mark.parametrize('nom', ['a.tif', 'a.jpg', 'a.png'])
def test_e2_12_champs_du_xmp_seul(tmp_path, nom):
    lues = ecrire(tmp_path / nom, '-XMP-dc:Creator=Zoé', '-XMP-dc:Creator=Max', '-XMP-dc:Rights=CC BY-NC-ND',
                  '-XMP-exif:DateTimeOriginal=2025:06:27 18:09:00+02:00', '-XMP-exif:FNumber=2.8',
                  '-XMP-exif:ExposureTime=0.5', '-XMP-exif:ISO=100', '-XMP-tiff:Model=X100', '-XMP-aux:Lens=Obj 23')
    assert lues == {'Auteur': 'Zoé ; Max', 'Droits': 'CC BY-NC-ND', 'Date': '27/06/2025 18:09:00',
                    'Ouverture': 'f/2,8', 'Vitesse': '1/2 s', 'ISO': '100', 'Appareil': 'X100', 'Objectif': 'Obj 23'}


@outil
def test_e2_12_droits_vides_dans_l_exif_et_champs_qui_se_contredisent(tmp_path):
    lues = ecrire(tmp_path / 'a.tif', '-Copyright= ', '-XMP-dc:Rights=CC BY-NC-ND', '-Artist=Zoé',
                  '-XMP-dc:Creator=zoé', '-IPTC:By-line=Max')
    assert lues == {'Droits': 'CC BY-NC-ND', 'Auteur': 'Zoé / Max'}


@outil
def test_e2_12_ni_gps_ni_date_de_modification(tmp_path):
    assert ecrire(tmp_path / 'a.jpg', '-GPSLatitude=48.5', '-GPSLatitudeRef=N', '-ModifyDate=2025:01:01 00:00:00') == {}
    assert ecrire(tmp_path / 'b.jpg', '-CreateDate=2024:02:03 04:05:06') == {'Numérisation': '03/02/2024 04:05:06'}


@pytest.mark.parametrize('t, texte', [(1 / 60, '1/60 s'), (1 / 8000, '1/8000 s'), (.25, '1/4 s'), (.4, '0,4 s'),
                                      (1, '1 s'), (2.5, '2,5 s'), (30, '30 s'), (10 / 13, '0,8 s'), (.0769, '1/13 s')])
def test_e2_12_vitesse(t, texte):
    assert prise._vitesse(t) == texte


@pytest.mark.parametrize('texte, attendue', [
    ('0000:00:00 00:00:00', ''), ('    :  :     :  :  ', ''), ('2025:13:01 00:00:00', ''), ('n importe quoi', ''),
    ('2025-06-27', '27/06/2025'), ('2025-06-27T18:09:00.12+02:00', '27/06/2025 18:09:00')])
def test_e2_12_date(texte, attendue):
    assert prise._date(texte) == attendue


def test_e2_12_objectif_et_appareil():
    assert prise._objectif([24, 70, 2.8, 2.8]) == '24-70 mm f/2,8' and prise._objectif([60, 60]) == '60 mm'
    assert prise._objectif([]) == '' and prise._appareil('NIKON CORPORATION', 'NIKON D750') == 'NIKON D750'
    assert prise._appareil('Phase One', 'IQ4') == 'Phase One IQ4' and prise._appareil('', '') == ''


def test_e2_12_valeurs_abimees():
    """Dénominateur nul, XMP tronqué, entités, texte démesuré : rien d'inventé, aucune erreur."""
    bombe = b'<!DOCTYPE x [<!ENTITY a "aaaa">]><x:xmpmeta xmlns:x="adobe:ns:meta/">&a;</x:xmpmeta>'
    for xmp in (b'<x:xmpmeta', bombe, b'\xff' * 50, b''):
        b = Balises({700: (1, len(xmp), xmp), 315: (2, 5000, b'a' * 5000)}, {33434: (5, 1, bytes(8))})
        lues = dict(prise.lignes(b))
        assert list(lues) == ['Auteur'] and lues['Auteur'] == 'a' * 5000    # abrégé à l'écran seulement


def test_e2_12_metadonnees_illisibles(tmp_path):
    (tmp_path / 'a.tif').write_bytes(b'II*\0' + b'\xff' * 20)
    assert prise.lire(str(tmp_path / 'a.tif')) is None and prise.lire(str(tmp_path / 'absent')) is None
    Image.fromarray(np.zeros((4, 4), np.uint8)).save(tmp_path / 'b.png')
    assert prise.lire(str(tmp_path / 'b.png')) == []


def test_e2_12_reunir_par_mots_entiers():
    assert prise._reunir('Joanne', 'Ann', 'joanne', '') == 'Joanne / Ann'
    assert prise._reunir('Dupont Martin', 'Martin', '(c) x', '(C) X') == 'Dupont Martin / (c) x'
