import { useState } from 'react'
import { useStore } from '../store.js'
import { postJson } from '../connection.js'
import { Icon } from '../icons.jsx'

const PROTOCOLO = { 'sctr-json': 'SCTR-JSON', 'm6-tr06': 'TR-06' }
const IPV4 = /^(25[0-5]|2[0-4]\d|1?\d?\d)(\.(25[0-5]|2[0-4]\d|1?\d?\d)){3}$/
const ID_EXTERNO = /^[A-Za-z0-9_.:-]{1,32}$/

function partidaTexto(partida) {
  return partida?.local ? 'Simulador neste PC' : 'Configuração de partida'
}

// Texto curto da origem atual de uma chave, para o painel de comando.
export function origemTexto(c) {
  if (!c) return null
  if (c.origem === 'externo') return `M6 externo ${c.destino} · TR-06 ${c.id_externo}`
  const proto = PROTOCOLO[c.protocolo] || c.protocolo
  return `${partidaTexto(c.partida)} · ${c.destino || 'sem destino'} · ${proto}${c.id_externo ? ` ${c.id_externo}` : ''}`
}

function fromServer(m6, ids) {
  return {
    host: m6.externo.host || '',
    porta: String(m6.externo.porta ?? 5006),
    filtrar: !!m6.externo.filtrar_origem,
    linhas: Object.fromEntries(ids.map((sid, i) => {
      const c = m6.chaves[sid]
      const id = c.origem === 'externo' ? c.id_externo : (c.partida.id_externo || `CH-${String(i + 1).padStart(2, '0')}`)
      return [sid, { externo: c.origem === 'externo', id }]
    })),
  }
}

function problemaDe(form, externas) {
  if (!externas.length) return null
  if (!IPV4.test(form.host.trim()) || form.host.trim() === '0.0.0.0') return 'Informe o IPv4 do M6 externo (ex.: 10.132.160.50).'
  const porta = Number(form.porta)
  if (!Number.isInteger(porta) || porta < 1 || porta > 65535) return 'Porta deve ser um inteiro de 1 a 65535 (padrão 5006).'
  const vistos = new Set()
  for (const sid of externas) {
    const id = form.linhas[sid].id.trim()
    if (!ID_EXTERNO.test(id)) return `idChave inválido para ${sid}: use letras, números, "-", "_", "." ou ":" (ex.: CH-01).`
    if (vistos.has(id)) return `idChave ${id} repetido: cada atuador TR-06 precisa de um idChave próprio.`
    vistos.add(id)
  }
  return null
}

export default function OrigemM6() {
  const S = useStore()
  const [draft, setDraft] = useState(null)
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [done, setDone] = useState(null)
  const m6 = S.m6
  if (!m6) return null

  const ids = Object.keys(m6.chaves)
  const nome = (sid) => S.catalogo?.nodes?.find((node) => node.id === sid)?.label || sid
  const server = fromServer(m6, ids)
  const form = draft || server
  const externas = ids.filter((sid) => form.linhas[sid].externo)
  const externasAgora = ids.filter((sid) => m6.chaves[sid].origem === 'externo')
  const destinoMudou = form.host.trim() !== server.host || form.porta.trim() !== server.porta
  const trocam = ids.filter((sid) => {
    const a = server.linhas[sid]
    const b = form.linhas[sid]
    return a.externo !== b.externo || (b.externo && (a.id !== b.id.trim() || destinoMudou))
  })
  const mudou = trocam.length > 0 || (externas.length > 0 && form.filtrar !== server.filtrar)
  const problema = problemaDe(form, externas)
  const pendente = [...S.chaves.values()].some((sw) => sw.pendente)
  const operando = S.conn === 'SINCRONIZADA' && ['OPERACIONAL', 'DEGRADADO'].includes(S.servico?.estado)

  function edit(patch) {
    setDraft({ ...form, ...patch })
    setDone(null)
    setError(null)
  }
  function editLinha(sid, patch) {
    edit({ linhas: { ...form.linhas, [sid]: { ...form.linhas[sid], ...patch } } })
  }

  async function aplicar() {
    setBusy(true)
    setError(null)
    try {
      const chaves = Object.fromEntries(externas.map((sid) => [sid, form.linhas[sid].id.trim()]))
      await postJson('/api/m6', { host: form.host.trim() || null, porta: Number(form.porta), filtrar_origem: form.filtrar, chaves })
      setDraft(null)
      setDone(externas.length
        ? `${externas.map(nome).join(', ')} no M6 externo ${form.host.trim()}:${Number(form.porta)}.`
        : 'Todas as chaves voltaram à configuração de partida.')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
      setConfirm(false)
    }
  }

  return (
    <section className="card m6-origin" aria-label="Origem do M6">
      <div className="card-head">
        <div>
          <h3>Origem do M6</h3>
          <div className="muted small">Cada chave segue a configuração de partida ou um M6 externo no formato TR-06 (CMD_CHAVE / EST_CHAVE).</div>
        </div>
        <span className="small muted">{externasAgora.length ? `${externasAgora.length} no M6 externo` : 'Todas na partida'}</span>
      </div>
      <div className="form-row">
        <label>IP do M6 externo
          <input className="mono" value={form.host} placeholder="10.132.160.50" onChange={(e) => edit({ host: e.target.value })} />
        </label>
        <label>Porta
          <input className="mono port" inputMode="numeric" value={form.porta} onChange={(e) => edit({ porta: e.target.value })} />
        </label>
        <label className="check">
          <input type="checkbox" checked={form.filtrar} onChange={(e) => edit({ filtrar: e.target.checked })} />
          Aceitar estados só deste IP
        </label>
      </div>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Chave</th><th>Origem</th><th>idChave (TR-06)</th><th>Destino agora</th></tr></thead>
          <tbody>
            {ids.map((sid) => {
              const c = m6.chaves[sid]
              const linha = form.linhas[sid]
              return (
                <tr key={sid} className={c.origem === 'externo' ? 'row-me' : undefined}>
                  <td><b>{nome(sid)}</b><div className="mono small muted">{sid}</div></td>
                  <td>
                    <select aria-label={`Origem de ${nome(sid)}`} value={linha.externo ? 'externo' : 'partida'}
                      onChange={(e) => editLinha(sid, { externo: e.target.value === 'externo' })}>
                      <option value="partida">{partidaTexto(c.partida)}</option>
                      <option value="externo">M6 externo</option>
                    </select>
                  </td>
                  <td>
                    <input className="mono id-externo" aria-label={`idChave de ${nome(sid)}`} value={linha.id} disabled={!linha.externo}
                      onChange={(e) => editLinha(sid, { id: e.target.value })} />
                  </td>
                  <td className="small">
                    <span className="mono">{c.destino || '—'}</span>
                    <div className="muted">{PROTOCOLO[c.protocolo] || c.protocolo}{c.id_externo ? ` · ${c.id_externo}` : ''}
                      {c.origem === 'externo' ? ' · externo' : ''}</div>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      {mudou && problema && <div className="note pending small">{problema}</div>}
      {pendente && <div className="note pending small">Há comando em andamento: a troca fica disponível quando ele terminar.</div>}
      {!confirm ? (
        <div className="actions">
          <button type="button" className="btn" disabled={!mudou || !!problema || pendente || !operando || busy}
            onClick={() => setConfirm(true)}>Aplicar…</button>
          {draft && <button type="button" className="btn ghost" onClick={() => { setDraft(null); setError(null) }}>Desfazer</button>}
        </div>
      ) : (
        <div className="confirm" role="group" aria-label="Confirmar origem do M6">
          <p>{trocam.length ? <>Trocar a origem do M6 de <b>{trocam.map(nome).join(', ')}</b>?</> : 'Aplicar o novo filtro de origem do M6 externo?'}</p>
          <p className="muted small">A posição das chaves trocadas volta a “desconhecida” até o novo M6 relatar. Nenhum comando é enviado na troca.</p>
          <div className="actions">
            <button type="button" className="btn primary" disabled={busy || pendente} onClick={aplicar}>Confirmar troca</button>
            <button type="button" className="btn ghost" disabled={busy} onClick={() => setConfirm(false)}>Cancelar</button>
          </div>
        </div>
      )}
      {error && <div className="note bad" role="alert"><Icon name="erro" /> Não aplicado. {error}</div>}
      {done && <div className="note ok small"><Icon name="ok" /> {done}</div>}
      <details>
        <summary>Como ligar um M6 de outro grupo</summary>
        <ul className="plain small">
          <li>O M3 envia CMD_CHAVE (103/2) para o IP e a porta acima; pela tabela do grupo, a porta do M6 é a 5006.</li>
          <li>O M6 responde com EST_CHAVE (103/1) na porta do M3, a 5003, por unicast ou broadcast.</li>
          <li>Se a chave continuar “desconhecida”, veja o Diagnóstico: a rejeição <span className="mono">origem_sem_vinculo</span> indica que o M6 responde de outro IP; desmarque o filtro.</li>
          <li>O TRIP do M2 vai direto ao M6 (101/1), sem passar pelo M3: o M2 precisa conhecer o IP do atuador.</li>
        </ul>
      </details>
    </section>
  )
}
