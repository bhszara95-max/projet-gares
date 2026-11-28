"""Point d'entrée pour pygbag (version web). En local : python -m gares"""
import asyncio

import pygame  # noqa: F401  — pygbag ne charge pygame que s'il est importé ici, dans main.py

from gares.ui.app import principal

asyncio.run(principal())
