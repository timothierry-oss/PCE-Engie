# 15 · Rentabilité d'un MW de batterie (`scripts/15_profitability.py`)

**À quoi il sert.** Il répond à deux questions : « jusqu'à combien de GW une batterie reste-t-elle rentable ? » et « vaut-il mieux installer maintenant ou attendre ? ».

**Deux revenus par MW** (en tête de `pce68.economics`).
- Le **revenu moyen** R(X) : ce que gagne chaque MW quand X GW sont installés. C'est le bon critère pour un investisseur qui ne possède qu'une petite part du parc, comme ENGIE.
- Le **revenu marginal**, ΔR_total / ΔX : ce que rapporte le MW ajouté, une fois retirée la perte qu'il impose au parc existant. Il donne la taille de parc optimale pour le système. Il peut devenir négatif quand le parc est grand.

**Entrées.**
- Les sorties du script 14 : la grille pour les revenus, les trajectoires pour la VAN.
- `config/base.yaml`, section `economics`. **Tous les coûts y sont à `null` (A FOURNIR)** : investissement et coût fixe par durée (fourchette basse, centrale, haute), durée de vie, taux d'actualisation, dégradation.

**Sorties.** `data/processed/profitability/<cas>_<durée>h/` (confidentiel) :
- `revenues_by_gw.csv` et `marginal_vs_cost.png` ;
- `break_even.csv`, `npv.csv` et `npv_by_install_year.png`, **seulement quand les coûts sont fournis**. Sans les coûts, le script le dit et saute ces étapes.

**Hypothèses.**
- La VAN est **tronquée à 2040** et signalée comme telle, sauf si un revenu après la prévision est fourni.
- Le capex est le même pour toutes les années de mise en service, sauf si `capex_by_install_year` est fourni.

**Commande.** `uv run python scripts/15_profitability.py [--duration 4]`

**Durée.** Quelques secondes.
