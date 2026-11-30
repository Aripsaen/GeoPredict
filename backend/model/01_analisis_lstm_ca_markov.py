#!/usr/bin/env python
# coding: utf-8



import json, gc, time
import numpy as np
import pandas as pd
import rasterio
import matplotlib.pyplot as plt
from pathlib import Path
from scipy.ndimage import uniform_filter, distance_transform_edt, binary_dilation

import torch
import torch.nn as nn
from sklearn.metrics import roc_auc_score, average_precision_score, cohen_kappa_score

pd.set_option("display.width", 220); pd.set_option("display.max_columns", 20)
torch.manual_seed(42); np.random.seed(42)
DISP = torch.device("cuda" if torch.cuda.is_available() else "cpu")
print("torch", torch.__version__, "|", DISP)



# ─────────── RUTAS ───────────
import os

RAIZ = Path(os.environ.get("GEOPREDICT_DATA_DIR",Path(__file__).resolve().parent.parent / "data"))

RASTERS = RAIZ / "cortados" / "reclasificado_real"

DRIVERS_TIF = RAIZ / "Driver_Factors" / "driver_factors.tif"

RUTA_AP = RAIZ / "Areas Protegidas" / "areas_protegidas_guayas.tif"
CACHE = RASTERS.parent / "features_cache"
SALIDA = Path(os.environ.get("GEOPREDICT_OUTPUT_DIR",RASTERS.parent / "resultados")
)
CACHE.mkdir(exist_ok=True); SALIDA.mkdir(exist_ok=True)

def ruta_anio(a): return RASTERS / f"{a}_recl.tif"


print("RASTERS:", RASTERS)
print("DRIVERS:", DRIVERS_TIF)
print("AREAS:", RUTA_AP)

# ─────────── CLASES ───────────
CLASES = {1: "Bosque", 2: "Formacion natural", 3: "Acuicultura", 4: "Agua",
          5: "Manglar", 6: "Agricultura", 7: "Area sin vegetacion"}
CODIGOS, NOMBRES = list(CLASES.keys()), list(CLASES.values())
N_CLASES = len(CODIGOS)
COD_ACUI = 3
ACUI = CODIGOS.index(COD_ACUI)
COLORES = {"Bosque": "#1b7a3d", "Formacion natural": "#8fbf5a", "Acuicultura": "#c0562e",
           "Agua": "#20278d", "Manglar": "#0f6e56", "Agricultura": "#e0b13a",
           "Area sin vegetacion": "#b0a99a"}

# ─────────── AÑOS ───────────
ANIOS = list(range(2015, 2025))
T_TOTAL = len(ANIOS)
IDX_VAL = 7                                            # 2022 = último año de entrada
T_ENT = IDX_VAL                                        # 7 transiciones de calibración
PERIODOS_CAL = [f"{a}-{a+1}" for a in ANIOS[:T_ENT]]
PERIODO_VAL  = f"{ANIOS[IDX_VAL]}-{ANIOS[IDX_VAL+1]}"

# ─────────── DRIVERS ───────────
BANDA_TIF = {"dem": 0, "pendiente": 1, "dist_agua": 2, "dist_calles": 3,
             "dist_area_protegida": 4, "dist_ciudades": 5, "poblacion": 6,
             "precipitacion": 7}
DRIVERS_USAR = ["dem", "pendiente", "dist_agua", "dist_calles",
                "dist_area_protegida", "precipitacion"]
METODO_NORM = {"dem": "cuantiles", "pendiente": "cuantiles", "poblacion": "cuantiles",
               "dist_agua": "log_minmax", "dist_calles": "log_minmax",
               "dist_area_protegida": "log_minmax", "dist_ciudades": "log_minmax",
               "precipitacion": "minmax"}

RANGO_ESPERADO = {"dem": (-100, 7000), "pendiente": (0, 90), "dist_agua": (0, 100_000),
                  "dist_calles": (0, 100_000), "dist_area_protegida": (0, 100_000),
                  "precipitacion": (100, 6000)}

# ─────────── HIPERPARÁMETROS ───────────
VENTANA, N_OCULTO, DROPOUT = 3, 16, 0.2
LR, BATCH, EPOCAS, PACIENCIA = 1e-3, 4096, 300, 40
SEP_RALEO, RATIO_NEG = 3, 3
LADO_BLOQUE, FRAC_VAL, N_QUANT = 200, 0.2, 1001
ESCALA_DENS, TOPE_DIST_M = 255.0, 65535
BLOQUE_INFER = 400_000

RECALCULAR_FEATURES = True

print(f"{T_ENT} transiciones: {PERIODOS_CAL[0]} a {PERIODOS_CAL[-1]}  |  validación {PERIODO_VAL}")



with rasterio.open(ruta_anio(ANIOS[0])) as src:
    PERFIL = src.profile
    res_x, res_y = src.res
    FILAS, COLS = src.height, src.width


LADO_X_M, LADO_Y_M = res_x * 111_252.0, res_y * 110_576.0
AREA_PIXEL_HA = LADO_X_M * LADO_Y_M / 10_000

clases = np.empty((T_TOTAL, FILAS, COLS), dtype=np.uint8)
for k, a in enumerate(ANIOS):
    with rasterio.open(ruta_anio(a)) as src:
        clases[k] = src.read(1)

valido = np.ones((FILAS, COLS), dtype=bool)
for k in range(T_TOTAL):
    valido &= np.isin(clases[k], CODIGOS)
N_VAL = int(valido.sum())

print(f"Grid {FILAS}×{COLS}  |  píxel {LADO_X_M:.2f}×{LADO_Y_M:.2f} m = {AREA_PIXEL_HA:.6f} ha")
print(f"Válidos: {N_VAL:,} ({100*N_VAL/(FILAS*COLS):.1f}%)  =  {N_VAL*AREA_PIXEL_HA:,.0f} ha")




def matriz_conteos(a, b, m, cod=CODIGOS):
    n = len(cod)
    lut = np.full(int(max(cod)) + 1, -1, dtype=np.int16)
    for k, c in enumerate(cod): lut[c] = k
    ia, ib = lut[a[m]].astype(np.int64), lut[b[m]].astype(np.int64)
    return np.bincount(ia * n + ib, minlength=n * n).reshape(n, n)

def a_prob(C):
    d = C.sum(axis=1, keepdims=True)
    return C / np.where(d == 0, 1, d)

matrices = {f"{ANIOS[k]}-{ANIOS[k+1]}":
            {"conteos": (Ck := matriz_conteos(clases[k], clases[k+1], valido)), "prob": a_prob(Ck)}
            for k in range(T_TOTAL - 1)}


_d = int(np.sum((clases[0] == 5) & (clases[1] == COD_ACUI) & valido))
assert _d == matrices[PERIODOS_CAL[0]]["conteos"][CODIGOS.index(5), ACUI]
assert matrices[PERIODOS_CAL[0]]["conteos"].sum() == N_VAL
print(f"{len(matrices)} matrices  |  verificación OK")




filas = []
for k in range(T_TOTAL - 1):
    p = f"{ANIOS[k]}-{ANIOS[k+1]}"
    Ck = matrices[p]["conteos"]
    g = int(Ck[:, ACUI].sum() - Ck[ACUI, ACUI])
    l = int(Ck[ACUI].sum() - Ck[ACUI, ACUI])
    filas.append({"periodo": p, "ganancia_px": g, "perdida_px": l, "neto_px": g - l,
                  "ganancia_ha": round(g * AREA_PIXEL_HA, 1),
                  "perdida_ha": round(l * AREA_PIXEL_HA, 1),
                  "total_acui": int(Ck[:, ACUI].sum())})
df_acui = pd.DataFrame(filas).set_index("periodo")
cal = df_acui.loc[PERIODOS_CAL]
df_acui





aporte = pd.DataFrame(
    {p: matrices[p]["conteos"][:, ACUI] for p in matrices}, index=NOMBRES
).drop(index="Acuicultura")

fig, ax = plt.subplots(1, 2, figsize=(13, 3.8))

aporte.T.plot(
    kind="bar",
    stacked=True,
    ax=ax[0],
    width=.8,
    color=[COLORES[n] for n in aporte.index]
)

ax[0].set_ylabel("píxeles")
ax[0].set_title("Origen del crecimiento acuícola")
ax[0].legend(fontsize=7)
ax[0].tick_params(axis="x", rotation=45)

ax[1].bar(
    df_acui.index,
    df_acui["neto_px"],
    color=["#0f6e56" if v > 0 else "#c0562e"
           for v in df_acui["neto_px"]]
)

ax[1].axhline(0, c="k", lw=.8)
ax[1].set_title("Cambio neto por período")
ax[1].tick_params(axis="x", rotation=45)
ax[1].grid(axis="y", alpha=.3)

plt.tight_layout()

fig.savefig(
    SALIDA / "cambios_acuicultura.png",
    dpi=150,
    bbox_inches="tight"
)

plt.close(fig)

print("Aporte al crecimiento por clase de origen (%):")
print((100 * aporte.sum(axis=1) / aporte.sum().sum()).round(2).sort_values(ascending=False))
print(f"\nCalibración {ANIOS[0]}-{ANIOS[T_ENT]}:  ganancia {cal['ganancia_px'].sum():,} px"
      f"  |  pérdida {cal['perdida_px'].sum():,} px"
      f"  |  neto {cal['neto_px'].sum():+,} px ({cal['neto_px'].sum()*AREA_PIXEL_HA:+,.0f} ha)")





ASV = NOMBRES.index("Area sin vegetacion")
filas = []
for p in matrices:
    Ck = matrices[p]["conteos"]
    g = int(Ck[:, ACUI].sum() - Ck[ACUI, ACUI])
    l = int(Ck[ACUI].sum() - Ck[ACUI, ACUI])
    filas.append({"periodo": p, "ASV->Acui": int(Ck[ASV, ACUI]), "Acui->ASV": int(Ck[ACUI, ASV]),
                  "%_gan_desde_ASV": round(100*Ck[ASV, ACUI]/g, 1) if g else 0,
                  "%_perd_hacia_ASV": round(100*Ck[ACUI, ASV]/l, 1) if l else 0})
pd.DataFrame(filas).set_index("periodo")





P_prom = np.mean([matrices[p]["prob"] for p in PERIODOS_CAL], axis=0)
P_ult  = matrices[PERIODOS_CAL[-1]]["prob"]
_w = np.arange(1, len(PERIODOS_CAL) + 1, dtype=float); _w /= _w.sum()
P_pond = np.sum([w * matrices[p]["prob"] for w, p in zip(_w, PERIODOS_CAL)], axis=0)
C_obs, P_obs = matrices[PERIODO_VAL]["conteos"], matrices[PERIODO_VAL]["prob"]

def calcular_cuota(n_cls, Pm):
    q = np.round(n_cls[:, None] * Pm).astype(np.int64)
    for i in range(len(n_cls)): q[i, i] += n_cls[i] - q[i].sum()
    assert (q.sum(axis=1) == n_cls).all() and (q >= 0).all()
    return q

n_ini = np.array([int(((clases[IDX_VAL] == c) & valido).sum()) for c in CODIGOS])
cuotas = {n: calcular_cuota(n_ini, P) for n, P in
          [("promedio", P_prom), ("ultima", P_ult), ("ponderada", P_pond)]}

df_cmp = pd.DataFrame(
    [{"origen": NOMBRES[i], "observado": int(C_obs[i, ACUI]),
      **{k: int(v[i, ACUI]) for k, v in cuotas.items()}}
     for i in range(N_CLASES) if i != ACUI]).set_index("origen")
df_cmp.loc["TOTAL"] = df_cmp.sum()

obs_total = int(df_cmp.loc["TOTAL", "observado"])
C_ult = matrices[PERIODOS_CAL[-1]]["conteos"]
nulo_q = int(C_ult[:, ACUI].sum() - C_ult[ACUI, ACUI])

print(f"Nuevos píxeles observados en {ANIOS[IDX_VAL+1]}: {obs_total:,} "
      f"({obs_total*AREA_PIXEL_HA:,.0f} ha)\n")
for c in list(cuotas) + ["NULO"]:
    v = nulo_q if c == "NULO" else int(df_cmp.loc["TOTAL", c])
    print(f"  {c:11s} {v:>8,}   error {v-obs_total:>+8,} ({100*(v-obs_total)/obs_total:>+6.1f}%)")

AGREGACION = "ultima"
P_FINAL, Q_FINAL = {"promedio": P_prom, "ultima": P_ult, "ponderada": P_pond}[AGREGACION], cuotas[AGREGACION]
print(f"\nElegida: {AGREGACION}")
df_cmp



def densidades_ventana(mapa, mascara, cod=CODIGOS, size=VENTANA):
    n_vec = np.maximum(uniform_filter(mascara.astype(np.float32), size=size,
                                      mode="constant", cval=0.0), 1e-9)
    out = np.empty((len(cod), *mapa.shape), dtype=np.float32)
    for k, c in enumerate(cod):
        b = ((mapa == c) & mascara).astype(np.float32)
        out[k] = uniform_filter(b, size=size, mode="constant", cval=0.0) / n_vec
    return out


for _n in ["dens_mm", "dist_mm"]:
    if _n in dir(): del globals()[_n]
gc.collect()

if RECALCULAR_FEATURES:
    for r in [CACHE / "densidades.npy", CACHE / "distancias.npy"]:
        if r.exists(): r.unlink()
    dens_mm = np.lib.format.open_memmap(CACHE / "densidades.npy", mode="w+",
                                        dtype=np.uint8, shape=(T_TOTAL, N_CLASES, FILAS, COLS))
    dist_mm = np.lib.format.open_memmap(CACHE / "distancias.npy", mode="w+",
                                        dtype=np.uint16, shape=(T_TOTAL, FILAS, COLS))
    for k, a in enumerate(ANIOS):
        dens_mm[k] = np.round(densidades_ventana(clases[k], valido) * ESCALA_DENS).astype(np.uint8)
        e = distance_transform_edt(clases[k] != COD_ACUI, sampling=(LADO_Y_M, LADO_X_M))
        dist_mm[k] = np.clip(e, 0, TOPE_DIST_M).astype(np.uint16)
        print(a, end=" ")
    dens_mm.flush(); dist_mm.flush(); del dens_mm, dist_mm; gc.collect()
    print()

dens_mm = np.load(CACHE / "densidades.npy", mmap_mode="r")
dist_mm = np.load(CACHE / "distancias.npy", mmap_mode="r")

D_MAX_CAL = float(max(dist_mm[k][valido].max() for k in range(IDX_VAL + 1)))
LOG_D_MAX = float(np.log1p(D_MAX_CAL))
print(f"densidades {dens_mm.nbytes/1e9:.2f} GB  |  distancias {dist_mm.nbytes/1e9:.2f} GB"
      f"  |  log_d_max {LOG_D_MAX:.4f}")




with rasterio.open(DRIVERS_TIF) as src:
    assert (src.height, src.width) == (FILAS, COLS) and src.crs == PERFIL["crs"], \
        "Los drivers no están en el grid del LULC"
    drivers_raw = src.read().astype(np.float64)
    if src.nodata is not None:
        drivers_raw[drivers_raw == src.nodata] = np.nan

print(f"{'banda':22s}{'min':>12s}{'max':>12s}{'NaN':>10s}")
for nom in DRIVERS_USAR:
    v = drivers_raw[BANDA_TIF[nom]][valido]      # BANDA_TIF, no la posición en la lista
    lo, hi = np.nanmin(v), np.nanmax(v)
    elo, ehi = RANGO_ESPERADO[nom]
    print(f"{nom:22s}{lo:>12,.1f}{hi:>12,.1f}{int(np.isnan(v).sum()):>10,}")
    assert elo <= lo and hi <= ehi, f"{nom}: rango implausible -- ¿banda correcta?" 



drivers = np.zeros((len(DRIVERS_USAR), FILAS, COLS), dtype=np.float32)
params_norm = {}
for k, nom in enumerate(DRIVERS_USAR):
    v = drivers_raw[BANDA_TIF[nom]].copy()
    con_dato = valido & np.isfinite(v)
    metodo = METODO_NORM[nom]
    p = {"metodo": metodo}
    if metodo == "cuantiles":
        qs = np.linspace(0, 100, N_QUANT)
        nodos = np.maximum.accumulate(np.percentile(v[con_dato], qs))
        z = np.interp(v, nodos, qs / 100.0); p["nodos"] = nodos.tolist()
    else:
        vt = np.log1p(np.clip(v, 0, None)) if metodo == "log_minmax" else v
        lo, hi = np.percentile(vt[con_dato], [1, 99])
        z = np.clip((vt - lo) / max(hi - lo, 1e-9), 0, 1); p["p1"], p["p99"] = float(lo), float(hi)
    mediana = float(np.median(z[con_dato]))
    z[~np.isfinite(v)] = mediana; z[~valido] = 0.0
    p["imputacion"], p["n_imputados"] = mediana, int((~np.isfinite(v) & valido).sum())
    drivers[k] = z.astype(np.float32); params_norm[nom] = p
    print(f"  {nom:22s} {metodo:12s} imputados={p['n_imputados']:>6,}  media={z[valido].mean():.3f}")

np.save(CACHE / "drivers.npy", drivers)

kd = DRIVERS_USAR.index("dem")
print(f"\n{'clase':24s}{'elev. mediana':>15s}{'normalizado':>14s}")
for c, nom in zip(CODIGOS, NOMBRES):
    m = (clases[0] == c) & valido
    if m.sum():
        print(f"{nom:24s}{np.nanmedian(drivers_raw[BANDA_TIF['dem']][m]):>13.1f} m"
              f"{np.median(drivers[kd][m]):>14.3f}")




N_FEATURES = 2 * N_CLASES + 1 + drivers.shape[0]      
ORDEN_FEATURES = ([f"densidad_{n}" for n in NOMBRES] + [f"onehot_{n}" for n in NOMBRES]
                  + ["dist_acuicultura"] + DRIVERS_USAR)
assert len(ORDEN_FEATURES) == N_FEATURES


def construir_features(idx, anios_idx):
    """idx: posiciones en el raster aplanado -> (N, len(anios_idx), N_FEATURES)"""
    X = np.empty((len(idx), len(anios_idx), N_FEATURES), dtype=np.float32)
    drv = np.column_stack([drivers[b].ravel()[idx] for b in range(drivers.shape[0])])
    for ti, k in enumerate(anios_idx):
        for c in range(N_CLASES):
            X[:, ti, c] = dens_mm[k, c].ravel()[idx] / ESCALA_DENS
        cls_k = clases[k].ravel()[idx]
        for c, cod in enumerate(CODIGOS):
            X[:, ti, N_CLASES + c] = (cls_k == cod)
        X[:, ti, 2*N_CLASES] = np.log1p(dist_mm[k].ravel()[idx].astype(np.float32)) / LOG_D_MAX
        X[:, ti, 2*N_CLASES + 1:] = drv
    return X


_X = construir_features(np.flatnonzero(valido.ravel())[:2000], list(range(T_ENT)))
assert _X.shape == (2000, T_ENT, N_FEATURES) and not np.isnan(_X).any()
print(f"N_FEATURES = {N_FEATURES}   |   tensor {_X.shape}   rango [{_X.min():.3f}, {_X.max():.3f}]")

json.dump({"anios": ANIOS, "codigos": CODIGOS, "nombres": NOMBRES, "n_features": N_FEATURES,
           "orden_features": ORDEN_FEATURES, "drivers_usados": DRIVERS_USAR,
           "normalizacion": params_norm, "log_d_max": LOG_D_MAX,
           "area_pixel_ha": AREA_PIXEL_HA, "crs": str(PERFIL["crs"])},
          open(CACHE / "meta.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)




class CeldaLSTM(nn.Module):
    def __init__(self, n_features, n_oculto):
        super().__init__()
        self.n_oculto = n_oculto
        self.W_x = nn.Parameter(torch.empty(n_features, 4 * n_oculto))
        self.W_h = nn.Parameter(torch.empty(n_oculto, 4 * n_oculto))
        self.b   = nn.Parameter(torch.zeros(4 * n_oculto))
        lim = 1.0 / np.sqrt(n_oculto)               
        nn.init.uniform_(self.W_x, -lim, lim); nn.init.uniform_(self.W_h, -lim, lim)
        with torch.no_grad():
            self.b[n_oculto:2 * n_oculto].fill_(1.0)   

    def forward(self, x, estado):
        h, c = estado
        i, f, g, o = (x @ self.W_x + h @ self.W_h + self.b).chunk(4, dim=1)
        i, f, g, o = torch.sigmoid(i), torch.sigmoid(f), torch.tanh(g), torch.sigmoid(o)
        c = f * c + i * g
        return o * torch.tanh(c), c


class ModeloASI(nn.Module):
    """Devuelve LOGITS: BCEWithLogitsLoss los espera así (es estable numéricamente)."""
    def __init__(self, n_features, n_oculto=N_OCULTO, dropout=DROPOUT):
        super().__init__()
        self.n_oculto = n_oculto
        self.celda = CeldaLSTM(n_features, n_oculto)
        self.dropout = nn.Dropout(dropout)
        self.cabezal = nn.Linear(n_oculto, 1)

    def forward(self, X):
        h = torch.zeros(X.shape[0], self.n_oculto, device=X.device, dtype=X.dtype)
        c = torch.zeros_like(h)
        out = []
        for t in range(X.shape[1]):
            h, c = self.celda(X[:, t, :], (h, c))
            out.append(self.cabezal(self.dropout(h)))
        return torch.cat(out, dim=1)


_m = ModeloASI(N_FEATURES).to(DISP)
n_par = sum(p.numel() for p in _m.parameters())
assert n_par == 4 * N_OCULTO * (N_OCULTO + N_FEATURES + 1) + N_OCULTO + 1

g = torch.Generator().manual_seed(1)
Xm = torch.randn(2000, T_ENT, N_FEATURES, generator=g).to(DISP)
ym = ((Xm[:, :, 0] > 1.5).float().cumsum(1) > 0).float()

def _fit(mod, X, y, ep, lr=.01):
    opt = torch.optim.Adam(mod.parameters(), lr=lr); fn = nn.BCEWithLogitsLoss()
    mod.train()
    for _ in range(ep):
        opt.zero_grad(); fn(mod(X), y).backward()
        nn.utils.clip_grad_norm_(mod.parameters(), 5.0); opt.step()

mT = ModeloASI(N_FEATURES, dropout=0.0).to(DISP); _fit(mT, Xm, ym, 300)
m1 = ModeloASI(N_FEATURES, dropout=0.0).to(DISP)
_fit(m1, Xm.reshape(-1, 1, N_FEATURES), ym.reshape(-1, 1), 300)
mT.eval(); m1.eval()
with torch.no_grad():
    aT = ((mT(Xm) > 0).float() == ym).float().mean().item()
    a1 = ((m1(Xm.reshape(-1,1,N_FEATURES)) > 0).float() == ym.reshape(-1,1)).float().mean().item()

print(f"Parámetros: {n_par:,}")
print(f"Prueba de memoria — base {max(ym.mean().item(), 1-ym.mean().item()):.3f} | "
      f"T=1 {a1:.4f} | T={T_ENT} {aT:.4f}  ->  {'OK' if aT > a1 + .05 else 'FALLA'}")





es_acui = (clases == COD_ACUI)
convierte = np.zeros((FILAS, COLS), bool); evaluable = np.zeros((FILAS, COLS), bool)
for k in range(T_ENT):
    convierte |= (~es_acui[k]) & es_acui[k+1] & valido
    evaluable |= (~es_acui[k]) & valido

bf, bc = np.arange(FILAS) // LADO_BLOQUE, np.arange(COLS) // LADO_BLOQUE
id_bloque = (bf[:, None] * (bc.max() + 1) + bc[None, :]).astype(np.int32)
rng = np.random.default_rng(42)
ids = np.arange(id_bloque.max() + 1); rng.shuffle(ids)
es_val = np.isin(id_bloque, ids[:int(len(ids) * FRAC_VAL)])

def ralear(m, sep, rng):
    of, oc = rng.integers(0, sep, size=2)
    g = np.zeros_like(m); g[of::sep, oc::sep] = True
    return m & g

rng = np.random.default_rng(7)
idx_pos_tr = np.flatnonzero(ralear(convierte & ~es_val, SEP_RALEO, rng).ravel())
idx_pos_va = np.flatnonzero(ralear(convierte &  es_val, SEP_RALEO, rng).ravel())

def submuestrear(m, n, rng):
    i = np.flatnonzero(m.ravel())
    return i if len(i) <= n else rng.choice(i, size=n, replace=False)

idx_neg_tr = submuestrear(ralear(evaluable & ~convierte & ~es_val, SEP_RALEO, rng),
                          RATIO_NEG * len(idx_pos_tr), rng)
idx_neg_va = submuestrear(ralear(evaluable & ~convierte &  es_val, SEP_RALEO, rng),
                          RATIO_NEG * len(idx_pos_va), rng)
idx_train = np.concatenate([idx_pos_tr, idx_neg_tr]); rng.shuffle(idx_train)
idx_val   = np.concatenate([idx_pos_va, idx_neg_va])

def armar(idx):
    X = construir_features(idx, list(range(T_ENT)))
    y = np.zeros((len(idx), T_ENT), np.float32); m = np.zeros((len(idx), T_ENT), np.float32)
    for t in range(T_ENT):
        y[:, t] = es_acui[t+1].ravel()[idx]
        m[:, t] = (~es_acui[t].ravel()[idx]) & valido.ravel()[idx]   # solo conversiones
    return X, y, m

X_tr, y_tr, m_tr = armar(idx_train)
X_va, y_va, m_va = armar(idx_val)
POS_WEIGHT = float((m_tr.sum() - (y_tr*m_tr).sum()) / max((y_tr*m_tr).sum(), 1))

print(f"train {len(idx_train):,} ({len(idx_pos_tr):,} pos)  |  val {len(idx_val):,} ({len(idx_pos_va):,} pos)")
print(f"pos_weight = {POS_WEIGHT:.2f}   |   base AP = {(y_va*m_va).sum()/m_va.sum():.4f}")



modelo = ModeloASI(N_FEATURES).to(DISP)
Xtr, ytr, mtr = (torch.from_numpy(a).to(DISP) for a in (X_tr, y_tr, m_tr))
Xva, yva, mva = (torch.from_numpy(a).to(DISP) for a in (X_va, y_va, m_va))

fn = nn.BCEWithLogitsLoss(pos_weight=torch.tensor(POS_WEIGHT, device=DISP), reduction="none")
opt = torch.optim.Adam(modelo.parameters(), lr=LR)
perdida = lambda lg, y, m: (fn(lg, y) * m).sum() / m.sum().clamp(min=1)

def evaluar(mod, X, y, m):
    mod.eval()
    with torch.no_grad():
        lg = mod(X); s = m.bool()
        pr, re = torch.sigmoid(lg)[s].cpu().numpy(), y[s].cpu().numpy()
    return perdida(lg, y, m).item(), roc_auc_score(re, pr), average_precision_score(re, pr)

hist = {"train": [], "val": [], "auc": [], "ap": []}
mejor, estado_mejor, sin_mejora, n = -1, None, 0, len(Xtr)
for ep in range(EPOCAS):
    modelo.train(); orden = torch.randperm(n, device=DISP); tot = 0.
    for i in range(0, n, BATCH):
        b = orden[i:i+BATCH]; opt.zero_grad()
        p = perdida(modelo(Xtr[b]), ytr[b], mtr[b]); p.backward()
        nn.utils.clip_grad_norm_(modelo.parameters(), 5.0); opt.step()
        tot += p.item() * len(b)
    pv, auc, ap = evaluar(modelo, Xva, yva, mva)
    for k_, v_ in zip(hist, [tot/n, pv, auc, ap]): hist[k_].append(v_)
    if ap > mejor:
        mejor, sin_mejora = ap, 0
        estado_mejor = {k: v.detach().clone() for k, v in modelo.state_dict().items()}
    else: sin_mejora += 1
    if (ep+1) % 25 == 0: print(f"  época {ep+1:3d}  AUC {auc:.4f}  AP {ap:.4f}")
    if sin_mejora >= PACIENCIA: break

modelo.load_state_dict(estado_mejor)
base_ap = float((y_va*m_va).sum()/m_va.sum())
print(f"\nMejor AP {mejor:.4f}  (base {base_ap:.4f} -> {mejor/base_ap:.1f}×)")

fig, ax = plt.subplots(1, 2, figsize=(11, 3.4))

ax[0].plot(hist["train"], label="train")
ax[0].plot(hist["val"], label="val")
ax[0].set_ylabel("BCE ponderada")
ax[0].set_xlabel("Época")
ax[0].legend()
ax[0].grid(alpha=.3)

ax[1].plot(hist["auc"], label="AUC")
ax[1].plot(hist["ap"], label="AP")
ax[1].axhline(
    base_ap,
    ls="--",
    c="gray",
    label=f"base ({base_ap:.3f})"
)
ax[1].set_xlabel("Época")
ax[1].legend()
ax[1].grid(alpha=.3)

plt.tight_layout()

fig.savefig(
    SALIDA / "entrenamiento_lstm.png",
    dpi=150,
    bbox_inches="tight"
)

plt.close(fig)





ANIOS_INFER = list(range(IDX_VAL + 1))
idx_todos = np.flatnonzero(valido.ravel())
asi_plano = np.zeros(FILAS * COLS, dtype=np.float32)
modelo.eval()
for i in range(0, len(idx_todos), BLOQUE_INFER):
    sub = idx_todos[i:i+BLOQUE_INFER]
    Xb = torch.from_numpy(construir_features(sub, ANIOS_INFER)).to(DISP)
    with torch.no_grad():
        asi_plano[sub] = torch.sigmoid(modelo(Xb)[:, -1]).cpu().numpy()
    del Xb
asi = asi_plano.reshape(FILAS, COLS)

perfil_asi = PERFIL.copy(); perfil_asi.update(dtype="float32", nodata=-1.0, count=1, compress="lzw")
_o = asi.copy(); _o[~valido] = -1.0
with rasterio.open(SALIDA / f"asi_{ANIOS[IDX_VAL+1]}.tif", "w", **perfil_asi) as dst:
    dst.write(_o, 1)
print(f"ASI: mediana {np.median(asi[valido]):.4f}  max {asi[valido].max():.4f}  -> GeoTIFF escrito")





d22 = dist_mm[IDX_VAL].ravel()[idx_todos].astype(np.float32)
a22 = asi_plano[idx_todos]
bordes = [0, 30, 60, 120, 250, 500, 1000, 2000, 5000, 1e9]
etiq = ["0 (es acui.)", "30-60 m", "60-120 m", "120-250 m", "250-500 m",
        "0.5-1 km", "1-2 km", "2-5 km", "> 5 km"]
print(f"{'distancia':>16s}{'píxeles':>12s}{'ASI medio':>12s}")
medias = []
for k in range(len(bordes)-1):
    m = (d22 >= bordes[k]) & (d22 < bordes[k+1])
    if m.sum() == 0: continue
    medias.append(a22[m].mean())
    print(f"{etiq[k]:>16s}{int(m.sum()):>12,}{a22[m].mean():>12.4f}")
print(f"\nMonótono decreciente: "
      f"{'SÍ' if all(medias[i] >= medias[i+1]-0.02 for i in range(len(medias)-1)) else 'NO'}")




candidatos = clases[IDX_VAL].ravel()[idx_todos] != COD_ACUI
idx_cand = idx_todos[candidatos]
asi_cand = asi_plano[idx_cand]
real_cand = clases[IDX_VAL+1].ravel()[idx_cand] == COD_ACUI
n_real = int(real_cand.sum())

dens_cand = dens_mm[IDX_VAL, ACUI].ravel()[idx_cand].astype(np.float32) / ESCALA_DENS
dist_cand = dist_mm[IDX_VAL].ravel()[idx_cand].astype(np.float32)
rankeadores = {"LSTM (ASI)": asi_cand, "densidad 3x3": dens_cand,
               "-distancia": -dist_cand,
               "azar": np.random.default_rng(0).random(len(idx_cand))}

fue_antes = np.zeros(FILAS * COLS, bool)
for k in range(IDX_VAL):
    fue_antes |= clases[k].ravel() == COD_ACUI
antes_c = fue_antes[idx_cand]

def comparar(nombre, pool, pos):
    N = int(pos[pool].sum())
    if N < 50:
        return None
    b = N / int(pool.sum())
    fila = {"escenario": nombre, "candidatos": int(pool.sum()), "positivos": N,
            "base_%": round(100*b, 3)}
    res = {}
    for nom, sc in rankeadores.items():
        o = np.argsort(sc[pool])[::-1][:N]
        ac = int(pos[pool][o].sum()); res[nom] = ac / N
        fila[nom] = round(ac / N, 4)
    mb = max(v for k, v in res.items() if k != "LSTM (ASI)")
    fila["ganancia"] = round(res["LSTM (ASI)"] / mb, 2)
    fila["lift"] = round(res["LSTM (ASI)"] / b, 1)
    return fila

banda = (dist_cand >= 30) & (dist_cand <= 250)
tabla = [f for f in [
    comparar("Global", np.ones(len(idx_cand), bool), real_cand),
    comparar("Expansión genuina", ~antes_c, real_cand & ~antes_c),
    comparar("Reinundación", antes_c, real_cand & antes_c),
    comparar("Proximidad 30-250 m", banda, real_cand),
    comparar("Genuina + proximidad", (~antes_c) & banda, real_cand & ~antes_c),
] if f]
df_esc = pd.DataFrame(tabla).set_index("escenario")
df_esc




if RUTA_AP.exists():
    with rasterio.open(RUTA_AP) as src:
        assert (src.height, src.width) == (FILAS, COLS)
        dentro_ap = (src.read(1) > 0) & valido
    permitido = ~dentro_ap
    print(f"Áreas protegidas: {int(dentro_ap.sum()):,} px "
          f"({int(dentro_ap.sum())*AREA_PIXEL_HA:,.0f} ha, {100*dentro_ap.sum()/N_VAL:.1f}%)")
    print(f"Candidatos bloqueados: {int((dentro_ap & (clases[IDX_VAL] != COD_ACUI)).sum()):,}")
else:
    permitido = np.ones((FILAS, COLS), bool)
    print("SIN restricción de áreas protegidas -- declararlo en el reporte.")

N_VEC = np.maximum(uniform_filter(valido.astype(np.float32), size=VENTANA,
                                  mode="constant", cval=0.0), 1e-9)

def ca_asignar(mapa_ini, asi, Q, permitido, w_s=.9, w_n=.1, K=20, con_perdidas=True, verbose=False):
    sim = mapa_ini.copy(); locked = np.zeros((FILAS, COLS), bool)
    restante = {i: int(Q[i, ACUI]) for i in range(N_CLASES) if i != ACUI and Q[i, ACUI] > 0}
    for k in range(1, K + 1):
        dens = uniform_filter(((sim == COD_ACUI) & valido).astype(np.float32),
                              size=VENTANA, mode="constant", cval=0.0) / N_VEC
        score = (w_s * asi + w_n * dens).ravel()
        for i in sorted(restante, key=lambda x: -restante[x]):     # por cuota, no por índice
            if restante[i] <= 0: continue
            n_it = int(np.ceil(restante[i] / (K - k + 1)))         # fraccionada
            idxc = np.flatnonzero(((sim == CODIGOS[i]) & valido & ~locked & permitido).ravel())
            if len(idxc) == 0: continue
            n_it = min(n_it, len(idxc)); s = score[idxc]
            sel = idxc[np.argpartition(-s, n_it-1)[:n_it]] if n_it < len(s) else idxc
            sim.flat[sel] = COD_ACUI; locked.flat[sel] = True; restante[i] -= len(sel)
    deficit = {NOMBRES[i]: r for i, r in restante.items() if r > 0}

    if con_perdidas:
 
        dest = [(j, int(Q[ACUI, j])) for j in range(N_CLASES) if j != ACUI and Q[ACUI, j] > 0]
        tot = sum(n for _, n in dest)
        if tot:
            idxp = np.flatnonzero(((sim == COD_ACUI) & valido & ~locked).ravel())
            tot = min(tot, len(idxp))
            peor = idxp[np.argsort(asi.ravel()[idxp])[:tot]]
            pos = 0
            for j, n in sorted(dest, key=lambda t: -t[1]):
                n = min(n, tot - pos)
                if n <= 0: break
                sim.flat[peor[pos:pos+n]] = CODIGOS[j]; pos += n
    if verbose and deficit: print("  DÉFICIT:", deficit)
    return sim





era = (clases[IDX_VAL] == COD_ACUI) & valido
nuevo_real = (clases[IDX_VAL+1] == COD_ACUI) & ~era & valido
n_nuevo_real = int(nuevo_real.sum())

def evaluar_sim(sim):
    ns = (sim == COD_ACUI) & ~era & valido
    ac = int((ns & nuevo_real).sum()); n = int(ns.sum())
    om, fa = n_nuevo_real - ac, n - ac
    return {"n_sim": n, "aciertos": ac, "precision": ac/max(n,1),
            "recall": ac/max(n_nuevo_real,1), "FoM": ac/max(ac+om+fa,1)}

res_wn = {w: evaluar_sim(ca_asignar(clases[IDX_VAL], asi, Q_FINAL, permitido,
                                    1-w, w, K=20, con_perdidas=False))
          for w in [0.0, 0.05, 0.1, 0.15, 0.2, 0.3]}
df_wn = pd.DataFrame(res_wn).T; df_wn.index.name = "w_n"
W_N = float(df_wn["FoM"].idxmax())

res_K = {K: evaluar_sim(ca_asignar(clases[IDX_VAL], asi, Q_FINAL, permitido,
                                   1-W_N, W_N, K=K, con_perdidas=False))
         for K in [1, 10, 20, 40]}
df_K = pd.DataFrame(res_K).T; df_K.index.name = "K"
K_FINAL = int(df_K["FoM"].idxmax())

print(f"w_n = {W_N}   (sin CA: FoM {res_wn[0.0]['FoM']:.4f} -> con CA: "
      f"{res_wn[W_N]['FoM']:.4f}, {res_wn[W_N]['FoM']/max(res_wn[0.0]['FoM'],1e-9):.3f}×)")
print(f"K   = {K_FINAL}\n")
print(df_wn.round(4).to_string()); print(); print(df_K.round(4).to_string())





sim_2023 = ca_asignar(clases[IDX_VAL], asi, Q_FINAL, permitido,
                      1-W_N, W_N, K=K_FINAL, con_perdidas=True, verbose=True)
m = evaluar_sim(sim_2023)
n_obs = int(((clases[IDX_VAL+1] == COD_ACUI) & valido).sum())
n_sim = int(((sim_2023 == COD_ACUI) & valido).sum())

print(f"\nAcuicultura total  observado {n_obs:,} ({n_obs*AREA_PIXEL_HA:,.0f} ha)  |  "
      f"simulado {n_sim:,} ({n_sim*AREA_PIXEL_HA:,.0f} ha)  -> {100*(n_sim-n_obs)/n_obs:+.2f}%")
print(f"Nuevos  observado {n_nuevo_real:,}  |  simulado {m['n_sim']:,}")
print(f"Aciertos {m['aciertos']:,}   precisión {m['precision']:.4f}   FoM {m['FoM']:.4f}")

perfil_u8 = PERFIL.copy(); perfil_u8.update(dtype="uint8", nodata=255, count=1, compress="lzw")
_s = sim_2023.copy(); _s[~valido] = 255
with rasterio.open(SALIDA / f"simulado_{ANIOS[IDX_VAL+1]}.tif", "w", **perfil_u8) as dst:
    dst.write(_s, 1)


ns = (sim_2023 == COD_ACUI) & ~era & valido
acuerdo = np.zeros((FILAS, COLS), np.uint8)
acuerdo[ns & nuevo_real] = 1; acuerdo[ns & ~nuevo_real] = 2; acuerdo[~ns & nuevo_real] = 3
_a = acuerdo.copy(); _a[~valido] = 255
with rasterio.open(SALIDA / f"acuerdo_{ANIOS[IDX_VAL+1]}.tif", "w", **perfil_u8) as dst:
    dst.write(_a, 1)
print("GeoTIFF de simulación y de acuerdo escritos.")




def componentes_fom(sim, clase=COD_ACUI):
    e = (clases[IDX_VAL] == clase) & valido
    on = (clases[IDX_VAL+1] == clase) & ~e & valido
    sn = (sim == clase) & ~e & valido
    ac = int((sn & on).sum()); om = int((on & ~sn).sum()); fa = int((sn & ~on).sum())
    return {"aciertos": ac, "omisiones": om, "falsas_alarmas": fa,
            "FoM": ac/max(ac+om+fa, 1), "prod_acc": ac/max(ac+om, 1), "user_acc": ac/max(ac+fa, 1)}


def kappa_simulation(sim):
    A, B, C = clases[IDX_VAL][valido], sim[valido], clases[IDX_VAL+1][valido]
    P_A = float((B == C).mean()); P_E = 0.0
    for cod in CODIGOS:
        en_i = A == cod; n_i = int(en_i.sum())
        if n_i == 0: continue
        tr = np.array([(C[en_i] == cj).mean() for cj in CODIGOS])
        P_E += (n_i / len(A)) * float((tr ** 2).sum())
    return (P_A - P_E) / (1 - P_E), P_A, P_E


y_obs, y_nulo = clases[IDX_VAL+1][valido], clases[IDX_VAL][valido]
k_cohen_nulo = cohen_kappa_score(y_obs, y_nulo)
k_cohen_mod  = cohen_kappa_score(y_obs, sim_2023[valido])

cambio_sim = sim_2023[valido] != y_nulo
gano  = int((cambio_sim & (sim_2023[valido] == y_obs)).sum())
perdi = int((cambio_sim & (y_nulo == y_obs)).sum())


apt = {"LSTM + CA": asi,
       "CA-Markov (dens.)": dens_mm[IDX_VAL, ACUI].astype(np.float32) / ESCALA_DENS,
       "CA-Markov (dist.)": 1.0 - np.log1p(dist_mm[IDX_VAL].astype(np.float32)) / LOG_D_MAX,
       "aleatorio + cuota": np.random.default_rng(0).random((FILAS, COLS)).astype(np.float32)}

filas = []
for nom, a in apt.items():
    s = ca_asignar(clases[IDX_VAL], a, Q_FINAL, permitido, 1-W_N, W_N, K=K_FINAL)
    fc = componentes_fom(s); ks, _, _ = kappa_simulation(s)
    filas.append({"modelo": nom, "aciertos": fc["aciertos"], "FoM": round(fc["FoM"], 4),
                  "prod_acc": round(fc["prod_acc"], 4), "user_acc": round(fc["user_acc"], 4),
                  "K_sim": round(ks, 4),
                  "kappa_cohen": round(cohen_kappa_score(y_obs, s[valido]), 4)})

fc_n = componentes_fom(clases[IDX_VAL]); ks_n, _, _ = kappa_simulation(clases[IDX_VAL])
filas.append({"modelo": "nulo (persistencia)", "aciertos": 0, "FoM": 0.0,
              "prod_acc": 0.0, "user_acc": 0.0, "K_sim": round(ks_n, 4),
              "kappa_cohen": round(k_cohen_nulo, 4)})
df_tabla = pd.DataFrame(filas).set_index("modelo")

fig, ax = plt.subplots(1, 2, figsize=(14, 3.4))
for a, col, tit, xl in zip(ax, ["FoM", "K_sim"],
                           ["Figure of Merit", "Kappa Simulation"],
                           [None, None, (0.9, 1.0)]):
    a.barh(df_tabla.index, df_tabla[col], color="#c0562e" if col == "FoM" else "#5c6e74")
    a.set_title(tit, fontsize=11); a.invert_yaxis(); a.grid(axis="x", alpha=.3)
    if xl: a.set_xlim(*xl)
    if col != "FoM": a.set_yticklabels([])
plt.tight_layout(); plt.show()
df_tabla

sn = (sim_2023 == COD_ACUI) & ~era & valido
print(f"{'radio':>7s}{'metros':>9s}{'FoM':>9s}")
fom0 = None
for r in [0, 1, 2, 3]:
    if r == 0: od, sd = nuevo_real, sn
    else:
        est = np.ones((2*r+1, 2*r+1), bool)
        od, sd = binary_dilation(nuevo_real, est), binary_dilation(sn, est)
    ac = int((sn & od).sum()); om = int((nuevo_real & ~sd).sum()); fa = int((sn & ~od).sum())
    f = ac / max(ac+om+fa, 1); fom0 = fom0 or f
    print(f"{r:>7d}{int(r*LADO_X_M):>9d}{f:>9.4f}")

json.dump({"AP": float(mejor), "base_AP": base_ap, "AUC": hist["auc"][int(np.argmax(hist["ap"]))],
           "pos_weight": POS_WEIGHT, "w_n": W_N, "K": K_FINAL, "agregacion": AGREGACION,
           "fom": componentes_fom(sim_2023), "kappa_cohen": k_cohen_mod,
           "kappa_cohen_nulo": k_cohen_nulo,
           "tabla": df_tabla.reset_index().to_dict(orient="records"),
           "escenarios": df_esc.reset_index().to_dict(orient="records")},
          open(SALIDA / "resultados.json", "w", encoding="utf-8"),
          indent=2, ensure_ascii=False, default=float)
df_tabla.to_csv(SALIDA / "tabla_resultados.csv")
print("\nGuardado en", SALIDA)

