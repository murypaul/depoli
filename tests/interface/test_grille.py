"""Grille sur l'image."""
import fabrique
import numpy as np
from PySide6.QtCore import Qt

from depoli.orientation import DROITE
from outils import pixels, touche


def test_grille_suit_zoom_et_rotation(fenetre, ecrire):
    w = fenetre(ecrire('a.png', np.full((200, 300, 3), 90, np.uint8)))
    assert not w.flottants.pas.isVisible()
    touche(w, Qt.Key_G)
    assert w.flottants.pas.isVisible() and w.bas.b_grille.isChecked() and not w.vue.modifie
    for preparer in (lambda: None, lambda: w.vue.zoomer(1.5), lambda: w.vue.tourner(DROITE)):
        preparer()
        (ox, oy), z, (L, H) = w.vue.origine(), w.vue.zoom(), w.vue.dims()
        xs, ys = w.vue.lignes_grille()
        assert (len(xs), len(ys)) == (7, 5) and xs[0] == ox and ys[0] == oy
        assert xs[3] == int(ox + z * L / 2) and ys[2] == int(oy + z * H / 2)
        capture = pixels(w.vue.grab())
        y = (ys[1] + ys[2]) // 2    # entre deux rangées, sous la pastille : seules les colonnes traversent
        trait = [x for x in range(xs[0] + 3, xs[-1] - 3) if capture[y, x, 0] > 180]
        assert trait == xs[1:-1]
    assert w.vue.dims() == (200, 300)


def test_nombres_bornes_et_conserves(fenetre, ecrire):
    chemin = ecrire('a.png', fabrique.hasard(200, 300))
    w = fenetre(chemin)
    touche(w, Qt.Key_G)
    moins_c, plus_c, moins_r, plus_r = w.flottants.b_pas
    for _ in range(60):
        plus_c.click()
        moins_r.click()
    assert (w.vue.colonnes, w.vue.rangees) == (50, 1)
    assert [v.text() for v in w.flottants.v_grille] == ['50', '1']
    moins_c.click()
    plus_r.click()
    w.close()
    from depoli.interface.fenetre import Fenetre

    suivante = Fenetre(profil_ecran=lambda e: None)
    assert (suivante.vue.colonnes, suivante.vue.rangees) == (49, 2) and not suivante.vue.grille
    suivante.close()
