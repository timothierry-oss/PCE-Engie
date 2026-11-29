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
- `--response 20251001_20261112_train20251001_20260430` : une réponse apprise sur une seule période (script 13 `--train`), pour la sensibilité à la période d'apprentissage. Le gaz, le CO2 et le pompage fixés sont alors les médianes de cette période.
- `--horizon day` : un LP par jour au lieu d'un par mois. Le parc ne connaît que les prix du lendemain, comme sur le marché journalier, et chaque jour commence et finit à 50 % de charge. C'est une borne plus prudente que le mois en prévision parfaite.
- `--embedded-storage estimated` (ou `manual`) : batteries déjà présentes dans la prévision, B(t) (phase 5.1, `forecast.embedded_storage`). Un parc de X GW est alors X GW installés **au total** : seuls X − B(t) GW sont ajoutés à la prévision, et les années où X ≤ B(t) sont marquées `already_in_forecast` et non calculées. `estimated` = déficit journalier moyen du bilan horaire de la prévision ÷ durée de la batterie : une **borne haute supposée**, écrite dans `data/processed/controles/implied_storage.csv`. Limite : la réponse du prix, apprise sur un marché presque sans batteries, surestime probablement l'effet de chaque GW ajouté.
- `--step-gw 0.125` : tranches du LP plus fines que `forecast.step_gw` (contrôle de précision, `make precision`).
- `--out <dossier>` : dossier de sortie choisi (utilisé par `run_uncertainty.py`). Avec `--years`, le nom de la variante prend le suffixe `_y<années>` : un test n'écrase plus jamais un calcul complet.

**Sorties.** `data/processed/forecast_lp/<variante>/` (confidentiel) :
- le résumé annuel, en €/MW/jour et en k€/MW/an, avec les GW installés au total (`installed_gw_total`), déjà dans la prévision (`embedded_gw`) et ajoutés (`added_gw`), et le statut de la ligne (`status`) ;
- les synthèses mensuelle et saisonnière ;
- les diagnostics d'équilibre, en % et en €/MW/jour ;
- la couverture du domaine d'apprentissage ;
- les figures et un Excel.

**Hypothèses.**
- La prévision ENGIE est supposée sans batteries (0 GW), ce qui reste une question ouverte.
- Prévision parfaite à l'intérieur de chaque mois, ou de chaque jour avec `--horizon day`.
- Le gaz ne bouge pas p^E.
- Une part importante des heures futures sort du domaine d'apprentissage : voir `coverage.csv`.

**Résultats.** Ils dérivent de la prévision ENGIE, qui est confidentielle. Ils ne sont donc pas recopiés ici : voir `data/processed/forecast_lp/<variante>/annual_summary.csv` sur un poste qui a la prévision.

**Commande.** `uv run python scripts/14_lp_forecast.py [--scenario …] [--duration 4] [--damping 0.75 --gw 5 10 17]`

**Durée.**
- 10 min pour la grille en 2 h, 11 min en 4 h, et 7 à 7,5 min pour la grille jour par jour (`--horizon day`) ;
- 2,5 min pour une trajectoire ;
- 4,5 à 7 min pour une sensibilité sur 5, 10 et 17 GW (`--damping` ou `--response`).
