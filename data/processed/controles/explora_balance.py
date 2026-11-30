import sys
import pandas as pd
from pce68.modelo.prevision import lee_prevision

df, _ = lee_prevision(sys.argv[1])
a, h = df["FechaLocal"].dt.year, df["FechaLocal"].dt.hour
eg_nz = (df["HIDRO_ES"] == df["P_BOMBEO_ES"]) & (df["HIDRO_ES"] != 0)
print("égalité non nulle :", eg_nz.sum(), "heures ; exemples :")
print(df.loc[eg_nz, ["FechaLocal", "HIDRO_ES", "P_BOMBEO_ES"]].head(8).to_string(index=False))
print("valeurs égales non nulles les plus fréquentes :", df.loc[eg_nz, "HIDRO_ES"].round(2).value_counts().head(5).to_dict())
print("\nSOLAR_PV : 10 plus grandes valeurs :", df["SOLAR_PV_ES"].nlargest(10).round(1).tolist())
print("max SOLAR_PV par année (MW) :", df.groupby(a)["SOLAR_PV_ES"].max().round(0).astype(int).to_dict())

prod = ["NUCLEAR_ES", "CCGT_ES", "EOLICA_ES", "SOLAR_PV_ES", "SOLAR_TERM_ES", "HIDRO_ES", "FLUY_ES",
        "COGEN_ES", "OTROS_ES", "P_BOMBEO_ES"]
b_sin_imp = df[prod].sum(axis=1) + df["DEMANDA_ES"] + df["EXPORT_ES"]     # demande et export < 0
b_con_imp = b_sin_imp + df["IMPORT_ES"]
mid = h.isin([13, 14])
t = pd.DataFrame({"bilan_13_14h_avec_imports_GW": b_con_imp[mid].groupby(a[mid]).mean() / 1000,
                  "bilan_13_14h_sans_imports_GW": b_sin_imp[mid].groupby(a[mid]).mean() / 1000,
                  "bilan_24h_avec_imports_GW": b_con_imp.groupby(a).mean() / 1000,
                  "imports_13_14h_GW": df.loc[mid, "IMPORT_ES"].groupby(a[mid]).mean() / 1000,
                  "exports_13_14h_GW": -df.loc[mid, "EXPORT_ES"].groupby(a[mid]).mean() / 1000,
                  "part_heures_bilan_negatif_pct": (b_con_imp < -1).groupby(a).mean() * 100})
print("\n", t.round(1).to_string())
for an in (2027, 2033, 2040):
    m = a == an
    print(f"\nprofil horaire {an} (GW, avec imports) :", (b_con_imp[m].groupby(h[m]).mean() / 1000).round(1).to_dict())
print("\nbilan min/max (GW, avec imports) :", round(b_con_imp.min() / 1000, 1), round(b_con_imp.max() / 1000, 1))
print("prix moyen quand bilan > 10 GW :", round(df.loc[b_con_imp > 10000, "PRECIO_ES"].mean(), 1),
      "; part prix <= 0 :", round((df.loc[b_con_imp > 10000, "PRECIO_ES"] <= 0).mean() * 100, 1), "%")
print("prix moyen quand |bilan| < 1 GW :", round(df.loc[b_con_imp.abs() < 1000, "PRECIO_ES"].mean(), 1))
print("corrélation bilan / solaire :", round(b_con_imp.corr(df["SOLAR_PV_ES"]), 3))
