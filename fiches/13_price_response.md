# 13 · Réponse du prix aux batteries, et sa validation (`scripts/13_price_response.py`)

**À quoi il sert.** Il apprend de combien le prix bouge quand le parc charge ou décharge d MW, g(d, z), à partir des courbes OMIE. Puis il valide la chaîne « LP + réponse » contre le simulateur sur des mois test.

**Entrées.**
- Les courbes (script 02), les fondamentaux et les combustibles.
- Les panels du script 08, pour la validation.
- `config/base.yaml`, section `response`.

**Sorties.**
- `reports/response/` :
  - `validation_static.csv` : l'erreur sur l'effet prix, par niveau de puissance ;
  - `validation_end_to_end.csv` : prix, spread, revenu en €/MW/jour et en k€/MW/an, par GW ;
  - une figure.
- `data/processed/price_response_*.joblib`, le modèle final utilisé par le script 14.

**Hypothèses** (en tête de `pce68.model.response`).
- La réponse est croissante en d et statique : elle ne dépend que de la puissance du même quart d'heure.
- Elle ne dépend pas de la durée de la batterie. En revanche, la validation a été faite avec des parcs de 2 h.

**Résultat (mois test, 17 GW).** Revenu de 133,9 €/MW/jour, contre 144,3 pour le simulateur (−7 %).

**Commande.** `uv run python scripts/13_price_response.py`

**Durée.** 1,5 min sans cache, 50 s avec le cache `data/processed/response_dp_*.npz`.
