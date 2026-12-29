"""NEF : aperçu JPEG intégré."""
import fabrique
import numpy as np
import pytest
from conftest import pret
from fabrique import lisse
from PySide6.QtCore import QPointF, Qt

from depoli import couleur, textes
from depoli.lecture import dossier, erreurs, fichier
from depoli.orientation import orienter
from outils import touche


def nef(chemin, jpeg, taille, orientation=1, espace=2, brut=None):
    """NEF minimal : vignette, aperçu JPEG en SubIFD, matrice brute factice, notes Nikon."""
    import struct

    def ifd(balises, debut):
        """balises : {code: (type, valeurs ou octets)} ; rend l'IFD et ses données, placés à `debut`."""
        formats = {3: 'H', 4: 'I', 7: 'B'}
        tete, suite = b'', b''
        apres = debut + 2 + 12 * len(balises) + 4
        for code, (genre, v) in sorted(balises.items()):
            donnees = v if genre == 7 else struct.pack(f'>{len(v)}{formats[genre]}', *v)
            if len(donnees) <= 4:
                valeur = donnees.ljust(4, b'\0')
            else:
                valeur = struct.pack('>I', apres + len(suite))
                suite += donnees + bytes(len(donnees) % 2)
            tete += struct.pack('>HHI', code, genre, len(v)) + valeur
        return struct.pack('>H', len(balises)) + tete + bytes(4) + suite

    corps = bytearray(b'MM\0*' + bytes(4))

    def ajouter(octets):
        position = len(corps)
        corps.extend(octets + bytes(len(octets) % 2))
        return position

    def page(balises):
        return ajouter(ifd(balises, len(corps)))

    largeur, hauteur = taille
    position = ajouter(jpeg)
    vignette = ajouter(bytes(12))
    base = {258: (3, [8, 8, 8]), 259: (3, [1]), 277: (3, [3])}
    apercu = page({254: (4, [1]), 256: (4, [largeur]), 257: (4, [hauteur]), 258: (3, [8, 8, 8]), 259: (3, [6]),
                   262: (3, [6]), 277: (3, [3]), 513: (4, [position]), 514: (4, [len(jpeg)])})
    matrice = page({254: (4, [0]), 256: (4, [brut or largeur]), 257: (4, [hauteur]), 258: (3, [16]),
                    259: (3, [1]), 262: (3, [32803]), 273: (4, [vignette]), 277: (3, [1]), 279: (4, [12])})
    notes = b'Nikon\0\x02\x10\0\0MM\0*' + struct.pack('>I', 8) + struct.pack('>HHHIHHI', 1, 0x1e, 3, 1, espace, 0, 0)
    exif = page({37500: (7, notes)})
    principale = page({**base, 254: (4, [1]), 256: (4, [2]), 257: (4, [2]), 262: (3, [2]), 273: (4, [vignette]),
                       274: (3, [orientation]), 278: (4, [2]), 279: (4, [12]), 330: (4, [apercu, matrice]),
                       34665: (4, [exif])})
    corps[4:8] = struct.pack('>I', principale)
    chemin.write_bytes(bytes(corps))
    return chemin


def jpeg_de(a, orientation=None):
    import io

    from PIL import Image

    flux, exif = io.BytesIO(), Image.Exif()
    if orientation:
        exif[274] = orientation
    Image.fromarray(a).save(flux, 'JPEG', quality=95, exif=exif)
    return flux.getvalue()


def decode(octets):
    import io

    from PIL import Image

    return np.array(Image.open(io.BytesIO(octets)))


@pytest.mark.parametrize('orientation', [1, 3, 6, 8])
def test_apercu_oriente_une_fois(tmp_path, orientation):
    a = lisse(48, 80, dtype=np.uint8)
    octets = jpeg_de(a, orientation=6)    # l'orientation du JPEG ne compte pas : celle du NEF seule
    chemin = nef(tmp_path / 'a.NEF', octets, (80, 48), orientation)
    image = fichier.charger(chemin)
    np.testing.assert_array_equal(image.valeurs, orienter(decode(octets), orientation))
    assert image.apercu_appareil == 'NEF' and image.orientation == orientation and image.bits == 8


@pytest.mark.parametrize(('espace', 'profil', 'suppose'), [(1, couleur.SRGB, False), (2, couleur.ADOBE_RGB, False),
                                                           (9, couleur.SRGB, True)])
def test_espace_de_l_appareil(tmp_path, espace, profil, suppose):
    chemin = nef(tmp_path / 'a.nef', jpeg_de(lisse(48, 80, dtype=np.uint8)), (80, 48), espace=espace)
    image = fichier.charger(chemin)
    assert image.profil is profil and image.sans_profil == suppose


def test_profil_adobe_fidele():
    attendu = couleur.lire_profil(fabrique.profil('adobe'))
    np.testing.assert_allclose(couleur.ADOBE_RGB.matrice, attendu.matrice, atol=2e-4)
    x = np.linspace(0, 1, 100)
    np.testing.assert_allclose(couleur.ADOBE_RGB.courbes[0](x), attendu.courbes[0](x), atol=2e-3)


def test_mentions_et_dossier(fenetre, qtbot, tmp_path, ecrire):
    ecrire('a.png', fabrique.hasard(30, 30))
    chemin = nef(tmp_path / 'b.NEF', jpeg_de(lisse(48, 80, dtype=np.uint8)), (80, 48))
    assert str(chemin) in dossier.lister(str(tmp_path / 'a.png'))
    assert '*.nef' in textes.FILTRE
    w = fenetre(tmp_path / 'a.png')
    w.basculer_infos()
    touche(w, Qt.Key_Right)
    pret(qtbot, w)
    assert textes.APERCU_APPAREIL in w.etat.mentions.text()
    w.vue.un_pour_un()
    w.vue.lire(QPointF(w.vue.width() / 2, w.vue.height() / 2))
    w.vue.pointeur = QPointF(w.vue.width() / 2, w.vue.height() / 2)
    w.vue.actualiser()
    assert w.etat.pixel.text().startswith('Aperçu : x ')
    lignes = dict(w.infos.lignes)
    assert lignes[textes.FORMAT_LIGNE] == textes.FORMAT_APERCU.format('NEF')
    assert lignes[textes.PROFIL_FICHIER] == "Adobe RGB (1998) (réglage de l'appareil)"
    touche(w, Qt.Key_Left)
    pret(qtbot, w)
    assert textes.APERCU_APPAREIL not in w.etat.mentions.text()


def test_sans_apercu_exploitable(tmp_path):
    octets = jpeg_de(lisse(48, 80, dtype=np.uint8))
    for chemin in (nef(tmp_path / 'petit.nef', octets, (80, 48), brut=400),
                   nef(tmp_path / 'sans.nef', b'', (80, 48))):
        with pytest.raises(erreurs.Illisible, match=textes.SANS_APERCU.format('NEF')):
            fichier.charger(chemin)
    coupe = tmp_path / 'coupe.nef'
    coupe.write_bytes(nef(tmp_path / 'ok.nef', octets, (80, 48)).read_bytes()[:200])
    with pytest.raises(erreurs.Illisible):
        fichier.charger(coupe)
