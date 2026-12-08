import { useState } from 'react'
import { useStore, serverNow } from '../store.js'
import { Badge, CONEXAO, SERVICO, age, clock } from '../format.jsx'
import { Icon } from '../icons.jsx'
import { savedPresentation, setPresentation } from '../apresentacao.js'

export default function Header() {
  const S = useStore()
  const sv = S.servico
  const conn = CONEXAO[S.conn]
  const svc = sv ? SERVICO[sv.estado] || { icone: 'desconhecido', cls: 's-off' } : null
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
          <Icon name="alerta" /> Interface {conn.texto.toLowerCase()}: os dados exibidos são os últimos recebidos (último lote {age(S.lastMsgAt - (Date.now() - serverNow()))}).
          Comandos ficam indisponíveis até a ressincronização; nada é reenviado automaticamente.
        </div>
      )}
      {S.erroConexao && <div className="banner bad"><Icon name="erro" /> {S.erroConexao}</div>}
      {sv && sv.degradacoes.length > 0 && (
        <div className="banner warn" role="status">
          <Icon name="alerta" /> Degradação: {sv.degradacoes.map((d) => `${d.detalhe} (${d.ocorrencias}×)`).join(' · ')}
        </div>
      )}
      {sv && sv.problemas_config.length > 0 && (
        <div className="banner bad"><Icon name="erro" /> Configuração: {sv.problemas_config.join(' · ')}</div>
      )}
    </header>
  )
}

function PresentationToggle() {
  const [on, setOn] = useState(savedPresentation)
  function toggle() {
    setPresentation(!on)
    setOn(!on)
  }
  return (
    <button type="button" className="mode-toggle" aria-pressed={on} onClick={toggle}
      title={on ? 'Voltar ao tema do sistema e aos tamanhos normais' : 'Tema claro e letras maiores, para projetor'}>
      <svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="1.5"
        strokeLinejoin="round" strokeLinecap="round" aria-hidden="true">
        <path d="M2.5 3.5h15v10h-15zM10 13.5v3M6.5 16.5h7" />
      </svg>
      Modo apresentação
    </button>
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
      <PresentationToggle />
      <span>Revisão <b className="mono">{S.rev ?? '—'}</b></span>
      <time className="mono" dateTime={new Date(now).toISOString()} title="Hora local">{clock(now)}</time>
    </footer>
  )
}
