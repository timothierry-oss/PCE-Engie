# Synthèse des incertitudes (phase 5)

CONFIDENTIEL : chiffres tirés de la prévision ENGIE, usage interne. Généré par `scripts/16_uncertainty.py` le 29/11/2026, à partir de 24 variantes sur 24 (`data/processed/forecast_lp/uncertainty_y2027`), années 2027 à 2027.

## Chiffres clés : revenu par MW, moyenne 2027 (k€/MW/an)

Cas central (pas de batteries dans la prévision, α = 1, LP au mois) et, entre crochets, le minimum et le maximum sur les variantes.

| GW installés | 2 h | 4 h |
|---|---|---|
| 1 | 72,6 [68,1 ; 80,4] | 125,2 [119,0 ; 139,3] |
| 5 | 50,5 [48,3 ; 65,4] | 70,7 [67,1 ; 104,8] |
| 10 | 34,2 [32,8 ; 51,9] | 28,8 [24,2 ; 67,7] |
| 17 | 18,8 [16,8 ; 37,6] | 8,7 [2,9 ; 30,6] |

## Ce qui pèse le plus (tornade, batterie de 2 h)

- 10 GW en 2030 : non calculé.
- 5 GW en 2027 : revenu central 50,5 k€/MW/an. Le facteur le plus influent est **amortissement α** : de 50,5 à 63,2 (amplitude 12,7 k€/MW/an, soit 25 % du central). Ensuite : batteries déjà dans la prévision (B) (3,0 k€/MW/an) ; horizon du LP (2,2 k€/MW/an).

## Conclusions robustes (vraies dans toutes les variantes ; 24 sur 24 calculées)

- Le revenu par MW à 17 GW est inférieur d'au moins 50 % à celui à 1 GW (moyenne 2027) : vraie dans 24/24 ; valeurs de 51,5 à 97,6.
- Le revenu par MW à 17 GW est inférieur d'au moins 50 % à celui du plus petit parc calculé (moyenne 2027) : vraie dans 24/24 ; valeurs de 51,5 à 97,6.
- La batterie de 4 h rapporte plus par MW que la 2 h à 1 et 5 GW, et moins à 17 GW (moyenne 2027) ; valeur = GW de bascule : vraie dans 12/12 ; valeurs de 8,2 à 14,5.

## Conclusions qui dépendent d'un facteur

- Aucune.

## Conclusions non évaluables avec ces résultats

- Le revenu marginal du parc devient négatif dans la grille en 2030 ; valeur = GW au-delà duquel il est négatif : années ou parcs non calculés.
- Un MW installé en 2027 gagne plus sur 2027-2030 qu'un MW installé en 2030 sur 2030-2033, à 5 GW constants (sans actualisation) ; valeur = écart en k€/MW : années ou parcs non calculés.
- Un MW installé en 2027 gagne plus sur 2027-2030 qu'un MW installé en 2030 sur 2030-2033, à 10 GW constants (sans actualisation) ; valeur = écart en k€/MW : années ou parcs non calculés.
- Un MW installé en 2027 gagne plus sur 2027-2030 qu'un MW installé en 2030 sur 2030-2033, à 17 GW constants (sans actualisation) ; valeur = écart en k€/MW : années ou parcs non calculés.

## Incertitude de modèle et précision

- Route A contre route B à 5 GW : revenu de la route A +18 % par rapport à la route B.
- Route A contre route B à 10 GW : revenu de la route A +53 % par rapport à la route B.
- Route A contre route B à 17 GW : revenu de la route A +139 % par rapport à la route B.

## À garder en tête

- B(t) « estimé » est une borne haute supposée : le déficit du bilan peut venir d'une production absente du fichier. La réponse du prix, apprise sur un marché presque sans batteries, surestime probablement l'effet de chaque GW ajouté quand la prévision contient déjà du stockage.
- α est une sensibilité, pas une estimation. Le LP au mois suppose une prévision parfaite (plafond de revenu).
- Les seuils des conclusions (50 %, 1 et 5 GW, etc.) sont des choix de formulation (`config uncertainty.claims`).
