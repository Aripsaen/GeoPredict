export default function TopBar({ zonas, zona, setZona, modo, setModo, onExportarPng, onExportarCsv }) {
  const zonaObj     = zonas.find((z) => z.id === zona);
  const fueraDeArea = zonaObj && !zonaObj.enAreaEstudio;
  const notaZona    = zonaObj?.nota ?? null;

  return (
    <header className="topbar">
      <button className="brand" onClick={() => {}}>
        <span className="brand-mark">GP</span>
        <span>
          <strong>GeoPredict</strong>
          <small>Expansión camaronera · Golfo de Guayaquil</small>
        </span>
      </button>

      <div className="topbar-controls">
        <div className="zona-selector">
          <label htmlFor="zona-select">Zona</label>
          <select
            id="zona-select"
            value={zona ?? ""}
            onChange={(e) => setZona(e.target.value || null)}
          >
            <option value="">Toda el área</option>
            {zonas.map((z) => (
              <option key={z.id} value={z.id}>
                {z.nombre}{z.limitesAproximados ? " (aprox.)" : ""}
              </option>
            ))}
          </select>
        </div>

        {notaZona && (
          <div className="nota-zona">
            {notaZona}
          </div>
        )}

        {fueraDeArea && (
          <div className="aviso-zona" role="alert">
            ⚠ {zonaObj.motivoFueraDeArea ?? "Zona fuera del área de estudio"}
          </div>
        )}

        <div className="modo-toggle" role="group" aria-label="Modo de visualización">
          <button
            className={modo === "historico" ? "active" : ""}
            onClick={() => setModo("historico")}
          >
            Histórico
          </button>
          <button
            className={modo === "prediccion" ? "active" : ""}
            onClick={() => setModo("prediccion")}
          >
            Predicción
          </button>
        </div>
      </div>

      <div className="export-buttons">
        <button className="btn-exportar" onClick={onExportarPng} title="Exportar imagen del mapa">
          Imagen
        </button>
        <button className="btn-exportar secondary" onClick={onExportarCsv} title="Exportar tabla de datos">
          CSV
        </button>
      </div>
    </header>
  );
}
