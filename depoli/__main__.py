"""depoli [fichier]"""
import sys

from PySide6.QtWidgets import QApplication

from depoli import noyau, textes


def creer(arguments):
    """Application et fenêtre montrée sur le fichier demandé."""
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName('depoli')
    app.setApplicationDisplayName(textes.APPLICATION)
    app.setDesktopFileName('depoli')
    noyau.bibliotheque()
    from depoli.fenetre import Fenetre

    fenetre = Fenetre()
    if arguments:
        fenetre.ouvrir(arguments[0])
    fenetre.show()
    return app, fenetre


def main():
    try:
        app, fenetre = creer(sys.argv[1:])
    except noyau.NoyauAbsent as e:
        from PySide6.QtWidgets import QMessageBox

        print(e, file=sys.stderr)
        boite = QMessageBox(QMessageBox.Critical, textes.APPLICATION, str(e))
        boite.addButton(textes.QUITTER, QMessageBox.AcceptRole)
        boite.exec()
        return 1
    code = app.exec()
    fenetre.chargeur.arreter()
    fenetre.analyse.arreter()
    return code


if __name__ == '__main__':
    sys.exit(main())
