# 14 · Chaîne de référence sur la prévision ENGIE, la « route B » (`scripts/14_lp_forecast.py`)

**À quoi il sert.** Il calcule les prix et le revenu des batteries sur la prévision ENGIE 2027-2040. Pour chaque mois, un LP planifie le parc ; les prix réagissent selon la réponse apprise par le script 13 ; on cherche l'équilibre où aucune batterie n'a intérêt à changer de plan. C'est **la chaîne retenue pour les résultats**.

**Entrées.**
- La prévision ENGIE, **confidentielle** (`forecast.cases`).
- `price_response_*.joblib` (script 13).
- `config/base.yaml`, section `forecast` : la grille `gw`, les trajectoires `trajectories` et la largeur de tranche `step_gw`.

**Options.**
- `--scenario` : `grid` (1 à 17 GW constants, par défaut), ou une trajectoire. `pniec` est à remplir ; `illustrative_test` sert seulement à tester le code et ne doit jamais être citée.
- `--duration 4` : batteries de 4 h.
- `--damping 0.5` : réponse amortie, une sensibilité.
- `--gw 5 10 17` : une partie de la grille seulement.
- `--case` : le cas de prévision.
- `--years` : une partie des années.

**Sorties.** `data/processed/forecast_lp/<variante>/` (confidentiel) :
- le résumé annuel, en €/MW/jour et en k€/MW/an ;
- les synthèses mensuelle et saisonnière ;
- les diagnostics d'équilibre, en % et en €/MW/jour ;
- la couverture du domaine d'apprentissage ;
- les figures et un Excel.

**Hypothèses.**
- La prévision ENGIE est supposée sans batteries (0 GW), ce qui reste une question ouverte.
- Prévision parfaite à l'intérieur de chaque mois.
- Le gaz ne bouge pas p^E.
- Une part importante des heures futures sort du domaine d'apprentissage : voir `coverage.csv`.

**Résultats.** Ils dérivent de la prévision ENGIE, qui est confidentielle. Ils ne sont donc pas recopiés ici : voir `data/processed/forecast_lp/<variante>/annual_summary.csv` sur un poste qui a la prévision.

**Commande.** `uv run python scripts/14_lp_forecast.py [--scenario …] [--duration 4] [--damping 0.75 --gw 5 10 17]`

**Durée.** 10 min pour la grille en 2 h, 11 min en 4 h, 2,5 min pour une trajectoire.
