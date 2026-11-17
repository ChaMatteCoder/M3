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
      <div className="brand">
        <svg viewBox="0 0 32 32" width="28" height="28" aria-hidden="true">
          <rect width="32" height="32" rx="6" fill="var(--navy)" />
          <path d="M6 22 L11 12 L16 19 L21 9 L26 16" stroke="#00B3C4" strokeWidth="3" fill="none"
            strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <div>
          <div className="title">Supervisório M3</div>
          <div className="subtitle">Medição, proteção e eventos — {sv ? `nó ${sv.no}, sessão ${sv.sessao}` : '—'}</div>
        </div>
      </div>
      <div className="status">
        <div className="stat">
          <span className="label">Serviço</span>
          {svc ? <Badge info={svc}>{sv.estado}</Badge> : <span className="muted">—</span>}
        </div>
        <div className="stat">
          <span className="label">Interface</span>
          <Badge info={conn} title={`desde ${clock(S.connSince)}`} />
        </div>
        <div className="stat">
          <span className="label">Revisão</span>
          <span className="mono">{S.rev ?? '—'}</span>
        </div>
        <div className="stat">
          <span className="label">Hora local</span>
          <span className="mono">{clock(serverNow())}</span>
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
