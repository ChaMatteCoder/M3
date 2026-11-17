// Canal WebSocket com o backend local (máquina de estados da interface do memorial):
// DESCONECTADA -> AGUARDANDO_SNAPSHOT -> SINCRONIZADA <-> RESSINCRONIZANDO.
// Reconectar NÃO repete solicitações de comando ou parametrização (essas vão só por HTTP).
import { S, applyDelta, applySnapshot, emit, setConn } from './store.js'

let ws = null
let retryTimer = null
let retryDelay = 1000

function send(obj) {
  if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(obj))
}

export function requestResync(motivo) {
  setConn('RESSINCRONIZANDO')
  send({ type: 'resync', motivo })
}

// ACK de aplicação: enviado somente depois que as vistas aplicaram a revisão (instrumentação VQ-02).
export function ackApplied() {
  const rev = S.pendingAck
  if (rev == null) return
  S.pendingAck = null
  send({ type: 'ack', rev })
}

export function connect() {
  clearTimeout(retryTimer)
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  ws = new WebSocket(`${proto}://${location.host}/ws`)
  setConn('AGUARDANDO_SNAPSHOT')
  ws.onopen = () => {
    retryDelay = 1000
    S.erroConexao = null
  }
  ws.onmessage = (ev) => {
    S.lastMsgAt = Date.now()
    let msg
    try {
      msg = JSON.parse(ev.data)
    } catch {
      return
    }
    if (msg.type === 'snapshot') applySnapshot(msg)
    else if (msg.type === 'delta') {
      if (!applyDelta(msg)) send({ type: 'resync', motivo: 'lacuna_de_revisao' })
    } else if (msg.type === 'error') {
      S.erroConexao = msg.mensagem || msg.codigo
      emit()
    }
  }
  ws.onclose = () => {
    ws = null
    setConn('DESCONECTADA')
    retryTimer = setTimeout(connect, retryDelay)
    retryDelay = Math.min(retryDelay * 2, 8000)
  }
  ws.onerror = () => {
    /* onclose trata a reconexão */
  }
}

export async function postJson(url, body) {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  let data = null
  try {
    data = await res.json()
  } catch {
    /* corpo vazio */
  }
  if (!res.ok) {
    const detail = data && data.detail
    const message =
      (detail && (detail.mensagem || (Array.isArray(detail) && detail.map((d) => d.msg).join('; ')))) ||
      `Falha HTTP ${res.status}`
    const err = new Error(message)
    err.code = detail && detail.codigo
    throw err
  }
  return data
}
