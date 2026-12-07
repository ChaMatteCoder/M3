import { serverNow, useStore } from '../store.js'
import { Badge, age, clock, int } from '../format.jsx'

const HIST = {
  eventos: { icone: '⚡', cls: 'c-bad', texto: 'Evento' },
  ativou: { icone: '●', cls: 'c-warn', texto: 'Ativou' },
  desativou: { icone: '○', cls: 'c-ok', texto: 'Desativou' },
  condicao_nova: { icone: '+', cls: 'q-unknown', texto: 'Condição nova' },
  condicao_removida: { icone: '−', cls: 'q-unknown', texto: 'Condição removida' },
  contadores_reduzidos: { icone: '↺', cls: 'c-warn', texto: 'Contadores reduzidos' },
}

// Nome do dispositivo: casa do catálogo quando o IED tem vínculo (idMU → MU → ativo).
function useDevices(S) {
  const assetOf = new Map((S.catalogo?.mus || []).map((m) => [m.id, m.asset_id]))
  const label = new Map((S.catalogo?.assets || []).map((a) => [a.id, a.label]))
  return {
    name: (ied, mu) => (mu ? label.get(assetOf.get(mu)) || mu : `IED ${ied}`),
    sub: (ied, mu) => (mu ? `${mu} · IED ${ied}` : `IED ${ied} · sem vínculo no catálogo`),
  }
}

function Device({ ied, mu, dev }) {
  return (
    <>
      {dev.name(ied, mu)}
      <div className="small muted mono">{dev.sub(ied, mu)}</div>
    </>
  )
}

function Fonte({ f, dev, staleMs }) {
  const stale = serverNow() - f.rx_ms > staleMs
  // Dispositivos: todos que aparecem nas contagens ou como ativos em alguma condição.
  const rows = new Map()
  for (const r of f.por_ied) rows.set(r.ied, { ied: r.ied, mu: r.mu, eventos: r.eventos, ativas: [] })
  for (const c of f.condicoes) {
    for (const a of c.ativos) {
      const row = rows.get(a.ied) || { ied: a.ied, mu: a.mu, eventos: 0, ativas: [] }
      row.ativas.push(c)
      rows.set(a.ied, row)
    }
  }
  const devices = [...rows.values()].sort((a, b) => a.ied - b.ied)
  return (
    <div className="card">
      <div className="card-head">
        <h3>Relatório do M4 <span className="mono muted small">{f.origem}</span></h3>
        <Badge info={stale ? { icone: '⌛', cls: 'q-stale', texto: 'Desatualizado' } : { icone: '✓', cls: 'q-good', texto: 'Atual' }} />
      </div>
      <p className="small muted">
        seq {int(f.seq)} · recebido {age(f.rx_ms)} · {int(f.recebidos)} relatório(s) desde {clock(f.primeiro_ms)}
        {f.lacunas > 0 && ` · ${int(f.lacunas)} perdido(s)`}
        {f.reinicios > 0 && ` · ${f.reinicios} reinício(s) do M4`}
      </p>
      <div className="m4-total">
        <span className="big-num">{int(f.total)}</span>
        <span className="muted">evento(s) acumulado(s) pelo M4</span>
      </div>

      <h3 className="mt">Por dispositivo</h3>
      {devices.length === 0 ? <p className="muted small">Nenhum evento por dispositivo.</p> : (
        <table>
          <thead><tr><th>Dispositivo</th><th>Eventos</th><th>Condição ativa agora</th></tr></thead>
          <tbody>
            {devices.map((r) => (
              <tr key={r.ied} className={r.ativas.length ? 'row-trip' : ''}>
                <td><Device ied={r.ied} mu={r.mu} dev={dev} /></td>
                <td className="mono">{int(r.eventos)}</td>
                <td>{r.ativas.length === 0 ? <span className="muted">—</span>
                  : r.ativas.map((c) => <span key={c.id} className="badge c-warn">● {c.id}: {c.expressao}</span>)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <h3 className="mt">Por condição</h3>
      {f.condicoes.length === 0 ? <p className="muted small">O M4 não informou condições.</p> : (
        <table>
          <thead><tr><th>#</th><th>Expressão</th><th>Total</th><th>Por dispositivo</th><th>Ativa agora</th></tr></thead>
          <tbody>
            {f.condicoes.map((c) => (
              <tr key={c.id} className={c.ativos.length ? 'row-trip' : ''}>
                <td className="mono">{c.id}</td>
                <td className="mono">{c.expressao}</td>
                <td className="mono">{int(c.total)}</td>
                <td>{c.por_ied.length === 0 ? <span className="muted">—</span> : (
                  <ul className="chips">
                    {c.por_ied.map((r) => <li key={r.ied} title={dev.sub(r.ied, r.mu)}>{dev.name(r.ied, r.mu)}: {int(r.eventos)}</li>)}
                  </ul>
                )}</td>
                <td>{c.ativos.length === 0 ? <span className="muted">não</span>
                  : c.ativos.map((a) => <span key={a.ied} className="badge c-warn" title={dev.sub(a.ied, a.mu)}>● {dev.name(a.ied, a.mu)}</span>)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}

function describe(e, dev) {
  const cond = e.condicao != null ? `condição ${e.condicao} (${e.expressao})` : ''
  switch (e.tipo) {
    case 'eventos':
      return <>+{int(e.novos)} evento(s) na <b>{dev.name(e.ied, e.mu)}</b> · {cond} · {int(e.total)} no total</>
    case 'ativou':
      return <>{cond} ativa na <b>{dev.name(e.ied, e.mu)}</b></>
    case 'desativou':
      return <>{cond} deixou de estar ativa na <b>{dev.name(e.ied, e.mu)}</b></>
    case 'condicao_nova':
      return <>{cond} passou a constar no relatório ({int(e.total)} evento(s))</>
    case 'condicao_removida':
      return <>{cond} saiu do relatório</>
    case 'contadores_reduzidos':
      return <>total caiu de {int(e.antes)} para {int(e.depois)} (contadores zerados no M4?)</>
    default:
      return e.tipo
  }
}

export default function EventosM4() {
  const S = useStore()
  const dev = useDevices(S)
  const fontes = [...S.m4.fontes.values()]
  const staleMs = Math.max(S.limites.desatualizado_ms || 2000, 2000)
  return (
    <div className="grid-two">
      <div>
        {fontes.length === 0 ? (
          <div className="card">
            <h3>Nenhum relatório do M4 recebido</h3>
            <p className="small muted">O M4 envia o relatório por UDP para a porta 5003 do M3, a cada ~500 ms, no formato
              {' '}<span className="mono">{'{"origem":"M4","seq":…,"total_eventos":…,"por_ied":{…},"condicoes":[…]}'}</span>.</p>
          </div>
        ) : fontes.map((f) => <Fonte key={f.host} f={f} dev={dev} staleMs={staleMs} />)}
        <p className="small muted mt">As contagens são do M4, que avalia as condições. O M3 só mostra o último relatório e registra
          o que mudou de um relatório para o seguinte.</p>
      </div>
      <div className="card">
        <h3>Mudanças observadas</h3>
        {S.m4.historico.length === 0 ? <p className="muted small">Nenhuma mudança desde que o M3 começou a receber.</p> : (
          <ul className="plain small">
            {[...S.m4.historico].reverse().slice(0, 80).map((e) => (
              <li key={e.n}>
                <span className="mono">{clock(e.t)}</span> <Badge info={HIST[e.tipo]} /> {describe(e, dev)}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}
