"""Feuille de style de la fenêtre : gris neutres, sans bleu."""

STYLE = """
QWidget#fenetre, QWidget#haut, QWidget#bas, QWidget#etat { background: #262626; color: #ededed; }
QWidget#haut { border-bottom: 1px solid #464646; }
QWidget#bas { border-top: 1px solid #464646; }
QWidget#etat { border-top: 1px solid #464646; }
QLabel { color: #ededed; background: transparent; }
QLabel#discret, QWidget#etat QLabel { color: #b8b8b8; }
QWidget#etat QLabel { font-size: 13px; }
QLabel#valeur:hover { background: #383838; border-radius: 4px; }
QLabel#nom { font-weight: 600; }
QPushButton { background: transparent; color: #ededed; border: 2px solid transparent; border-radius: 7px;
              padding: 4px 9px; min-height: 26px; }
QPushButton:hover { background: #383838; }
QPushButton:checked { background: #d0d0d0; color: #1a1a1a; }
QPushButton:focus { border-color: #d0d0d0; }
QPushButton#un { font-weight: 600; min-width: 40px; }
QPushButton#bord { background: rgba(38, 38, 38, 210); }
QPushButton#bord:hover { background: #383838; }
QPushButton#plein_texte { background: #383838; border: 1px solid #464646; padding: 6px 16px; }
QPushButton#plein_texte:focus { border: 2px solid #ededed; }
QMenu { background: #262626; color: #ededed; border: 1px solid #464646; padding: 5px; }
QMenu::item { padding: 7px 90px 7px 14px; border-radius: 6px; }
QMenu::item:selected { background: #383838; }
QMenu::separator { height: 1px; background: #464646; margin: 5px 0; }
QMenu::item:disabled { color: #6e6e6e; background: transparent; }
QDialog { background: #262626; }
QCheckBox { color: #ededed; spacing: 9px; padding: 4px 0; }
QCheckBox:disabled { color: #6e6e6e; }
QDialog QFrame#dialogue { border-radius: 0; }
QPushButton:disabled { color: #6e6e6e; }
QToolTip { background: #262626; color: #ededed; border: 1px solid #464646; }
QSlider { background: transparent; border: 2px solid transparent; border-radius: 7px; min-height: 30px; }
QSlider:focus { border-color: #d0d0d0; }
QSlider::groove:horizontal { height: 4px; background: #464646; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #464646; }
QSlider::handle:horizontal { background: #d0d0d0; width: 14px; margin: -5px 0; border-radius: 7px; }
QScrollArea#infos { border: 0; border-left: 1px solid #464646; background: #262626; }
QWidget#contenu { background: #262626; }
QWidget#puce, QWidget#pas, QFrame#dialogue { background: #262626; border: 1px solid #464646; border-radius: 9px; }
QWidget#puce QLabel, QWidget#pas QLabel, QFrame#dialogue QLabel { border: 0; }
QWidget#modification { background: rgba(38, 38, 38, 140); border: 0; border-radius: 7px; }
QWidget#modification:hover { background: #262626; }
QWidget#modification QLabel, QWidget#modification QPushButton { font-size: 12px; }
QWidget#modification QPushButton { min-height: 18px; padding: 0 6px; }
QLabel#modifie { color: #e0c48c; }
QPushButton#pas_a_pas { min-height: 24px; min-width: 16px; padding: 2px 6px; }
QPushButton#plein_texte:checked { background: #d0d0d0; color: #1a1a1a; }
QWidget#segment { background: #1e1e1e; border-radius: 8px; }
QWidget#segment QPushButton:checked:disabled { background: #464646; color: #a8a8a8; }
QWidget#filet { background: #464646; }
QLabel#mention { background: #262626; border-radius: 6px; padding: 3px 8px; }
QLineEdit { background: #1e1e1e; color: #ededed; border: 1px solid #464646; border-radius: 6px; padding: 4px 6px; }
QLineEdit:focus { border-color: #d0d0d0; }
QTextEdit { background: #1e1e1e; color: #ededed; border: 1px solid #464646; border-radius: 6px; }
QWidget#etiquette { background: #262626; border: 2px solid #262626; border-radius: 8px; }
QWidget#etiquette[actif="true"] { border-color: #d0d0d0; }
QWidget#etiquette QPushButton { font-size: 13px; min-height: 22px; padding: 1px 6px; }
"""
