"""Point d'entrée pour pygbag (version web). En local : python -m gares"""
import asyncio

import pygame

from gares.ui.app import principal

asyncio.run(principal())
