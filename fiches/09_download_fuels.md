# 09 · Télécharger les prix du gaz et du CO2 (`scripts/09_download_fuels.py`)

**À quoi il sert.** Il récupère le prix journalier du gaz (indice MIBGAS-ES) et le prix du CO2, deux variables explicatives des modèles.

**Entrées.**
- Le site de MIBGAS : un Excel par an.
- L'API ESIOS, pour l'indicateur 1391 (CO2) ; le jeton est dans `.env`.

**Sorties.** `data/processed/fuels.parquet`, avec les colonnes `day`, `gas_mibgas_es` (€/MWh) et `co2_eur_t` (€/t).

**Hypothèses** (`config/base.yaml`, section `fuels` ; en tête de `pce68.data.mibgas`).
- La journée gazière (de 6 h à 6 h) est rattachée au jour du marché électrique.
- La série ESIOS 1391 du CO2 est mensuelle et très lissée : c'est une **approximation** du prix EUA, à remplacer par l'EUA journalier si ENGIE le fournit.

**Commande.** `uv run python scripts/09_download_fuels.py`

**Durée.** 12 s.
