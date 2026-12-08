// Rótulos e formatação. Todo estado tem texto/ícone próprio além da cor (M3-RQ-04).
import { serverNow } from './store.js'
import { Icon } from './icons.jsx'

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
  open: { texto: 'ABERTA', icone: 'anel', cls: 'pos-open' },
  closed: { texto: 'FECHADA', icone: 'ponto', cls: 'pos-closed' },
  unknown: { texto: 'DESCONHECIDA', icone: 'desconhecido', cls: 'pos-unknown' },
}

export const QUALIDADE_CHAVE = {
  desconhecido: { texto: 'Sem informação', icone: 'desconhecido', cls: 'q-unknown' },
  atual: { texto: 'Atual', icone: 'ok', cls: 'q-good' },
  desatualizado: { texto: 'Desatualizado', icone: 'desatualizado', cls: 'q-stale' },
}

export const QUALIDADE_MU = {
  atual: { texto: 'Atual', icone: 'ok', cls: 'q-good' },
  desatualizada: { texto: 'Desatualizada', icone: 'desatualizado', cls: 'q-stale' },
}

export const COMANDO = {
  requested: { texto: 'Solicitado', icone: 'andamento', cls: 'c-pending' },
  sent: { texto: 'Enviado — aguardando aceite', icone: 'aguardando', cls: 'c-pending' },
  accepted: { texto: 'Aceito — aguardando estado', icone: 'aguardando', cls: 'c-pending' },
  state_observed: { texto: 'Estado observado', icone: 'ok', cls: 'c-ok' },
  rejected: { texto: 'Rejeitado', icone: 'erro', cls: 'c-bad' },
  unconfirmed: { texto: 'Não confirmado', icone: 'alerta', cls: 'c-warn' },
}

export const ACAO = { open: 'ABRIR', close: 'FECHAR' }

export const SERVICO = {
  PARADO: { icone: 'parado', cls: 's-off' },
  INICIALIZANDO: { icone: 'andamento', cls: 's-warn' },
  OPERACIONAL: { icone: 'ok', cls: 's-ok' },
  DEGRADADO: { icone: 'alerta', cls: 's-warn' },
  'FALHA DE CONFIGURAÇÃO': { icone: 'erro', cls: 's-bad' },
  ENCERRANDO: { icone: 'parado', cls: 's-off' },
}

export const CONEXAO = {
  DESCONECTADA: { texto: 'Desconectada', icone: 'erro', cls: 's-bad' },
  AGUARDANDO_SNAPSHOT: { texto: 'Aguardando snapshot', icone: 'andamento', cls: 's-warn' },
  SINCRONIZADA: { texto: 'Sincronizada', icone: 'ok', cls: 's-ok' },
  RESSINCRONIZANDO: { texto: 'Ressincronizando', icone: 'reconectando', cls: 's-warn' },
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
  sincronizada: { texto: 'Sincronizada', icone: 'ok', cls: 's-ok' },
  degradada: { texto: 'Sincronização degradada', icone: 'alerta', cls: 's-warn' },
  sem_dados: { texto: 'Sem dados do M5', icone: 'desconhecido', cls: 's-off' },
}

export const PARAM_STATUS = {
  enviado: { texto: 'Enviado — aguardando reconhecimento', icone: 'aguardando', cls: 'c-pending' },
  reconhecido: { texto: 'Reconhecido (compatível)', icone: 'ok', cls: 'c-ok' },
  divergente: { texto: 'Retorno divergente', icone: 'erro', cls: 'c-bad' },
  nao_confirmado: { texto: 'Não confirmado', icone: 'alerta', cls: 'c-warn' },
}

export function Badge({ info, children, title }) {
  if (!info) return null
  return (
    <span className={`badge ${info.cls}`} title={title}>
      <Icon name={info.icone} /> {children ?? info.texto}
    </span>
  )
}
