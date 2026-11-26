# 10 · Émulateur de l'impact des batteries, étape 2 du client (`scripts/10_impact_model.py`)

**À quoi il sert.** Il apprend une approximation rapide du simulateur 08 : le prix avec X GW, p^X = f(t, X, z), où z regroupe des variables observables (heure, saison, prix sans batteries, demande, renouvelables, gaz, CO2…).

**Modèles comparés.**
- Une régression ridge, transparente.
- Du gradient boosting.
- Deux cibles :
  - le rapport y = p^X / p0 (formule du client), pondéré par p0², car le rapport explose quand p0 est proche de 0 ;
  - l'écart Δ = p^X − p0.

**Entrées.**
- Les panels du script 08.
- `data/processed/fundamentals.parquet` (script 07) et `data/processed/fuels.parquet` (script 09).

**Sorties.**
- `reports/model/` : métriques (globales et par mois), résultats par GW, coefficients de la ridge, figures.
- `data/processed/cv_predictions_*.parquet` et `impact_model_*.joblib`.

**Hypothèses** (en tête de `pce68.model.impact`).
- Validation hors échantillon : chaque mois est prédit par un modèle entraîné sans ce mois.

**Résultat.** Le meilleur modèle est `gbm_delta`, avec une erreur de prix de 4,5 €/MWh. Les modèles « rapport » non pondérés sont inutilisables.

**Commande.** `uv run python scripts/10_impact_model.py`, puis la même commande avec `--periods 2026-01-01:2026-11-12`.

**Durée.** 4,5 min, puis 3 min (2,9 Go de mémoire au plus).
