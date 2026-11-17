import { useEffect, useState } from 'react'
import { useStore } from './store.js'
import { ackApplied } from './connection.js'
import Header from './components/Header.jsx'
import Supervisao from './components/Supervisao.jsx'
import Medicoes from './components/Medicoes.jsx'
import Mapa from './components/Mapa.jsx'
import Protecao from './components/Protecao.jsx'
import Diagnostico from './components/Diagnostico.jsx'

const TABS = [
  { id: 'supervisao', nome: 'Unifilar e comandos' },
  { id: 'medicoes', nome: 'Medições RMS' },
  { id: 'mapa', nome: 'Mapa de eventos' },
  { id: 'protecao', nome: 'Proteção e parâmetros' },
  { id: 'diagnostico', nome: 'Diagnóstico' },
]

function savedTab() {
  try {
    const t = localStorage.getItem('m3.aba')
    return TABS.some((x) => x.id === t) ? t : 'supervisao'
  } catch {
    return 'supervisao'
  }
}

// Relógio de 1 s para idades ("há 3 s") mesmo sem novos lotes.
function useTicker(ms) {
  const [, set] = useState(0)
  useEffect(() => {
    const id = setInterval(() => set((n) => n + 1), ms)
    return () => clearInterval(id)
  }, [ms])
}

export default function App() {
  const S = useStore()
  const [tab, setTab] = useState(savedTab)
  useTicker(1000)

  // ACK de aplicação: depois do commit do React e do próximo quadro de pintura.
  useEffect(() => {
    if (S.pendingAck == null) return
    const id = requestAnimationFrame(() => setTimeout(ackApplied, 0))
    return () => cancelAnimationFrame(id)
  }, [S.version])

  function choose(id) {
    setTab(id)
    try {
      localStorage.setItem('m3.aba', id)
    } catch {
      /* armazenamento indisponível: só conveniência */
    }
  }

  const pendentes = [...S.comandos.values()].filter((c) => ['sent', 'accepted', 'requested'].includes(c.status)).length
  const cepAtivos = S.cep.alarmes.size
  const counts = {
    medicoes: S.mus.size,
    mapa: cepAtivos + S.geo.size,
    supervisao: pendentes || null,
  }

  return (
    <div className="app">
      <Header />
      <nav className="tabs" role="tablist">
        {TABS.map((t) => (
          <button key={t.id} role="tab" aria-selected={tab === t.id} className={tab === t.id ? 'tab on' : 'tab'}
            onClick={() => choose(t.id)}>
            {t.nome}
            {counts[t.id] ? <span className="count">{counts[t.id]}</span> : null}
          </button>
        ))}
      </nav>
      <main className="content">
        {!S.loaded ? (
          <div className="empty big">
            <p>Aguardando o estado inicial do backend…</p>
            <p className="muted">Se demorar, confira se o backend está em execução (python -m backend).</p>
          </div>
        ) : (
          <>
            {tab === 'supervisao' && <Supervisao />}
            {tab === 'medicoes' && <Medicoes />}
            {tab === 'mapa' && <Mapa />}
            {tab === 'protecao' && <Protecao />}
            {tab === 'diagnostico' && <Diagnostico />}
          </>
        )}
      </main>
    </div>
  )
}
