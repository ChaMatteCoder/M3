import { useEffect, useRef } from 'react'
import * as echarts from 'echarts/core'
import { BarChart, LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, MarkLineComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { serverNow, useStore } from '../store.js'
import { Badge, age, clock, int } from '../format.jsx'
import { Icon } from '../icons.jsx'
import { chartFont } from '../apresentacao.js'

echarts.use([LineChart, BarChart, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent, CanvasRenderer])

// O M4 publica a cada ~500 ms: três períodos sem relatório indicam que ele caiu, não que deixou de haver eventos.
const M4_SILENCIO_MS = 1500
// ISA-101: cinza para o normal, cor só para o anormal (condição atendida agora, M4 sem comunicação).
const DASHES = ['dashed', 'dotted', [8, 3, 2, 3], [2, 4], [12, 4]]

function css(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || '#888'
}

function EChart({ option, height, label }) {
  const el = useRef(null)
  const chart = useRef(null)
  useEffect(() => {
    const c = echarts.init(el.current, null, { renderer: 'canvas' })
    chart.current = c
    const ro = new ResizeObserver(() => c.resize())
    ro.observe(el.current)
    return () => {
      ro.disconnect()
      c.dispose()
    }
  }, [])
  useEffect(() => {
    chart.current?.setOption(option, { notMerge: true, lazyUpdate: true })
  }, [option])
  return <div ref={el} className="chart" style={{ height }} role="img" aria-label={label} />
}

// Por evento (acumulado): total_eventos e total por condição em degraus, no instante de recepção do relatório.
// Cada ponto substitui o anterior (os valores já vêm acumulados); o reinício do M4 corta as linhas.
function acumuladoOption(pontos, f) {
  const text = css('--text')
  const muted = css('--text-muted')
  const grid = css('--grid')
  const warn = css('--warn')
  const ids = []
  const nomes = new Map()
  for (const p of pontos) {
    for (const c of p.condicoes) {
      if (!nomes.has(c.id)) ids.push(c.id)
      nomes.set(c.id, `C${c.id} ${c.expressao}`)
    }
  }
  const total = []
  const porCond = new Map(ids.map((id) => [id, []]))
  let anterior = null
  for (const p of pontos) {
    if (p.reinicio && anterior) {
      total.push([p.t, anterior.total], [p.t, null])
      for (const id of ids) {
        const c = anterior.condicoes.find((x) => x.id === id)
        porCond.get(id).push([p.t, c ? c.total : null], [p.t, null])
      }
    }
    total.push([p.t, p.total])
    for (const id of ids) {
      const c = p.condicoes.find((x) => x.id === id)
      porCond.get(id).push([p.t, c ? c.total : null])          // condição removida: a linha dela termina
    }
    anterior = p
  }
  if (anterior && f.rx_ms > anterior.t) {                       // último valor vale até o último relatório recebido
    total.push([f.rx_ms, anterior.total])
    for (const id of ids) {
      const c = anterior.condicoes.find((x) => x.id === id)
      porCond.get(id).push([f.rx_ms, c ? c.total : null])
    }
  }
  const reinicios = pontos.filter((p, i) => i > 0 && p.reinicio).map((p) => ({ xAxis: p.t }))
  const base = { type: 'line', step: 'end', showSymbol: false, connectNulls: false, animation: false }
  return {
    animation: false,
    textStyle: { fontSize: chartFont() },
    grid: { left: 44, right: 16, top: 26, bottom: 54 },
    tooltip: { trigger: 'axis' },
    legend: { type: 'scroll', bottom: 0, icon: 'rect', itemWidth: 22, itemHeight: 3, textStyle: { color: muted },
      pageTextStyle: { color: muted } },
    xAxis: { type: 'time', splitNumber: 4,
      axisLabel: { color: muted, formatter: '{HH}:{mm}:{ss}', hideOverlap: true }, splitLine: { show: false },
      axisLine: { lineStyle: { color: grid } } },
    yAxis: { type: 'value', minInterval: 1, min: 0, name: 'eventos', nameTextStyle: { color: muted },
      axisLabel: { color: muted }, splitLine: { lineStyle: { color: grid } } },
    series: [
      { ...base, name: 'Total', data: total, lineStyle: { color: text, width: 2.5 }, itemStyle: { color: text },
        markLine: reinicios.length ? { symbol: 'none', silent: true, data: reinicios,
          lineStyle: { color: warn, type: 'solid', width: 2 }, label: { formatter: 'M4 reiniciado', color: warn } } : undefined },
      ...ids.map((id, i) => ({ ...base, name: nomes.get(id), data: porCond.get(id),
        lineStyle: { color: muted, width: 1.5, type: DASHES[i % DASHES.length] }, itemStyle: { color: muted } })),
    ],
  }
}

// Por dispositivo: uma barra por IED com o acumulado do último relatório (por_ied); vermelho só onde há
// condição atendida agora (ieds_ativos).
function dispositivoOption(rows, dev) {
  const muted = css('--text-muted')
  const grid = css('--grid')
  const normal = css('--unknown')
  const bad = css('--bad')
  const ordered = [...rows].reverse()                         // primeiro IED no topo
  return {
    animation: false,
    textStyle: { fontSize: chartFont() },
    grid: { left: 8, right: 40, top: 8, bottom: 24, containLabel: true },
    tooltip: {
      trigger: 'item',
      formatter: (item) => {
        const r = ordered[item.dataIndex]
        const conds = r.porCondicao.map((c) => `C${c.id} ${c.expressao}: ${c.eventos}`).join('<br/>')
        const ativas = r.ativas.length ? `<br/><b>Atendida agora:</b> ${r.ativas.map((c) => `C${c.id}`).join(', ')}` : ''
        return `<b>${dev.name(r.ied, r.mu)}</b> · IED ${r.ied}<br/>${r.eventos} evento(s)${conds ? `<br/>${conds}` : ''}${ativas}`
      },
    },
    xAxis: { type: 'value', minInterval: 1, min: 0, axisLabel: { color: muted }, splitLine: { lineStyle: { color: grid } } },
    yAxis: { type: 'category', data: ordered.map((r) => `IED ${r.ied} · ${dev.name(r.ied, r.mu)}`),
      axisLabel: { color: muted }, axisLine: { lineStyle: { color: grid } } },
    series: [{
      type: 'bar', barMaxWidth: 22, animation: false,
      data: ordered.map((r) => ({ value: r.eventos, itemStyle: { color: r.ativas.length ? bad : normal } })),
      label: { show: true, position: 'right', color: muted },
    }],
  }
}

const HIST = {
  eventos: { icone: 'evento', cls: 'c-bad', texto: 'Evento' },
  ativou: { icone: 'ponto', cls: 'c-warn', texto: 'Ativou' },
  desativou: { icone: 'anel', cls: 'c-ok', texto: 'Desativou' },
  condicao_nova: { icone: 'mais', cls: 'q-unknown', texto: 'Condição nova' },
  condicao_removida: { icone: 'menos', cls: 'q-unknown', texto: 'Condição removida' },
  contadores_reduzidos: { icone: 'reinicio', cls: 'c-warn', texto: 'Contadores reduzidos' },
}

// Nome do dispositivo: casa do catálogo quando o IED tem vínculo (idMU → MU → ativo).
function useDevices(S) {
  const assetOf = new Map((S.catalogo?.mus || []).map((m) => [m.id, m.asset_id]))
  const label = new Map((S.catalogo?.assets || []).map((a) => [a.id, a.label]))
  return {
    name: (ied, mu) => (mu ? label.get(assetOf.get(mu)) || mu : `IED ${ied}`),
    sub: (ied, mu) => (mu ? `${mu} · IED ${ied}` : `IED ${ied} · sem vínculo no catálogo`),
  }
}

function Device({ ied, mu, dev }) {
  return (
    <>
      {dev.name(ied, mu)}
      <div className="small muted mono">{dev.sub(ied, mu)}</div>
    </>
  )
}

function Fonte({ f, dev, pontos }) {
  const silencio = serverNow() - f.rx_ms
  const stale = silencio > M4_SILENCIO_MS
  // Dispositivos: todos que aparecem nas contagens, nas condições ou como ativos em alguma condição.
  const rows = new Map()
  const row = (ied, mu) => {
    if (!rows.has(ied)) rows.set(ied, { ied, mu, eventos: 0, ativas: [], porCondicao: [] })
    return rows.get(ied)
  }
  for (const r of f.por_ied) row(r.ied, r.mu).eventos = r.eventos
  for (const c of f.condicoes) {
    for (const r of c.por_ied) row(r.ied, r.mu).porCondicao.push({ id: c.id, expressao: c.expressao, eventos: r.eventos })
    for (const a of c.ativos) row(a.ied, a.mu).ativas.push(c)
  }
  const devices = [...rows.values()].sort((a, b) => a.ied - b.ied)
  const atendidas = f.condicoes.filter((c) => c.ativos.length)
  const comEvento = devices.filter((r) => r.eventos > 0).length
  return (
    <div className="card">
      <div className="card-head">
        <h3>Relatório do M4 <span className="mono muted small">{f.origem}</span></h3>
        <Badge info={stale ? { icone: 'alerta', cls: 'c-bad', texto: 'M4 sem comunicação' } : { icone: 'ok', cls: 'q-good', texto: 'Atual' }} />
      </div>

      <div className="kpis">
        <div className="kpi">
          <span className="kpi-label">Eventos acumulados</span>
          <span className="kpi-value">{int(f.total)}</span>
          <span className="kpi-sub">contados pelo M4</span>
        </div>
        <div className={atendidas.length ? 'kpi alarm' : 'kpi'}>
          <span className="kpi-label">{atendidas.length > 0 && <Icon name="ponto" />} Condições atendidas agora</span>
          <span className="kpi-value">{atendidas.length} <small>de {f.condicoes.length}</small></span>
          <span className="kpi-sub">{atendidas.length ? atendidas.map((c) => `C${c.id}`).join(', ') : 'nenhuma'}</span>
        </div>
        <div className="kpi">
          <span className="kpi-label">Dispositivos com evento</span>
          <span className="kpi-value">{comEvento} <small>de {devices.length}</small></span>
          <span className="kpi-sub">IEDs no relatório</span>
        </div>
        <div className={stale ? 'kpi alarm' : 'kpi'}>
          <span className="kpi-label">{stale && <Icon name="alerta" />} Último relatório</span>
          <span className="kpi-value kpi-text">{age(f.rx_ms)}</span>
          <span className="kpi-sub">seq {int(f.seq)} · {int(f.recebidos)} recebido(s){f.lacunas > 0 ? ` · ${int(f.lacunas)} perdido(s)` : ''}
            {f.reinicios > 0 ? ` · ${f.reinicios} reinício(s)` : ''}</span>
        </div>
      </div>

      {stale && (
        <div className="note bad small" role="status">Sem relatório do M4 há {Math.round(silencio / 100) / 10} s (mais de 3 períodos):
          o M4 pode ter caído. Os gráficos mostram o último relatório recebido, não ausência de eventos.</div>
      )}

      {atendidas.length > 0 && (
        <ul className="chips mt-s">
          {atendidas.map((c) => (
            <li key={c.id} className="badge c-bad"><Icon name="ponto" /> C{c.id} {c.expressao} · ativa em{' '}
              {c.ativos.map((a) => `IED ${a.ied} (${dev.name(a.ied, a.mu)})`).join(', ')}</li>
          ))}
        </ul>
      )}

      <div className="m4-charts">
        <section>
          <h3>Por evento (acumulado)</h3>
          <p className="small muted">Total e total por condição, na hora em que cada relatório chegou. Cada relatório substitui o
            anterior, sem somar.</p>
          {pontos.length === 0 ? <p className="muted small">Aguardando o primeiro relatório.</p> : (
            <div className="chart-box">
              <EChart option={acumuladoOption(pontos, f)} height={260} label="Eventos acumulados do M4 ao longo do tempo" />
            </div>
          )}
        </section>
        <section>
          <h3>Por dispositivo</h3>
          <p className="small muted">Acumulado por IED no último relatório; em vermelho, o IED com condição atendida agora.</p>
          {devices.length === 0 ? <p className="muted small">Nenhum evento por dispositivo.</p> : (
            <div className="chart-box">
              <EChart option={dispositivoOption(devices, dev)} height={Math.max(260, 40 + devices.length * 34)}
                label="Eventos acumulados do M4 por dispositivo" />
            </div>
          )}
        </section>
      </div>

      <details className="m4-detail">
        <summary>Detalhe por dispositivo e por condição (tabelas)</summary>
        <h3 className="mt">Detalhe por dispositivo</h3>
        {devices.length === 0 ? <p className="muted small">Nenhum evento por dispositivo.</p> : (
          <table>
            <thead><tr><th>Dispositivo</th><th>Eventos</th><th>Condição ativa agora</th></tr></thead>
            <tbody>
              {devices.map((r) => (
                <tr key={r.ied} className={r.ativas.length ? 'row-trip' : ''}>
                  <td><Device ied={r.ied} mu={r.mu} dev={dev} /></td>
                  <td className="mono">{int(r.eventos)}</td>
                  <td>{r.ativas.length === 0 ? <span className="muted">—</span>
                    : r.ativas.map((c) => <span key={c.id} className="badge c-warn"><Icon name="ponto" /> {c.id}: {c.expressao}</span>)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}

        <h3 className="mt">Detalhe por condição</h3>
        {f.condicoes.length === 0 ? <p className="muted small">O M4 não informou condições.</p> : (
          <table>
            <thead><tr><th>#</th><th>Expressão</th><th>Total</th><th>Por dispositivo</th><th>Ativa agora</th></tr></thead>
            <tbody>
              {f.condicoes.map((c) => (
                <tr key={c.id} className={c.ativos.length ? 'row-trip' : ''}>
                  <td className="mono">{c.id}</td>
                  <td className="mono">{c.expressao}</td>
                  <td className="mono">{int(c.total)}</td>
                  <td>{c.por_ied.length === 0 ? <span className="muted">—</span> : (
                    <ul className="chips">
                      {c.por_ied.map((r) => <li key={r.ied} title={dev.sub(r.ied, r.mu)}>{dev.name(r.ied, r.mu)}: {int(r.eventos)}</li>)}
                    </ul>
                  )}</td>
                  <td>{c.ativos.length === 0 ? <span className="muted">não</span>
                    : c.ativos.map((a) => <span key={a.ied} className="badge c-warn" title={dev.sub(a.ied, a.mu)}><Icon name="ponto" /> {dev.name(a.ied, a.mu)}</span>)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </details>
    </div>
  )
}

function describe(e, dev) {
  const cond = e.condicao != null ? `condição ${e.condicao} (${e.expressao})` : ''
  switch (e.tipo) {
    case 'eventos':
      return <>+{int(e.novos)} evento(s) na <b>{dev.name(e.ied, e.mu)}</b> · {cond} · {int(e.total)} no total</>
    case 'ativou':
      return <>{cond} ativa na <b>{dev.name(e.ied, e.mu)}</b></>
    case 'desativou':
      return <>{cond} deixou de estar ativa na <b>{dev.name(e.ied, e.mu)}</b></>
    case 'condicao_nova':
      return <>{cond} passou a constar no relatório ({int(e.total)} evento(s))</>
    case 'condicao_removida':
      return <>{cond} saiu do relatório</>
    case 'contadores_reduzidos':
      return <>total caiu de {int(e.antes)} para {int(e.depois)} (contadores zerados no M4?)</>
    default:
      return e.tipo
  }
}

export default function EventosM4() {
  const S = useStore()
  const dev = useDevices(S)
  const fontes = [...S.m4.fontes.values()]
  const mudancas = (
    <div className="card">
      <div className="card-head">
        <h3>Mudanças observadas</h3>
        {S.m4.historico.length > 0 && (
          <span className="feed-count">
            {S.m4.historico.length > 80 ? `80 mais recentes de ${S.m4.historico.length}` : `${S.m4.historico.length} registradas`}
          </span>
        )}
      </div>
      {S.m4.historico.length === 0 ? <p className="muted small">Nenhuma mudança desde que o M3 começou a receber.</p> : (
        <ul className="plain small feed tall">
          {[...S.m4.historico].reverse().slice(0, 80).map((e) => (
            <li key={e.n}>
              <span className="mono">{clock(e.t)}</span> <Badge info={HIST[e.tipo]} /> {describe(e, dev)}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
  const nota = (
    <p className="small muted mt">As contagens são do M4, que avalia as condições. O M3 só mostra o último relatório e registra
      o que mudou de um relatório para o seguinte.</p>
  )
  if (fontes.length === 0) {
    return (
      <div className="grid-two">
        <div>
          <div className="card">
            <h3>Nenhum relatório do M4 recebido</h3>
            <p className="small muted">O M4 envia o relatório por UDP para a porta 5003 do M3 (na rede do grupo, a 5004 também é
              aceita), a cada ~500 ms, no formato
              {' '}<span className="mono">{'{"origem":"M4","seq":…,"total_eventos":…,"por_ied":{…},"condicoes":[…]}'}</span>.</p>
          </div>
          {nota}
        </div>
        {mudancas}
      </div>
    )
  }
  // Painel: indicadores e gráficos de cada M4 no topo; a lista de mudanças logo abaixo, com rolagem própria.
  return (
    <div className="col">
      {fontes.map((f) => <Fonte key={f.host} f={f} dev={dev} pontos={S.m4.serie.filter((p) => p.fonte === f.host)} />)}
      {mudancas}
      {nota}
    </div>
  )
}
