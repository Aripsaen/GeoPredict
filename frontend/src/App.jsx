import { useEffect, useMemo, useRef, useState } from "react";
import "./App.css";
import L from "leaflet";
import parseGeoraster from "georaster";
import GeoRasterLayer from "georaster-layer-for-leaflet";
import "leaflet/dist/leaflet.css";
import {
  uploadAnalysisFiles,
  executeAnalysis,
  getAnalysisResults,
} from "./services/api";

const ACCEPT = ".tif,.tiff,image/tiff";

function App() {
  const [rasters, setRasters] = useState([]);
  const [driverFile, setDriverFile] = useState(null);
  const [protectedAreas, setProtectedAreas] = useState(null);

  const [validated, setValidated] = useState(false);
  const [running, setRunning] = useState(false);
  const [analysisId, setAnalysisId] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");

  const detectedYears = useMemo(() => {
    return [...new Set(
      rasters
        .map((file) => {
          const match = file.name.match(/(?:19|20)\d{2}/);
          return match ? Number(match[0]) : null;
        })
        .filter(Boolean)
    )].sort((a, b) => a - b);
  }, [rasters]);

  const period =
    detectedYears.length >= 2
      ? `${detectedYears[0]}–${detectedYears[detectedYears.length - 1]}`
      : detectedYears.length === 1
        ? String(detectedYears[0])
        : "Por detectar";

  const dataReady = rasters.length >= 2 && Boolean(driverFile);

  function resetResults() {
    setValidated(false);
    setResult(null);
    setAnalysisId("");
    setError("");
  }

  function addRasters(event) {
    const files = Array.from(event.target.files || []).filter((file) =>
      /\.(tif|tiff)$/i.test(file.name)
    );

    if (!files.length) {
      setError("Selecciona archivos GeoTIFF (.tif o .tiff).");
      return;
    }

    setRasters((current) => {
      const existing = new Set(
        current.map((file) => `${file.name}-${file.size}-${file.lastModified}`)
      );

      return [
        ...current,
        ...files.filter(
          (file) =>
            !existing.has(`${file.name}-${file.size}-${file.lastModified}`)
        ),
      ];
    });

    resetResults();
    event.target.value = "";
  }

  function setSingleFile(event, setter, label) {
    const file = event.target.files?.[0];
    if (!file) return;

    if (!/\.(tif|tiff)$/i.test(file.name)) {
      setError(`${label} debe ser un archivo GeoTIFF (.tif o .tiff).`);
      return;
    }

    setter(file);
    resetResults();
    event.target.value = "";
  }

  function removeRaster(index) {
    setRasters((current) => current.filter((_, i) => i !== index));
    resetResults();
  }

  function validateData() {
    setError("");

    if (rasters.length < 2) {
      setError("Carga al menos dos mapas LULC para formar una secuencia histórica.");
      return;
    }

    if (!driverFile) {
      setError("Carga el archivo driver_factors.tif.");
      return;
    }

    const years = detectedYears;
    if (years.length >= 2 && years.length !== rasters.length) {
      setError(
        "Hay uno o más rasters cuyo nombre no contiene un año reconocible."
      );
      return;
    }

    setValidated(true);
    document.getElementById("configuracion")?.scrollIntoView({
      behavior: "smooth",
      block: "start",
    });
  }

  async function startAnalysis() {
    if (!validated || running) return;

    setRunning(true);
    setError("");
    setResult(null);

    try {
      const files = [...rasters];
      if (driverFile) files.push(driverFile);
      if (protectedAreas) files.push(protectedAreas);

      const uploadResponse = await uploadAnalysisFiles(files);

      const id =
        uploadResponse?.analisis_id ||
        uploadResponse?.analysis_id ||
        uploadResponse?.id;

      if (!id) {
        throw new Error(
          "El backend recibió los archivos, pero no devolvió el ID del análisis."
        );
      }

      setAnalysisId(id);

      const executionResponse = await executeAnalysis(id);

      // En caso de que ejecutar ya devuelva el resultado completo.
      if (executionResponse && hasAnalysisData(executionResponse)) {
        setResult(normalizeResult(executionResponse));
      } else {
        const finalResult = await getAnalysisResults(id);
        setResult(normalizeResult(finalResult));
      }

      setTimeout(() => {
        document.getElementById("resultados")?.scrollIntoView({
          behavior: "smooth",
          block: "start",
        });
      }, 150);
    } catch (err) {
      console.error("GeoPredict - Error durante el análisis:", err);

      let message =
        err?.message ||
        "No fue posible ejecutar el análisis.";

      if (err?.status === 422) {
        message =
          `El backend rechazó los archivos enviados (422). ${message}`;
      } else if (err?.status === 400) {
        message =
          `Los datos enviados no son válidos (400). ${message}`;
      } else if (err?.status >= 500) {
        message =
          `El backend encontró un error interno (${err.status}). ${message}`;
      }

      setError(message);
    }

     finally {
      setRunning(false);
    }
  }

  function clearProject() {
    setRasters([]);
    setDriverFile(null);
    setProtectedAreas(null);
    setValidated(false);
    setRunning(false);
    setAnalysisId("");
    setResult(null);
    setError("");
  }

  function downloadJson() {
    if (!result) return;

    const blob = new Blob([JSON.stringify(result, null, 2)], {
      type: "application/json",
    });

    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `geopredict-${analysisId || "resultado"}.json`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <button className="brand" onClick={() => scrollToId("inicio")}>
          <span className="brand-mark">GP</span>
          <span>
            <strong>GeoPredict</strong>
            <small>Análisis geoespacial e inteligencia artificial</small>
          </span>
        </button>

        <nav>
          <button onClick={() => scrollToId("datos")}>DATOS</button>
          <button onClick={() => scrollToId("configuracion")}>MODELO</button>
          <button onClick={() => scrollToId("resultados")}>RESULTADOS</button>
        </nav>

        <span className="project-badge">
          <i />
          Proyecto IA
        </span>
      </header>

      <main id="inicio" className="page">
        <section className="hero">
          <span className="eyebrow">SIMULACIÓN TERRITORIAL</span>
          <h1>Predicción de expansión acuícola</h1>
          <p>
            Prepara los datos históricos y los factores territoriales para
            ejecutar el modelo Markov + LSTM + Autómata Celular.
          </p>

          <div className="hero-tags">
            <span>{period !== "Por detectar" ? period : "Mapas históricos"}</span>
            <span>GeoTIFF</span>
            <span>10 mapas LULC</span>
            <span>LSTM + CA-Markov</span>
          </div>
        </section>

        <Workflow validated={validated} finished={Boolean(result)} />

        <section id="datos" className="section">
          <SectionHeading
            number="01"
            title="Preparación de datos"
            description="Carga los GeoTIFF históricos y los factores territoriales utilizados por el análisis."
          />

          <div className="data-grid">
            <article className="panel">
              <PanelHeader
                kicker="HISTORIAL LULC"
                title="Mapas de cobertura del suelo"
                description="Selecciona los rasters históricos que forman la secuencia temporal."
                badge={`${rasters.length} cargados`}
                ok={rasters.length > 0}
              />

              <label className="dropzone">
                <input
                  type="file"
                  accept={ACCEPT}
                  multiple
                  onChange={addRasters}
                />
                <span className="drop-icon">↑</span>
                <strong>Seleccionar mapas GeoTIFF</strong>
                <small>.tif / .tiff · puedes seleccionar varios</small>
              </label>

              <div className="list-heading">
                <strong>Archivos seleccionados</strong>
                <span>
                  Período: <b>{period}</b>
                </span>
              </div>

              <div className="file-list">
                {rasters.length ? (
                  rasters.map((file, index) => (
                    <FileRow
                      key={`${file.name}-${file.size}-${file.lastModified}`}
                      file={file}
                      year={extractYear(file.name)}
                      onRemove={() => removeRaster(index)}
                    />
                  ))
                ) : (
                  <EmptyState text="Aún no has cargado mapas LULC." />
                )}
              </div>
            </article>

            <article className="panel">
              <PanelHeader
                kicker="FACTORES TERRITORIALES"
                title="Datos auxiliares"
                description="Carga los archivos que condicionan la simulación espacial."
                badge={driverFile ? "Driver cargado" : "Pendiente"}
                ok={Boolean(driverFile)}
              />

              <FileSelector
                title="Driver factors"
                description="Archivo multibanda utilizado por el modelo."
                file={driverFile}
                onChange={(event) =>
                  setSingleFile(event, setDriverFile, "Driver factors")
                }
                onRemove={() => {
                  setDriverFile(null);
                  resetResults();
                }}
              />

              <div className="optional-box">
                <div>
                  <span className="optional-label">RESTRICCIÓN TERRITORIAL · OPCIONAL</span>
                  <strong>Áreas protegidas</strong>
                  <small>
                    {protectedAreas
                      ? protectedAreas.name
                      : "Puedes agregar el raster de áreas protegidas."}
                  </small>
                </div>

                {protectedAreas ? (
                  <button
                    className="icon-button"
                    onClick={() => setProtectedAreas(null)}
                    aria-label="Eliminar áreas protegidas"
                  >
                    ×
                  </button>
                ) : (
                  <label className="mini-upload">
                    <input
                      type="file"
                      accept={ACCEPT}
                      onChange={(event) =>
                        setSingleFile(
                          event,
                          setProtectedAreas,
                          "Áreas protegidas"
                        )
                      }
                    />
                    +
                  </label>
                )}
              </div>

              <div className="data-summary">
                <div>
                  <span>Mapas históricos</span>
                  <b>{rasters.length}</b>
                </div>
                <div>
                  <span>Driver factors</span>
                  <b>{driverFile ? "✓" : "—"}</b>
                </div>
                <div>
                  <span>Áreas protegidas</span>
                  <b>{protectedAreas ? "✓" : "Opcional"}</b>
                </div>
              </div>
            </article>
          </div>

          {error && <div className="alert error">{error}</div>}

          <div className="action-bar">
            <button className="button secondary" onClick={clearProject}>
              Limpiar
            </button>
            <button
              className="button primary"
              onClick={validateData}
              disabled={!dataReady}
            >
              Validar datos <span>→</span>
            </button>
          </div>
        </section>

        <section id="configuracion" className="section">
          <SectionHeading
            number="02"
            title="Configuración del análisis"
            description="Revisa la información detectada antes de enviar los datos al backend."
          />

          <div className="config-layout">
            <article className="panel config-main">
              <div className="config-top">
                <div>
                  <span className="panel-kicker">ESCENARIO</span>
                  <h2>Simulación territorial</h2>
                </div>
                <span className={`ready ${validated ? "ok" : ""}`}>
                  <i />
                  {validated ? "Listo para ejecutar" : "Pendiente de validación"}
                </span>
              </div>

              <div className="config-fields">
                <ConfigField label="Año inicial" value={detectedYears[0] ?? "—"} />
                <ConfigField
                  label="Año final"
                  value={detectedYears.at(-1) ?? "—"}
                />
                <ConfigField label="Mapas LULC" value={`${rasters.length}`} />
                <ConfigField label="K" value="40" />
                <ConfigField label="Agregación" value="Última" />
                <ConfigField
                  label="Áreas protegidas"
                  value={protectedAreas ? "Sí" : "Opcional"}
                />
              </div>

              <div className="model-flow">
                <ModelNode number="01" title="Markov" text="Cuantifica cambios" />
                <span>→</span>
                <ModelNode number="02" title="LSTM / ASI" text="Estima aptitud" />
                <span>→</span>
                <ModelNode number="03" title="CA" text="Distribuye espacialmente" />
              </div>

              {running && (
                <div className="processing">
                  <div className="spinner" />
                  <div>
                    <strong>Ejecutando el modelo...</strong>
                    <small>
                      El backend está procesando el análisis. No cierres esta
                      pestaña.
                    </small>
                  </div>
                </div>
              )}

              {analysisId && (
                <div className="analysis-id">
                  ID del análisis: <b>{analysisId}</b>
                </div>
              )}
            </article>

            <article className="panel checklist">
              <span className="panel-kicker">VALIDACIÓN</span>
              <h2>Comprobaciones</h2>

              <CheckItem label="Mapas LULC" ok={rasters.length >= 2} />
              <CheckItem label="Driver factors" ok={Boolean(driverFile)} />
              <CheckItem
                label="Áreas protegidas"
                ok={Boolean(protectedAreas)}
                optional
              />
              <CheckItem label="Datos listos" ok={validated} />

              <button
                className="button primary large"
                disabled={!validated || running}
                onClick={startAnalysis}
              >
                {running ? "Ejecutando..." : "Iniciar análisis"}
                {!running && <span>→</span>}
              </button>
            </article>
          </div>
        </section>

        <section id="resultados" className="section results-section">
          <SectionHeading
            number="03"
            title="Resultados"
            description="Resultados reales devueltos por el modelo LSTM + CA-Markov."
          />

          {!result ? (
            <div className="empty-results panel">
              <div className="empty-results-icon">GP</div>
              <h2>Los resultados aparecerán aquí</h2>
              <p>
                Ejecuta el análisis para visualizar métricas, comparación de
                modelos y escenarios.
              </p>
            </div>
          ) : (
            <Results result={result} onDownload={downloadJson} />
          )}
        </section>
      </main>

      <footer className="footer">
        <div>
          <strong>GeoPredict</strong>
          <span>Análisis geoespacial e inteligencia artificial</span>
        </div>
        <span>Proyecto académico</span>
      </footer>
    </div>
  );
}

function Results({ result, onDownload }) {
  const metrics = [
    {
      label: "AUC",
      value: formatNumber(result.AUC),
      detail: "Área bajo la curva",
      tone: "teal",
    },
    {
      label: "AP",
      value: formatNumber(result.AP),
      detail: "Average Precision",
      tone: "blue",
    },
    {
      label: "Base AP",
      value: formatNumber(result.base_AP),
      detail: "Línea base",
      tone: "gold",
    },
    {
      label: "Kappa de Cohen",
      value: formatNumber(result.kappa_cohen),
      detail: "Concordancia",
      tone: "purple",
    },
  ];

  const scenarios = result.escenarios || [];
  const table = result.tabla || [];

  return (
    <div className="results-content">
      <div className="result-head">
        <div>
          <span className="result-success">✓ ANÁLISIS COMPLETADO</span>
          <h2>Resumen del modelo</h2>
          <p>
            Los valores mostrados provienen directamente de la respuesta del
            backend.
          </p>
        </div>
        <button className="button secondary" onClick={onDownload}>
          Descargar JSON
        </button>
      </div>

      <div className="metric-grid">
        {metrics.map((metric) => (
          <MetricCard key={metric.label} {...metric} />
        ))}
      </div>

      <div className="highlight-grid">
        <div className="highlight-card">
          <span>FIGURE OF MERIT</span>
          <strong>{formatNumber(result.fom?.FoM)}</strong>
          <small>Calidad de la predicción espacial de cambios</small>
        </div>

        <div className="highlight-card">
          <span>MEJOR MODELO</span>
          <strong>{table[0]?.modelo || "LSTM + CA"}</strong>
          <small>
            FoM: {formatNumber(table[0]?.FoM)} · K_sim:{" "}
            {formatNumber(table[0]?.K_sim)}
          </small>
        </div>

        <div className="highlight-card">
          <span>CONFIGURACIÓN</span>
          <strong>K = {result.K ?? 40}</strong>
          <small>
            Agregación: {result.agregacion || "ultima"} · Pos weight:{" "}
            {formatNumber(result.pos_weight)}
          </small>
        </div>
      </div>

      <div className="results-two-column">
        <article className="panel">
          <div className="panel-title">
            <div>
              <span className="panel-kicker">EVALUACIÓN</span>
              <h2>Comparación de modelos</h2>
            </div>
          </div>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Modelo</th>
                  <th>FoM</th>
                  <th>K_sim</th>
                  <th>Kappa</th>
                </tr>
              </thead>
              <tbody>
                {table.map((row, index) => (
                  <tr key={row.modelo}>
                    <td>
                      <strong>{row.modelo}</strong>
                      {index === 0 && <span className="winner">MEJOR</span>}
                    </td>
                    <td>{formatNumber(row.FoM)}</td>
                    <td>{formatNumber(row.K_sim)}</td>
                    <td>{formatNumber(row.kappa_cohen)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>

        <article className="panel">
          <div className="panel-title">
            <div>
              <span className="panel-kicker">CAMBIO ESPACIAL</span>
              <h2>Figure of Merit</h2>
            </div>
            <strong className="big-inline">
              {formatNumber(result.fom?.FoM)}
            </strong>
          </div>

          <div className="bar-chart">
            {table.map((row) => (
              <div className="bar-row" key={row.modelo}>
                <div className="bar-label">
                  <span>{row.modelo}</span>
                  <b>{formatNumber(row.FoM)}</b>
                </div>
                <div className="bar-track">
                  <i style={{ width: `${Math.min((row.FoM || 0) / 0.07 * 100, 100)}%` }} />
                </div>
              </div>
            ))}
          </div>
        </article>
      </div>

      <article className="panel scenarios-panel">
        <div className="panel-title">
          <div>
            <span className="panel-kicker">ESCENARIOS</span>
            <h2>Evaluación por escenario</h2>
          </div>
        </div>

        <div className="scenario-grid">
          {scenarios.map((scenario) => (
            <ScenarioCard key={scenario.escenario} scenario={scenario} />
          ))}
        </div>
      </article>

      <article className="panel generated-images-panel">
        <div className="panel-title">
          <div>
            <span className="panel-kicker">VISUALIZACIONES</span>
            <h2>Resultados gráficos del modelo</h2>
          </div>
        </div>

        <div className="generated-images-grid">
          <ResultImage
            title="Cambios de acuicultura"
            description="Origen y evolución del crecimiento acuícola por período."
            src={result.archivos?.cambios_acuicultura}
          />

          <ResultImage
            title="Entrenamiento LSTM"
            description="Evolución del entrenamiento y desempeño del modelo LSTM."
            src={result.archivos?.entrenamiento_lstm}
          />

          <ResultImage
            title="Comparación de modelos"
            description="Comparación gráfica de los modelos evaluados."
            src={result.archivos?.comparacion_modelos}
          />
        </div>
      </article>

      <article className="panel spatial-panel">
        <div className="panel-title">
          <div>
            <span className="panel-kicker">VISOR GEOESPACIAL</span>
            <h2>Mapa de predicción</h2>
          </div>
          <span className="status-pill ok">GeoTIFF disponible</span>
        </div>

        <GeoTiffViewer
          archivos={result.archivos}
        />
      </article>

      <details className="raw-results">
        <summary>Ver resultados completos del backend</summary>
        <pre>{JSON.stringify(result, null, 2)}</pre>
      </details>
    </div>
  );
}

function ScenarioCard({ scenario }) {
  const isBest =
    scenario.escenario === "Genuina + proximidad" ||
    scenario.escenario === "Expansión genuina";

  return (
    <article className={`scenario-card ${isBest ? "featured" : ""}`}>
      <div className="scenario-title">
        <span>{scenario.escenario}</span>
        {isBest && <b>DESTACADO</b>}
      </div>

      <div className="scenario-main">
        <div>
          <small>Ganancia</small>
          <strong>{formatNumber(scenario.ganancia)}x</strong>
        </div>
        <div>
          <small>Lift</small>
          <strong>{formatNumber(scenario.lift)}x</strong>
        </div>
      </div>

      <div className="scenario-details">
        <div>
          <span>Candidatos</span>
          <b>{formatInteger(scenario.candidatos)}</b>
        </div>
        <div>
          <span>Positivos</span>
          <b>{formatInteger(scenario.positivos)}</b>
        </div>
        <div>
          <span>Base</span>
          <b>{formatPercent(scenario["base_%"])}%</b>
        </div>
        <div>
          <span>LSTM (ASI)</span>
          <b>{formatPercent(scenario["LSTM (ASI)"] * 100)}%</b>
        </div>
      </div>
    </article>
  );
}


function ResultImage({ title, description, src }) {
  if (!src) {
    return (
      <div className="result-image-card">
        <div className="result-image-empty">
          <span>IMG</span>
          <strong>{title}</strong>
          <small>No disponible en este análisis.</small>
        </div>
      </div>
    );
  }

  const imageUrl = `http://127.0.0.1:8000${src}`;

  return (
    <article className="result-image-card">
      <div className="result-image-header">
        <div>
          <strong>{title}</strong>
          <small>{description}</small>
        </div>
      </div>

      <div className="result-image-frame">
        <img
          src={imageUrl}
          alt={title}
          loading="lazy"
        />
      </div>
    </article>
  );
}


function GeoTiffViewer({ archivos }) {
  const mapRef = useRef(null);
  const mapContainerRef = useRef(null);
  const layerRef = useRef(null);

  const selectedRaster = "simulado";
  const [loading, setLoading] = useState(false);
  const [mapError, setMapError] = useState("");

  useEffect(() => {
    if (!mapContainerRef.current || mapRef.current) {
      return;
    }

    const map = L.map(mapContainerRef.current);

    L.tileLayer(
      "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
      {
        attribution: "&copy; OpenStreetMap contributors",
      }
    ).addTo(map);

    map.setView([-2.2, -79.9], 10);

    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    async function loadRaster() {
      if (!mapRef.current || !archivos?.[selectedRaster]) {
        return;
      }

      setLoading(true);
      setMapError("");

      try {
        if (layerRef.current) {
          mapRef.current.removeLayer(layerRef.current);
          layerRef.current = null;
        }

        const url = `http://127.0.0.1:8000${archivos[selectedRaster]}`;

        const response = await fetch(url);

        if (!response.ok) {
          throw new Error(
            `No se pudo cargar el GeoTIFF (${response.status}).`
          );
        }

        const arrayBuffer = await response.arrayBuffer();

        const georaster = await parseGeoraster(arrayBuffer);

        const layer = new GeoRasterLayer({
          georaster,
          opacity: 0.75,
          resolution: 128,

          pixelValuesToColorFn: (values) => {
            const value = values?.[0];

            if (value === null || value === undefined) {
              return null;
            }

            const colors = {
              1: "#1f8a70",
              2: "#e5b83d",
              3: "#4c78a8",
              4: "#d95f02",
              5: "#7b61a8",
              6: "#59a14f",
              7: "#e15759",
              8: "#76b7b2",
              9: "#f28e2b",
              10: "#9c9c9c",
            };

            return colors[Math.round(value)] || "#3388ff";
          },
        });

        layer.addTo(mapRef.current);

        layerRef.current = layer;

        const bounds = layer.getBounds();

        if (bounds && bounds.isValid()) {
          mapRef.current.fitBounds(bounds, {
            padding: [20, 20],
          });
        }
      } catch (error) {
        console.error("Error cargando GeoTIFF:", error);
        setMapError(error.message || "No se pudo cargar el raster.");
      } finally {
        setLoading(false);
      }
    }

    loadRaster();
  }, [archivos, selectedRaster]);

  return (
    <div className="geotiff-viewer">
      

      {loading && (
        <div className="map-loading">
          Cargando GeoTIFF...
        </div>
      )}

      {mapError && (
        <div className="alert error">
          {mapError}
        </div>
      )}

      <div
        ref={mapContainerRef}
        className="geotiff-map"
      />
    </div>
  );
}

function Workflow({ validated, finished }) {
  return (
    <div className="workflow">
      <WorkflowStep number="01" title="Datos" text="Carga y validación" active />
      <i className={validated ? "done" : ""} />
      <WorkflowStep
        number="02"
        title="Modelo"
        text="Configuración"
        active={validated}
      />
      <i className={finished ? "done" : ""} />
      <WorkflowStep
        number="03"
        title="Resultado"
        text="Métricas y escenarios"
        active={finished}
      />
    </div>
  );
}

function WorkflowStep({ number, title, text, active }) {
  return (
    <div className={`workflow-step ${active ? "active" : ""}`}>
      <span>{number}</span>
      <div>
        <strong>{title}</strong>
        <small>{text}</small>
      </div>
    </div>
  );
}

function SectionHeading({ number, title, description }) {
  return (
    <div className="section-heading">
      <span>{number}</span>
      <div>
        <h2>{title}</h2>
        <p>{description}</p>
      </div>
    </div>
  );
}

function PanelHeader({ kicker, title, description, badge, ok }) {
  return (
    <div className="panel-header">
      <div>
        <span className="panel-kicker">{kicker}</span>
        <h2>{title}</h2>
        <p>{description}</p>
      </div>
      <span className={`status-pill ${ok ? "ok" : ""}`}>{badge}</span>
    </div>
  );
}

function FileSelector({ title, description, file, onChange, onRemove }) {
  return (
    <div className="file-selector">
      <div>
        <strong>{title}</strong>
        <small>{file ? file.name : description}</small>
      </div>

      {file ? (
        <button className="icon-button" onClick={onRemove} aria-label={`Eliminar ${title}`}>
          ×
        </button>
      ) : (
        <label className="select-small">
          Seleccionar
          <input type="file" accept={ACCEPT} onChange={onChange} />
        </label>
      )}
    </div>
  );
}

function FileRow({ file, year, onRemove }) {
  return (
    <div className="file-row">
      <span className="file-type">TIF</span>
      <div>
        <strong title={file.name}>{file.name}</strong>
        <small>
          {year ? `Año ${year}` : "GeoTIFF"} ·{" "}
          {(file.size / 1024 / 1024).toFixed(2)} MB
        </small>
      </div>
      {year && <b className="year-badge">{year}</b>}
      <button className="icon-button" onClick={onRemove} aria-label={`Eliminar ${file.name}`}>
        ×
      </button>
    </div>
  );
}

function EmptyState({ text }) {
  return <div className="empty-state">{text}</div>;
}

function ConfigField({ label, value }) {
  return (
    <div className="config-field">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function ModelNode({ number, title, text }) {
  return (
    <div className="model-node">
      <span>{number}</span>
      <strong>{title}</strong>
      <small>{text}</small>
    </div>
  );
}

function CheckItem({ label, ok, optional = false }) {
  return (
    <div className="check-item">
      <span className={`check-circle ${ok ? "ok" : ""}`}>{ok ? "✓" : "—"}</span>
      <span>{label}</span>
      {optional && <small>Opcional</small>}
    </div>
  );
}

function MetricCard({ label, value, detail, tone }) {
  return (
    <article className={`metric-card ${tone}`}>
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{detail}</small>
    </article>
  );
}

function extractYear(name) {
  const match = name.match(/(?:19|20)\d{2}/);
  return match ? match[0] : null;
}

function formatNumber(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "—";
  }
  return Number(value).toFixed(4);
}

function formatPercent(value) {
  if (
    value === null ||
    value === undefined ||
    Number.isNaN(Number(value))
  ) {
    return "—";
  }

  return Number(value).toFixed(1);
}

function formatInteger(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "—";
  }
  return new Intl.NumberFormat("es-EC").format(Number(value));
}

function hasAnalysisData(data) {
  return Boolean(
    data &&
      (data.AP !== undefined ||
        data.AUC !== undefined ||
        data.fom ||
        data.tabla ||
        data.escenarios)
  );
}

function normalizeResult(data) {
  const resultados = data?.resultado || data?.resultados || data;

  return {
    ...resultados,
    archivos: data?.archivos || resultados?.archivos || {},
  };
}

function scrollToId(id) {
  document.getElementById(id)?.scrollIntoView({
    behavior: "smooth",
    block: "start",
  });
}

export default App;
