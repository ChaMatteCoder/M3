import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import * as echarts from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, MarkLineComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { serverNow, useStore } from '../store.js'
import { Badge, POSICAO, QUALIDADE_MU, age, int, num } from '../format.jsx'
import { Icon } from '../icons.jsx'
import { chartFont } from '../apresentacao.js'

echarts.use([LineChart, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent, CanvasRenderer])

const PHASE_DASH = { A: 'solid', B: 'dashed', C: 'dotted' }

function css(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || '#888'
}

function MuChart({ mu, windowMs, rev, sec, switchChangedAt, switchLabel }) {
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
    const firstSample = Math.min(now, ...Object.values(mu.ch).map(({ t }) => t[0] ?? now))
    const start = Math.max(now - windowMs, Math.min(firstSample, now - 10_000))
    const text = css('--text-muted')
    const grid = css('--grid')
    const fs = chartFont()
    const series = Object.keys(mu.ch).sort().map((ch) => {
      const s = mu.ch[ch]
      const data = new Array(s.t.length)
      for (let i = 0; i < s.t.length; i++) data[i] = [s.t[i], s.v[i]]
      return {
        name: `Fase ${ch}`, type: 'line', data, showSymbol: false, sampling: 'lttb',
        lineStyle: { width: 1.8, type: PHASE_DASH[ch] },
        itemStyle: { color: css(`--phase-${ch.toLowerCase()}`) }, animation: false,
      }
    })
    if (series.length) {
      const showMarker = switchLabel && switchChangedAt != null && switchChangedAt >= start && switchChangedAt <= now
      series[0].markLine = {
        silent: true, symbol: 'none', animation: false,
        lineStyle: { color: text, type: 'dashed' },
        label: {
          formatter: '{b}', position: 'end', rotate: 0, align: 'right', color: text, fontSize: fs,
          backgroundColor: css('--card'), padding: [2, 5],
        },
        data: showMarker ? [{ name: switchLabel, xAxis: switchChangedAt }] : [],
      }
    }
    c.setOption({
      animation: false,
      grid: { left: 52, right: 20, top: 34, bottom: 48 },
      legend: { bottom: 4, textStyle: { color: text, fontSize: fs }, itemWidth: 18 },
      tooltip: {
        trigger: 'axis',
        valueFormatter: (v) => `${num(v, 2)} A`,
        axisPointer: { animation: false },
      },
      xAxis: {
        type: 'time', min: start, max: now,
        axisLabel: { color: text, fontSize: fs - 2, hideOverlap: true, formatter: '{HH}:{mm}:{ss}' },
        splitLine: { show: false }, axisLine: { lineStyle: { color: grid } },
      },
      yAxis: {
        type: 'value', name: 'A (RMS)', nameTextStyle: { color: text, fontSize: fs - 2 }, scale: true,
        axisLabel: { color: text, fontSize: fs - 2 }, splitLine: { lineStyle: { color: grid } },
      },
      series,
    }, { replaceMerge: ['series'] })
  }, [rev, mu, windowMs, sec, switchChangedAt, switchLabel])

  return <div ref={el} className="chart" role="img" aria-label={`Correntes RMS da MU ${mu.id}`} />
}

function MuPanel({ mu, windowMs, asset, sw, switchName, onShowSwitch, focused }) {
  const q = QUALIDADE_MU[mu.qualidade]
  const title = asset?.label || mu.id
  const switchLabel = sw && `${switchName} ${POSICAO[sw.posicao].texto.toLowerCase()}`
  const flags = mu.flags ? Object.entries(mu.flags).filter(([k]) => k !== 'campos_extras') : []
  return (
    <article className={`mu ${focused ? 'mu-focused' : 'card'} ${mu.qualidade !== 'atual' ? 'stale' : ''}`}>
      <div className="mu-heading">
        <div>
          {focused ? <h1 className="view-title">{title}</h1> : <h2>{title}</h2>}
          <div className="mu-metadata">
            {asset && <span className="mono">{mu.id}</span>}
            {!asset && <span className="pending-link"><Icon name="alerta" /> Vínculo pendente no catálogo</span>}
            {switchLabel && <span>Chave {switchLabel}</span>}
            <Badge info={q}>{q.texto} · {age(mu.ultima_ms)}</Badge>
          </div>
        </div>
        {sw && focused && <button type="button" className="btn ghost" onClick={() => onShowSwitch(sw.id)}>Ver no unifilar</button>}
      </div>
      <div className="phases">
        {['A', 'B', 'C'].map((ch) => {
          const sample = mu.ultimo?.[ch]
          return (
            <div key={ch} className="phase">
              <span className="ph-name">Fase {ch}</span>
              {sample ? <span className="ph-reading"><b className="ph-val">{num(sample[1], 2)}</b> <span className="ph-unit">A</span></span>
                : <span className="ph-unit">Sem amostra</span>}
            </div>
          )
        })}
      </div>
      <div className="chart-box">
        <div className="panel-bar">
          <h3>Corrente RMS</h3>
          <span className="small muted">Até {windowMs / 1000} s</span>
        </div>
        <MuChart mu={mu} windowMs={windowMs} rev={mu.seriesRev} sec={Math.floor(serverNow() / 1000)}
          switchChangedAt={focused ? sw?.mudou_ms : null}
          switchLabel={focused && sw?.posicao !== 'unknown' ? switchLabel : null} />
      </div>
      <details className="mu-details">
        <summary>Detalhes da medição</summary>
        <p className="small muted">
          {asset && <>Ativo {asset.id} · </>}Perfil {mu.perfil} · origem {mu.origem} ·
          Eixo: tempo de recepção no M3 · tempo do produtor: {mu.tempo_produtor_tipo === 'contador_bruto'
            ? `contador bruto ${mu.tempo_produtor} (não convertido para UTC)` : mu.tempo_produtor || 'desconhecido'}
          {mu.unidade_origem !== 'A' && <> · convertido de {mu.unidade_origem}</>}
          {' · '}{int(Object.values(mu.amostras || {}).reduce((a, b) => a + b, 0))} amostras
          {Object.values(mu.agregadas || {}).some((n) => n > 0) && <> · cadência alta: janelas de 50 ms com mín./máx./último</>}
          {mu.tardias > 0 && <> · {mu.tardias} atrasada(s) ignorada(s)</>}
          {mu.sessoes > 1 && <> · {mu.sessoes} sessões do emissor</>}
          {flags.length > 0 && <> · {flags.map(([k, v]) => `${k}=${v}`).join(', ')}</>}
        </p>
      </details>
    </article>
  )
}

function MuList({ entries, selection, onSelect }) {
  return (
    <ul className="inventory-list">
      {entries.map(({ mu, asset }) => (
        <li key={mu.id}>
          <button type="button" aria-pressed={selection === mu.id} onClick={() => onSelect(mu.id)}>
            {asset?.label || mu.id}
            {asset?.label && <small className="mono">{mu.id}</small>}
          </button>
        </li>
      ))}
    </ul>
  )
}

export default function Medicoes({ inventoryHost, onShowSwitch }) {
  const S = useStore()
  const [filter, setFilter] = useState('')
  const [selection, setSelection] = useState()
  const windowMs = (S.limites.historico_s || 60) * 1000
  const assets = new Map((S.catalogo?.assets || []).map((item) => [item.id, item]))
  const switches = new Map([...S.chaves.values()].map((item) => [item.ativo, item]))
  const names = new Map((S.catalogo?.nodes || []).map((item) => [item.id, item.label]))
  const query = filter.trim().toLocaleLowerCase('pt-BR')
  const entries = [...S.mus.values()]
    .sort((a, b) => a.id.localeCompare(b.id))
    .map((mu) => ({ mu, asset: assets.get(mu.ativo), sw: switches.get(mu.ativo) }))
    .filter(({ mu, asset }) => [mu.id, mu.ativo, asset?.label].some((part) => part?.toLocaleLowerCase('pt-BR').includes(query)))
  const linked = entries.filter(({ asset }) => asset)
  const unbound = entries.filter(({ asset }) => !asset)
  const all = selection === null
  const current = entries.find(({ mu }) => mu.id === selection) || entries[0]
  const active = all ? null : current?.mu.id
  const visible = all ? entries : current ? [current] : []
  useEffect(() => {
    if (selection === undefined && active) setSelection(active)
  }, [selection, active])

  return (
    <>
      {inventoryHost && createPortal(
        <div className="inventory">
          <label htmlFor="mu-filter">Medições por casa ou MU</label>
          <input id="mu-filter" type="search" placeholder="Filtrar medições" value={filter} onChange={(event) => setFilter(event.target.value)} />
          <ul className="inventory-list">
            <li><button type="button" aria-pressed={all} onClick={() => setSelection(null)}>Todas as MUs</button></li>
          </ul>
          <MuList entries={linked} selection={active} onSelect={setSelection} />
          {!!unbound.length && (
            <>
              <h3>MUs sem vínculo</h3>
              <MuList entries={unbound} selection={active} onSelect={setSelection} />
            </>
          )}
          <p className="small muted">{int(S.mus.size)} MUs · limite {int(S.limites.max_mus)}</p>
        </div>, inventoryHost)}
      {(all || !current) && <h1 className="view-title">Medições RMS</h1>}
      {S.mus.size === 0 && (
        <div className="card empty">
          <p>Nenhuma MU identificada ainda.</p>
          <p className="muted">O gráfico aparece quando o M3 recebe a primeira medição válida.</p>
        </div>
      )}
      {S.mus.size > 0 && !entries.length && <div className="card empty">Nenhuma medição corresponde ao filtro.</div>}
      {!!visible.length && (
        <div className={all ? 'grid-mu' : 'mu-view'}>
          {visible.map(({ mu, asset, sw }) => <MuPanel key={mu.id} mu={mu} asset={asset} sw={sw} windowMs={windowMs}
            focused={!all} switchName={sw ? names.get(sw.id) || sw.id : null} onShowSwitch={onShowSwitch} />)}
        </div>
      )}
    </>
  )
}
