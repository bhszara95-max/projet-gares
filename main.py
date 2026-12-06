"""Lancer l'application : python main.py (--fenetre pour l'avoir dans une fenêtre).
C'est aussi le fichier que pygbag lance pour la version web."""
import asyncio
import os
import sys

import pygame

from gares.ui.app import principal


def main():
    if "--gestes" in sys.argv:   # diagnostic : chaque événement de molette / pavé tactile dans la console
        os.environ["GARES_GESTES"] = "1"
    if "--mesure" in sys.argv:   # temps de chaque changement de page
        os.environ["GARES_MESURE"] = os.environ["GARES_MESURE_FIN"] = os.environ["GARES_FENETRE"] = "1"
    if "--mesure-zoom" in sys.argv:   # seulement la fluidité des gestes (zoom, déplacement), puis on quitte
        os.environ["GARES_MESURE_FIN"] = os.environ["GARES_FENETRE"] = "1"
        os.environ["GARES_MESURE"] = "zoom"
    if "--fenetre" in sys.argv:   # dans une fenêtre plutôt qu'en plein écran
        os.environ["GARES_FENETRE"] = "1"
    if "--palette" in sys.argv:   # écran de test des conventions (palette, légende, formats)
        from gares.ui.palette import capturer_palette
        for f in capturer_palette():
            print(f)
    elif "--planches" in sys.argv:   # planche_jour.png / planche_nuit.png (chaque page, jour et nuit)
        from gares.ui.app import capturer_planches
        for f in capturer_planches():
            print(f)
    elif "--captures" in sys.argv:
        from gares.ui.app import capturer
        for f in capturer():
            print(f)
    else:
        asyncio.run(principal())


if sys.platform == "emscripten":   # dans le navigateur (pygbag) : pas d'options
    asyncio.run(principal())
else:
    main()
