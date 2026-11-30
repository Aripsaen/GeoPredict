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
        {tabActiva === "estadisticas" && <EstadisticasTab zona={zona} />}
        {tabActiva === "vigilancia"   && (
          <VigilanciaTab
            capasVis={capasVis}
            setCapasVis={setCapasVis}
            zona={zona}
            zonas={zonas}
          />
        )}
        {tabActiva === "modelo"       && <ModeloTab />}
      </div>
    </aside>
  );
}
