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
- `max_supportable_cost.csv` et `.png` : le **coût maximal supportable** (phase 5.4), calculé sans aucun coût.

**Coût maximal supportable.** On ne connaît pas les coûts, alors on inverse la question. La valeur actuelle des revenus d'1 MW mis en service l'année Y est exactement le coût total maximal (investissement + coûts fixes actualisés) qu'il peut supporter pour être rentable. ENGIE n'a plus qu'à le comparer à ses propres coûts.
- Il est donné par année de mise en service (`economics.install_years`), taille de parc, durée de batterie, taux d'actualisation et durée de vie.
- Taux (5, 7 et 9 % réels), durées de vie (10 et 15 ans) et dégradation (0, donc un plafond) : `economics.calculation_grid`. Ce sont des **hypothèses de calcul, pas des données** (grille validée par Paul le 29/11/2026). Les clés de coûts restent à `null`.
- Les revenus s'arrêtent en 2040 : la colonne `years_covered` dit combien d'années de vie sont réellement couvertes, et la figure l'écrit (« 6/15 y »).
- Les coûts publiés de la revue de littérature se mettent dans `economics.published_costs` (source, url, année, durée, capex, coût fixe). Le script les trace alors en bandes horizontales, en citant la source. La bande va du taux le plus haut au plus bas de la grille.
- `--uncertainty` : le même calcul pour les 24 variantes de la grille d'incertitudes, dans `data/processed/profitability/uncertainty/` (voir la fiche [16](16_uncertainty.md)). La bande du graphique couvre les variantes au taux central ; une variante dont le parc est déjà dans la prévision une année de la vie de la batterie (B estimé) est écartée, car son coût n'est pas défini (le compter sur les seules autres années comparerait des durées de vie différentes).

**Hypothèses.**
- La VAN est **tronquée à 2040** et signalée comme telle, sauf si un revenu après la prévision est fourni.
- Le capex est le même pour toutes les années de mise en service, sauf si `capex_by_install_year` est fourni.

**Commande.** `uv run python scripts/15_profitability.py [--duration 4] [--uncertainty]`

**Durée.** Quelques secondes.
