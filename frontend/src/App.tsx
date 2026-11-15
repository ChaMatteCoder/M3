import { MuChart } from "./MuChart";
import type { MuView, SupervisorView } from "./types";
import { useSupervisorStream } from "./useSupervisorStream";

const CONNECTION_LABEL: Record<SupervisorView["connection"], string> = {
  connecting: "◌ CONECTANDO",
  online: "● BACKEND CONECTADO",
  offline: "✕ BACKEND DESCONECTADO",
};

function formatAge(ms: number): string {
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`;
}

function MuPanel({ mu, view }: { mu: MuView; view: SupervisorView }) {
  const { meta } = mu;
  const stale = meta.quality === "stale" || view.connection !== "online";
  return (
    <section className={`panel${stale ? " panel--stale" : ""}`}>
      <header className="panel__head">
        <h2>{meta.mu_id}</h2>
        <span className={`badge${stale ? " badge--warn" : ""}`}>
          {stale ? "◷ DESATUALIZADO" : "● VÁLIDO"}
        </span>
        <span className={`badge${meta.linked ? "" : " badge--warn"}`}>
          {meta.linked ? `ativo ${meta.asset_id}` : "△ VÍNCULO PENDENTE"}
        </span>
      </header>
      <dl className="readings">
        {Object.entries(mu.channels).map(([channel, points]) => (
          <div key={channel}>
            <dt>I{channel} RMS</dt>
            <dd>
              {points.length ? points[points.length - 1][1].toFixed(2) : "sem dado"}
              <small> {meta.unit}</small>
            </dd>
          </div>
        ))}
        <div>
          <dt>Idade do dado</dt>
          <dd>{formatAge(meta.age_ms)}</dd>
        </div>
      </dl>
      <MuChart
        mu={mu}
        serverTimeMs={view.serverTimeMs}
        historySeconds={view.limits?.history_seconds ?? 60}
      />
      <footer className="panel__foot">
        Eixo do tempo: recepção no M3 · relógio do produtor:{" "}
        {meta.measured_at ?? "não informado"} · sessão {meta.session_id}
      </footer>
    </section>
  );
}

export function App() {
  const view = useSupervisorStream();
  const counters = view.diagnostics?.counters ?? {};
  const rejected = Object.entries(counters)
    .filter(([name]) => name.startsWith("rejected_") || name.startsWith("dropped_"))
    .reduce((sum, [, n]) => sum + n, 0);

  return (
    <main>
      <header className="topbar">
        <h1>M3 · Supervisório</h1>
        <span className={`badge${view.connection === "online" ? "" : " badge--alarm"}`}>
          {CONNECTION_LABEL[view.connection]}
        </span>
        <span className="topbar__info">
          MUs: {view.mus.length}
          {view.limits ? ` / ${view.limits.max_mus}` : ""} · recebidas: {counters.received ?? 0} ·
          aceitas: {counters.accepted ?? 0} · rejeitadas/descartadas: {rejected} · catálogo{" "}
          {view.catalogRevision || "—"}
        </span>
      </header>

      {view.mus.length === 0 ? (
        <p className="empty">
          Nenhuma MU identificada ainda. O gráfico de cada MU aparece na primeira mensagem válida
          recebida na porta UDP do M3.
        </p>
      ) : (
        <div className="grid">
          {view.mus.map((mu) => (
            <MuPanel key={mu.meta.mu_id} mu={mu} view={view} />
          ))}
        </div>
      )}

      {view.diagnostics && view.diagnostics.recent_rejections.length > 0 && (
        <section className="panel">
          <header className="panel__head">
            <h2>Rejeições recentes</h2>
          </header>
          <table className="log">
            <thead>
              <tr>
                <th>Recepção</th>
                <th>Origem</th>
                <th>Código</th>
                <th>Detalhe</th>
              </tr>
            </thead>
            <tbody>
              {[...view.diagnostics.recent_rejections].reverse().map((r, i) => (
                <tr key={i}>
                  <td>{new Date(r.t).toLocaleTimeString("pt-BR")}</td>
                  <td>{r.origin}</td>
                  <td>{r.code}</td>
                  <td>{r.detail}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </main>
  );
}
