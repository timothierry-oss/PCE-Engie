import sys
import pandas as pd
from pce68.modelo.prevision import lee_prevision

df, _ = lee_prevision(sys.argv[1])
a, dia = df["FechaLocal"].dt.year, df["FechaLocal"].dt.date
eg = (df["HIDRO_ES"] == df["P_BOMBEO_ES"]) & (df["HIDRO_ES"] > 1)
print("heures égales > 1 MW :", eg.sum(), "; jours concernés :", dia[eg].nunique())
nb = eg.groupby(dia).sum()
print("répartition du nb d'heures égales par jour concerné :", nb[nb > 0].value_counts().sort_index().to_dict())
print("jours à 24 h (ou 23/25) égales :", (nb >= 23).sum(), "; exemples :", [str(d) for d in nb[nb >= 23].index[:8]])
print("par mois de l'année (heures) :", eg.groupby(df["FechaLocal"].dt.month).sum().to_dict())

prod = ["NUCLEAR_ES", "CCGT_ES", "EOLICA_ES", "SOLAR_PV_ES", "SOLAR_TERM_ES", "HIDRO_ES", "FLUY_ES",
        "COGEN_ES", "OTROS_ES", "P_BOMBEO_ES", "IMPORT_ES"]
b = df[prod].sum(axis=1) + df["DEMANDA_ES"] + df["EXPORT_ES"]
t = pd.DataFrame({
    "surplus_GWh_jour": b.clip(lower=0).groupby(a).sum() / 1000 / a.value_counts().sort_index() * 24,
    "deficit_GWh_jour": (-b).clip(lower=0).groupby(a).sum() / 1000 / a.value_counts().sort_index() * 24,
    "P_BOMBEO_GWh_jour": df["P_BOMBEO_ES"].groupby(a).sum() / 1000 / a.value_counts().sort_index() * 24,
    "OTROS_GWh_jour": df["OTROS_ES"].groupby(a).sum() / 1000 / a.value_counts().sort_index() * 24,
})
print("\n", t.round(0).to_string())
