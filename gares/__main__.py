"""Lancer l'application :  python -m gares   (plein écran ; --fenetre : dans une fenêtre ; captures : --captures ;
planches : --planches ; palette : --palette)"""
import sys


def main() -> None:
    if "--gestes" in sys.argv:   # diagnostic : chaque événement de molette / pavé tactile dans la console
        import os
        os.environ["GARES_GESTES"] = "1"
    if "--mesure" in sys.argv:   # temps de chaque changement de page (gares/ui/mesure.py), puis on quitte
        import os
        os.environ["GARES_MESURE"] = os.environ["GARES_MESURE_FIN"] = os.environ["GARES_FENETRE"] = "1"
    if "--mesure-zoom" in sys.argv:   # seulement la fluidité des gestes (zoom, déplacement), puis on quitte
        import os
        os.environ["GARES_MESURE_FIN"] = os.environ["GARES_FENETRE"] = "1"
        os.environ["GARES_MESURE"] = "zoom"
    if "--fenetre" in sys.argv:   # dans une fenêtre plutôt qu'en plein écran
        import os
        os.environ["GARES_FENETRE"] = "1"
    if "--palette" in sys.argv:   # écran de test des conventions (palette, légende, formats)
        from .ui.palette import capturer_palette
        for f in capturer_palette():
            print(f)
    elif "--planches" in sys.argv:   # planche_jour.png / planche_nuit.png (chaque page, jour et nuit)
        from .ui.app import capturer_planches
        for f in capturer_planches():
            print(f)
    elif "--captures" in sys.argv:
        from .ui.app import capturer
        for f in capturer():
            print(f)
    else:
        from .ui.app import lancer
        lancer()


if __name__ == "__main__":
    main()
