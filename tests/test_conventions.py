"""Conventions : formats des nombres, noms, et vocabulaire banni des textes de l'interface.  pytest"""
import ast
import re
from pathlib import Path

import pytest

from gares import config
from gares import conventions as C
from gares import style

UI = Path(__file__).resolve().parent.parent / "gares" / "ui"
# mots qui ne doivent plus apparaître dans un texte affiché (docs/rapport/CONVENTIONS.md, glossaire)
BANNIS = [re.compile(m) for m in (r"personnes", r"τ", r"capteur", r"pers/min", r"Trajet", r"Chemin le",
                                   r"taux d'occupation", r"\bLAZ\b", r"\bMONT\b")]
IDENTIFIANT = re.compile(r"^[A-Z0-9_]+$")   # GARE_ST_LAZARE, LAZ_M2… : identifiants, pas des textes affichés


@pytest.mark.parametrize("valeur, attendu", [(4257.3, "4 257"), (12, "12"), (1234567, "1 234 567")])
def test_nombre(valeur, attendu):
    assert C.nombre(valeur) == attendu


def test_formats():
    assert C.nombre(1.5, 1) == "1,5"                       # virgule décimale
    assert C.pourcent(.853) == "85 %"
    assert (C.pourcent(.999, strict=True), C.pourcent(1, strict=True), C.pourcent(.001, strict=True)) == ("99 %", "100 %", "1 %")
    assert (C.duree(6.33), C.duree(.5), C.duree(65), C.duree(4)) == ("6 min 20", "30 s", "1 h 05", "4 min")
    assert (C.distance(.65), C.distance(5.83)) == ("650 m", "5,8 km")
    assert (C.heure(8), C.heure(18.5)) == ("8 h", "18 h 30")
    assert C.debit(12.4) == "12 voyageurs/min" and C.facteur(1) == "× 1,0"
    assert (C.duree_trajet(37.7), C.duree_trajet(3.67)) == ("38 min", "3 min 40")
    assert (C.duree_trajet(7.7), C.duree(7.7), C.duree(1.71)) == ("7 min 40", "7 min 40", "1 min 40")   # aux 10 s
    assert (C.voyageurs(1), C.voyageurs(0), C.voyageurs(2)) == ("voyageur", "voyageurs", "voyageurs")


def test_seuils_viennent_de_config():
    libelles = [lab for _, lab in C.seuils_occupation()]
    assert libelles == [f"moins de {round(100 * config.SEUIL_ORANGE)} %",
                        f"{round(100 * config.SEUIL_ORANGE)} à {round(100 * config.SEUIL_ROUGE)} %",
                        f"{round(100 * config.SEUIL_ROUGE)} % et plus"]


def test_noms_des_5_gares():
    gares = ["GARE_NORD", "GARE_EST", "GARE_ST_LAZARE", "GARE_LYON", "GARE_MONTPARNASSE"]
    assert [C.nom_gare(g) for g in gares] == ["Nord", "Est", "Saint-Lazare", "Lyon", "Montparnasse"]
    assert all(C.nom_gare(g, long=True).startswith("Gare") for g in gares)


def contraste(c1, c2) -> float:
    """Rapport de contraste WCAG entre deux couleurs RVB (1 = identiques, 21 = noir / blanc)."""
    def lum(c):
        v = [x / 255 for x in c]
        v = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v]
        return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]
    a, b = sorted((lum(c1), lum(c2)), reverse=True)
    return (a + .05) / (b + .05)


def test_itineraires_couleur_et_forme():
    """Plus court = bleu foncé plein épais ; moins encombré = bleu clair en tirets ; accessible = violet fin à
    étapes. Les formes diffèrent (lisible en noir et blanc) et les contrastes sont suffisants."""
    t = style.TRAITS_ITINERAIRE
    assert {t[c][1] for c in t} == {"plein", "tirets", "etapes"} and t["court"][2] > t["fluide"][2] > t["pmr"][2]
    for th in style.THEMES:
        assert contraste(th.itineraire, th.itineraire_clair) >= 2.0          # les deux bleus se distinguent
        assert contraste(th.itineraire_clair, th.seine) >= 2.0               # bleu clair ≠ Seine
        assert contraste(th.itineraire, th.arrondissement) >= 3.0            # bleu foncé lisible sur la carte
    nuit = next(th for th in style.THEMES if th.sombre)
    assert contraste(nuit.itineraire, nuit.fond) >= 3.0                     # bleu foncé visible sur le fond Nuit


def test_une_couleur_un_sens():
    """Dans chaque thème : feu = rouge danger, évacuation = vert sûr, et l'itinéraire n'a pas la couleur
    d'un autre rôle (interface, occupation, PMR, Seine)."""
    for th in style.THEMES:
        assert th.feu == th.haut and th.evacuation == th.bas
        autres = {th.accent, th.bas, th.moyen, th.haut, th.fumee, th.seine, style.PMR}
        assert th.itineraire not in autres and th.itineraire_clair not in autres
        assert len({th.accent, th.bas, th.moyen, th.haut, th.fumee, style.PMR}) == 6


def _textes_affiches(fichier: Path) -> list[tuple[int, str]]:
    """Chaînes littérales du module (f-strings comprises), hors docstrings."""
    arbre = ast.parse(fichier.read_text("utf-8"))
    docstrings = {id(n.body[0].value) for n in ast.walk(arbre)
                  if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body
                  and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    return [(n.lineno, n.value) for n in ast.walk(arbre)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings
            and not IDENTIFIANT.match(n.value) and "αβδθ" not in n.value]  # (liste de glyphes de rendu.py)


@pytest.mark.parametrize("fichier", sorted(UI.glob("*.py")), ids=lambda f: f.name)
def test_vocabulaire_banni_absent_de_l_interface(fichier):
    trouves = [(l, s) for l, s in _textes_affiches(fichier) for m in BANNIS if m.search(s)]
    assert not trouves, f"mots bannis (voir docs/rapport/CONVENTIONS.md) : {trouves}"
