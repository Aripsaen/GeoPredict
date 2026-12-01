const CLASES = [
  { codigo: 1, nombre: "Bosque",              color: "#1b7a3d" },
  { codigo: 2, nombre: "Formación natural",   color: "#8fbf5a" },
  { codigo: 3, nombre: "Acuicultura",         color: "#c0562e" },
  { codigo: 4, nombre: "Agua",                color: "#20278d" },
  { codigo: 5, nombre: "Manglar",             color: "#0f6e56" },
  { codigo: 6, nombre: "Agricultura",         color: "#e0b13a" },
  { codigo: 7, nombre: "Área sin vegetación", color: "#b0a99a" },
];

export default function MapLegend({ modo, tabActiva }) {
  return (
    <div className="map-legend">
      <h4>COBERTURA</h4>
      {CLASES.map(({ codigo, nombre, color }) => (
        <div key={codigo} className="legend-item">
          <span
            className="legend-swatch"
            style={{ background: color }}
            aria-hidden="true"
          />
          <span>{nombre}</span>
        </div>
      ))}
      {modo === "prediccion" && (
        <div className="legend-item prediccion" style={{ marginTop: 6, paddingTop: 6, borderTop: "1px solid #dce7ea" }}>
          <span className="legend-swatch" aria-hidden="true" />
          <span style={{ color: "#7c3fa0", fontWeight: 700 }}>Predicha (ejemplo)</span>
        </div>
      )}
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
