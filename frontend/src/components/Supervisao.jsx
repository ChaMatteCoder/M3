import { useMemo, useState } from 'react'
import { useStore } from '../store.js'
import { postJson } from '../connection.js'
import { ACAO, Badge, COMANDO, FEEDBACK, POSICAO, QUALIDADE_CHAVE, QUALIDADE_MU, age, clockMs, num } from '../format.jsx'

const COL = 230
const ACEITE = { accepted: 'aceito', rejected: 'rejeitado', duplicate: 'repetição', eco: 'eco do estado (TR-06)' }
const BUS_Y = 50
const SW_TOP = 95
const SW_BOT = 175
const LOAD_Y = 225

// Layout a partir do catálogo: barramento -> chaves -> cargas. Nada é deduzido de nomes ou IPs.
function layout(catalogo) {
  const nodes = new Map((catalogo?.nodes || []).map((n) => [n.id, n]))
  const out = new Map()
  for (const e of catalogo?.edges || []) {
    if (!out.has(e.from)) out.set(e.from, [])
    out.get(e.from).push(e.to)
  }
  const buses = [...nodes.values()].filter((n) => n.kind === 'bus')
  const columns = []
  const placed = new Set()
  for (const bus of buses) {
    placed.add(bus.id)
    for (const child of out.get(bus.id) || []) {
      const node = nodes.get(child)
      if (!node) continue
      const loads = (out.get(child) || []).map((id) => nodes.get(id)).filter(Boolean)
      columns.push({ bus: bus.id, sw: node.kind === 'switch' ? node : null, loads: node.kind === 'switch' ? loads : [node] })
      placed.add(child)
      loads.forEach((l) => placed.add(l.id))
    }
  }
  const orphans = [...nodes.values()].filter((n) => !placed.has(n.id))
  return { buses, columns, orphans }
}

function SwitchSymbol({ x, sw, selected, onSelect, pending }) {
  const pos = sw?.posicao || 'unknown'
  const q = sw?.qualidade || 'desconhecido'
  const info = POSICAO[pos]
  const color = pos === 'closed' ? 'var(--closed)' : pos === 'open' ? 'var(--open)' : 'var(--unknown)'
  const dash = q !== 'atual' ? '5 4' : undefined
  return (
    <g className={`sw ${selected ? 'sel' : ''}`} onClick={onSelect} role="button" tabIndex={0}
      onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && onSelect()}
      aria-label={`Chave ${sw?.id}: ${info.texto}`}>
      <rect x={x - 60} y={SW_TOP - 18} width={120} height={SW_BOT - SW_TOP + 36} rx={8} className="sw-hit" />
      <line x1={x} y1={BUS_Y} x2={x} y2={SW_TOP} className="wire" />
      <circle cx={x} cy={SW_TOP} r={4} className="term" />
      <circle cx={x} cy={SW_BOT} r={4} className="term" />
      {pos === 'closed' && <line x1={x} y1={SW_BOT} x2={x} y2={SW_TOP} stroke={color} strokeWidth={5} strokeDasharray={dash} />}
      {pos === 'open' && <line x1={x} y1={SW_BOT} x2={x - 34} y2={SW_TOP + 12} stroke={color} strokeWidth={5} strokeDasharray={dash} />}
      {pos === 'unknown' && (
        <>
          <line x1={x} y1={SW_BOT} x2={x} y2={SW_TOP} stroke={color} strokeWidth={3} strokeDasharray="3 5" />
          <text x={x + 12} y={(SW_TOP + SW_BOT) / 2 + 6} className="sw-q">?</text>
        </>
      )}
      <text x={x + 14} y={SW_TOP + 16} className="sw-label">{sw?.rotulo || sw?.id}</text>
      <text x={x + 14} y={SW_TOP + 34} className={`sw-state ${info.cls}`}>{info.texto}</text>
      <text x={x + 14} y={SW_TOP + 50} className="sw-sub">{QUALIDADE_CHAVE[q].icone} {QUALIDADE_CHAVE[q].texto}</text>
      {pending && (
        <text x={x + 14} y={SW_TOP + 66} className="sw-pend">⏳ {ACAO[pending.acao]} {COMANDO[pending.status]?.texto.split(' —')[0]}</text>
      )}
      {sw?.bloqueada && (
        <text x={x + 14} y={SW_TOP + (pending ? 82 : 66)} className="sw-lock">🔒 BLOQUEADA (TRIP)</text>
      )}
      <line x1={x} y1={SW_BOT} x2={x} y2={LOAD_Y} className="wire" />
    </g>
  )
}

function LoadBox({ x, node, asset, mu, prot }) {
  const w = 200
  const phases = mu ? Object.entries(mu.ultimo || {}).sort() : []
  const q = mu ? QUALIDADE_MU[mu.qualidade] : null
  const lines = []
  if (!mu) lines.push(['muted', 'sem dado de MU'])
  else {
    lines.push(['mono', `MU ${mu.id}`])
    for (const [ch, [, v]] of phases) lines.push(['val', `Fase ${ch}: ${num(v, 2)} A RMS`])
    lines.push([q.cls, `${q.icone} ${q.texto} · ${age(mu.ultima_ms)}`])
  }
  const h = 46 + lines.length * 17
  return (
    <g>
      <rect x={x - w / 2} y={LOAD_Y} width={w} height={h} rx={8} className={`load ${prot === 'trip' ? 'trip' : ''}`} />
      <text x={x - w / 2 + 10} y={LOAD_Y + 20} className="load-title">{node.label || node.id}</text>
      <text x={x - w / 2 + 10} y={LOAD_Y + 36} className="load-sub">{node.id}</text>
      {prot === 'trip' && <text x={x + w / 2 - 10} y={LOAD_Y + 20} textAnchor="end" className="trip-badge">⚡ TRIP</text>}
      {lines.map(([cls, text], i) => (
        <text key={i} x={x - w / 2 + 10} y={LOAD_Y + 56 + i * 17} className={`load-line ${cls}`}>{text}</text>
      ))}
      {asset?.position == null && <text x={x - w / 2 + 10} y={LOAD_Y + h - 6} className="load-sub">sem posição no catálogo</text>}
    </g>
  )
}

function protectionOf(S, muId) {
  if (!muId) return null
  const states = [...S.protecoes.values()].filter((p) => p.mu === muId).map((p) => p.estado)
  if (states.includes('trip')) return 'trip'
  return states.length ? 'normal' : null
}

function Unifilar({ selected, onSelect }) {
  const S = useStore()
  const cat = S.catalogo
  const lay = useMemo(() => layout(cat), [cat])
  const assets = new Map((cat?.assets || []).map((a) => [a.id, a]))
  const muByAsset = new Map()
  for (const mu of S.mus.values()) if (mu.ativo) muByAsset.set(mu.ativo, mu)
  const swByNode = new Map([...S.chaves.values()].map((s) => [s.id, s]))
  const width = Math.max(1, lay.columns.length) * COL + 40
  const height = LOAD_Y + 46 + 5 * 17 + 20
  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="unifilar" role="img" aria-label="Diagrama unifilar do circuito de demonstração">
      {lay.buses.map((b) => (
        <g key={b.id}>
          <line x1={20} y1={BUS_Y} x2={width - 20} y2={BUS_Y} className="bus" />
          <text x={24} y={BUS_Y - 12} className="bus-label">{b.label || b.id} ({b.id})</text>
        </g>
      ))}
      {lay.columns.map((col, i) => {
        const x = 20 + COL / 2 + i * COL
        const sw = col.sw ? { ...swByNode.get(col.sw.id), rotulo: col.sw.label, id: col.sw.id } : null
        const pending = sw?.pendente ? S.comandos.get(sw.pendente) : null
        return (
          <g key={i}>
            {col.sw ? (
              <SwitchSymbol x={x} sw={sw} selected={selected === col.sw.id} pending={pending}
                onSelect={() => onSelect(col.sw.id)} />
            ) : (
              <line x1={x} y1={BUS_Y} x2={x} y2={LOAD_Y} className="wire" />
            )}
            {col.loads.map((node) => (
              <LoadBox key={node.id} x={x} node={node} asset={assets.get(node.id)} mu={muByAsset.get(node.id)}
                prot={protectionOf(S, muByAsset.get(node.id)?.id)} />
            ))}
          </g>
        )
      })}
    </svg>
  )
}

function CommandPanel({ switchId, onClear }) {
  const S = useStore()
  const [confirm, setConfirm] = useState(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState(null)
  const sw = switchId ? S.chaves.get(switchId) : null
  if (!sw) {
    return (
      <div className="card">
        <h3>Comando de chave</h3>
        <p className="muted">Selecione uma chave no unifilar para solicitar abertura ou fechamento ao M6.</p>
      </div>
    )
  }
  // A confirmação fica presa à chave em que foi aberta: trocar a seleção a cancela.
  const conf = confirm && confirm.sw === sw.id ? confirm : null
  const pending = sw.pendente ? S.comandos.get(sw.pendente) : null
  const disabled = busy || !!pending || S.conn !== 'SINCRONIZADA' || !['OPERACIONAL', 'DEGRADADO'].includes(S.servico?.estado)
  const node = S.catalogo?.nodes?.find((n) => n.id === sw.id)
  const pos = POSICAO[sw.posicao]

  async function send() {
    setBusy(true)
    setMsg(null)
    try {
      const r = await postJson('/api/commands', { switch_id: conf.sw, action: conf.action })
      setMsg({ ok: true, text: `${r.id}: ${ACAO[r.acao]} ${r.chave} transmitido a ${r.destino}. Aguardando retorno do M6.` })
    } catch (e) {
      setMsg({ ok: false, text: `Não enviado: ${e.message}` })
    } finally {
      setBusy(false)
      setConfirm(null)
    }
  }

  return (
    <div className="card">
      <div className="card-head">
        <h3>Chave {node?.label || ''} <span className="mono">{sw.id}</span></h3>
        <button className="link" onClick={onClear}>limpar seleção</button>
      </div>
      <dl className="kv">
        <dt>Posição informada pelo M6</dt>
        <dd><span className={`pos ${pos.cls}`}>{pos.icone} {pos.texto}</span></dd>
        <dt>Qualidade</dt>
        <dd><Badge info={QUALIDADE_CHAVE[sw.qualidade]} /> {sw.rx_ms ? `último relato ${age(sw.rx_ms)}` : ''}</dd>
        <dt>Origem do feedback</dt>
        <dd>{sw.feedback ? FEEDBACK[sw.feedback] : '—'} {sw.no ? <span className="muted">({sw.no})</span> : null}</dd>
        <dt>Ativo</dt>
        <dd className="mono">{sw.ativo}</dd>
        <dt>Destino configurado</dt>
        <dd className="mono">{sw.rota || 'não configurado'}</dd>
        <dt>Protocolo do M6</dt>
        <dd>{sw.protocolo === 'm6-tr06' ? <>TR-06 (CMD_CHAVE / EST_CHAVE), id <span className="mono">{sw.id_externo}</span></> : 'SCTR-JSON 1.0'}</dd>
        <dt>Bloqueio por proteção</dt>
        <dd>{sw.bloqueada == null ? <span className="muted">não informado pelo M6</span>
          : sw.bloqueada ? <span className="badge c-bad">🔒 bloqueada (TRIP ativo)</span> : 'não'}</dd>
        <dt>Correlação do estado</dt>
        <dd className="mono">{sw.comando_correlacionado || 'sem comando correlacionado'}</dd>
      </dl>
      {sw.bloqueada && (
        <div className="note bad">🔒 O M6 informa bloqueio por proteção: um FECHAR deve ser recusado pelo atuador.
          A liberação vem do fim da falta (TRIP FIM do M2) ou do reset local no próprio M6; o M3 não desbloqueia.</div>
      )}
      {pending && (
        <div className="note pending">⏳ Solicitação em andamento: <b>{pending.id}</b> — {ACAO[pending.acao]} · {COMANDO[pending.status].texto}.
          Nova solicitação para esta chave fica bloqueada até a conclusão ou o fim do prazo local.</div>
      )}
      {!conf ? (
        <div className="actions">
          <button className="btn danger" disabled={disabled} onClick={() => setConfirm({ sw: sw.id, action: 'open' })}>Abrir…</button>
          <button className="btn" disabled={disabled} onClick={() => setConfirm({ sw: sw.id, action: 'close' })}>Fechar…</button>
        </div>
      ) : (
        <div className="confirm" role="alertdialog" aria-label="Confirmar comando">
          <p>Confirmar <b>{ACAO[conf.action]}</b> a chave <b>{node?.label}</b> <span className="mono">{conf.sw}</span>?</p>
          {conf.action === 'close' && sw.bloqueada && <p className="warn-text small">⚠ Chave bloqueada por proteção: o M6 deve recusar este fechamento.</p>}
          <p className="muted small">Uma única transmissão, sem reenvio automático. O resultado só será dado como
            confirmado com retorno de estado correlacionado do M6.</p>
          <div className="actions">
            <button className="btn primary" disabled={busy} onClick={send}>Confirmar {ACAO[conf.action]}</button>
            <button className="btn ghost" disabled={busy} onClick={() => setConfirm(null)}>Cancelar</button>
          </div>
        </div>
      )}
      {msg && <div className={`note ${msg.ok ? 'ok' : 'bad'}`}>{msg.ok ? '✓' : '✕'} {msg.text}</div>}
    </div>
  )
}

function CommandHistory() {
  const S = useStore()
  const list = [...S.comandos.values()].reverse().slice(0, 30)
  return (
    <div className="card">
      <h3>Solicitações de atuação</h3>
      {list.length === 0 ? <p className="muted">Nenhuma solicitação nesta sessão.</p> : (
        <div className="table-wrap">
          <table>
            <thead><tr><th>ID</th><th>Chave</th><th>Ação</th><th>Andamento</th><th>Aceite</th><th>Estado</th><th>Observações</th></tr></thead>
            <tbody>
              {list.map((c) => (
                <tr key={c.id}>
                  <td className="mono">{c.id.split('-').slice(-1)[0]}<div className="muted small">{clockMs(c.solicitado_ms)}</div></td>
                  <td className="mono">{c.chave}</td>
                  <td>{ACAO[c.acao]}</td>
                  <td><Badge info={COMANDO[c.status]} />{c.tardio && <span className="badge c-warn">tardio</span>}
                    {c.motivo && <div className="small muted">{c.motivo}</div>}</td>
                  <td>{c.aceite ? `${ACEITE[c.aceite] || c.aceite} · ${num(c.lat_aceite_ms, 0)} ms` : '—'}</td>
                  <td>{c.posicao_observada ? `${POSICAO[c.posicao_observada].texto}${c.lat_estado_ms != null ? ` · ${num(c.lat_estado_ms, 0)} ms` : ''}` : '—'}</td>
                  <td className="small">{c.notas.slice(-2).join(' ')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {S.bloqueados.length > 0 && (
        <details>
          <summary>Solicitações bloqueadas antes do envio ({S.bloqueados.length})</summary>
          <ul className="plain small">
            {[...S.bloqueados].reverse().map((b, i) => (
              <li key={i}>{clockMs(b.t)} · {b.chave} · {ACAO[b.acao] || b.acao}: {b.mensagem}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  )
}

function Unbound() {
  const S = useStore()
  const list = [...S.mus.values()].filter((m) => !m.ativo)
  if (!list.length) return null
  return (
    <div className="card">
      <h3>MUs sem vínculo no catálogo</h3>
      <p className="muted small">Descobertas por mensagem válida; aparecem nos gráficos, mas a posição no circuito e no mapa fica pendente até vínculo explícito.</p>
      <ul className="plain">
        {list.map((m) => (
          <li key={m.id}><span className="mono">{m.id}</span> · {m.perfil} · origem {m.origem} · {age(m.ultima_ms)}</li>
        ))}
      </ul>
    </div>
  )
}

export default function Supervisao() {
  const S = useStore()
  const [selected, setSelected] = useState(null)
  return (
    <div className="grid-sup">
      <section className="card wide">
        <div className="card-head">
          <h3>Unifilar — circuito de demonstração <span className="muted small">(catálogo {S.catalogo?.revision})</span></h3>
          <div className="legend small">
            <span className="pos pos-closed">● FECHADA</span><span className="pos pos-open">○ ABERTA</span>
            <span className="pos pos-unknown">? DESCONHECIDA</span><span>tracejado = sem informação atual</span>
          </div>
        </div>
        <Unifilar selected={selected} onSelect={setSelected} />
        <p className="muted small">Topologia de demonstração do supervisório; não é projeto de instalação elétrica. Posição
          mostrada = último estado informado pelo M6; clique, trip e silêncio não alteram a posição.</p>
      </section>
      <div className="col">
        <CommandPanel switchId={selected} onClear={() => setSelected(null)} />
        <Unbound />
      </div>
      <div className="wide"><CommandHistory /></div>
    </div>
  )
}
