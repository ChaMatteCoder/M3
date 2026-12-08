import { Fragment, useEffect, useState } from 'react'
import { useStore } from '../store.js'
import { clock, clockMs, int, num } from '../format.jsx'
import { Icon } from '../icons.jsx'

function useDiagnostics(ms) {
  const [data, setData] = useState(null)
  useEffect(() => {
    let alive = true
    async function load() {
      try {
        const r = await fetch('/api/diagnostics')
        if (r.ok && alive) setData(await r.json())
      } catch {
        /* backend indisponível: a interface já indica desconexão */
      }
    }
    load()
    const id = setInterval(load, ms)
    return () => {
      alive = false
      clearInterval(id)
    }
  }, [ms])
  return data
}

const NIVEL = { info: 'info', aviso: 'alerta', erro: 'erro' }

export default function Diagnostico() {
  const S = useStore()
  const d = useDiagnostics(2000)
  const st = S.estatisticas
  const [nivel, setNivel] = useState('todos')
  const diario = [...S.diario].reverse().filter((x) => nivel === 'todos' || x.nivel === nivel).slice(0, 200)
  return (
    <div className="grid-two grid-diag">
      <div className="col">
        <div className="card">
          <div className="card-head">
            <h3>Recepção por endpoint</h3>
            <a className="btn ghost sm" href="/api/evidence" download>Baixar evidência (JSON)</a>
          </div>
          <p className="small muted">Cada datagrama é classificado uma vez: recebidos = rejeitados + duplicados + admitidos + descartados antes da fila.</p>
          <table>
            <thead><tr><th>Endpoint</th><th>Recebidos</th><th>Rejeitados</th><th>Duplicados</th><th>Admitidos</th><th>Descartados</th><th>Balanço</th></tr></thead>
            <tbody>
              {st && Object.entries(st.rx).map(([name, ep]) => (
                <tr key={name}>
                  <td className="mono">{name}</td><td>{int(ep.rx)}</td><td>{int(ep.rejeitado)}</td><td>{int(ep.duplicado)}</td>
                  <td>{int(ep.admitido)}</td><td>{int(ep.descartado_antes)}</td>
                  <td>{d ? (d.balanco_rx_fecha[name] ? <><Icon name="ok" /> fecha</> : <><Icon name="erro" /> não fecha</>) : '…'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="card">
          <h3>Filas limitadas</h3>
          <table>
            <thead><tr><th>Fila</th><th>Ocupação</th><th>Máx.</th><th>Admitidos</th><th>Processados</th><th>Descarte (cheia)</th><th>Descarte (idade)</th><th>Recusados</th></tr></thead>
            <tbody>
              {st && Object.entries(st.filas).map(([name, q]) => (
                <tr key={name}>
                  <td className="mono">{name}</td><td>{q.q} / {q.cap}</td><td>{q.max}</td><td>{int(q.admitido)}</td><td>{int(q.processado)}</td>
                  <td>{int(q.descartado_fila)}</td><td>{int(q.descartado_idade)}</td><td>{int(q.recusado)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {d && <div className="small">{Object.values(d.balanco_filas_fecha).every(Boolean) ? <><Icon name="ok" /> balanço de todas as filas fecha</> : <><Icon name="erro" /> balanço de fila não fecha</>}</div>}
        </div>
        <div className="card">
          <h3>Latência local (ACK de aplicação da interface)</h3>
          <p className="small muted">L = t_ack − t_rx no mesmo relógio monotônico do backend; inclui o retorno do ACK (conservador). Não é WCET.</p>
          <table>
            <thead><tr><th>Cliente</th><th>n</th><th>p50</th><th>p95</th><th>p99</th><th>máx.</th><th>Revisões</th><th>Ressinc.</th></tr></thead>
            <tbody>
              {st && Object.entries(st.clientes).map(([cid, c]) => (
                <tr key={cid} className={cid === S.cliente ? 'row-me' : ''}>
                  <td className="mono">{cid}{cid === S.cliente ? ' (esta aba)' : ''}</td><td>{int(c.latencia.n)}</td>
                  <td>{num(c.latencia.p50_ms, 0)} ms</td><td>{num(c.latencia.p95_ms, 0)} ms</td><td>{num(c.latencia.p99_ms, 0)} ms</td>
                  <td>{num(c.latencia.max_ms, 1)} ms</td><td>{int(c.revisoes_confirmadas)} / {int(c.revisoes_enviadas)}</td><td>{c.ressincronizacoes}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="small muted">Meta candidata: p95 ≤ 500 ms no cenário H8. Lacunas de revisão vistas nesta aba: {S.lacunas} · snapshots recebidos: {S.snapshots}</div>
        </div>
        <div className="card">
          <h3>Recursos e saídas</h3>
          {st && d && (
            <dl className="kv">
              <dt>Working set do backend</dt><dd>{d.memoria_mib != null ? `${num(d.memoria_mib, 1)} MiB (meta 512 MiB)` : 'indisponível'}</dd>
              <dt>MUs / pontos retidos</dt><dd>{st.mus} / {int(st.pontos)}</dd>
              <dt>Cache de deduplicação</dt><dd>{int(st.dedup)} de {int(d.limites.dedup_entries)} IDs</dd>
              <dt>Saída M4</dt><dd>{int(st.m4.enviados)} supervisor_state · {int(st.m4.perdidos)} perdidos</dd>
              <dt>Transmissões</dt><dd>{Object.entries(st.tx).map(([r, t]) => `${r}: ${int(t.enviados)} (${int(t.bytes)} B${t.falhas ? `, ${t.falhas} falhas` : ''})`).join(' · ') || '—'}</dd>
              <dt>Comandos pendentes</dt><dd>{st.comandos_pendentes}</dd>
              <dt>Tempo em execução</dt><dd>{num(st.uptime_s, 0)} s</dd>
              {Object.entries(d.sockets).map(([name, s]) => (
                <Fragment key={name}><dt>Socket {name}</dt>
                  <dd className="mono">{s.ok ? <Icon name="ok" /> : (s.opcional ? '–' : <Icon name="erro" />)} {s.bind}{s.rcvbuf_solicitado ? ` · SO_RCVBUF ${int(s.rcvbuf_efetivo)} B (solicitado ${int(s.rcvbuf_solicitado)})` : ''}
                    {s.opcional ? ' · escuta tolerante' : ''}{s.eco_proprio ? ` · ${int(s.eco_proprio)} ecos do próprio M3 ignorados` : ''}{s.erro ? ` · ${s.erro}` : ''}</dd></Fragment>
              ))}
            </dl>
          )}
        </div>
      </div>
      <div className="col">
        <div className="card">
          <h3>Rejeições por código</h3>
          {st && Object.keys(st.rejeicoes).length === 0 ? <p className="muted small">Nenhuma rejeição.</p> : (
            <ul className="chips">
              {st && Object.entries(st.rejeicoes).sort((a, b) => b[1] - a[1]).map(([c, n]) => <li key={c}><span className="mono">{c}</span> {int(n)}</li>)}
            </ul>
          )}
          {d && d.rejeicoes_recentes.length > 0 && (
            <details>
              <summary>Últimas rejeições ({d.rejeicoes_recentes.length})</summary>
              <ul className="plain small feed">
                {[...d.rejeicoes_recentes].reverse().slice(0, 40).map((r, i) => (
                  <li key={i}><span className="mono">{clockMs(r.t)}</span> {r.endpoint} · {r.origem} · <b>{r.codigo}</b> {r.detalhe} ({r.bytes} B)</li>
                ))}
              </ul>
            </details>
          )}
        </div>
        <div className="card">
          <div className="card-head">
            <h3>Diário do serviço</h3>
            <select value={nivel} onChange={(e) => setNivel(e.target.value)}>
              <option value="todos">todos</option><option value="info">info</option><option value="aviso">avisos</option><option value="erro">erros</option>
            </select>
          </div>
          <ul className="plain small diary">
            {diario.map((x, i) => (
              <li key={i} className={`lv-${x.nivel}`}>
                <span className="mono">{clock(x.t)}</span> <Icon name={NIVEL[x.nivel]} /> <b>{x.origem}</b> — {x.texto}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  )
}
