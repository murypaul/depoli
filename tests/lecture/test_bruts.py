"""E21.1 : DNG, CR2, CR3, ARW, RAF, ORF et RW2 par leur aperçu."""
import fabrique_bruts as fb
import numpy as np
import pytest
from fabrique import lisse

from depoli import copie, couleur, textes
from depoli.lecture import balises, dossier, erreurs, fichier
from depoli.orientation import orienter

TAILLE, BRUT = (1200, 800), (1216, 812)
FAMILLES = ('dng', 'cr2', 'cr3', 'arw', 'raf', 'orf', 'rw2')


def image_(taille=TAILLE):
    return lisse(taille[1], taille[0], dtype=np.uint8)


def fabriquer(famille, octets, orientation=1, taille=TAILLE, brut=BRUT):
    moyen = fb.jpeg(np.full((120, 160, 3), 10, 'u1'))
    if famille == 'raf':    # ni le RAF ni le RW2 n'ont forcément d'orientation hors du JPEG
        return fb.raf(octets, brut)
    if famille == 'rw2':
        return fb.rw2(octets, brut)
    if famille == 'cr3':
        return fb.cr3(octets, moyen, brut, orientation)
    if famille == 'orf':
        return fb.orf(octets, taille, brut, orientation)
    return getattr(fb, famille)(octets, taille, brut, orientation)


def ecrire(tmp_path, famille, contenu):
    chemin = tmp_path / f'a.{famille}'
    chemin.write_bytes(contenu)
    return chemin


@pytest.mark.parametrize('famille', FAMILLES)
@pytest.mark.parametrize('orientation', [1, 6])
def test_e21_1_apercu_oriente_une_fois(tmp_path, famille, orientation):
    en_jpeg = famille in ('raf', 'rw2')    # l'orientation vient alors du JPEG, sinon du conteneur seul
    octets = fb.jpeg(image_(), orientation=orientation if en_jpeg else 8)
    chemin = ecrire(tmp_path, famille, fabriquer(famille, octets, orientation))
    avant = chemin.read_bytes()
    image = fichier.charger(chemin)
    np.testing.assert_array_equal(image.valeurs, orienter(fb.decode(octets), orientation))
    assert image.apercu_appareil == famille.upper() and image.orientation == orientation and image.bits == 8
    assert image.brut == (BRUT[::-1] if orientation == 6 else BRUT)
    assert copie.empeche(image) == textes.COPIE_APERCU.format(famille.upper())
    assert chemin.read_bytes() == avant
    assert str(chemin) in dossier.lister(str(chemin)) and f'*.{famille}' in textes.FILTRE
    assert fichier.decrire(str(chemin)) == (None, None) if famille in ('dng', 'cr2', 'arw') else True


def test_e21_1_memes_dimensions_non_dites(tmp_path):
    chemin = ecrire(tmp_path, 'dng', fabriquer('dng', fb.jpeg(image_()), brut=TAILLE))
    assert fichier.charger(chemin).brut is None
    recadre = fb.dng(fb.jpeg(image_()), TAILLE, BRUT, recadre=TAILLE)    # DefaultCropSize prime
    assert fichier.charger(ecrire(tmp_path, 'dng', recadre)).brut is None


@pytest.mark.parametrize('famille', FAMILLES)
def test_e21_1_reconnu_au_contenu(tmp_path, famille):
    """Sous un nom de TIFF, les signatures (et DNGVersion) suffisent."""
    if famille == 'arw':
        pytest.skip('un ARW ne se distingue d’un TIFF que par sa mosaïque : couvert par le refus des bruts')
    chemin = tmp_path / 'renomme.tif'
    chemin.write_bytes(fabriquer(famille, fb.jpeg(image_())))
    assert fichier.charger(chemin).apercu_appareil == famille.upper()


@pytest.mark.parametrize(('contenu', 'profil', 'suppose'), [
    (lambda: fb.dng(fb.jpeg(image_()), TAILLE, BRUT, espace=3), couleur.ADOBE_RGB, False),
    (lambda: fb.dng(fb.jpeg(image_()), TAILLE, BRUT, espace=2), couleur.SRGB, False),
    (lambda: fb.cr2(fb.jpeg(image_()), TAILLE, BRUT, espace=2), couleur.ADOBE_RGB, False),
    (lambda: fb.cr3(fb.jpeg(image_()), fb.jpeg(image_((160, 120))), BRUT, espace=2), couleur.ADOBE_RGB, False),
    (lambda: fb.dng(fb.jpeg(image_(), interop='R03'), TAILLE, BRUT), couleur.ADOBE_RGB, False),
    (lambda: fb.dng(fb.jpeg(image_()), TAILLE, BRUT), couleur.SRGB, True)])
def test_e21_1_espace_de_couleur(tmp_path, contenu, profil, suppose):
    image = fichier.charger(ecrire(tmp_path, 'dng', contenu()))
    assert image.profil is profil and image.sans_profil == suppose


def test_e21_1_profil_du_jpeg(tmp_path):
    import fabrique

    octets = fb.jpeg(image_(), icc_profile=fabrique.profil('adobe'))
    image = fichier.charger(ecrire(tmp_path, 'dng', fb.dng(octets, TAILLE, BRUT, espace=2)))
    assert image.profil.octets == fabrique.profil('adobe')


@pytest.mark.parametrize('famille', FAMILLES)
def test_e21_1_vignette_seule_refusee(tmp_path, famille):
    octets = fb.jpeg(image_((320, 240)))
    chemin = ecrire(tmp_path, famille, fabriquer(famille, octets, taille=(320, 240), brut=(6000, 4000)))
    with pytest.raises(erreurs.Illisible) as e:
        fichier.charger(chemin)
    assert str(e.value) == textes.SANS_APERCU.format(famille.upper())


@pytest.mark.parametrize('famille', FAMILLES)
def test_e21_1_tronque_et_abime(tmp_path, famille):
    entier = fabriquer(famille, fb.jpeg(image_()))
    rng = np.random.default_rng(1)
    essais = [entier[:n] for n in (0, 3, 12, 60, 200, len(entier) // 2, len(entier) - 200)]
    for _ in range(60):
        abime = bytearray(entier)
        for k in rng.integers(0, len(abime), 6):
            abime[k] = rng.integers(0, 256)
        essais.append(bytes(abime))
    for contenu in essais:
        try:
            fichier.charger(ecrire(tmp_path, famille, contenu))
        except erreurs.Illisible as e:
            assert str(e)


@pytest.mark.parametrize('famille', ['cr3', 'raf', 'orf', 'rw2', 'dng'])
def test_e21_1_prise_de_vue_sans_erreur(tmp_path, famille):
    chemin = ecrire(tmp_path, famille, fabriquer(famille, fb.jpeg(image_())))
    b = balises.lire(chemin)
    if famille == 'cr3':
        assert 33434 in b.exif and 271 in b.principal


@pytest.mark.parametrize('famille', FAMILLES)
def test_e21_1_exiftool_lit_les_memes_apercus(tmp_path, famille):
    """Second lecteur de la structure fabriquée, s'il est là : sans lui, la fabrique ne prouverait qu'elle-même."""
    import shutil
    import subprocess

    if not shutil.which('exiftool'):
        pytest.skip('exiftool absent')
    octets = fb.jpeg(image_())
    chemin = ecrire(tmp_path, famille, fabriquer(famille, octets))
    # CR3 : exiftool ne sort que l'aperçu de la boîte PRVW, pas le JPEG de la piste
    attendu = fb.jpeg(np.full((120, 160, 3), 10, 'u1')) if famille == 'cr3' else octets
    for balise in ('JpgFromRaw', 'PreviewImage', 'ThumbnailImage'):
        lu = subprocess.run(['exiftool', '-b', f'-{balise}', str(chemin)], capture_output=True).stdout
        if lu == attendu:
            return
    pytest.fail('exiftool ne retrouve pas l’aperçu')
