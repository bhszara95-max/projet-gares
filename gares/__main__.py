"""Lancer l'application :  python -m gares   (captures : --captures ; palette : --palette)"""
import sys


def main() -> None:
    if "--palette" in sys.argv:   # écran de test des conventions (palette, légende, formats)
        from .ui.palette import capturer_palette
        for f in capturer_palette():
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
