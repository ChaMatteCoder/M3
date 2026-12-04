import { useStore, serverNow } from '../store.js'
import { Badge, CONEXAO, SERVICO, age, clock } from '../format.jsx'

export default function Header() {
  const S = useStore()
  const sv = S.servico
  const conn = CONEXAO[S.conn]
  const svc = sv ? SERVICO[sv.estado] || { icone: '?', cls: 's-off' } : null
  const offline = S.conn !== 'SINCRONIZADA'
  return (
    <header className="header">
      <div className="titlebar">
        <div className="brand">
          <svg viewBox="0 0 24 24" width="25" height="25" fill="none" stroke="currentColor"
            strokeWidth="1.5" aria-hidden="true">
            <path d="M1 1h22v22H1zM4 12h4m8 0h4M9.5 11l5-4" />
            <circle cx="9" cy="12" r="1" /><circle cx="15" cy="12" r="1" />
          </svg>
          <span>Supervisório M3</span>
        </div>
        <div className="service-status">
          <span>Serviço</span>
          {svc ? <Badge info={svc}>{sv.estado}</Badge> : <span>—</span>}
        </div>
      </div>
      {offline && S.loaded && (
        <div className="banner warn" role="status">
          ⚠ Interface {conn.texto.toLowerCase()}: os dados exibidos são os últimos recebidos (último lote {age(S.lastMsgAt - (Date.now() - serverNow()))}).
          Comandos ficam indisponíveis até a ressincronização; nada é reenviado automaticamente.
        </div>
      )}
      {S.erroConexao && <div className="banner bad">✕ {S.erroConexao}</div>}
      {sv && sv.degradacoes.length > 0 && (
        <div className="banner warn" role="status">
          ⚠ Degradação: {sv.degradacoes.map((d) => `${d.detalhe} (${d.ocorrencias}×)`).join(' · ')}
        </div>
      )}
      {sv && sv.problemas_config.length > 0 && (
        <div className="banner bad">✕ Configuração: {sv.problemas_config.join(' · ')}</div>
      )}
    </header>
  )
}

export function StatusBar() {
  const S = useStore()
  const now = serverNow()
  return (
    <footer className="statusbar" aria-label="Estado da interface">
      <div className="connection-status">
        <span>Interface</span>
        <Badge info={CONEXAO[S.conn]} title={`desde ${clock(S.connSince)}`} />
      </div>
      <div className="session-status">
        {S.servico && <><span>Nó <b className="mono">{S.servico.no}</b></span><span>Sessão <b className="mono">{S.servico.sessao}</b></span></>}
      </div>
      <span>Revisão <b className="mono">{S.rev ?? '—'}</b></span>
      <time className="mono" dateTime={new Date(now).toISOString()} title="Hora local">{clock(now)}</time>
    </footer>
  )
}
