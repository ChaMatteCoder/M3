import { useEffect, useRef, useState } from 'react'
import { useStore } from './store.js'
import { ackApplied } from './connection.js'
import Header, { StatusBar } from './components/Header.jsx'
import Supervisao from './components/Supervisao.jsx'
import Medicoes from './components/Medicoes.jsx'
import Mapa from './components/Mapa.jsx'
import Protecao from './components/Protecao.jsx'
import Diagnostico from './components/Diagnostico.jsx'
import EventosM4 from './components/EventosM4.jsx'

const TABS = [
  { id: 'supervisao', nome: 'Unifilar', titulo: 'Rede elétrica', icone: 'M3 4h14M6 4v5m8-5v5M6 11v5m8-5v5M4 16h4m4 0h4M6 11l3-2m5 2V9' },
  { id: 'medicoes', nome: 'Medições RMS', icone: 'M3 3v14h14M5 12l3-4 3 3 5-6' },
  { id: 'mapa', nome: 'Mapa de eventos', icone: 'm2.5 5 5-2 5 2 5-2v12l-5 2-5-2-5 2V5Zm5-2v12m5-10v12' },
  { id: 'protecao', nome: 'Proteção', titulo: 'Proteção e parâmetros', icone: 'M10 2.5 16 5v4.5c0 3.5-2.2 6-6 8-3.8-2-6-4.5-6-8V5l6-2.5ZM7.5 10l1.7 1.7 3.4-3.4' },
  { id: 'm4', nome: 'Eventos M4', titulo: 'Eventos do M4', icone: 'M4 16V9m4 7V4m4 12v-5m4 5V7M3 16.5h14' },
  { id: 'diagnostico', nome: 'Diagnóstico', icone: 'M3 10h3l2.3-5 3.4 10 2.3-5h3' },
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
  const [selectedSwitch, setSelectedSwitch] = useState()
  const [inventoryHost, setInventoryHost] = useState(null)
  const content = useRef(null)
  useTicker(1000)

  // ACK de aplicação: depois do commit do React e do próximo quadro de pintura.
  useEffect(() => {
    if (S.pendingAck == null) return
    const id = requestAnimationFrame(() => setTimeout(ackApplied, 0))
    return () => cancelAnimationFrame(id)
  }, [S.version])

  useEffect(() => {
    content.current?.scrollTo(0, 0)
  }, [tab])

  function choose(id) {
    setTab(id)
    try {
      localStorage.setItem('m3.aba', id)
    } catch {
      /* armazenamento indisponível: só conveniência */
    }
  }

  function showSwitch(id) {
    setSelectedSwitch(id)
    choose('supervisao')
  }

  const pendentes = [...S.comandos.values()].filter((c) => ['sent', 'accepted', 'requested'].includes(c.status)).length
  const cepAtivos = S.cep.alarmes.size
  const counts = {
    medicoes: S.mus.size,
    mapa: cepAtivos + S.geo.size,
    supervisao: pendentes || null,
    m4: [...S.m4.fontes.values()].reduce((n, f) => n + f.condicoes.reduce((k, c) => k + c.ativos.length, 0), 0) || null,
  }
  const view = TABS.find((item) => item.id === tab)

  return (
    <div className="app">
      <Header />
      <div className="workspace">
        <aside className="sidebar">
          <nav className="nav" aria-label="Áreas do supervisório">
            {TABS.map((item) => (
              <button key={item.id} type="button" className="nav-item"
                aria-current={tab === item.id ? 'page' : undefined} onClick={() => choose(item.id)}>
                <svg viewBox="0 0 20 20" width="19" height="19" fill="none" stroke="currentColor"
                  strokeWidth="1.5" strokeLinejoin="round" strokeLinecap="round" aria-hidden="true">
                  <path d={item.icone} />
                </svg>
                <span>{item.nome}</span>
                {counts[item.id] ? <span className="count">{counts[item.id]}</span> : null}
              </button>
            ))}
          </nav>
          <div ref={setInventoryHost} hidden={tab !== 'medicoes' || !S.loaded} />
        </aside>
        <main ref={content} className="content">
          {(tab !== 'medicoes' || !S.loaded) && <h1 className="view-title">{view.titulo || view.nome}</h1>}
          {!S.loaded ? (
            <div className="empty big">
              <p>Aguardando sincronização com o M3…</p>
              <p className="muted">Confira se o backend está em execução.</p>
            </div>
          ) : (
            <>
              {tab === 'supervisao' && <Supervisao selected={selectedSwitch} onSelect={setSelectedSwitch} />}
              {tab === 'medicoes' && <Medicoes inventoryHost={inventoryHost} onShowSwitch={showSwitch} />}
              {tab === 'mapa' && <Mapa />}
              {tab === 'protecao' && <Protecao />}
              {tab === 'm4' && <EventosM4 />}
              {tab === 'diagnostico' && <Diagnostico />}
            </>
          )}
        </main>
      </div>
      <StatusBar />
    </div>
  )
}
