"""Lancer l'application :  python -m gares        (captures : python -m gares --captures)"""
import sys


def main() -> None:
    if "--captures" in sys.argv:
        from .ui.app import capturer
        for f in capturer():
            print(f)
    else:
        from .ui.app import lancer
        lancer()


if __name__ == "__main__":
    main()
