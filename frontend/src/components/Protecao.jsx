import { useState } from 'react'
import { useStore } from '../store.js'
import { postJson } from '../connection.js'
import { Badge, PARAM_STATUS, age, clock, clockMs, num } from '../format.jsx'
import { Icon } from '../icons.jsx'

function ParameterForm() {
  const S = useStore()
  const opts = S.opcoesParametros
  const [mu, setMu] = useState('')
  const [param, setParam] = useState('')
  const [valor, setValor] = useState('')
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)
  if (!opts) return null
  const spec = opts.parametros.find((p) => p.nome === param)
  const value = valor === '' ? NaN : Number(valor.replace(',', '.'))
  const pendingPair = [...S.parametros.values()].some((r) => r.mu === mu && r.parametro === param && r.status === 'enviado')
  // Último valor que o M2 informou como aplicado (reconhecimento=true), por MU e parâmetro.
  const inForce = new Map()
  for (const r of [...S.parametros.values()].sort((a, b) => a.solicitado_ms - b.solicitado_ms)) {
    if (r.valor_resposta != null) inForce.set(`${r.mu}|${r.parametro}`, r.valor_resposta)
  }
  let ruleProblem = null
  for (const rule of opts.regras || []) {
    const lo = inForce.get(`${mu}|${rule.menor}`)
    const hi = inForce.get(`${mu}|${rule.maior}`)
    if (param === rule.maior && lo != null && value <= lo) ruleProblem = `${rule.maior} precisa ser maior que ${rule.menor} em vigor (${num(lo, 2)}).`
    if (param === rule.menor && hi != null && value >= hi) ruleProblem = `${rule.menor} precisa ser menor que ${rule.maior} em vigor (${num(hi, 2)}).`
  }
  let problem = null
  if (!mu || !param) problem = 'Selecione MU e parâmetro.'
  else if (!spec?.disponivel) problem = spec?.situacao
  else if (!Number.isFinite(value)) problem = spec?.opcoes ? 'Escolha o tipo de curva.' : 'Informe um número finito.'
  else if ((spec.min != null && value < spec.min) || (spec.max != null && value > spec.max)) problem = `Fora da faixa configurada [${num(spec.min, 2)}; ${num(spec.max, 2)}] ${spec.unidade}.`
  else if (ruleProblem) problem = ruleProblem
  else if (pendingPair) problem = 'Já existe solicitação pendente para este par MU/parâmetro.'

  async function submit(e) {
    e.preventDefault()
    if (problem) return
    setBusy(true)
    setMsg(null)
    try {
      const r = await postJson('/api/parameters', { mu_id: mu, parametro: param, valor: value })
      setMsg({ ok: true, text: `${r.id}: ${r.parametro} = ${num(r.valor, 3)} enviado ao M2 (idMU ${r.id_mu}) por ${r.destino}.` })
    } catch (err) {
      setMsg({ ok: false, text: `Não enviado: ${err.message}` })
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="card" onSubmit={submit}>
      <h3>Parametrização de proteção no M2 <span className="muted small">(recurso 100/11)</span></h3>
      <p className="small muted">A solicitação não executa proteção no M3 e não altera posição de chave. Uma transmissão por pedido,
        sem reenvio; o reconhecimento do M2 não comprova, sozinho, aplicação persistente.</p>
      <div className="form-row">
        <label>MU
          <select value={mu} onChange={(e) => setMu(e.target.value)}>
            <option value="">—</option>
            {opts.mus.map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
        </label>
        <label>Parâmetro
          <select value={param} onChange={(e) => { setParam(e.target.value); setValor('') }}>
            <option value="">—</option>
            {opts.parametros.map((p) => (
              <option key={p.nome} value={p.nome} disabled={!p.disponivel}>{p.rotulo} ({p.nome}){p.disponivel ? '' : ' — indisponível'}</option>
            ))}
          </select>
        </label>
        <label>Valor {spec?.unidade ? `(${spec.unidade})` : ''}
          {spec?.opcoes ? (
            <select value={valor} onChange={(e) => setValor(e.target.value)}>
              <option value="">—</option>
              {spec.opcoes.map((o) => <option key={o.valor} value={String(o.valor)}>{o.valor} · {o.rotulo}</option>)}
            </select>
          ) : (
            <input inputMode="decimal" value={valor} onChange={(e) => setValor(e.target.value)} placeholder={spec ? `${spec.min} a ${spec.max}` : ''} />
          )}
        </label>
        <button className="btn primary" disabled={busy || !!problem}>Enviar solicitação</button>
      </div>
      {spec && !spec.opcoes && <div className="small muted">Faixa: {num(spec.min, 2)} a {num(spec.max, 2)} {spec.unidade} · {spec.situacao}</div>}
      {spec?.opcoes && <div className="small muted">Código inteiro da curva IEC · {spec.situacao}</div>}
      {(opts.regras || []).map((r) => (
        <div key={r.maior} className="small muted">Regra do M2: {r.maior} &gt; {r.menor}, conferida com o valor em vigor na MU.
          Para subir os dois, mande primeiro o {r.maior}; para descer, primeiro o {r.menor}. Pedido recusado fica sem resposta.</div>
      ))}
      {problem && (mu || param || valor) && <div className="small warn-text"><Icon name="alerta" /> {problem}</div>}
      {msg && <div className={`note ${msg.ok ? 'ok' : 'bad'}`}>{msg.ok ? <Icon name="ok" /> : <Icon name="erro" />} {msg.text}</div>}
      <div className="table-wrap">
        <table>
          <thead><tr><th>ID</th><th>MU</th><th>Parâmetro</th><th>Valor</th><th>Situação</th><th>Retorno</th><th>Notas</th></tr></thead>
          <tbody>
            {[...S.parametros.values()].reverse().slice(0, 20).map((r) => (
              <tr key={r.id}>
                <td className="mono">{r.id}<div className="small muted">{clockMs(r.solicitado_ms)}</div></td>
                <td className="mono">{r.mu} <span className="muted">(idMU {r.id_mu})</span></td>
                <td>{r.parametro}</td>
                <td>{num(r.valor, 3)}</td>
                <td><Badge info={PARAM_STATUS[r.status]} />{r.tardio && <span className="badge c-warn">tardio</span>}</td>
                <td>{r.valor_resposta != null ? `${num(r.valor_resposta, 3)} · ${num(r.lat_ms, 0)} ms` : '—'}</td>
                <td className="small">{r.notas.slice(-1)[0]}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </form>
  )
}

export default function Protecao() {
  const S = useStore()
  const prots = [...S.protecoes.values()].sort((a, b) => a.mu.localeCompare(b.mu))
  const alarms = [...S.alarmesM2.values()].sort((a, b) => (b.ativo - a.ativo) || a.mu.localeCompare(b.mu))
  return (
    <div className="grid-two">
      <div className="card">
        <h3>Avisos de proteção (M2)</h3>
        <p className="small muted">Condição informada pelo M2. Trip não comprova abertura da chave; ausência de mensagem não significa normalização.
          A posição vem somente do M6.</p>
        {prots.length === 0 ? <p className="muted">Nenhum aviso recebido.</p> : (
          <table>
            <thead><tr><th>MU</th><th>Proteção</th><th>Função</th><th>Estado</th><th>Recebido</th></tr></thead>
            <tbody>
              {prots.map((p) => (
                <tr key={`${p.mu}|${p.protecao}`} className={p.estado === 'trip' ? 'row-trip' : ''}>
                  <td className="mono">{p.mu}</td>
                  <td className="mono">{p.protecao === 'm2-uri' ? '200/3' : p.protecao}
                    {p.evento && <div className="small muted">{p.evento}</div>}</td>
                  <td>{p.funcao ? `ANSI ${p.funcao}` : '—'}</td>
                  <td>{p.estado === 'trip' ? <span className="badge c-bad"><Icon name="evento" /> TRIP</span>
                    : p.estado === 'normal' ? <span className="badge c-ok"><Icon name="ok" /> normal</span> : <span className="badge q-unknown"><Icon name="desconhecido" /> desconhecido</span>}
                    {p.repeticoes > 0 && <span className="small muted"> repetido {p.repeticoes}×</span>}</td>
                  <td>{age(p.rx_ms)}<div className="small muted">mudou {clock(p.mudou_ms)}</div></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <h3 className="mt">Alarmes do M2 (200/4)</h3>
        {alarms.length === 0 ? <p className="muted small">Nenhum alarme recebido.</p> : (
          <table>
            <thead><tr><th>MU</th><th>Código</th><th>Situação</th><th>Aberto</th></tr></thead>
            <tbody>
              {alarms.map((a) => (
                <tr key={`${a.mu}|${a.codigo}`} className={a.ativo ? 'row-trip' : ''}>
                  <td className="mono">{a.mu}</td>
                  <td>{a.codigo}<div className="small muted">{a.estado_sistema}</div></td>
                  <td>{a.ativo ? <span className="badge c-bad"><Icon name="ponto" /> ativo</span>
                    : <span className="badge c-ok"><Icon name="ok" /> encerrado</span>}
                    {!a.ativo && <div className="small muted">por {a.encerrado_por} às {clock(a.encerrado_ms)}</div>}
                    {a.ocorrencias > 1 && <div className="small muted">{a.ocorrencias} ocorrências</div>}</td>
                  <td>{clock(a.aberto_ms)}<div className="small muted">{a.descricao}</div></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <h3 className="mt">Recursos M2 por URI (200/3 eventos, 200/4 diagnósticos)</h3>
        {S.m2.length === 0 ? <p className="muted small">Nenhum recurso 200/3 ou 200/4 recebido.</p> : (
          <ul className="plain small feed">
            {[...S.m2].reverse().slice(0, 40).map((e, i) => (
              <li key={i}>
                <span className="mono">{clock(e.rx_ms)}</span> · <b>{e.uri}</b> · idMU {e.id_mu}{e.mu ? ` (${e.mu})` : ' (sem vínculo)'} ·{' '}
                {e.classe === 'evento'
                  ? <>evento <b>{e.tipo_evento}</b>{e.estado_mapeado ? ` → ${e.estado_mapeado}${e.funcao ? ` (ANSI ${e.funcao})` : ''}`
                    : e.encerra_alarmes?.length ? ` → encerra ${e.encerra_alarmes.join(', ')}` : ' (rótulo sem mapeamento de estado no perfil)'}</>
                  : <>diagnóstico <b>{e.codigo_erro}</b> · estado do sistema {e.estado_sistema}</>}
                <div className="muted">{e.descricao}</div>
              </li>
            ))}
          </ul>
        )}
      </div>
      <ParameterForm />
    </div>
  )
}
