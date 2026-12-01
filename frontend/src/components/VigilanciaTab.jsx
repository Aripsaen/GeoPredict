import { useState, useEffect, useMemo } from "react";
import { getGrilla, calcularHaRiesgo } from "../services/datos";

function fmt(n) {
  return new Intl.NumberFormat("es-EC").format(n);
}

// Mapa estático de qué zonas contienen (parcialmente) cada AP
const AP_DATA = [
  {
    nombre: "Manglares Churute",
    tipo:   "Reserva Ecológica",
    zonas:  ["puna", "naranjal", "yaguachi"],
  },
  {
    nombre: "Manglares El Morro",
    tipo:   "Refugio de Vida Silvestre",
    zonas:  ["puna"],
  },
  {
    nombre: "Manglares El Salado",
    tipo:   "Reserva de Producción de Fauna",
    zonas:  ["duran", "yaguachi"],
  },
  {
    nombre: "Isla Santay",
    tipo:   "Área Nacional de Recreación",
    zonas:  ["duran", "yaguachi"],
  },
];

export default function VigilanciaTab({
  capasVis, setCapasVis, zona, zonas,
  distanciaMax, setDistanciaMax, umbralProb, setUmbralProb,
}) {
  const [grilla, setGrilla]   = useState(null);
  const [cargando, setCargando] = useState(true);

  useEffect(() => {
    getGrilla()
      .then((g) => { setGrilla(g); })
      .catch(console.error)
      .finally(() => { setCargando(false); });
  }, []);

  const zonaObj = useMemo(
    () => (zona && zonas ? zonas.find((z) => z.id === zona) ?? null : null),
    [zona, zonas],
  );

  const haRiesgo = useMemo(() => {
    if (!grilla) return null;
    return calcularHaRiesgo(grilla, { distanciaMax, umbralProb }, zonaObj);
  }, [grilla, distanciaMax, umbralProb, zonaObj]);

  // APs que tocan la zona seleccionada (o todas si no hay zona)
  const apEnZona = useMemo(
    () => AP_DATA.filter((ap) => !zona || ap.zonas.includes(zona)),
    [zona],
  );

  return (
    <div>
      {/* Capas de vigilancia */}
      <div className="panel-section">
        <div className="panel-section-title">CAPAS DE VIGILANCIA</div>

        <ToggleRow
          label="Aptitud (probabilidad)"
          detalle="Probabilidad de conversión a acuicultura por celda (datos de ejemplo)"
          activo={capasVis.aptitud}
          onChange={(v) => setCapasVis((c) => ({ ...c, aptitud: v }))}
        />
        <ToggleRow
          label="Manglar"
          detalle="Cobertura de manglar (año 2024)"
          activo={capasVis.manglar}
          onChange={(v) => setCapasVis((c) => ({ ...c, manglar: v }))}
        />
        <ToggleRow
          label="Áreas protegidas"
          detalle="Isla Santay, Manglares El Salado, Churute, El Morro"
          activo={capasVis.areasProtegidas}
          onChange={(v) => setCapasVis((c) => ({ ...c, areasProtegidas: v }))}
        />
      </div>

      {/* Controles de riesgo */}
      <div className="panel-section">
        <div className="panel-section-title">ZONAS EN RIESGO (DATOS DE EJEMPLO)</div>

        <div className="slider-group">
          <label>
            Distancia máxima a manglar o AP
            <strong>{fmt(distanciaMax)} m</strong>
          </label>
          <input
            type="range"
            min="100" max="2000" step="50"
            value={distanciaMax}
            onChange={(e) => setDistanciaMax(Number(e.target.value))}
          />
        </div>

        <div className="slider-group">
          <label>
            Umbral de probabilidad
            <strong>{(umbralProb * 100).toFixed(0)} %</strong>
          </label>
          <input
            type="range"
            min="0.05" max="0.9" step="0.05"
            value={umbralProb}
            onChange={(e) => setUmbralProb(Number(e.target.value))}
          />
        </div>

        <div className="vigilancia-result">
          <span className="vigilancia-result-icon">⚠</span>
          <div>
            {cargando ? (
              <strong style={{ fontSize: 14 }}>Cargando datos...</strong>
            ) : haRiesgo !== null ? (
              <>
                <strong>{fmt(haRiesgo)} ha</strong>
                <small>
                  en riesgo · dist. a manglar/AP ≤ {fmt(distanciaMax)} m · prob. ≥{" "}
                  {(umbralProb * 100).toFixed(0)} % · fuera de áreas protegidas
                  {zona ? ` · zona ${zonaObj?.nombre ?? zona}` : ""}
                </small>
              </>
            ) : (
              <strong style={{ fontSize: 14 }}>—</strong>
            )}
          </div>
        </div>
      </div>

      {/* Áreas protegidas en la zona */}
      <div className="panel-section">
        <div className="panel-section-title">
          ÁREAS PROTEGIDAS EN LA ZONA
        </div>

        {apEnZona.length === 0 ? (
          <p style={{ fontSize: 11, color: "var(--text-muted)" }}>
            Ninguna área protegida dentro de la zona seleccionada.
          </p>
        ) : (
          <div style={{ display: "grid", gap: 6 }}>
            {apEnZona.map(({ nombre, tipo }) => (
              <div
                key={nombre}
                style={{
                  padding: "8px 10px",
                  border: "1px solid var(--border-light)",
                  borderRadius: 8,
                  background: "var(--bg-subtle)",
                }}
              >
                <strong style={{ fontSize: 11 }}>{nombre}</strong>
                <div style={{ fontSize: 9, color: "var(--text-secondary)", marginTop: 2 }}>
                  {tipo}
                </div>
              </div>
            ))}
          </div>
        )}

        {!zona && (
          <p style={{ fontSize: 9, color: "var(--text-muted)", marginTop: 6 }}>
            Selecciona una zona en la barra superior para filtrar.
          </p>
        )}
      </div>
    </div>
  );
}

function ToggleRow({ label, detalle, activo, onChange }) {
  const id = `toggle-${label.replace(/\s+/g, "-")}`;
  return (
    <div className="toggle-row">
      <div className="toggle-info">
        <strong>{label}</strong>
        <small>{detalle}</small>
      </div>
      <label className="toggle-switch" aria-label={label}>
        <input
          id={id}
          type="checkbox"
          checked={activo}
          onChange={(e) => onChange(e.target.checked)}
        />
        <span className="toggle-track" />
      </label>
    </div>
  );
}
