# 12 · Émulateur appliqué à la prévision ENGIE, contre-vérification (`scripts/12_adjust_forecast.py`)

**À quoi il sert.** Il applique les émulateurs du script 10 à la prévision horaire d'ENGIE pour 2027-2040, pour chaque puissance de la grille. C'est l'étape 3 telle que l'écrit le client (p' = ŷ · p^E, ou p^E + Δ). Elle sert de **contre-vérification** de la chaîne de référence (script 14).

**Entrées.**
- La prévision ENGIE (`config/base.yaml`, section `forecast.cases`). Elle est **confidentielle**.
- `impact_model_*.joblib` (script 10).

**Sorties.** `data/processed/forecast_adjusted/<cas>/` (confidentiel, ignoré par git) : prix ajustés, résumé annuel, couverture du domaine d'apprentissage, figures et Excel.

**Hypothèses** (en tête de `pce68.model.forecast`).
- **La prévision est supposée sans batteries (0 GW)**, ce qui reste une question à ENGIE.
- Le gaz, le CO2 et la consommation de pompage sont fixés à leur médiane d'apprentissage.
- Hors du domaine d'apprentissage, les arbres extrapolent à plat.

**Limite.** L'émulateur ne dit pas quand les batteries chargent : il ne peut pas calculer de revenu sur la prévision.

**Commande.** `uv run python scripts/12_adjust_forecast.py [--case base_case]`

**Durée.** 80 s pour 9 puissances et 3 modèles.
