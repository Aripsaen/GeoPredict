import EstadisticasTab from "./EstadisticasTab";
import VigilanciaTab   from "./VigilanciaTab";
import ModeloTab       from "./ModeloTab";

const TABS = [
  { id: "estadisticas", label: "Estadísticas" },
  { id: "vigilancia",   label: "Vigilancia"   },
  { id: "modelo",       label: "Sobre el modelo" },
];

export default function SidePanel({
  tabActiva,
  setTabActiva,
  zona,
  zonas,
  capasVis,
  setCapasVis,
  distanciaMax,
  setDistanciaMax,
  umbralProb,
  setUmbralProb,
  onVerEnMapa,
}) {
  return (
    <aside className="side-panel">
      <nav className="panel-tabs" role="tablist">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            role="tab"
            aria-selected={tabActiva === tab.id}
            className={`panel-tab${tabActiva === tab.id ? " active" : ""}`}
            onClick={() => setTabActiva(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </nav>

      <div className="panel-content" role="tabpanel">
        {tabActiva === "estadisticas" && <EstadisticasTab zona={zona} zonas={zonas} onVerEnMapa={onVerEnMapa} />}
        {tabActiva === "vigilancia"   && (
          <VigilanciaTab
            capasVis={capasVis}
            setCapasVis={setCapasVis}
            zona={zona}
            zonas={zonas}
            distanciaMax={distanciaMax}
            setDistanciaMax={setDistanciaMax}
            umbralProb={umbralProb}
            setUmbralProb={setUmbralProb}
          />
        )}
        {tabActiva === "modelo"       && <ModeloTab />}
      </div>
    </aside>
  );
}
