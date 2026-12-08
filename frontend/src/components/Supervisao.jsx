import { useEffect, useMemo, useRef, useState } from 'react'
import { useStore } from '../store.js'
import { postJson } from '../connection.js'
import { ACAO, Badge, COMANDO, FEEDBACK, POSICAO, QUALIDADE_CHAVE, QUALIDADE_MU, age, clockMs, num } from '../format.jsx'
import { Icon } from '../icons.jsx'
import OrigemM6, { origemTexto } from './OrigemM6.jsx'

const COL = 244
const PAD = 28
const ACEITE = { accepted: 'aceito', rejected: 'rejeitado', duplicate: 'repetição', eco: 'eco do estado (TR-06)' }
const BUS_Y = 58
const SW_TOP = 108
const SW_BOT = 165
const BRANCH_Y = 220
const LOAD_Y = 242

// Layout a partir do catálogo: barramento -> chaves -> cargas. Nada é deduzido de nomes ou IPs.
function layout(catalogo) {
  const nodes = new Map((catalogo?.nodes || []).map((n) => [n.id, n]))
  const out = new Map()
  for (const e of catalogo?.edges || []) {
    if (!out.has(e.from)) out.set(e.from, [])
    out.get(e.from).push(e.to)
  }
  const buses = []
  const columns = []
  let left = PAD
  for (const bus of [...nodes.values()].filter((node) => node.kind === 'bus')) {
    const start = left
    for (const child of out.get(bus.id) || []) {
      const node = nodes.get(child)
      if (!node) continue
      const sw = node.kind === 'switch' ? node : null
      const loads = sw ? (out.get(child) || []).map((id) => nodes.get(id)).filter(Boolean) : [node]
      const span = Math.max(loads.length, 1) * COL
      columns.push({
        key: `${bus.id}:${child}`, sw, x: left + span / 2,
        loads: loads.map((load, i) => ({ node: load, x: left + (i + 0.5) * COL })),
      })
      left += span
    }
    const end = Math.max(left, start + COL)
    buses.push({ ...bus, start, end })
    left = end + PAD
  }
  return { buses, columns, width: left }
}

function SwitchSymbol({ x, sw, name, selected, onSelect, pending }) {
  const pos = sw?.posicao || 'unknown'
  const q = sw?.qualidade || 'desconhecido'
  const info = POSICAO[pos]
  const quality = QUALIDADE_CHAVE[q]
  const stale = q !== 'atual'

  return (
    <g className={`sw ${selected ? 'sel' : ''}`} onClick={onSelect} role="button" tabIndex={0}
      onKeyDown={(event) => {
        if (event.key !== 'Enter' && event.key !== ' ') return
        event.preventDefault()
        onSelect()
      }}
      aria-pressed={selected} aria-label={`Chave ${name}, ${info.texto.toLowerCase()}, ${quality.texto.toLowerCase()}`}>
      <title>{sw?.id || name}</title>
      <rect x={x - 43} y={SW_TOP - 16} width={168} height={115} className="sw-hit" />
      <rect x={x - 31} y={SW_TOP - 13} width={62} height={SW_BOT - SW_TOP + 26} className="sw-highlight" />
      <line x1={x} y1={BUS_Y} x2={x} y2={SW_TOP} className="wire" />
      <line x1={x} y1={SW_BOT} x2={pos === 'open' ? x + 19 : x}
        y2={pos === 'open' ? SW_TOP + 17 : SW_TOP}
        className={`contact ${pos === 'unknown' ? 'unknown' : ''}`} strokeDasharray={stale ? '5 4' : undefined} />
      <circle cx={x} cy={SW_TOP} r={4.5} className="term" />
      <circle cx={x} cy={SW_BOT} r={4.5} className="term" />
      <text x={x + 41} y={SW_TOP + 11} className="sw-label">{name}</text>
      <text x={x + 41} y={SW_TOP + 30} className={`sw-state ${info.cls}`}>{info.texto}</text>
      <Icon name={quality.icone} className={stale ? 'svg-ico warn' : 'svg-ico'} x={x + 41} y={SW_TOP + 37.5} size={11} />
      <text x={x + 56} y={SW_TOP + 47} className={`sw-sub ${quality.cls}`}>{quality.texto}</text>
      {pending && <Icon name="aguardando" className="svg-ico warn" x={x + 41} y={SW_TOP + 54.5} size={11} />}
      {pending && <text x={x + 56} y={SW_TOP + 64} className="sw-pend">{ACAO[pending.acao]} pendente</text>}
      {sw?.bloqueada && (
        <text x={x + 41} y={SW_TOP + (pending ? 81 : 64)} className="sw-lock">Bloqueada · TRIP</text>
      )}
    </g>
  )
}

function LoadBox({ x, node, asset, mu, prot }) {
  const half = 87
  const q = mu ? QUALIDADE_MU[mu.qualidade] : null
  return (
    <g>
      <title>{node.id}</title>
      <rect x={x - half} y={LOAD_Y} width={half * 2} height={35} className={`load ${prot === 'trip' ? 'trip' : ''}`} />
      <text x={x - half + 12} y={LOAD_Y + 23} className="load-title">{node.label || node.id}</text>
      {prot === 'trip' && <text x={x + half - 12} y={LOAD_Y + 23} textAnchor="end" className="trip-badge">TRIP</text>}
      {['A', 'B', 'C'].map((channel, i) => (
        <g key={channel}>
          <text x={x - half + 12} y={LOAD_Y + 60 + i * 25} className="phase-label">Fase {channel}</text>
          <text x={x + half - 12} y={LOAD_Y + 60 + i * 25} textAnchor="end" className="phase-value">
            {mu?.ultimo?.[channel] ? `${num(mu.ultimo[channel][1], 2)} A` : '—'}
          </text>
        </g>
      ))}
      <line x1={x - half + 12} x2={x + half - 12} y1={LOAD_Y + 124} y2={LOAD_Y + 124} className="load-rule" />
      {q && <Icon name={q.icone} className={q.cls === 'q-stale' ? 'svg-ico warn' : 'svg-ico'} x={x - half + 12} y={LOAD_Y + 134.5} size={11} />}
      <text x={x - half + (q ? 27 : 12)} y={LOAD_Y + 144} className={`load-sub ${q?.cls || ''}`}>
        {q ? `${q.texto} · ${age(mu.ultima_ms)}` : 'Sem medição'}
      </text>
      {mu && <text x={x - half + 12} y={LOAD_Y + 162} className="load-sub mono">{mu.id}</text>}
      {asset?.position == null && <text x={x - half + 12} y={LOAD_Y + 180} className="load-sub">Sem posição no catálogo</text>}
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

  if (!lay.buses.length) return <div className="empty">Nenhum barramento definido no catálogo.</div>

  return (
    <svg viewBox={`0 0 ${lay.width} ${LOAD_Y + 194}`} className="unifilar"
      style={{ minWidth: Math.round(lay.width * 0.78) }} role="group" aria-label="Diagrama unifilar">
      {lay.buses.map((b) => (
        <g key={b.id}>
          <title>{b.id}</title>
          <line x1={b.start} y1={BUS_Y} x2={b.end} y2={BUS_Y} className="bus" />
          <text x={b.start} y={BUS_Y - 16} className="bus-label">{b.label || b.id}</text>
        </g>
      ))}
      {lay.columns.map(({ key, sw: node, x, loads }) => {
        const sw = S.chaves.get(node?.id)
        const pending = sw?.pendente ? S.comandos.get(sw.pendente) : null
        const sourceY = node ? SW_BOT : BUS_Y
        return (
          <g key={key}>
            {node && <SwitchSymbol x={x} sw={sw} name={node.label || node.id}
              selected={selected === node.id} pending={pending} onSelect={() => onSelect(node.id)} />}
            <line x1={x} y1={sourceY} x2={x} y2={loads.length > 1 ? BRANCH_Y : LOAD_Y} className="wire" />
            {loads.length > 1 && <line x1={loads[0].x} y1={BRANCH_Y} x2={loads.at(-1).x} y2={BRANCH_Y} className="wire" />}
            {loads.map(({ x: loadX, node: load }) => (
              <g key={load.id}>
                {loads.length > 1 && <line x1={loadX} y1={BRANCH_Y} x2={loadX} y2={LOAD_Y} className="wire" />}
                <LoadBox x={loadX} node={load} asset={assets.get(load.id)} mu={muByAsset.get(load.id)}
                  prot={protectionOf(S, muByAsset.get(load.id)?.id)} />
              </g>
            ))}
          </g>
        )
      })}
    </svg>
  )
}

function LastCommand({ command, switchName }) {
  if (!command) {
    return (
      <div className="last-command">
        <h3>Última solicitação</h3>
        <p className="small muted">Nenhuma solicitação para esta chave nesta sessão.</p>
      </div>
    )
  }
  const accepted = ['accepted', 'duplicate', 'eco'].includes(command.aceite)
  const observed = command.status === 'state_observed'
  const steps = [
    { label: 'Enviado', done: command.enviado_ms != null, time: command.enviado_ms },
    { label: command.aceite === 'eco' ? 'Eco do M6 (TR-06)' : 'Aceito', done: accepted, time: accepted ? command.aceite_ms : null },
    { label: 'Estado observado', done: observed, time: observed ? command.estado_ms : null },
  ]

  return (
    <div className="last-command">
      <h3>Última solicitação</h3>
      <div className="command-subject">{command.acao === 'open' ? 'Abrir' : 'Fechar'} {switchName}</div>
      <ol className="command-steps">
        {steps.map(({ label, done, time }) => (
          <li key={label}>
            <span className={done ? 'step-mark done' : 'step-mark'}>{done ? <Icon name="ok" /> : '—'}</span>
            <span>{label}</span>
            {time != null && <time dateTime={new Date(time).toISOString()} className="mono muted">{clockMs(time)}</time>}
          </li>
        ))}
      </ol>
      {(!observed || command.tardio) && (
        <div className="command-result">
          <Badge info={COMANDO[command.status]} />
          {command.tardio && <span className="badge c-warn">Retorno tardio</span>}
          {command.motivo && <p className="small muted">{command.motivo}</p>}
        </div>
      )}
    </div>
  )
}

function CommandPanel({ switchId, onClear }) {
  const S = useStore()
  const [confirm, setConfirm] = useState(null)
  const [busy, setBusy] = useState(false)
  const [submitted, setSubmitted] = useState(null)
  const [error, setError] = useState(null)
  const cancelButton = useRef(null)
  useEffect(() => {
    if (confirm) cancelButton.current?.focus()
  }, [confirm])

  const sw = switchId ? S.chaves.get(switchId) : null
  if (!sw) {
    return (
      <section className="card command-panel" aria-label="Comando de chave">
        <h2>Comando de chave</h2>
        <p className="muted">Selecione uma chave no unifilar para solicitar abertura ou fechamento ao M6.</p>
      </section>
    )
  }
  const command = S.comandos.get(sw.ultimo_comando)
  const latest = submitted && submitted.solicitado_ms > (command?.solicitado_ms ?? -Infinity) ? submitted : command
  const disabled = busy || !!sw.pendente || S.conn !== 'SINCRONIZADA' || !['OPERACIONAL', 'DEGRADADO'].includes(S.servico?.estado)
  const switchName = S.catalogo?.nodes?.find((node) => node.id === sw.id)?.label || sw.id
  const asset = S.catalogo?.assets?.find((item) => item.id === sw.ativo)
  const pos = POSICAO[sw.posicao]
  const muId = S.catalogo?.mus?.find((mu) => mu.asset_id === sw.ativo)?.id
  const tripped = protectionOf(S, muId) === 'trip'

  async function send() {
    if (!confirm || disabled) return
    setBusy(true)
    setError(null)
    try {
      const response = await postJson('/api/commands', { switch_id: sw.id, action: confirm })
      setSubmitted(response)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
      setConfirm(null)
    }
  }

  return (
    <section className="card command-panel" aria-label="Comando de chave">
      <div className="card-head">
        <div>
          <h2>Chave {switchName}</h2>
          <div className="muted small">{asset?.label || sw.ativo}</div>
        </div>
        <button type="button" className="link small" onClick={onClear}>Limpar seleção</button>
      </div>
      <div className="reported-state">
        <div className="small muted">Posição informada pelo M6</div>
        <div className={`pos ${pos.cls}`}><Icon name={pos.icone} /> {pos.texto}</div>
        <div className="report-quality">
          <Badge info={QUALIDADE_CHAVE[sw.qualidade]} />{sw.rx_ms != null && <span className="small muted">{age(sw.rx_ms)}</span>}
        </div>
        <div className="small muted">Retorno {sw.feedback ? FEEDBACK[sw.feedback] : 'ainda indisponível'}</div>
        {S.m6?.chaves?.[sw.id] && <div className="small muted">Origem: {origemTexto(S.m6.chaves[sw.id])}</div>}
      </div>
      {sw.bloqueada && (
        <div className="note bad"><b>Bloqueada por proteção (TRIP)</b><br />
          O M6 deve recusar o fechamento até o fim da falta ou o reset local do atuador.</div>
      )}
      {tripped && (
        <div className="note bad"><b>TRIP da proteção ativo na {muId}</b><br />
          O trip prevalece: o M3 recusa o fechamento até o M2 informar o fim do evento.</div>
      )}
      {!confirm ? (
        <div className="actions switch-actions">
          <button type="button" className="btn" disabled={disabled} onClick={() => setConfirm('open')}>Abrir…</button>
          <button type="button" className="btn" disabled={disabled || tripped} onClick={() => setConfirm('close')}
            title={tripped ? 'TRIP da proteção ativo' : undefined}>Fechar…</button>
        </div>
      ) : (
        <div className="confirm" role="group" aria-label="Confirmar comando">
          <p>Confirmar <b>{ACAO[confirm]}</b> a chave <b>{switchName}</b>?</p>
          {confirm === 'close' && sw.bloqueada && <p className="warn-text small"><Icon name="alerta" /> O M6 deve recusar o fechamento por proteção.</p>}
          <p className="muted small">O M3 envia uma vez e aguarda o retorno do estado do M6.</p>
          <div className="actions">
            <button type="button" className="btn primary" disabled={disabled} onClick={send}>Confirmar {ACAO[confirm]}</button>
            <button type="button" className="btn ghost" ref={cancelButton} disabled={busy} onClick={() => setConfirm(null)}>Cancelar</button>
          </div>
        </div>
      )}
      {error && <div className="note bad" role="alert"><Icon name="erro" /> Não enviado. {error}</div>}
      <LastCommand command={latest} switchName={switchName} />
      <details className="switch-details">
        <summary>Detalhes da chave</summary>
        <dl className="kv">
          <dt>Identificador</dt><dd className="mono">{sw.id}</dd>
          <dt>Ativo</dt><dd className="mono">{sw.ativo}</dd>
          <dt>Nó do M6</dt><dd className="mono">{sw.no || '—'}</dd>
          <dt>Destino</dt><dd className="mono">{sw.rota || 'não configurado'}</dd>
          <dt>Protocolo</dt>
          <dd>{sw.protocolo === 'm6-tr06' ? <>TR-06 (CMD_CHAVE / EST_CHAVE), id <span className="mono">{sw.id_externo}</span></> : 'SCTR-JSON 1.0'}</dd>
          <dt>Bloqueio por proteção</dt><dd>{sw.bloqueada == null ? 'Não informado pelo M6' : sw.bloqueada ? 'Ativo' : 'Liberado'}</dd>
          <dt>Estado correlacionado</dt><dd className="mono">{sw.comando_correlacionado || '—'}</dd>
        </dl>
      </details>
    </section>
  )
}

function CommandHistory() {
  const S = useStore()
  const list = [...S.comandos.values()].reverse().slice(0, 30)
  return (
    <div className="card">
      <h3>Histórico de comandos</h3>
      {list.length === 0 ? <p className="muted">Nenhuma solicitação nesta sessão.</p> : (
        <div className="table-wrap feed">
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
          <ul className="plain small feed">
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

export default function Supervisao({ selected, onSelect }) {
  const S = useStore()
  const switchId = selected === undefined ? S.chaves.keys().next().value : selected
  return (
    <div className="grid-sup">
      <section className="card diagram-card" aria-label="Circuito">
        <div className="panel-bar">
          <h2>Diagrama unifilar</h2>
          {S.catalogo?.revision && <span className="small muted">Catálogo <span className="mono">{S.catalogo.revision}</span></span>}
        </div>
        <div className="diagram-scroll">
          <Unifilar selected={switchId} onSelect={onSelect} />
        </div>
        <div className="diagram-footer small muted">
          <span>Corrente RMS por fase</span>
          <span>Tracejado indica posição sem informação atual</span>
        </div>
      </section>
      <CommandPanel key={`${S.servico?.sessao}:${switchId}`} switchId={switchId} onClear={() => onSelect(null)} />
      <div className="col wide">
        <Unbound />
        <OrigemM6 />
        <CommandHistory />
      </div>
    </div>
  )
}
