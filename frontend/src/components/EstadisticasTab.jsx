import { useState, useEffect, useMemo } from "react";
import { getSuperficie, getConversiones } from "../services/datos";
import ExampleBadge from "./ExampleBadge";

const ZONA_OPTS = [
  { value: "total", label: "Toda el área" },
  { value: "puna",      label: "Puná" },
  { value: "naranjal",  label: "Naranjal" },
  { value: "yaguachi",  label: "Yaguachi" },
  { value: "duran",     label: "Durán" },
];

const PERIODOS_OPTS = [
  { value: "todos",     label: "Todos los periodos" },
  { value: "2015-2020", label: "2015-2020" },
  { value: "2020-2024", label: "2020-2024" },
  { value: "2022-2023", label: "2022-2023" },
  { value: "2023-2024", label: "2023-2024" },
];

const CLS_COLORS = {
  bosque: "#1b7a3d",
  formacionNatural: "#8fbf5a",
  agua: "#20278d",
  manglar: "#0f6e56",
  agricultura: "#e0b13a",
  sinVegetacion: "#b0a99a",
};

const CLS_NAMES = {
  bosque: "Bosque",
  formacionNatural: "Formación natural",
  agua: "Agua",
  manglar: "Manglar",
  agricultura: "Agricultura",
  sinVegetacion: "Área sin vegetación",
};

function fmt(n) {
  return new Intl.NumberFormat("es-EC").format(Math.round(n));
}

function fmtPct(n) {
  return `${n > 0 ? "+" : ""}${n.toFixed(1)} %`;
}

function fmtCambio(n) {
  if (!n && n !== 0) return "—";
  const s = n > 0 ? "+" : "";
  return `${s}${fmt(n)} ha`;
}

export default function EstadisticasTab({ zona: zonaTopbar }) {
  const [superficie, setSuperficie]     = useState([]);
  const [conversiones, setConversiones] = useState([]);
  const [periodoFiltro, setPeriodo]     = useState("todos");

  // La zona sigue al selector de la barra superior; si no hay zona activa, usa "total"
  const zonaFiltro = zonaTopbar ?? "total";

  useEffect(() => {
    getSuperficie().then((d) => setSuperficie(d)).catch(console.error);
    getConversiones().then((d) => setConversiones(d)).catch(console.error);
  }, []);

  // ── HU-03: superficie por año ──────────────────────────────────────────────
  const filasSup = useMemo(() => {
    return superficie.map((entry, i) => {
      const ha     = entry.acuicultura_ha[zonaFiltro] ?? entry.acuicultura_ha.total;
      const haPrev = i > 0
        ? (superficie[i - 1].acuicultura_ha[zonaFiltro] ?? superficie[i - 1].acuicultura_ha.total)
        : null;
      const diff  = haPrev !== null ? ha - haPrev : null;
      const pct   = haPrev ? ((diff / haPrev) * 100) : null;
      const ganancia = entry.ganancia_ha ? (entry.ganancia_ha[zonaFiltro] ?? entry.ganancia_ha.total) : null;
      const perdida  = entry.perdida_ha  ? (entry.perdida_ha[zonaFiltro]  ?? entry.perdida_ha.total)  : null;
      return { ...entry, ha, diff, pct, ganancia, perdida };
    });
  }, [superficie, zonaFiltro]);

  // ── HU-04: conversiones por clase ─────────────────────────────────────────
  const filasConv = useMemo(() => {
    let filtradas = conversiones;

    if (periodoFiltro !== "todos") {
      const [desde, hasta] = periodoFiltro.split("-").map(Number);
      filtradas = conversiones.filter((c) => {
        const [a, b] = c.periodo.split("-").map(Number);
        return a >= desde && b <= hasta;
      });
    }

    const acum = {};
    for (const conv of filtradas) {
      const src = zonaFiltro === "total" ? conv.clases : conv.zonas[zonaFiltro];
      if (!src) continue;
      for (const [cls, ha] of Object.entries(src)) {
        if (cls === "total") continue;
        acum[cls] = (acum[cls] ?? 0) + ha;
      }
    }

    const total = Object.values(acum).reduce((s, v) => s + v, 0);
    return Object.entries(acum)
      .sort(([, a], [, b]) => b - a)
      .map(([cls, ha]) => ({ cls, ha, pct: total ? (ha / total) * 100 : 0 }));
  }, [conversiones, periodoFiltro, zonaFiltro]);

  const maxConv = filasConv[0]?.ha ?? 1;

  return (
    <div>
      {/* Filtro de zona (sigue al selector de la barra superior) */}
      <div className="panel-filters">
        <div className="filter-group">
          <span style={{ fontSize: 11, color: "var(--text-secondary)" }}>
            Mostrando: <strong style={{ color: "var(--text-primary)" }}>
              {ZONA_OPTS.find((o) => o.value === zonaFiltro)?.label ?? "Toda el área"}
            </strong>
          </span>
          <span className="approx-note">Cambiar zona en la barra superior</span>
        </div>
      </div>

      {/* HU-03: Superficie por año */}
      <div className="panel-section">
        <div className="panel-section-title">SUPERFICIE ACUÍCOLA POR AÑO</div>
        {zonaFiltro === "total" && (
          <p style={{ fontSize: 9, color: "var(--text-muted)", marginBottom: 6 }}>
            * El total incluye zonas fuera de las 4 zonas seleccionables.
          </p>
        )}
        <table className="data-table">
          <thead>
            <tr>
              <th>Año</th>
              <th>Hectáreas</th>
              <th>Cambio anual</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {filasSup.map((f) => (
              <tr key={f.anio}>
                <td>
                  <strong>{f.anio}</strong>
                  {f.esEjemplo && (
                    <span style={{ marginLeft: 4 }}>
                      <ExampleBadge texto="ejemplo" />
                    </span>
                  )}
                  {f.esPrediccion && (
                    <span style={{ marginLeft: 4 }}>
                      <ExampleBadge texto="predicción" />
                    </span>
                  )}
                </td>
                <td><strong>{fmt(f.ha)}</strong></td>
                <td>
                  {f.esPrediccion && f.ganancia != null ? (
                    <div style={{ display: "flex", flexDirection: "column", gap: 1 }}>
                      <span className="change-positive" style={{ fontSize: 10 }}>
                        +{fmt(f.ganancia)} ha nuevas (pred.)
                      </span>
                      <span className="change-negative" style={{ fontSize: 10 }}>
                        −{fmt(f.perdida)} ha abandono (est.)
                      </span>
                      {f.diff !== null && (
                        <span style={{ fontSize: 9, color: "var(--text-muted)" }}>
                          Neto: {fmtCambio(f.diff)}
                        </span>
                      )}
                    </div>
                  ) : f.diff !== null ? (
                    <span className={f.diff > 0 ? "change-positive" : "change-negative"}>
                      {fmtCambio(f.diff)}
                    </span>
                  ) : "—"}
                </td>
                <td style={{ color: "var(--text-muted)", fontSize: 10, whiteSpace: "nowrap" }}>
                  {f.esPrediccion ? "" : (f.pct !== null ? fmtPct(f.pct) : "")}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* HU-04: Coberturas convertidas */}
      <div className="panel-section">
        <div className="panel-section-title">COBERTURAS CONVERTIDAS A ACUICULTURA</div>

        <div className="panel-filters">
          <div className="filter-group">
            <label>Periodo</label>
            <select value={periodoFiltro} onChange={(e) => setPeriodo(e.target.value)}>
              {PERIODOS_OPTS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
            <span className="approx-note">* Desglose por zona aproximado</span>
          </div>
        </div>

        {filasConv.length === 0 ? (
          <p style={{ fontSize: 11, color: "var(--text-muted)" }}>Sin datos para esta selección.</p>
        ) : (
          <div style={{ display: "grid", gap: 8 }}>
            {filasConv.map(({ cls, ha, pct }) => (
              <div key={cls}>
                <div className="compare-bar">
                  <span style={{ width: 110, fontSize: 10, color: "var(--text-primary)", display: "flex", alignItems: "center", gap: 4 }}>
                    <span
                      className="cls-dot"
                      style={{ background: CLS_COLORS[cls] ?? "#aaa" }}
                    />
                    {CLS_NAMES[cls] ?? cls}
                  </span>
                  <div className="compare-bar-track">
                    <div
                      className="compare-bar-fill"
                      style={{
                        width: `${(ha / maxConv) * 100}%`,
                        background: CLS_COLORS[cls] ?? "#aaa",
                      }}
                    />
                  </div>
                  <span>{fmt(ha)} ha</span>
                </div>
                <div style={{ fontSize: 9, color: "var(--text-muted)", paddingLeft: 118, marginTop: 1 }}>
                  {pct.toFixed(1)} % del total convertido
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
