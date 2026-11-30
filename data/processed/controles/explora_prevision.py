import sys
import pandas as pd
from pce68.modelo.prevision import lee_prevision, COLUMNAS_FICHERO

df, avisos = lee_prevision(sys.argv[1])
print("avisos:", avisos)
print(df.shape, df["FechaLocal"].min(), df["FechaLocal"].max())
num = df[COLUMNAS_FICHERO[1:]]
print("\nsignes (part d'heures < 0, = 0, > 0) et moyenne (MW) :")
print(pd.DataFrame({"neg": (num < 0).mean(), "zero": (num == 0).mean(), "pos": (num > 0).mean(),
                    "moyenne": num.mean(), "min": num.min(), "max": num.max()}).round(3).to_string())
eg = df["HIDRO_ES"] == df["P_BOMBEO_ES"]
print("\nHIDRO == P_BOMBEO :", round(eg.mean() * 100, 1), "% des heures ;",
      "dont les deux à 0 :", round((eg & (df["HIDRO_ES"] == 0)).mean() * 100, 1), "%")
print("par année (%) :", (eg.groupby(df["FechaLocal"].dt.year).mean() * 100).round(1).to_dict())
print("par heure (%) :", (eg.groupby(df["FechaLocal"].dt.hour).mean() * 100).round(0).astype(int).to_dict())
