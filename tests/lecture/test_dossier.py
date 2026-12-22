"""Images d'un dossier en tri naturel."""
import pytest

from depoli.lecture import dossier


def test_tri_naturel():
    noms = ['2026_0_41.tif', '2026_0_4.tif', '2026_0_14-000.jpg', '2026_0_5-000.jpg', 'B.png', 'a10.png', 'a9.png',
            'Été.jpg', 'ete2.jpg', 'fin.jpg', '10.jpg', '9.jpg', 'x007.jpg', 'x7b.jpg', 'a-1.png', 'a.png', '²m.jpg']
    assert sorted(noms, key=dossier.cle) == [
        '²m.jpg', '9.jpg', '10.jpg', '2026_0_4.tif', '2026_0_5-000.jpg', '2026_0_14-000.jpg', '2026_0_41.tif',
        'a.png', 'a9.png', 'a10.png', 'a-1.png', 'B.png', 'Été.jpg', 'ete2.jpg', 'fin.jpg', 'x007.jpg', 'x7b.jpg']


@pytest.mark.parametrize('noms', [['1', 'a', '1a', 'a1', '', 'A', 'à']])
def test_cle_toujours_comparable(noms):
    sorted(noms, key=dossier.cle)


def test_liste_du_dossier(tmp_path):
    for n in ('b.JPG', 'a.tif', 'c.TIFF', 'd.png', 'notes.txt', '.cache.jpg'):
        (tmp_path / n).write_bytes(b'x')
    (tmp_path / 'sous.jpg').mkdir()
    assert [p.rsplit('/', 1)[1] for p in dossier.lister(tmp_path / 'a.tif')] == ['a.tif', 'b.JPG', 'c.TIFF', 'd.png']
    assert str(tmp_path / 'notes.txt') in dossier.lister(tmp_path / 'notes.txt')
