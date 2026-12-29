"""E21.2 : EXR et FITS. Les fichiers sont écrits sans la bibliothèque qui les lit."""
import fabrique_formats as ff
import numpy as np
import pytest
import tifffile

from depoli import copie, textes
from depoli.lecture import erreurs, fichier


def rng_(forme, bas, haut, dtype):
    return np.random.default_rng(4).uniform(bas, haut, forme).astype(dtype)


def cause(chemin):
    with pytest.raises(erreurs.Illisible) as e:
        fichier.charger(chemin)
    return str(e.value)


@pytest.mark.parametrize('dtype', ['<f2', '<f4'])
@pytest.mark.parametrize('noms', [('R', 'G', 'B'), ('R', 'G', 'B', 'A'), ('Y',), ('Y', 'A'), ('Z',)])
def test_e21_2_exr_valeurs(tmp_path, dtype, noms):
    plans = {n: rng_((7, 9), 0, 1, dtype) * (1 if n != 'B' else .5) for n in noms}
    image = fichier.charger(ff.exr(tmp_path / 'a.exr', plans))
    attendu = np.dstack([plans[n] for n in noms])
    np.testing.assert_array_equal(image.origine.valeurs, attendu)
    assert image.origine.profondeur == textes.BITS_FLOTTANTS.format(np.dtype(dtype).itemsize * 8)
    assert image.origine.mention.startswith(textes.EXR_LINEAIRE) and image.profil.nom.endswith('linéaire')
    assert image.valeur(2, 3) == attendu[3, 2].tolist()
    if attendu.max() <= 1:    # de 0 à 1 : le code d'écran est la valeur, lue comme lumière linéaire
        np.testing.assert_array_equal(image.valeurs, np.rint(attendu.astype(np.float64) * 65535))
        np.testing.assert_allclose(image.il[0, image.valeurs[..., 0]], attendu[..., 0], atol=1e-4)


def test_e21_2_exr_etale_et_canaux(tmp_path):
    plans = {n: rng_((5, 6), 0, 8, '<f4') for n in ('R', 'G', 'B', 'Z', 'diffuse.R')}
    plans['R'][0, 0], plans['R'][0, 1] = np.nan, np.inf
    image = fichier.charger(ff.exr(tmp_path / 'a.exr', plans))
    attendu = np.dstack([plans[n] for n in ('R', 'G', 'B')])
    np.testing.assert_array_equal(image.origine.valeurs, attendu)
    mention = image.origine.mention
    assert textes.CANAUX_MONTRES.format(3, 5) in mention and 'NaN : 1' in mention and 'infinis : 1' in mention
    assert copie.empeche(image) == textes.COPIE_EXR


def test_e21_2_exr_alpha_hors_bornes_non_applique(tmp_path):
    plans = {n: rng_((5, 6), 0, 4, '<f4') for n in 'RGB'} | {'A': np.full((5, 6), .5, '<f4')}
    image = fichier.charger(ff.exr(tmp_path / 'a.exr', plans))
    assert image.valeurs.shape[2] == 3 and textes.ALPHA_NON_APPLIQUE in image.origine.mention
    assert copie.empeche(image) == textes.COPIE_EXR


def test_e21_2_exr_couche_et_fenetre(tmp_path):
    plans = {f'beauty.{n}': rng_((5, 6), 0, 1, '<f2') for n in 'RGB'}
    plans['mask'] = rng_((5, 6), 0, 1, '<f2')
    image = fichier.charger(ff.exr(tmp_path / 'a.exr', plans, fenetre=(2, 3), affichage=(40, 30)))
    np.testing.assert_array_equal(image.origine.valeurs, np.dstack([plans[f'beauty.{n}'] for n in 'RGB']))
    assert textes.EXR_FENETRE in image.origine.mention


def test_e21_2_exr_copie_reouverte_identique(tmp_path):
    plans = {n: rng_((8, 9), 0, 1, '<f4') for n in 'RGB'}
    image = fichier.charger(ff.exr(tmp_path / 'a.exr', plans))
    copie.enregistrer(image, tmp_path / 'c.tif')
    np.testing.assert_array_equal(tifffile.imread(tmp_path / 'c.tif'), np.dstack([plans[n] for n in 'RGB']))
    relue = fichier.charger(tmp_path / 'c.tif')
    np.testing.assert_array_equal(relue.valeurs, image.valeurs)
    np.testing.assert_allclose(relue.matrice, image.matrice, atol=1e-4)


def test_e21_2_exr_refus(tmp_path):
    plans = {n: np.zeros((3, 3), '<f2') for n in ('Y', 'RY', 'BY')}
    assert cause(ff.exr(tmp_path / 'a.exr', plans)) == textes.EXR_SOUS_ECHANTILLONNE
    assert cause(ff.exr(tmp_path / 'b.exr', {'Y': np.zeros((3, 3), '<f2')}, drapeaux=0x1000)) == textes.EXR_VARIANTE


@pytest.mark.parametrize('cartes, dtype, stockes, physiques, copie_', [
    ((), 'u1', (0, 255), None, ''),
    ((('BZERO', 32768),), 'i2', (-32768, 32767), lambda a: (a.astype(np.int64) + 32768).astype('u2'), ''),
    ((('BZERO', -128),), 'u1', (0, 255), lambda a: (a.astype(np.int64) - 128).astype('i1'), ''),
    ((('BZERO', 2147483648),), 'i4', (-1000, 1000), lambda a: (a.astype(np.int64) + 2147483648).astype('u4'), ''),
    ((), 'i2', (-500, 900), None, ''),
    ((), 'i4', (-50000, 90000), None, ''),
    ((), 'f4', (-2, 7), None, ''),
    ((), 'f8', (0, 1), None, ''),
    ((('BZERO', 1.5), ('BSCALE', 0.25)), 'i2', (-500, 900), lambda a: a * .25 + 1.5, textes.COPIE_FITS)])
def test_e21_2_fits(tmp_path, cartes, dtype, stockes, physiques, copie_):
    a = rng_((6, 8), *stockes, dtype)
    attendu = physiques(a) if physiques else a
    image = fichier.charger(ff.fits(tmp_path / 'a.fits', a, *cartes))
    haut = np.flipud(attendu)    # la première ligne écrite est en bas
    valeurs = image.origine.valeurs if image.origine else image.valeurs
    np.testing.assert_array_equal(valeurs[..., 0], haut)
    assert valeurs.dtype.kind == attendu.dtype.kind and image.format == 'FITS'
    assert image.coordonnees_fichier(2, 0) == (2, 5)    # coordonnées du fichier
    assert copie.empeche(image) == copie_
    if not copie_:
        copie.enregistrer(image, tmp_path / 'c.tif')
        np.testing.assert_array_equal(tifffile.imread(tmp_path / 'c.tif'), haut)


def test_e21_2_fits_blank_cube_et_extension(tmp_path):
    a = rng_((4, 5), 0, 100, 'i2')
    a[1, 2] = -99
    image = fichier.charger(ff.fits(tmp_path / 'a.fit', a, ('BLANK', -99)))
    assert np.isnan(image.origine.valeurs[2, 2, 0]) and 'NaN : 1' in image.origine.mention
    cube = rng_((3, 4, 5), 0, 1, 'f4')
    (tmp_path / 'c.fts').write_bytes(ff.hdu() + ff.hdu(cube, premier=False))
    image = fichier.charger(tmp_path / 'c.fts')
    assert image.pages == 3
    np.testing.assert_array_equal(image.origine.valeurs[..., 0], np.flipud(cube[0]))


def test_e21_2_fits_refus(tmp_path):
    (tmp_path / 'a.fits').write_bytes(ff.hdu())
    assert cause(tmp_path / 'a.fits') == textes.FITS_SANS_IMAGE
    (tmp_path / 'b.fits').write_bytes(ff.hdu() + ff.hdu(np.zeros((2, 8), 'u1'), [('ZIMAGE', True)], premier=False))
    assert cause(tmp_path / 'b.fits') == textes.FITS_COMPRESSE


@pytest.mark.parametrize('nom', ['exr', 'fits'])
def test_e21_2_tronque_et_abime(tmp_path, nom):
    chemin = tmp_path / f'a.{nom}'
    if nom == 'exr':
        ff.exr(chemin, {n: rng_((30, 40), 0, 1, '<f2') for n in 'RGB'})
    else:
        ff.fits(chemin, rng_((300, 400), 0, 1, 'f4'))
    entier = chemin.read_bytes()
    rng = np.random.default_rng(2)
    essais = [entier[:n] for n in (4, 9, 80, 300, len(entier) // 2, len(entier) - 3000)]
    for contenu in essais:
        chemin.write_bytes(contenu)
        assert cause(chemin)
    for _ in range(60):
        abime = bytearray(entier)
        for k in rng.integers(0, min(len(abime), 3000), 4):
            abime[k] = rng.integers(0, 256)
        chemin.write_bytes(bytes(abime))
        try:
            fichier.charger(chemin)
        except erreurs.Illisible as e:
            assert str(e)


def test_e21_2_fits_rognage(tmp_path):
    a = rng_((12, 16), 0, 60000, 'u1')
    image = fichier.charger(ff.fits(tmp_path / 'a.fits', a))
    copie.enregistrer(image, tmp_path / 'c.tif', cadre=(3, 2, 5, 4))
    np.testing.assert_array_equal(tifffile.imread(tmp_path / 'c.tif'), np.flipud(a)[2:6, 3:8])
