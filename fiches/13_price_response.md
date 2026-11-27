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

**Sensibilité à la période d'apprentissage (phase 3.3).** Les options `--train` et `--test` apprennent la réponse sur une période et la testent sur une autre, sans recouvrement.
- Le modèle est gardé sous le nom `price_response_<suffixe>_train<période>.joblib`, que le script 14 peut utiliser avec `--response`.
- Les sorties vont dans `reports/response/train<…>_test<…>/`.

Deux périodes disjointes : A, du 01/10/2025 au 30/04/2026 (automne et hiver), et B, du 01/05 au 12/11/2026 (été et automne). Revenu à 17 GW, en €/MW/jour :

| Apprentissage → test | Simulateur | LP + réponse | Écart |
|---|---|---|---|
| référence : jusqu'au 31/07/2026 → août-novembre 2026 | 144,3 | 133,9 | −7 % |
| A → B | 132,2 | 115,1 | −13 % |
| B → A | 30,9 | 22,8 | −26 % (−8 €/MW/jour) |

Lecture :
- La méthode sous-estime toujours le revenu, c'est-à-dire qu'elle surestime l'effet des batteries.
- L'erreur grandit avec la taille du parc, et quand la saison testée n'a pas été vue à l'apprentissage.
- À 2 et 5 GW, l'écart reste entre −8 % et +1 %.
- En hiver, le revenu est faible : un écart absolu proche de celui de la référence (8 contre 10 €/MW/jour) donne donc un écart relatif plus grand.
- La colonne « emulator_gbm_delta » ne se compare pas directement : ses prédictions (script 10, validation croisée par mois) ont été apprises sur des mois des deux périodes.

**Commandes.**
- `uv run python scripts/13_price_response.py`
- `uv run python scripts/13_price_response.py --train 2025-10-01:2026-04-30 --test 2026-05-01:2026-11-12`
- `uv run python scripts/13_price_response.py --train 2026-05-01:2026-11-12 --test 2025-10-01:2026-04-30`

**Durée.** 1,5 min sans cache, 50 s avec le cache `data/processed/response_dp_*.npz` ; 1 min pour chaque sensibilité.
