// Estado de apresentação da interface. Recebe snapshot + deltas por revisão do backend;
// nunca muta o estado do domínio do M3 (a fonte da verdade é o coordenador do backend).
import { useSyncExternalStore } from 'react'

const listeners = new Set()

function blank() {
  return {
    conn: 'DESCONECTADA', // DESCONECTADA | AGUARDANDO_SNAPSHOT | SINCRONIZADA | RESSINCRONIZANDO
    connSince: Date.now(),
    lastMsgAt: 0,
    loaded: false,
    rev: null,
    offset: 0,
    cliente: null,
    motivoSnapshot: null,
    servico: null,
    catalogo: null,
    area: null,
    limites: {},
    mus: new Map(),
    chaves: new Map(),
    m6: null, // origem do M6 por chave: configuração de partida ou M6 externo (TR-06)
    comandos: new Map(),
    bloqueados: [],
    protecoes: new Map(),
    m2: [],
    alarmesM2: new Map(),
    geo: new Map(),
    parametros: new Map(),
    opcoesParametros: null,
    cep: { meta: null, alarmes: new Map(), historico: [] },
    m4: { fontes: new Map(), historico: [], serie: [] },
    diario: [],
    estatisticas: null,
    lacunas: 0,
    snapshots: 0,
    version: 0,
    pendingAck: null,
    erroConexao: null,
  }
}

export const S = blank()

export function emit() {
  S.version++
  for (const fn of listeners) fn()
}

export function subscribe(fn) {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

export function useStore() {
  useSyncExternalStore(subscribe, () => S.version)
  return S
}

export function serverNow() {
  return Date.now() + S.offset
}

const MAX_DIARIO = 400
const MAX_HIST = 300
const MAX_M2 = 200
const MAX_SERIE_M4 = 600

function keepTail(arr, n) {
  if (arr.length > n) arr.splice(0, arr.length - n)
}

function trimWindow(series, windowMs) {
  const n = series.t.length
  if (!n) return
  const limit = series.t[n - 1] - windowMs
  let i = 0
  while (i < n && series.t[i] < limit) i++
  if (i) {
    series.t.splice(0, i)
    series.v.splice(0, i)
  }
}

function applyMu(entry, isSnapshot) {
  const windowMs = (S.limites.historico_s || 60) * 1000
  let mu = S.mus.get(entry.id)
  const { ch, ...meta } = entry
  if (!mu || isSnapshot) {
    mu = { ...meta, ch: {}, criadoNaUi: mu ? mu.criadoNaUi : Date.now() }
    S.mus.set(entry.id, mu)
  } else {
    Object.assign(mu, meta)
  }
  for (const [name, d] of Object.entries(ch || {})) {
    let series = mu.ch[name]
    if (!series || isSnapshot) series = mu.ch[name] = { t: [], v: [] }
    if (d.cut) {
      series.t.splice(series.t.length - d.cut, d.cut)
      series.v.splice(series.v.length - d.cut, d.cut)
    }
    for (let i = 0; i < d.t.length; i++) {
      series.t.push(d.t[i])
      series.v.push(d.v[i])
    }
    trimWindow(series, windowMs)
  }
  mu.seriesRev = S.rev
}

function byKey(map, list, keyFn) {
  for (const item of list || []) map.set(keyFn(item), item)
}

const protKey = (p) => `${p.mu}|${p.protecao}`
const alarmKey = (a) => `${a.mu}|${a.codigo}`

function applyCep(cep, isSnapshot) {
  if (!cep) return
  if (cep.meta) S.cep.meta = cep.meta
  if (isSnapshot) {
    S.cep.alarmes = new Map()
    S.cep.historico = []
  }
  for (const a of cep.alarmes || []) S.cep.alarmes.set(a.key, a)
  for (const key of cep.removidos || []) S.cep.alarmes.delete(key)
  if (cep.historico) {
    S.cep.historico.push(...cep.historico)
    keepTail(S.cep.historico, MAX_HIST)
  }
}

// Relatório do M4: último relatório por origem, histórico de mudanças e série do acumulado (numerados, sem repetição).
function applyM4(rel, isSnapshot) {
  if (!rel) return
  if (isSnapshot) S.m4 = { fontes: new Map(), historico: [], serie: [] }
  byKey(S.m4.fontes, rel.fontes, (x) => x.host)
  const last = S.m4.historico.length ? S.m4.historico[S.m4.historico.length - 1].n : 0
  const fresh = (rel.historico || []).filter((e) => e.n > last)
  if (fresh.length) {
    S.m4.historico.push(...fresh)
    keepTail(S.m4.historico, MAX_HIST)
  }
  const lastP = S.m4.serie.length ? S.m4.serie[S.m4.serie.length - 1].n : 0
  const points = (rel.serie || []).filter((p) => p.n > lastP)
  if (points.length) {
    S.m4.serie.push(...points)
    keepTail(S.m4.serie, MAX_SERIE_M4)
  }
}

export function applySnapshot(msg) {
  const keep = { conn: S.conn, connSince: S.connSince }
  Object.assign(S, blank(), keep)
  S.rev = msg.rev
  S.offset = msg.now - Date.now()
  S.cliente = msg.cliente
  S.motivoSnapshot = msg.motivo
  S.servico = msg.servico
  S.catalogo = msg.catalogo
  S.area = msg.area
  S.limites = msg.limites || {}
  for (const mu of msg.mus || []) applyMu(mu, true)
  byKey(S.chaves, msg.chaves, (x) => x.id)
  S.m6 = msg.m6_origem || null
  byKey(S.comandos, msg.comandos, (x) => x.id)
  S.bloqueados = msg.bloqueados || []
  byKey(S.protecoes, msg.protecoes, protKey)
  S.m2 = [...(msg.m2 || [])]
  byKey(S.alarmesM2, msg.alarmes_m2, alarmKey)
  byKey(S.geo, msg.eventos_geo, (x) => x.key)
  byKey(S.parametros, msg.parametros, (x) => x.id)
  S.opcoesParametros = msg.opcoes_parametros
  applyCep(msg.cep, true)
  applyM4(msg.m4_relatorio, true)
  S.diario = [...(msg.diario || [])]
  S.estatisticas = msg.estatisticas
  S.loaded = true
  S.snapshots++
  S.pendingAck = msg.rev
  setConn('SINCRONIZADA', false)
  emit()
}

// Devolve false quando há lacuna de revisão: a interface deve pedir novo snapshot.
export function applyDelta(msg) {
  if (S.conn !== 'SINCRONIZADA') return true // aguardando snapshot: deltas ignorados
  if (msg.rev_from !== S.rev) {
    S.lacunas++
    setConn('RESSINCRONIZANDO', false)
    emit()
    return false
  }
  S.rev = msg.rev
  S.offset = msg.now - Date.now()
  for (const mu of msg.mus || []) applyMu(mu, false)
  byKey(S.chaves, msg.chaves, (x) => x.id)
  byKey(S.comandos, msg.comandos, (x) => x.id)
  if (S.comandos.size > 300) {
    const extra = S.comandos.size - 300
    let i = 0
    for (const k of S.comandos.keys()) {
      if (i++ >= extra) break
      S.comandos.delete(k)
    }
  }
  if (msg.bloqueados) S.bloqueados = msg.bloqueados
  if (msg.m6_origem) S.m6 = msg.m6_origem
  byKey(S.protecoes, msg.protecoes, protKey)
  if (msg.m2) {
    S.m2.push(...msg.m2)
    keepTail(S.m2, MAX_M2)
  }
  byKey(S.alarmesM2, msg.alarmes_m2, alarmKey)
  byKey(S.geo, msg.eventos_geo, (x) => x.key)
  byKey(S.parametros, msg.parametros, (x) => x.id)
  applyCep(msg.cep, false)
  applyM4(msg.m4_relatorio, false)
  if (msg.diario) {
    S.diario.push(...msg.diario)
    keepTail(S.diario, MAX_DIARIO)
  }
  if (msg.servico) S.servico = msg.servico
  if (msg.estatisticas) S.estatisticas = msg.estatisticas
  S.pendingAck = msg.rev
  emit()
  return true
}

export function setConn(state, notify = true) {
  if (S.conn !== state) {
    S.conn = state
    S.connSince = Date.now()
  }
  if (notify) emit()
}
