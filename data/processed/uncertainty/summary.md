# Synthèse des incertitudes (phase 5)

CONFIDENTIEL : chiffres tirés de la prévision ENGIE, usage interne. Généré par `scripts/16_uncertainty.py` le 30/11/2026, à partir de 24 variantes sur 24 (`data/processed/forecast_lp/uncertainty`), années 2027 à 2040.

## Chiffres clés : revenu par MW, moyenne 2027-2030 (k€/MW/an)

Cas central (pas de batteries dans la prévision, α = 1, LP au mois) et, entre crochets, le minimum et le maximum sur les variantes.

| GW installés | 2 h | 4 h |
|---|---|---|
| 1 | 52,6 [49,2 ; 56,8] | 88,7 [84,2 ; 98,6] |
| 5 | 32,4 [31,1 ; 48,2] | 40,0 [37,6 ; 72,0] |
| 10 | 19,4 [18,3 ; 35,2] | 12,8 [9,3 ; 39,7] |
| 17 | 8,9 [7,3 ; 23,1] | 4,1 [0,8 ; 14,8] |

## Ce qui pèse le plus (tornade, batterie de 2 h)

- 10 GW en 2030 : revenu central 10,4 k€/MW/an. Le facteur le plus influent est **amortissement α** : de 10,4 à 20,7 (amplitude 10,4 k€/MW/an, soit 100 % du central). Ensuite : batteries déjà dans la prévision (B) (4,5 k€/MW/an) ; horizon du LP (1,1 k€/MW/an). Année en extrapolation (couverture 48 %).
- 5 GW en 2027 : revenu central 50,5 k€/MW/an. Le facteur le plus influent est **amortissement α** : de 50,5 à 63,2 (amplitude 12,7 k€/MW/an, soit 25 % du central). Ensuite : batteries déjà dans la prévision (B) (3,0 k€/MW/an) ; horizon du LP (2,2 k€/MW/an).

## Conclusions robustes (vraies dans toutes les variantes ; 24 sur 24 calculées)

- Le revenu par MW à 17 GW est inférieur d'au moins 50 % à celui du plus petit parc calculé (moyenne 2027-2030) : vraie dans 24/24 ; valeurs de 56,9 à 99,0.
- Le revenu marginal du parc devient négatif dans la grille en 2030 ; valeur = GW au-delà duquel il est négatif : vraie dans 24/24 ; valeurs de 3,5 à 12,8.
- Un MW installé en 2027 gagne plus sur 2027-2030 qu'un MW installé en 2030 sur 2030-2033, à 10 GW constants (sans actualisation) ; valeur = écart en k€/MW : vraie dans 24/24 ; valeurs de 21,0 à 75,9.
- Un MW installé en 2027 gagne plus sur 2027-2030 qu'un MW installé en 2030 sur 2030-2033, à 17 GW constants (sans actualisation) ; valeur = écart en k€/MW : vraie dans 24/24 ; valeurs de 3,2 à 41,3.

## Conclusions qui dépendent d'un facteur

- Le revenu par MW à 17 GW est inférieur d'au moins 50 % à celui à 1 GW (moyenne 2027-2030) : vraie dans 12/24 (évaluable dans 12) ; dépend de batteries déjà dans la prévision (B) : vraie partout où elle est évaluable, non évaluable dans 12 ; valeurs de 61,8 à 99,0.
- La batterie de 4 h rapporte plus par MW que la 2 h à 1 et 5 GW, et moins à 17 GW (moyenne 2027-2030) ; valeur = GW de bascule : vraie dans 6/12 (évaluable dans 6) ; dépend de batteries déjà dans la prévision (B) : vraie partout où elle est évaluable, non évaluable dans 6 ; valeurs de 6,6 à 11,8.
- Un MW installé en 2027 gagne plus sur 2027-2030 qu'un MW installé en 2030 sur 2030-2033, à 5 GW constants (sans actualisation) ; valeur = écart en k€/MW : vraie dans 18/24 (évaluable dans 18) ; dépend surtout de batteries déjà dans la prévision (B) : vraie partout où elle est évaluable, non évaluable dans 6 ; valeurs de 39,2 à 101,5.

## Incertitude de modèle et précision

- Années en extrapolation (couverture du domaine < 50 %) : 2030 à 2040.
- Route A contre route B à 5 GW après 2030 : revenu de la route A de +35 à +52 % par rapport à la route B.
- Route A contre route B à 10 GW après 2030 : revenu de la route A de +104 à +155 % par rapport à la route B.
- Route A contre route B à 17 GW après 2030 : revenu de la route A de +375 à +514 % par rapport à la route B.
- Tranches deux fois plus fines (0.125 GW) : le revenu bouge de -0,0 à +0,3 % (10 GW en 2027, 10 GW en 2030, 17 GW en 2027, 17 GW en 2030).

## À garder en tête

- B(t) « estimé » est une borne haute supposée : le déficit du bilan peut venir d'une production absente du fichier. La réponse du prix, apprise sur un marché presque sans batteries, surestime probablement l'effet de chaque GW ajouté quand la prévision contient déjà du stockage.
- α est une sensibilité, pas une estimation. Le LP au mois suppose une prévision parfaite (plafond de revenu).
- Les seuils des conclusions (50 %, 1 et 5 GW, etc.) sont des choix de formulation (`config uncertainty.claims`).
