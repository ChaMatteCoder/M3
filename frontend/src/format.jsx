// Rótulos e formatação. Todo estado tem texto/ícone próprio além da cor (M3-RQ-04).
import { serverNow } from './store.js'

const nf = new Map()
export function num(value, digits = 2) {
  if (value == null || Number.isNaN(value)) return '—'
  let f = nf.get(digits)
  if (!f) {
    f = new Intl.NumberFormat('pt-BR', { minimumFractionDigits: digits, maximumFractionDigits: digits })
    nf.set(digits, f)
  }
  return f.format(value)
}

export function int(value) {
  if (value == null) return '—'
  return new Intl.NumberFormat('pt-BR').format(value)
}

export function age(ms) {
  if (ms == null) return '—'
  const s = Math.max(0, (serverNow() - ms) / 1000)
  if (s < 1) return 'agora'
  if (s < 60) return `há ${num(s, s < 10 ? 1 : 0)} s`
  if (s < 3600) return `há ${Math.floor(s / 60)} min ${Math.floor(s % 60)} s`
  return `há ${Math.floor(s / 3600)} h`
}

export function clock(ms) {
  if (ms == null) return '—'
  return new Date(ms).toLocaleTimeString('pt-BR', { hour12: false })
}

export function clockMs(ms) {
  if (ms == null) return '—'
  const d = new Date(ms)
  return d.toLocaleTimeString('pt-BR', { hour12: false }) + ',' + String(d.getMilliseconds()).padStart(3, '0')
}

export const POSICAO = {
  open: { texto: 'ABERTA', icone: '○', cls: 'pos-open' },
  closed: { texto: 'FECHADA', icone: '●', cls: 'pos-closed' },
  unknown: { texto: 'DESCONHECIDA', icone: '?', cls: 'pos-unknown' },
}

export const QUALIDADE_CHAVE = {
  desconhecido: { texto: 'Sem informação', icone: '?', cls: 'q-unknown' },
  atual: { texto: 'Atual', icone: '✓', cls: 'q-good' },
  desatualizado: { texto: 'Desatualizado', icone: '⌛', cls: 'q-stale' },
}

export const QUALIDADE_MU = {
  atual: { texto: 'Atual', icone: '✓', cls: 'q-good' },
  desatualizada: { texto: 'Desatualizada', icone: '⌛', cls: 'q-stale' },
}

export const COMANDO = {
  requested: { texto: 'Solicitado', icone: '…', cls: 'c-pending' },
  sent: { texto: 'Enviado — aguardando aceite', icone: '⏳', cls: 'c-pending' },
  accepted: { texto: 'Aceito — aguardando estado', icone: '⏳', cls: 'c-pending' },
  state_observed: { texto: 'Estado observado', icone: '✓', cls: 'c-ok' },
  rejected: { texto: 'Rejeitado', icone: '✕', cls: 'c-bad' },
  unconfirmed: { texto: 'Não confirmado', icone: '⚠', cls: 'c-warn' },
}

export const ACAO = { open: 'ABRIR', close: 'FECHAR' }

export const SERVICO = {
  PARADO: { icone: '■', cls: 's-off' },
  INICIALIZANDO: { icone: '…', cls: 's-warn' },
  OPERACIONAL: { icone: '✓', cls: 's-ok' },
  DEGRADADO: { icone: '⚠', cls: 's-warn' },
  'FALHA DE CONFIGURAÇÃO': { icone: '✕', cls: 's-bad' },
  ENCERRANDO: { icone: '■', cls: 's-off' },
}

export const CONEXAO = {
  DESCONECTADA: { texto: 'Desconectada', icone: '✕', cls: 's-bad' },
  AGUARDANDO_SNAPSHOT: { texto: 'Aguardando snapshot', icone: '…', cls: 's-warn' },
  SINCRONIZADA: { texto: 'Sincronizada', icone: '✓', cls: 's-ok' },
  RESSINCRONIZANDO: { texto: 'Ressincronizando', icone: '↻', cls: 's-warn' },
}

export const FEEDBACK = {
  simulated: 'simulado (não é sensor de contato)',
  software: 'variável de software (não comprova contato)',
  contact_sensor: 'sensor de contato',
}

export const CEP_KIND = {
  sessao_admitida: 'Sessão admitida',
  aberto: 'Alarme aberto',
  geometria_resolvida: 'Geometria recebida',
  pendente: 'ID ativo sem geometria',
  parcial: 'Versão parcial aplicada',
  fim_retomada: 'Fim por retomadas (regra 2)',
  fim_parada: 'Fim por parada do M5 (regra 0)',
  fim_outro: 'Fim (regra sem interpretação)',
  fim_sincronizacao: 'Encerrado por sincronização',
  sessao_substituida: 'Encerrado por troca de sessão',
}

export const COD_EVENTO_CEP = { 1: 'Queda de energia', 2: 'Retomada parcial' }

export const SYNC_CEP = {
  sincronizada: { texto: 'Sincronizada', icone: '✓', cls: 's-ok' },
  degradada: { texto: 'Sincronização degradada', icone: '⚠', cls: 's-warn' },
  sem_dados: { texto: 'Sem dados do M5', icone: '?', cls: 's-off' },
}

export const PARAM_STATUS = {
  enviado: { texto: 'Enviado — aguardando reconhecimento', icone: '⏳', cls: 'c-pending' },
  reconhecido: { texto: 'Reconhecido (compatível)', icone: '✓', cls: 'c-ok' },
  divergente: { texto: 'Retorno divergente', icone: '✕', cls: 'c-bad' },
  nao_confirmado: { texto: 'Não confirmado', icone: '⚠', cls: 'c-warn' },
}

export function Badge({ info, children, title }) {
  if (!info) return null
  return (
    <span className={`badge ${info.cls}`} title={title}>
      <span aria-hidden="true">{info.icone}</span> {children ?? info.texto}
    </span>
  )
}
