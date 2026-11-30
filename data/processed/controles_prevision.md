# Contrôles de la prévision ENGIE (forecast_base_case.xlsx)

CONFIDENTIEL : dérivé de la prévision ENGIE, reste dans `data/` (ignoré par git).
Fait le 26/11/2026 sur `data/forecast_base_case.xlsx` : 122 736 heures, du 01/01/2027 à 0 h au 31/12/2040 à 23 h, heure locale.
Fichier lu avec `pce68.modelo.prevision.lee_prevision`. Rien n'a été corrigé, sauf la réparation déjà présente dans le code (point 1).
Tableau annuel : `controles_prevision.csv`. Scripts d'analyse : `controles/` (à intégrer au dépôt avec des tests en phase 1).

## 1. Valeur texte dans EXPORT_ES (vérifié)

Ligne 51 du fichier Excel (03/01/2027 à 1 h, heure locale), `EXPORT_ES = '-4011,2vsc'`. Les heures voisines valent −3 975 et −4 004 MW, donc −4 011,2 est cohérent. C'est la seule valeur non numérique des 14 colonnes. `lee_prevision` la remplace par -4011,2 MW en retirant le texte et en lisant la virgule comme séparateur décimal. **Supposé** : « vsc » est une faute de frappe. Effet négligeable (1 heure sur 122 736).

## 2. HIDRO_ES identique à P_BOMBEO_ES (vérifié, mais à nuancer)

- Égalité dans **40,6 %** des heures. Mais **dans 37,5 % des heures, les deux valent 0**. Cela se produit surtout entre 10 h et 17 h : égalité dans plus de 85 % des heures entre 11 h et 15 h, quand le solaire couvre la demande. Cette partie n'est pas forcément une anomalie.
- Égalité avec une valeur non nulle : 3 874 heures (3,2 %). Dans 2 194 d'entre elles, les deux valent 0,1 ou 0,2 MW (quasi nul). **Il reste 1 663 heures sur 279 jours où les deux colonnes ont la même valeur au-dessus de 1 MW** (par exemple 1 812,80 MW le 01/01/2027 à 3 h). Ces heures sont dispersées (1 à 19 heures par jour, jamais une journée entière) et concentrées en novembre (635 h), septembre et octobre.
- Question à ENGIE : ces 1 663 heures sont-elles une erreur d'export (une colonne recopiée dans l'autre) ? P_BOMBEO_ES est-il la production des turbines de pompage, et HIDRO_ES l'hydraulique hors pompage ?

## 3. Le bilan horaire ne boucle pas, surtout à midi (vérifié)

Bilan = NUCLEAR + CCGT + EOLICA + SOLAR_PV + SOLAR_TERM + HIDRO + FLUY + COGEN + OTROS + P_BOMBEO + IMPORT + DEMANDA + EXPORT (DEMANDA et EXPORT sont négatifs dans le fichier).

| Année | Bilan moyen 13-14 h (GW) | Sans les imports (GW) | Moyenne sur 24 h (GW) | Surplus (GWh/jour) | Déficit (GWh/jour) | Production du pompage (GWh/jour) | Prix moyen quand le surplus dépasse 10 GW (€/MWh) |
|---|---|---|---|---|---|---|---|
| 2027 | 11,1 | 10,7 | 3,8 | 93 | 1 | 21 | −0,2 |
| 2030 | 15,3 | 14,3 | 5,0 | 125 | 5 | 26 | 19,1 |
| 2035 | 24,0 | 22,1 | 7,7 | 195 | 10 | 31 | 44,2 |
| 2040 | 30,1 | 27,5 | 10,2 | 259 | 15 | 32 | 41,7 |

- Le surplus suit le solaire (corrélation 0,89 avec SOLAR_PV_ES). La nuit, le surplus est de 1 à 3 GW. Le soir (20-22 h), le déficit est faible : −0,9 à −1,3 GW en 2033 et 2040.
- **L'énergie en surplus n'est pas restituée plus tard** : le déficit et la production du pompage restent bien en dessous du surplus (en 2040 : 259 GWh/jour de surplus contre 15 de déficit et 32 de pompage).
- **Le prix reste positif pendant ces heures de surplus à partir de 2030** (19 à 44 €/MWh en moyenne quand le surplus dépasse 10 GW), alors qu'il est proche de 0 en 2027.

Interprétations possibles (**toutes supposées**, à vérifier avec ENGIE) :
1. Le solaire et l'éolien sont donnés en production disponible, sans retirer l'écrêtement.
2. Des consommations ne figurent pas dans le fichier : consommation de pompage (il n'y a pas de colonne), charge de batteries, électrolyseurs, pertes du réseau.
3. La hausse du prix en heures de surplus après 2030 cadre mal avec de l'écrêtement pur. Elle s'explique mieux par une demande flexible croissante qui achète à ces heures (batteries, électrolyseurs). **Si ce sont des batteries, l'hypothèse « prévision = 0 GW » est fausse**, et nos scénarios de X GW doubleraient une partie du stockage déjà présent.

## 4. Autres vérifications (sans anomalie)

- SOLAR_PV_ES vaut au maximum 99 990 MW en 2040. Ce maximum croît régulièrement, de 45 GW en 2027 à 100 GW en 2040, sans valeur aberrante isolée : **supposé** cohérent avec une hausse du parc installé.
- PRECIO_ES : de −9,4 à 250,5 €/MWh ; 4,4 % d'heures à 0 et 0,7 % d'heures négatives.
- DEMANDA_ES et EXPORT_ES sont toujours négatifs ou nuls, les autres colonnes toujours positives ou nulles.

## Questions pour ENGIE

1. La prévision contient-elle des batteries, ou une autre demande flexible (électrolyse) ? Combien de GW, avec quelle trajectoire ?
2. Comment le surplus de midi est-il absorbé (écrêtement, pompage, batteries, autre) ? Peut-on avoir les colonnes manquantes (consommation de pompage, charge de stockage, écrêtement) ?
3. Les 1 663 heures où HIDRO_ES = P_BOMBEO_ES (au-dessus de 1 MW) sont-elles une erreur d'export ?
4. La valeur `-4011,2vsc` (EXPORT_ES, ligne 51) vaut-elle bien -4011,2 MW ?
