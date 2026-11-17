import { useEffect, useRef, useState } from 'react'
import * as echarts from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { serverNow, useStore } from '../store.js'
import { Badge, QUALIDADE_MU, age, int, num } from '../format.jsx'

echarts.use([LineChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer])

const PHASE_COLOR = { A: '#1F5FAD', B: '#D9730D', C: '#2E8B57' }
const PHASE_DASH = { A: 'solid', B: 'dashed', C: 'dotted' }

function css(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || '#888'
}

function MuChart({ mu, windowMs, rev, sec }) {
  const el = useRef(null)
  const chart = useRef(null)
  const visible = useRef(true)

  useEffect(() => {
    const c = echarts.init(el.current, null, { renderer: 'canvas' })
    chart.current = c
    const ro = new ResizeObserver(() => c.resize())
    ro.observe(el.current)
    // Painéis fora da área visível não são redesenhados; os dados continuam no estado.
    const io = new IntersectionObserver(([e]) => {
      visible.current = e.isIntersecting
    })
    io.observe(el.current)
    return () => {
      ro.disconnect()
      io.disconnect()
      c.dispose()
    }
  }, [])

  useEffect(() => {
    const c = chart.current
    if (!c || !visible.current) return
    const now = serverNow()
    const text = css('--text-muted')
    const grid = css('--grid')
    const series = Object.keys(mu.ch).sort().map((ch) => {
      const s = mu.ch[ch]
      const data = new Array(s.t.length)
      for (let i = 0; i < s.t.length; i++) data[i] = [s.t[i], s.v[i]]
      return {
        name: `Fase ${ch}`, type: 'line', data, showSymbol: false, sampling: 'lttb',
        lineStyle: { width: 1.6, type: PHASE_DASH[ch] }, itemStyle: { color: PHASE_COLOR[ch] }, animation: false,
      }
    })
    c.setOption({
      animation: false,
      grid: { left: 52, right: 14, top: 28, bottom: 26 },
      legend: { top: 0, right: 8, textStyle: { color: text, fontSize: 11 }, itemWidth: 18 },
      tooltip: {
        trigger: 'axis',
        valueFormatter: (v) => `${num(v, 2)} A`,
        axisPointer: { animation: false },
      },
      xAxis: {
        type: 'time', min: now - windowMs, max: now,
        axisLabel: { color: text, fontSize: 10, hideOverlap: true, formatter: '{HH}:{mm}:{ss}' },
        splitLine: { show: false }, axisLine: { lineStyle: { color: grid } },
      },
      yAxis: {
        type: 'value', name: 'A (RMS)', nameTextStyle: { color: text, fontSize: 10 }, scale: true,
        axisLabel: { color: text, fontSize: 10 }, splitLine: { lineStyle: { color: grid } },
      },
      series,
    }, { replaceMerge: ['series'] })
  }, [rev, mu, windowMs, sec])

  return <div ref={el} className="chart" role="img" aria-label={`Correntes RMS da MU ${mu.id}`} />
}

function MuPanel({ mu, windowMs, S }) {
  const q = QUALIDADE_MU[mu.qualidade]
  const phases = Object.entries(mu.ultimo || {}).sort()
  const asset = mu.ativo ? S.catalogo?.assets?.find((a) => a.id === mu.ativo) : null
  const flags = mu.flags ? Object.entries(mu.flags).filter(([k]) => k !== 'campos_extras') : []
  return (
    <article className={`card mu ${mu.qualidade !== 'atual' ? 'stale' : ''}`}>
      <div className="card-head">
        <div>
          <h3 className="mono">{mu.id}</h3>
          <div className="small muted">
            {asset ? <>ativo <b>{asset.label}</b> ({asset.id})</> : <span className="pending-link">⚠ vínculo pendente no catálogo</span>}
            {' · '}perfil {mu.perfil} · origem {mu.origem}
          </div>
        </div>
        <Badge info={q}>{q.texto} · {age(mu.ultima_ms)}</Badge>
      </div>
      <div className="phases">
        {phases.map(([ch, [, v]]) => (
          <div key={ch} className="phase">
            <span className="ph-name" style={{ color: PHASE_COLOR[ch] }}>Fase {ch}</span>
            <span className="ph-val">{num(v, 2)}</span><span className="ph-unit">A RMS</span>
          </div>
        ))}
        {['A', 'B', 'C'].filter((ch) => !mu.ch[ch]).map((ch) => (
          <div key={ch} className="phase absent"><span className="ph-name">Fase {ch}</span><span className="ph-unit">ausente</span></div>
        ))}
      </div>
      <MuChart mu={mu} windowMs={windowMs} rev={mu.seriesRev} sec={Math.floor(serverNow() / 1000)} />
      <div className="small muted foot">
        Eixo: tempo de recepção no M3 · tempo do produtor: {mu.tempo_produtor_tipo === 'contador_bruto'
          ? `contador bruto ${mu.tempo_produtor} (não convertido para UTC)` : mu.tempo_produtor || 'desconhecido'}
        {mu.unidade_origem !== 'A' && <> · convertido de {mu.unidade_origem}</>}
        {' · '}{int(Object.values(mu.amostras || {}).reduce((a, b) => a + b, 0))} amostras
        {Object.values(mu.agregadas || {}).some((n) => n > 0) && <> · cadência alta: janelas de 50 ms com mín./máx./último</>}
        {mu.tardias > 0 && <> · {mu.tardias} atrasada(s) ignorada(s)</>}
        {mu.sessoes > 1 && <> · {mu.sessoes} sessões do emissor</>}
        {flags.length > 0 && <> · {flags.map(([k, v]) => `${k}=${v}`).join(', ')}</>}
      </div>
    </article>
  )
}

export default function Medicoes() {
  const S = useStore()
  const [filter, setFilter] = useState('')
  const windowMs = (S.limites.historico_s || 60) * 1000
  const mus = [...S.mus.values()]
    .filter((m) => !filter || m.id.includes(filter) || (m.ativo || '').includes(filter))
    .sort((a, b) => a.id.localeCompare(b.id))
  return (
    <div>
      <div className="toolbar">
        <div>
          <b>{S.mus.size}</b> MU(s) no inventário <span className="muted">(capacidade configurada {S.limites.max_mus})</span>
          <span className="muted small"> · um gráfico por MU · janela de {S.limites.historico_s} s · curvas de valores RMS, não forma de onda</span>
        </div>
        <input type="search" placeholder="Filtrar por MU ou ativo" value={filter} onChange={(e) => setFilter(e.target.value)} />
      </div>
      {S.mus.size === 0 ? (
        <div className="empty">
          <p>Nenhuma MU identificada ainda.</p>
          <p className="muted">A primeira mensagem RMS válida de cada MU cria o painel automaticamente, sem cadastro prévio.</p>
        </div>
      ) : (
        <div className="grid-mu">
          {mus.map((mu) => <MuPanel key={mu.id} mu={mu} windowMs={windowMs} S={S} />)}
        </div>
      )}
    </div>
  )
}
