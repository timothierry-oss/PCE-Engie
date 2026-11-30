# 16 · Incertitudes : grille de variantes et conclusions robustes (`scripts/run_uncertainty.py`, `scripts/16_uncertainty.py`)

**À quoi il sert.** ENGIE n'a pas encore répondu : la prévision contient-elle des batteries ? quelle trajectoire ? quels coûts ? Plutôt que d'attendre, chaque inconnue devient un paramètre, chaque paramètre une fourchette, et toutes les combinaisons sont calculées. Quand ENGIE répondra, il suffira de lire la bonne case. Le script 16 dit aussi quelles conclusions restent vraies quelles que soient les réponses.

**Les quatre facteurs** (`config/base.yaml`, section `uncertainty`). Ils donnent 24 variantes de la route B (script 14), chacune sur la grille de 9 GW.

| Facteur | Valeurs | Cas central |
|---|---|---|
| Batteries déjà dans la prévision, B(t) | `none`, `estimated` | `none` |
| Amortissement α de la réponse du prix | 1, 0,75, 0,5 | 1 |
| Durée de la batterie | 2 h, 4 h | les deux |
| Horizon du LP | `month` (prévision parfaite du mois), `day` | `month` |

**B(t) estimé** (`pce68.model.forecast.implied_storage`) :
- on calcule le bilan horaire de la prévision : production (dont turbinage `P_BOMBEO_ES` et imports) moins demande et exports ;
- on garde le déficit (bilan négatif), on le somme par jour en GWh, puis on en fait la moyenne par an ;
- on divise par la durée de la batterie (un cycle par jour) pour obtenir des GW équivalents.

C'est une **borne haute supposée** : le déficit peut aussi venir d'une production absente du fichier. Sortie : `data/processed/controles/implied_storage.csv`.

**Étapes** (`make uncertainty`) :
1. `run_uncertainty.py` lance le script 14 pour chaque variante, dans `data/processed/forecast_lp/uncertainty/<variante>/`, par exemple `b-estimated_a0.75_4h_day`.
   - Un journal par variante est écrit dans `data/logs/uncertainty/`.
   - Une variante terminée écrit `done.json` et est sautée au lancement suivant : on peut relancer après une coupure.
   - `--years 2027` lance un test dans un dossier séparé (`uncertainty_y2027`) ; `--jobs 2` lance deux variantes à la fois.
2. `15_profitability.py --uncertainty` calcule le coût maximal supportable de chaque variante (fiche [15](15_profitability.md)).
3. `16_uncertainty.py` produit les figures, les conclusions et la synthèse.

**Sorties du script 16** (`data/processed/uncertainty/`, confidentiel) :
- `tornado.png` : le revenu par MW à 10 GW en 2030 et à 5 GW en 2027 (2 h), quand chaque facteur varie seul, les autres restant au cas central ;
- `fan.png` : le revenu par MW (moyenne 2027-2030) selon les GW installés, avec le cas central et le minimum et le maximum sur les variantes, une courbe par durée ;
- `heatmap.png` : une carte année × GW (cas central, 2 h et 4 h) avec des lignes d'égal revenu. Une trajectoire de `forecast.trajectories` y est tracée dès qu'elle est remplie (ou avec `--trajectory`) ;
- `model_uncertainty.png` : la route A (émulateur, script 12) contre la route B, en spread et en revenu, avec la couverture du domaine d'apprentissage ;
- `robust_conclusions.csv` et `claims_by_variant.csv` : les conclusions candidates, variante par variante ;
- `precision.csv` : le contrôle de précision, s'il a été lancé ;
- `summary.md` : une demi-page en français pour l'équipe.

**Règles de lecture.**
- Une conclusion est **robuste** seulement si elle est vraie, et calculable, dans toutes les variantes. Sinon, elle « dépend de » le facteur qui sépare les variantes où elle est vraie des autres. Quand elle est vraie partout où elle est évaluable mais ne l'est pas partout (typiquement un parc X ≤ B(t), déjà dans la prévision avec B estimé), le statut le dit : « vraie partout où elle est évaluable, non évaluable dans k ». Le facteur la rend alors non calculable, pas fausse.
- Les seuils (50 %, 1 et 5 GW, 2030, etc.) sont des **choix de formulation** (`uncertainty.claims`), pas des résultats.
- Les années où moins de 50 % des heures sont dans le domaine d'apprentissage sont hachurées « extrapolation » (`uncertainty.coverage_threshold_pct`).
- Le revenu de la route A est celui d'1 MW qui prend le prix de l'émulateur comme donné : c'est une hypothèse du script 16.
- Avec B estimé, le revenu par MW est celui des MW **ajoutés**, et les parcs X ≤ B(t) ne sont pas calculés.

**Contrôle de précision.** `make precision` relance le cas central (2 h, mois) avec des tranches de 0,125 GW au lieu de 0,25, sur 2027 et 2030 seulement. Le script 16 compare les revenus à 10 et 17 GW.

**Commandes.**
```
uv run python scripts/run_uncertainty.py --years 2027 --jobs 2         # test
caffeinate -is make uncertainty JOBS=2                                 # grille complète, une nuit
uv run python scripts/16_uncertainty.py --runs data/processed/forecast_lp/uncertainty_y2027 --window 2027 2027
```
Pour une nuit : Mac branché, capot ouvert (fermer le capot met le Mac en veille, même avec `caffeinate`).

**Durée** (mesurée le 29/11/2026 sur le MacBook M1 de 8 Go, sauf mention contraire) :
- test `--years 2027` des 24 variantes : 13 min (22 variantes deux par deux) ;
- grille complète avec `--jobs 2` : **2 h 19 min** (nuit du 29 au 30/11/2026, 24/24 réussies), dont 15 et 16 en quelques secondes. Une variante dure de 7 à 19 min quand deux tournent à la fois : LP au mois plus long que LP au jour, B estimé plus court (moins de MW ajoutés). Une variante à la fois : environ 3,5 h (estimation, non mesurée) ;
- `make precision` : environ 5 min ;
- `15_profitability.py --uncertainty` : quelques secondes ; `16_uncertainty.py` : 10 s, dont les 504 LP de la route A.

**Résultats.** Ils dérivent de la prévision ENGIE, qui est confidentielle : voir `data/processed/uncertainty/summary.md` sur un poste qui a la prévision.
