"""Lancer l'application :  python -m gares   (captures : --captures ; planches : --planches ; palette : --palette)"""
import sys


def main() -> None:
    if "--gestes" in sys.argv:   # diagnostic : chaque événement de molette / pavé tactile dans la console
        import os
        os.environ["GARES_GESTES"] = "1"
    if "--palette" in sys.argv:   # écran de test des conventions (palette, légende, formats)
        from .ui.palette import capturer_palette
        for f in capturer_palette():
            print(f)
    elif "--planches" in sys.argv:   # chaque page, jour et nuit, + planche_jour.png / planche_nuit.png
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
