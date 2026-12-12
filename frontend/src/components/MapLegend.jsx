const CLASES = [
  { codigo: 1, nombre: "Bosque",              color: "#1b7a3d" },
  { codigo: 2, nombre: "Formación natural",   color: "#8fbf5a" },
  { codigo: 3, nombre: "Acuicultura",         color: "#c0562e" },
  { codigo: 4, nombre: "Agua",                color: "#20278d" },
  { codigo: 5, nombre: "Manglar",             color: "#0f6e56" },
  { codigo: 6, nombre: "Agricultura",         color: "#e0b13a" },
  { codigo: 7, nombre: "Área sin vegetación", color: "#b0a99a" },
];

const APTITUD_SECTION = (
  <div style={{ marginTop: 6, paddingTop: 6, borderTop: "1px solid #dce7ea" }}>
    <div style={{ fontSize: 9, color: "var(--text-secondary)", marginBottom: 3 }}>
      APTITUD (probabilidad)
    </div>
    <div style={{ display: "flex", alignItems: "center", gap: 4 }}>
      <div style={{
        width: 60, height: 10, borderRadius: 2,
        background: "linear-gradient(to right, rgba(222,235,247,0.5), rgba(49,130,189,0.7), rgba(8,81,156,0.9))",
      }} aria-hidden="true" />
      <span style={{ fontSize: 9, color: "var(--text-secondary)" }}>baja → alta</span>
    </div>
  </div>
);

export default function MapLegend({ modo, tabActiva, capasVis }) {
  if (modo === "prediccion") {
    return (
      <div className="map-legend">
        <h4>COBERTURA 2026</h4>
        <div className="legend-item">
          <span className="legend-swatch" style={{ background: "#c0562e" }} aria-hidden="true" />
          <span>Acuicultura existente</span>
        </div>
        <div className="legend-item prediccion">
          <span className="legend-swatch" aria-hidden="true" />
          <span style={{ color: "#7c3fa0", fontWeight: 700 }}>Predicha (ejemplo)</span>
        </div>
        <div className="legend-item" style={{ opacity: 0.6 }}>
          <span className="legend-swatch" style={{ background: "#d9dee0" }} aria-hidden="true" />
          <span style={{ color: "var(--text-secondary)" }}>Otras coberturas</span>
        </div>
        {capasVis?.aptitud && APTITUD_SECTION}
      </div>
    );
  }

  return (
    <div className="map-legend">
      <h4>COBERTURA</h4>
      {CLASES.map(({ codigo, nombre, color }) => (
        <div key={codigo} className="legend-item">
          <span className="legend-swatch" style={{ background: color }} aria-hidden="true" />
          <span>{nombre}</span>
        </div>
      ))}
      {capasVis?.aptitud && APTITUD_SECTION}
      {tabActiva === "vigilancia" && (
        <div className="legend-item" style={{ marginTop: 6, paddingTop: 6, borderTop: "1px solid #dce7ea" }}>
          <span
            className="legend-swatch"
            style={{ background: "rgba(210, 40, 40, 0.80)", border: "1px solid #c02020" }}
            aria-hidden="true"
          />
          <span>Zona en riesgo</span>
        </div>
      )}
    </div>
  );
}
