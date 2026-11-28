"""Particules qui circulent le long des arêtes : leur nombre suit le flux réel de la simulation."""
from __future__ import annotations

import random

from . import rendu as R

DUREE_TRAJET = 1.4  # secondes réelles pour parcourir une arête


class Particules:
    def __init__(self) -> None:
        self.liste: dict[tuple[int, int], list[float]] = {}  # (arête, sens) -> positions s ∈ [0, 1]
        self.reste: dict[tuple[int, int], float] = {}

    def vider(self) -> None:
        self.liste.clear()
        self.reste.clear()

    def maj(self, dt: float, debits: dict[tuple[int, int], float], vitesse: float = 1.0) -> None:
        """debits[(i, sens)] = nombre de particules à émettre par seconde."""
        for cle, debit in debits.items():
            acc = self.reste.get(cle, random.random()) + debit * dt
            n = int(acc)
            self.reste[cle] = acc - n
            if n:
                self.liste.setdefault(cle, []).extend(random.uniform(0, 0.08) for _ in range(min(n, 30)))
        pas = dt * vitesse / DUREE_TRAJET
        for cle, ps in self.liste.items():
            self.liste[cle] = [s + pas for s in ps if s + pas < 1.0][:400]

    def dessiner(self, surf, geometrie, couleur_de, rayon: float = 2.2, lueur: bool = True, theme=None) -> None:
        """geometrie(i, sens) -> polyligne ; couleur_de(i) -> couleur."""
        for (i, sens), ps in self.liste.items():
            if not ps:
                continue
            pts = geometrie(i, sens)
            if not pts:
                continue
            c = couleur_de(i)
            for s in ps:
                p, _ = R.point_sur(pts, s)
                a = min(1.0, s * 6, (1 - s) * 6)  # apparition / disparition en fondu
                if lueur:
                    R.lueur(surf, c, p, rayon * 3.2, .55 * a)
                    R.disque(surf, R.melange((255, 255, 255), c, .35), p, rayon * (.7 + .3 * a))
                else:
                    R.disque(surf, R.melange(theme.texte, c, .75) if theme else c, p, rayon * (.7 + .3 * a))
