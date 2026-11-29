"""Paramètres de la simulation et de l'interface (valeurs par défaut, modifiables dans l'appli)."""

# --- simulation -----------------------------------------------------------------
DT = 1 / 6                 # pas de temps Δt en minutes (10 s)
PART_PMR = 0.02            # part des voyageurs en fauteuil roulant
AFFLUENCE = 1.0            # multiplicateur des flux d'entrée (slider « affluence »)
HEURE_DEFAUT = 12          # heure simulée (profils horaires IDFM réels ; sans données : sans effet)
JOUR_DEFAUT = "JOHV"       # jour type IDFM : jour ouvré hors vacances scolaires
CRITERE_DEFAUT = "fluide"  # critère de routage des voyageurs valides
HISTORIQUE_MAX = 3000      # nombre de pas gardés pour la timeline

# --- seuils d'occupation (section 2.5) ---------------------------------------------
SEUIL_ORANGE = 0.4
SEUIL_ROUGE = 0.8

# --- incendie (section 3) -----------------------------------------------------------
ALPHA = 0.06               # coefficient de diffusion
THETA1 = 30.0              # seuil « enfumé »
THETA2 = 75.0              # seuil « bloqué »
DELTA = 6                  # retard de détection sans capteur (pas)
SOURCE_FEU = 12.0          # terme source par pas

# --- interface -----------------------------------------------------------------------
LARGEUR, HAUTEUR = 1440, 900  # résolution logique par défaut ; la hauteur est fixe, la largeur suit le format de la fenêtre
LARGEUR_MIN = 1280            # largeur logique minimale (fenêtres étroites : marges couleur du fond)
BARRE = 58                 # hauteur de la barre du haut
MENU = 250                 # largeur du menu latéral d'une gare
FPS = 60
PAS_PAR_SECONDE = 6        # vitesse de simulation par défaut
