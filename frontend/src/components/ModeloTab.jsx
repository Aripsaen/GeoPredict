import { useState, useEffect } from "react";
import { getModelo } from "../services/datos";

function fmt4(n) {
  return n.toFixed(4);
}

export default function ModeloTab() {
  const [modelo, setModelo] = useState(null);

  useEffect(() => {
    getModelo().then(setModelo).catch(console.error);
  }, []);

  if (!modelo) return <p style={{ fontSize: 11, color: "var(--text-muted)", padding: 8 }}>Cargando...</p>;

  const maxFoM = Math.max(...modelo.tabla.map((r) => r.FoM), 0.001);

  return (
    <div>
      {/* Resumen no técnico */}
      <div className="panel-section">
        <p style={{ fontSize: 13, color: "var(--text-primary)", lineHeight: 1.65, fontWeight: 500 }}>
          {modelo.resumen}
        </p>
        <p style={{ marginTop: 8, fontSize: 11, color: "var(--text-secondary)", lineHeight: 1.5 }}>
          {modelo.nota}
        </p>
      </div>

      {/* Tabla de desempeño */}
      <div className="panel-section">
        <div className="panel-section-title">COMPARACIÓN DE MODELOS · {modelo.periodoValidacion}</div>
        <table className="data-table">
          <thead>
            <tr>
              <th>Modelo</th>
              <th>FoM</th>
            </tr>
          </thead>
          <tbody>
            {modelo.tabla.map((row) => (
              <tr key={row.modelo}>
                <td>
                  <strong>{row.modelo}</strong>
                  {row.esPrincipal && (
                    <span style={{ marginLeft: 5, padding: "2px 5px", borderRadius: 4, background: "var(--teal-light)", color: "var(--teal)", fontSize: 8, fontWeight: 800 }}>
                      MEJOR
                    </span>
                  )}
                </td>
                <td>{fmt4(row.FoM)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p style={{ marginTop: 6, fontSize: 9, color: "var(--text-muted)" }}>
          Kappa de simulación no se muestra: &apos;Sin cambios&apos; obtiene el valor más alto aunque no predice ningún cambio. Ver explicación más abajo.
        </p>
      </div>

      {/* Gráfico de barras FoM */}
      <div className="panel-section">
        <div className="panel-section-title">FIGURE OF MERIT</div>
        <div style={{ display: "grid", gap: 10 }}>
          {modelo.tabla.map((row) => (
            <div key={row.modelo}>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 10, marginBottom: 3 }}>
                <span style={{ color: "var(--text-primary)" }}>{row.modelo}</span>
                <strong style={{ color: "var(--navy)" }}>{fmt4(row.FoM)}</strong>
              </div>
              <div className="compare-bar-track" style={{ height: 8 }}>
                <div
                  className="compare-bar-fill"
                  style={{
                    width: `${(row.FoM / maxFoM) * 100}%`,
                    background: row.esPrincipal ? "var(--teal)" : "var(--border)",
                  }}
                />
              </div>
            </div>
          ))}
        </div>
        <p style={{ marginTop: 8, fontSize: 9, color: "var(--text-muted)" }}>
          Con margen de 1 píx. (~30 m): {modelo.fomConMargen[1]?.FoM.toFixed(4)} ·
          2 píx.: {modelo.fomConMargen[2]?.FoM.toFixed(4)}
        </p>
      </div>

      {/* Detalles técnicos desplegables */}
      <div className="panel-section">
        <details className="tech-details">
          <summary>Detalles técnicos</summary>
          <div className="tech-details-body">
            <p><strong>FoM (Figure of Merit)</strong></p>
            <p>{modelo.explicacion.fom}</p>
            <p style={{ marginTop: 8 }}><strong>Kappa de simulación</strong></p>
            <p>{modelo.explicacion.kappa}</p>
          </div>
        </details>
      </div>

      {/* Factores del modelo — HU-02 */}
      <div className="panel-section">
        <div className="panel-section-title">FACTORES USADOS EN LA PREDICCIÓN</div>
        <div className="factor-list">
          {modelo.factores.map((f) => (
            <div key={f.id} className="factor-item disabled">
              <span className="factor-toggle" aria-hidden="true" />
              <div className="factor-info">
                <strong>{f.nombre}</strong>
                <small>{f.descripcion}</small>
              </div>
            </div>
          ))}
        </div>
        <p className="factor-dev-note">
          La predicción usa los 7 factores por defecto. La selección individual está en desarrollo.
        </p>
      </div>
    </div>
  );
}
