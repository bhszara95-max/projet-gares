"""Valide les JSON et affiche un résumé :  python scripts/valider.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gares import validation as v  # noqa: E402

macro, internes = v.charger_macro(), v.charger_internes()
ok = True
print("=== Macro-graphe")
print(f"{len(macro['noeuds_sources'])} sources, {len(macro['gares'])} gares, {len(macro['connexions'])} connexions")
for e in v.erreurs_macro(macro, internes):
    ok = False; print("  ✗", e)
print("\n=== Graphes internes")
for gid, g in internes.items():
    errs = v.erreurs_graphe_interne(g)
    ok &= not errs
    pmr = v.peut_sortir(g, pmr_seulement=True)
    sans_pmr = [n for n, b in pmr.items() if not b]
    taux = [n["occupation"] / n["capacite_max"] for n in g["noeuds"] if n["type"] != "sortie"]
    couleurs = (sum(t < .4 for t in taux), sum(.4 <= t < .8 for t in taux), sum(t >= .8 for t in taux))
    print(f"{gid:18} {len(g['noeuds']):2} nœuds  {len(g['aretes']):2} arêtes  "
          f"vert/orange/rouge = {couleurs}  {'OK' if not errs else 'ERREURS'}")
    if sans_pmr:
        print(f"   ↳ sans évacuation PMR : {', '.join(sans_pmr)}")
    for e in errs:
        print("  ✗", e)
print("\n=== Propriétaires")
errs = v.erreurs_proprietaires(v.charger("proprietaires.json"), {g["id"] for g in macro["gares"]})
ok &= not errs
print("OK" if not errs else "\n".join("  ✗ " + e for e in errs))
sys.exit(0 if ok else 1)
