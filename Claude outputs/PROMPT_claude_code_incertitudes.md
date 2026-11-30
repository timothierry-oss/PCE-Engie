# Mission : encadrer les incertitudes (phase 5) sans attendre les réponses d'ENGIE

## Contexte

On continue sur la branche `ameliorations-equipe` du dépôt `~/Projets/PCE-Engie` (phases 0 à 4 faites les 26 et 27/11, voir `CLAUDE.md`, section « Avancement et suite »). Le code est en anglais. Toutes les règles de `CLAUDE.md` restent valables, en particulier :

- rien n'est poussé sur GitHub ;
- les sorties dérivées de la prévision ENGIE restent dans `data/` ;
- aucun chiffre inventé ;
- chaque nouveauté a ses tests ;
- tu annonces avant de modifier un fichier ;
- tu me demandes avant tout calcul de plus de 30 minutes.

Réponds-moi en français, en séparant ce qui est vérifié de ce qui est supposé.

**L'idée de cette phase.** ENGIE n'a pas encore répondu (batteries déjà dans la prévision ? trajectoire ? coûts ?). Plutôt que d'attendre, on transforme chaque inconnue en paramètre, chaque paramètre en fourchette, et on calcule un éventail de résultats. Quand ENGIE répondra, il suffira de lire la bonne case. Le livrable est aussi une liste de **conclusions robustes** : celles qui restent vraies quelles que soient les réponses d'ENGIE.

Commence par lire `CLAUDE.md`, le README, `config/base.yaml`, puis `scripts/14_lp_forecast.py`, `scripts/15_profitability.py`, `src/pce68/economics.py`, `src/pce68/model/forecast.py` et `src/pce68/dispatch/equilibrium.py`. Propose-moi ensuite un plan (fichiers touchés, durée de calcul estimée) et **attends mon accord**.

## 5.1 Le scénario « batteries déjà présentes dans la prévision » B(t)

**Pourquoi.** Le bilan horaire de la prévision ENGIE ne boucle pas (voir `data/processed/controles_prevision.md`). Une partie de l'énergie apparaît « de nulle part » le soir, ce qui ressemble à des batteries qui déchargent. Si la prévision contient déjà B GW de batteries, nos scénarios « X GW » en comptent une partie deux fois.

**Estimation de B(t).** Dans `src/pce68/model/forecast.py`, ajoute une fonction qui estime, année par année, le stockage implicite :

1. Calcule l'écart horaire production − (demande + exports), avec le turbinage `P_BOMBEO_ES` compté côté production.
2. Prends le déficit (écart négatif), somme-le par jour en GWh, puis fais la moyenne par an.
3. Calcule la part de ce déficit qui tombe entre 18 h et 23 h.
4. Déduis-en des GW équivalents : déficit journalier ÷ durée de la batterie (un cycle par jour).

Pour contrôle, mon calcul rapide donnait un déficit moyen de 1,4 GWh/jour en 2027, 5,2 en 2030, 10,0 en 2035 et 15,4 en 2040. La part entre 18 h et 23 h valait 19 % en 2027, puis 55 à 60 % à partir de 2030. Soit environ 0,7, 2,6, 5,0 et 7,7 GW de batteries de 2 h. Explique tout écart avec ces chiffres.

Écris le résultat dans `data/processed/controles/implied_storage.csv`. C'est une **borne haute supposée** : le déficit peut aussi venir d'une production absente du fichier. Dis-le dans l'en-tête du module et dans les sorties.

**Configuration.** Ajoute une nouvelle clé `forecast.embedded_storage`, avec trois modes :

- `none` : hypothèse actuelle, 0 GW dans la prévision ;
- `estimated` : B(t) estimé comme ci-dessus ;
- `manual` : valeurs par année, à `null` en attendant la réponse d'ENGIE.

**Dans le script 14.** Avec B(t) > 0, un scénario « X GW au total » ajoute seulement X − B(t) GW à la prévision. Si X ≤ B(t), la ligne est marquée « déjà dans la prévision » et non calculée. Les sorties donnent les deux colonnes : `installed_gw_total` et `added_gw`.

**Limite à documenter.** La réponse du prix g a été apprise sur 2026, un marché presque sans batteries. Appliquée à une prévision qui contient déjà du stockage, elle surestime probablement l'effet de chaque GW ajouté. Écris-le dans l'en-tête et dans le README.

**Tests.** Bilan qui boucle → 0 GW. Déficit connu → GW attendus. X ≤ B → ligne non calculée.

## 5.2 La grille d'incertitudes

**Le croisement à calculer.** Quatre facteurs :

- batteries déjà présentes : {`none`, `estimated`} ;
- α : {1, 0,75, 0,5} ;
- durée : {2 h, 4 h} ;
- horizon du LP : {`month` (prévision parfaite), `day`}.

Soit 24 variantes, sur la grille de 9 GW (1 à 17). Avec environ 10 minutes par variante, compte environ 4 h au total.

**Mise en œuvre.**

- Ajoute une cible `make uncertainty` et un petit lanceur qui :
  - saute les variantes déjà calculées (reprise possible après une coupure) ;
  - écrit un journal par variante dans `data/logs/` ;
  - nomme les dossiers de sortie de façon lisible (`b-estimated_a0.75_4h_day`, par exemple).
- Vérifie d'abord sur `--years 2027` que tout tourne. **Demande-moi** avant de lancer la grille complète. Je la lancerai probablement pendant une nuit, Mac branché et en veille désactivée : rappelle-moi la commande (`caffeinate`).

**Contrôle de précision.** L'écart d'équilibre vaut environ 1 k€/MW/an à 17 GW, pour un revenu d'environ 8. Relance une seule variante de référence (`none`, α = 1, 2 h, `month`) avec des tranches deux fois plus fines, sur 2027 et 2030 seulement. Indique de combien bougent les revenus à 10 et 17 GW.

## 5.3 La synthèse : `scripts/16_uncertainty.py`

Sorties dans `data/processed/uncertainty/` (confidentiel). Figures et textes des fichiers en anglais.

**Figures.** Trois figures, plus un indicateur d'incertitude de modèle :

1. **Graphique en tornade** à deux points de référence : 10 GW en 2030, et 5 GW en 2027 (batterie de 2 h). Pour chaque facteur : le revenu quand on le fait varier seul, les autres restant au cas central (`none`, α = 1, `month`). Barres triées par ampleur.
2. **Éventail.** Revenu par MW (moyenne 2027-2030) selon les GW installés, une courbe par durée : la valeur centrale, plus le minimum et le maximum sur toutes les variantes.
3. **Carte année × GW** (cas central, 2 h et 4 h), avec des lignes d'égal revenu. Prévois de pouvoir y tracer une trajectoire de GW quand on l'aura.
4. **Incertitude de modèle après 2030.** Compare, année par année, la route A (script 12, émulateur) et la route B (script 14) : spread et revenu, cas central. Ajoute la couverture du domaine (`all_in_range_excl_ccgt_pct`) sur le même graphique. Sur toutes les figures, les années où la couverture tombe sous 50 % sont grisées ou hachurées, avec la mention « extrapolation ».

**Tableau des conclusions robustes.** Pour chaque affirmation candidate, indique dans combien de variantes elle est vraie (sur 24), avec la plage de valeurs observée :

- le revenu par MW à 17 GW est inférieur d'au moins 50 % à celui à 1 GW (moyenne 2027-2030) ;
- la batterie de 4 h rapporte plus que la 2 h par MW à 1 GW et à 5 GW, et moins à 17 GW (donne le GW de bascule dans chaque variante) ;
- le revenu marginal du parc devient négatif au-delà de N GW en 2030 (donne N par variante) ;
- un MW installé en 2027 gagne plus sur 2027-2030 qu'un MW installé en 2030 sur 2030-2033 (cas à GW constant ; à reformuler avec une trajectoire plus tard).

Les seuils (50 %, etc.) sont des choix de formulation : mets-les en config et dis-le. Ne présente comme robuste que ce qui est vrai dans les 24 variantes. Le reste est classé « dépend de… », avec le facteur responsable.

**Résumé.** Un fichier `summary.md` en français : une demi-page lisible par l'équipe, avec les chiffres clés, ce qui est robuste et ce qui dépend de quel facteur.

## 5.4 Rentabilité sans les coûts : le coût maximal supportable

**L'idée.** On n'a pas les coûts, mais on peut inverser la question. La valeur actuelle des revenus d'1 MW mis en service l'année Y est exactement le **coût total maximal** (investissement + coûts fixes actualisés) qu'il peut supporter pour être rentable. ENGIE n'aura plus qu'à comparer avec ses propres coûts.

**Calcul.** Ajoute cette sortie au script 15 (`max_supportable_cost_keur_mw`), par :

- année de mise en service (`economics.install_years`) ;
- taille de parc ;
- durée de batterie ;
- variante de la grille.

**Les hypothèses de calcul.** Le calcul a besoin d'un taux d'actualisation et d'une durée de vie. **Propose-moi** une grille (par exemple 3 taux et 2 durées) dans une clé `economics.calculation_grid`, marquée comme « hypothèses de calcul, pas des données ». Ne l'utilise qu'après mon accord. Les clés de coûts existantes restent à `null`.

**Revenus après 2040.** On n'a pas de prévision au-delà de 2040. Garde la troncature actuelle, et indique dans les sorties combien d'années de vie sont réellement couvertes.

**Fourchettes de coûts publiées.** L'équipe cherche dans la revue de littérature des coûts de batteries publiés. Prévois une clé `economics.published_costs` : une liste de `{source, url, year, duration_h, capex_eur_kw, fixed_om_eur_kw_year}`, vide pour l'instant. Si elle est remplie, le script trace ces coûts en bandes horizontales sur la figure du coût maximal supportable, en citant la source.

## 5.5 Mettre à jour la documentation

- Une fiche `fiches/16_uncertainty.md`, et la fiche 15 mise à jour.
- Le README : nouvelle section « Incertitudes ». Pour chaque inconnue : pourquoi on n'est pas sûrs, dans quel sens ça peut jouer, comment le code l'encadre.
- `CLAUDE.md`, section « Avancement et suite ».

## À la fin, envoie-moi un bilan en français

1. Ce qui a changé (fichiers, fonctions).
2. Les commandes pour reproduire, et la durée réelle des calculs.
3. L'état des tests et du lint.
4. Le tableau des conclusions robustes, et le graphique en tornade décrit en deux phrases : quel facteur pèse le plus, et de combien.
5. Ce qui reste supposé.
