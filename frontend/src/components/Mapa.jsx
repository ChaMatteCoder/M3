import { useEffect, useMemo, useRef, useState } from 'react'
import L from 'leaflet'
import { S as STORE, useStore } from '../store.js'
import { Badge, CEP_KIND, COD_EVENTO_CEP, SYNC_CEP, age, clock, int } from '../format.jsx'
import { Icon } from '../icons.jsx'

const PALETTE = ['#C0392B', '#8E44AD', '#D35400', '#1565C0', '#00897B', '#6D4C41', '#AD1457', '#2E7D32', '#5E35B1', '#EF6C00']

const FETCH_BUDGET = 200000 // casas buscadas para desenho (pontos + grade)
const CELL_DEG = 0.0005     // ~55 m: célula da grade de agrupamento de alarmes grandes

function colorOf(key, order) {
  return PALETTE[(order.get(key) ?? 0) % PALETTE.length]
}

// Busca paginada e versionada das casas de um alarme. Resposta de versão antiga não é aplicada.
async function fetchHouses(key, versao) {
  const casas = []
  const multiplos = new Map()
  let offset = 0
  let parcial = false
  for (;;) {
    const res = await fetch(`/api/cep/houses?key=${encodeURIComponent(key)}&offset=${offset}&limit=5000`)
    if (!res.ok) return null
    const page = await res.json()
    if (page.versao !== versao) return null
    if (page.pendente) return { versao, casas: [], multiplos, pendente: true }
    parcial = !!page.parcial
    for (const c of page.casas) casas.push(c)
    for (const [id, n] of page.multiplos) multiplos.set(id, n)
    offset += page.casas.length
    if (!page.casas.length || offset >= page.total) break
  }
  return { versao, casas, multiplos, pendente: false, parcial }
}

export default function Mapa() {
  const S = useStore()
  const el = useRef(null)
  const map = useRef(null)
  const layers = useRef(null)
  const tiles = useRef(null)
  const inflight = useRef(new Set())
  const [online, setOnline] = useState(false)
  const [houses, setHouses] = useState(new Map())
  const [hidden, setHidden] = useState(() => new Set())
  const [forced, setForced] = useState(() => new Set())
  const [base, setBase] = useState({ ok: null, prov: null })
  const budget = S.limites.marcadores_visiveis || 5000

  const alarms = useMemo(
    () => [...S.cep.alarmes.values()].sort((a, b) => a.producer.localeCompare(b.producer) || a.id - b.id),
    [S.version], // eslint-disable-line react-hooks/exhaustive-deps
  )
  const order = useMemo(() => new Map(alarms.map((a, i) => [a.key, i])), [alarms])

  // Como cada alarme aparece: casas individuais enquanto cabem no orçamento de marcadores;
  // alarmes grandes (até 20.000 casas no perfil CEP 0.5) aparecem agrupados em grade.
  const plan = useMemo(() => {
    let used = 0
    let fetched = 0
    const shown = []
    const modes = new Map()
    const omitted = []
    for (const a of alarms) {
      const n = a.n_casas || 0
      if (!n || hidden.has(a.key)) {
        if (n) omitted.push(a.key)
        continue
      }
      if (fetched + n > FETCH_BUDGET && !forced.has(a.key)) {
        omitted.push(a.key)
        continue
      }
      const mode = used + n <= budget ? 'pontos' : 'grade'
      if (mode === 'pontos') used += n
      fetched += n
      shown.push(a)
      modes.set(a.key, mode)
    }
    return { shown, modes, omitted, used, fetched }
  }, [alarms, hidden, forced, budget])

  const shownSig = plan.shown.map((a) => `${a.key}@${a.versao}:${plan.modes.get(a.key)}`).join('|')
  const circleSig = alarms.map((a) => `${a.key}@${a.versao}:${a.centro}:${a.raio_m}`).join('|') + '#' + shownSig
  const geoSig = [...S.geo.values()].map((e) => `${e.key}:${e.repeticoes}`).join('|') + '#' + (S.catalogo?.revision || '')

  // Inicialização do mapa: base local (IBGE), recorte de demonstração e camadas.
  useEffect(() => {
    const area = STORE.area
    const center = area ? [area.centroInicial.lat, area.centroInicial.lon] : [-18.919, -48.277]
    const m = L.map(el.current, { preferCanvas: true, zoomSnap: 0.5 }).setView(center, 14)
    map.current = m
    m.attributionControl.setPrefix('Leaflet')
    const renderer = L.canvas({ padding: 0.3 })
    layers.current = {
      renderer,
      assets: L.layerGroup().addTo(m),
      geo: L.layerGroup().addTo(m),
      circles: L.layerGroup().addTo(m),
      houses: L.layerGroup().addTo(m),
    }
    if (area) {
      const b = area.limitesGeracaoCasas
      L.rectangle([[b.latMin, b.lonMin], [b.latMax, b.lonMax]], {
        color: '#007D8A', weight: 2, dashArray: '6 6', fill: false, interactive: false,
      }).addTo(m).bindTooltip('Recorte de demonstração M3–M5 (não é limite oficial)')
    }
    fetch('/api/basemap')
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error('sem base'))))
      .then((geo) => {
        L.geoJSON(geo, {
          style: { color: '#17384C', weight: 2, fillColor: '#17384C', fillOpacity: 0.04 }, interactive: false,
        }).addTo(m)
        m.attributionControl.addAttribution('Contorno municipal: IBGE')
        setBase((s) => ({ ...s, ok: true }))
      })
      .catch(() => setBase((s) => ({ ...s, ok: false })))
    fetch('/api/basemap/provenance').then((r) => (r.ok ? r.json() : null)).then((p) => setBase((s) => ({ ...s, prov: p })))
    return () => m.remove()
  }, [])

  // Camada online opcional (desligada por padrão: a demonstração não depende de rede externa).
  useEffect(() => {
    const m = map.current
    if (!m) return
    if (online && !tiles.current) {
      tiles.current = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19, attribution: '© OpenStreetMap contributors',
      }).addTo(m)
      tiles.current.bringToBack()
    } else if (!online && tiles.current) {
      tiles.current.remove()
      tiles.current = null
    }
  }, [online])

  // Ativos do catálogo e eventos geográficos canônicos (até 16 ativos por evento).
  useEffect(() => {
    const lg = layers.current
    if (!lg) return
    lg.assets.clearLayers()
    lg.geo.clearLayers()
    const affected = new Map()
    for (const ev of S.geo.values()) for (const a of ev.localizados) {
      if (!affected.has(a.id)) affected.set(a.id, [])
      affected.get(a.id).push(ev)
    }
    for (const asset of S.catalogo?.assets || []) {
      if (!asset.position) continue
      const evs = affected.get(asset.id)
      L.circleMarker([asset.position.lat, asset.position.lon], {
        renderer: lg.renderer, radius: evs ? 10 : 7, weight: 3, color: '#17384C',
        fillColor: evs ? '#F4B400' : '#FFFFFF', fillOpacity: 1,
      }).bindTooltip(`${asset.label} (${asset.id})${evs ? ` — afetado por ${evs.map((e) => e.id).join(', ')}` : ''}`,
        { permanent: true, direction: 'right', className: 'asset-tip' }).addTo(lg.assets)
    }
  }, [geoSig]) // eslint-disable-line react-hooks/exhaustive-deps

  // Regiões resumidas (centro/raio) de todos os alarmes CEP.
  useEffect(() => {
    const lg = layers.current
    if (!lg) return
    lg.circles.clearLayers()
    const shownKeys = new Set(plan.shown.map((a) => a.key))
    for (const a of alarms) {
      if (!a.centro) continue
      L.circle(a.centro, {
        renderer: lg.renderer, radius: a.raio_m || 50, color: colorOf(a.key, order), weight: 2,
        fillOpacity: 0.06, dashArray: shownKeys.has(a.key) ? undefined : '4 6',
      }).bindTooltip(`Alarme ${a.id} (${a.producer}) — ${int(a.n_casas)} casas · região resumida`).addTo(lg.circles)
    }
  }, [circleSig]) // eslint-disable-line react-hooks/exhaustive-deps

  // Busca de detalhes das casas para os alarmes exibidos.
  useEffect(() => {
    for (const a of plan.shown) {
      const cached = houses.get(a.key)
      const tag = `${a.key}@${a.versao}`
      if ((cached && cached.versao === a.versao) || inflight.current.has(tag)) continue
      inflight.current.add(tag)
      fetchHouses(a.key, a.versao).then((data) => {
        inflight.current.delete(tag)
        const current = STORE.cep.alarmes.get(a.key)
        if (!data || !current || current.versao !== data.versao) return
        setHouses((prev) => new Map(prev).set(a.key, data))
      })
    }
  }, [shownSig, houses]) // eslint-disable-line react-hooks/exhaustive-deps

  // Casas no mapa (Canvas): pontos individuais ou grade agrupada; "não confirmada" = contorno tracejado.
  useEffect(() => {
    const lg = layers.current
    if (!lg) return
    lg.houses.clearLayers()
    for (const a of plan.shown) {
      const data = houses.get(a.key)
      if (!data || data.versao !== a.versao) continue
      const color = colorOf(a.key, order)
      if (plan.modes.get(a.key) === 'grade') {
        const cells = new Map()
        for (const [id, lat, lon, unconf] of data.casas) {
          const k = `${Math.floor(lat / CELL_DEG)}:${Math.floor(lon / CELL_DEG)}`
          let c = cells.get(k)
          if (!c) cells.set(k, (c = { lat: 0, lon: 0, n: 0, u: 0, multi: 0 }))
          c.lat += lat
          c.lon += lon
          c.n += 1
          if (unconf) c.u += 1
          if (data.multiplos.has(id)) c.multi += 1
        }
        for (const c of cells.values()) {
          L.circleMarker([c.lat / c.n, c.lon / c.n], {
            renderer: lg.renderer, radius: Math.min(16, 4 + 2.2 * Math.log2(c.n)), weight: c.multi ? 2 : 1,
            color: c.multi ? '#000' : color, fillColor: color, fillOpacity: c.u === c.n ? 0.15 : 0.55,
            dashArray: c.u ? '3 3' : undefined,
          }).bindTooltip(`Alarme ${a.id}: ${int(c.n)} casas neste grupo (~55 m)`
            + (c.u ? ` · ${int(c.u)} não confirmada(s)` : '') + (c.multi ? ` · ${int(c.multi)} em outro alarme também` : ''))
            .addTo(lg.houses)
        }
        continue
      }
      for (const [id, lat, lon, unconf] of data.casas) {
        const multi = data.multiplos.get(id)
        L.circleMarker([lat, lon], {
          renderer: lg.renderer, radius: multi ? 4.5 : 3, weight: multi ? 2 : unconf ? 1.2 : 0.5,
          color: multi ? '#000' : color, fillColor: color, fillOpacity: unconf ? 0.1 : 0.85,
          dashArray: unconf ? '2 2' : undefined,
        }).bindTooltip(`Casa ${id} · alarme ${a.id}${unconf ? ' · não confirmada na versão parcial mais recente' : ''}`
          + (multi ? ` · em ${multi} alarmes ativos` : '')).addTo(lg.houses)
      }
    }
  }, [shownSig, houses]) // eslint-disable-line react-hooks/exhaustive-deps

  // Limpeza do cache de detalhes de alarmes encerrados.
  useEffect(() => {
    const keys = new Set(alarms.map((a) => a.key))
    if ([...houses.keys()].some((k) => !keys.has(k))) {
      setHouses((prev) => new Map([...prev].filter(([k]) => keys.has(k))))
    }
  }, [alarms]) // eslint-disable-line react-hooks/exhaustive-deps

  function toggle(a) {
    const isShown = plan.shown.includes(a)
    const h = new Set(hidden)
    const f = new Set(forced)
    if (isShown) {
      h.add(a.key)
      f.delete(a.key)
    } else {
      h.delete(a.key)
      f.add(a.key)
    }
    setHidden(h)
    setForced(f)
  }

  function focus(a) {
    if (a.centro && map.current) map.current.fitBounds(L.latLng(a.centro).toBounds((a.raio_m || 100) * 2.4))
  }

  function home() {
    const b = STORE.area?.limitesGeracaoCasas
    if (b && map.current) map.current.fitBounds([[b.latMin, b.lonMin], [b.latMax, b.lonMax]])
  }

  const meta = S.cep.meta
  const loading = plan.shown.filter((a) => (houses.get(a.key)?.versao ?? -1) !== a.versao && a.n_casas)
  const totalLinks = alarms.reduce((s, a) => s + (a.n_casas || 0), 0)

  return (
    <div className="grid-map">
      <section className="card map-card">
        <div className="card-head">
          <h3>Mapa — Uberlândia (recorte de demonstração)</h3>
          <div className="actions small">
            <button className="btn ghost sm" onClick={home}>Centralizar recorte</button>
            <label className="check"><input type="checkbox" checked={online} onChange={(e) => setOnline(e.target.checked)} />
              ruas (OpenStreetMap, requer internet)</label>
          </div>
        </div>
        <div ref={el} className="map" role="region" aria-label="Mapa dos eventos do M5" />
        <div className="legend small">
          <span><span className="dot" style={{ background: '#C0392B' }} /> casa afetada (cor por alarme)</span>
          <span><span className="dot ring" /> casa em mais de um alarme ativo</span>
          <span><span className="dot unconf" /> não confirmada (versão parcial)</span>
          <span><span className="dot group" /> grupo de casas (~55 m) de alarme grande</span>
          <span><span className="circle-ico" /> região resumida (centro/raio — não prova que todo o interior está afetado)</span>
          <span><span className="dot asset" /> ativo do catálogo (amarelo = afetado por evento canônico)</span>
          <span><span className="rect-ico" /> recorte M3–M5</span>
        </div>
        <p className="small muted">
          {base.ok === false ? <><Icon name="alerta" /> Base cartográfica local ausente: </> : 'Base local: '}
          {base.prov ? `${base.prov.conteudo} — ${base.prov.fonte}, obtida em ${base.prov.obtido_em}.` : 'contorno municipal do IBGE.'}
          {' '}Casas individuais: {int(plan.used)} de no máximo {int(budget)}
          {plan.modes && [...plan.modes.values()].includes('grade') && <> · alarmes grandes agrupados em grade</>}
          {plan.omitted.length > 0 && <b> · {plan.omitted.length} alarme(s) sem detalhe no mapa (todos continuam listados ao lado)</b>}
          {loading.length > 0 && <> · carregando detalhes de {loading.length} alarme(s)…</>}
        </p>
      </section>

      <aside className="col">
        <div className="card">
          <h3>Sincronização CEP (M5)</h3>
          {(meta?.produtores || []).map((p) => (
            <div key={p.id} className="producer">
              <div><b>{p.id}</b> <Badge info={SYNC_CEP[p.qualidade]} /></div>
              <div className="small muted">
                sessão {p.sessao ? <span className="mono">{p.sessao.slice(0, 13)}…</span> : '—'} · manifesto numMsg {p.manifesto_n ?? '—'}
                {p.idade_sync_s != null && <> · último {p.idade_sync_s} s atrás</>}
              </div>
              <div className="small">{p.alarmes_ativos} alarme(s) · {int(p.vinculos_casa_alarme)} vínculos casa–alarme · {int(p.casas_distintas)} casas distintas</div>
              {p.qualidade === 'degradada' && <div className="small warn-text">Sem SESSAO_CEP recente: alarmes preservados com idade; silêncio não encerra ocorrências.</div>}
            </div>
          ))}
          {meta && <div className="small muted">adaptador CEP: {meta.isolamento} · montagens abertas {meta.montagens_abertas} · versões parciais {meta.estatisticas.versoes_parciais || 0} · expiradas {meta.estatisticas.montagens_expiradas || 0} · partes duplicadas {meta.estatisticas.cep_parte_duplicada || 0} · sem ACK ao M5</div>}
        </div>

        <div className="card">
          <h3>Alarmes ativos <span className="muted small">({alarms.length} · {int(totalLinks)} casas)</span></h3>
          {alarms.length === 0 ? <p className="muted">Nenhum alarme CEP ativo.</p> : (
            <ul className="alarms">
              {alarms.map((a) => {
                const shown = plan.shown.includes(a)
                return (
                  <li key={a.key} className={a.estado === 'pendente' ? 'pend' : ''}>
                    <span className="swatch" style={{ background: colorOf(a.key, order) }} />
                    <div className="grow">
                      <button className="link" onClick={() => focus(a)}>Alarme {a.id}</button>
                      <span className="muted small"> {a.producer}</span>
                      {a.estado === 'pendente'
                        ? <span className="badge c-warn"><Icon name="alerta" /> pendente de geometria</span>
                        : <span className="badge c-bad"><Icon name="ponto" /> ativo</span>}
                      {a.parcial && <span className="badge c-warn" title="Versão encerrada por prazo sem todas as partes"><Icon name="alerta" /> incompleto: {int(a.partes_recebidas)} de {int(a.partes)} partes</span>}
                      <div className="small">
                        {a.n_casas != null ? `${int(a.n_casas)} casas` : 'casas ainda não recebidas'}
                        {a.cod_evento != null && <> · {COD_EVENTO_CEP[a.cod_evento] || `código ${a.cod_evento}`}</>}
                        {' '}· numMsg {a.versao}{a.partes ? ` · ${a.partes} parte(s)` : ''}
                        {a.qtd_pacotes != null && <> · {int(a.qtd_pacotes)} pacotes de queda</>}
                        {a.nao_confirmadas > 0 && <> · <span className="warn-text">{int(a.nao_confirmadas)} não confirmada(s)</span></>}
                        {plan.modes.get(a.key) === 'grade' && <> · agrupado no mapa</>}
                      </div>
                      <div className="small muted">
                        aberto {clock(a.aberto_ms)} · atualizado {age(a.atualizado_ms)} ({a.atualizacoes}×)
                        {a.delta_casas && (a.delta_casas[0] || a.delta_casas[1]) && a.atualizacoes > 1
                          ? ` · última: +${a.delta_casas[0]} / −${a.delta_casas[1]} casas` : ''}
                      </div>
                    </div>
                    {a.n_casas ? (
                      <label className="check small"><input type="checkbox" checked={shown} onChange={() => toggle(a)} /> casas</label>
                    ) : null}
                  </li>
                )
              })}
            </ul>
          )}
        </div>

        <div className="card">
          <h3>Eventos do contrato canônico</h3>
          {S.geo.size === 0 ? <p className="muted small">Nenhum geographic_event recebido.</p> : (
            <ul className="plain small feed">
              {[...S.geo.values()].reverse().slice(0, 20).map((e) => (
                <li key={e.key}>
                  <b>{e.id}</b> · código {e.codigo}{e.tipo ? ` (${e.tipo})` : ''} · {clock(e.rx_ms)}
                  {e.repeticoes > 0 && ` · repetido ${e.repeticoes}×`}
                  <div>{e.localizados.map((a) => a.rotulo).join(', ') || '—'}</div>
                  {e.pendentes.length > 0 && <div className="warn-text"><Icon name="alerta" /> localização pendente: {e.pendentes.join(', ')}</div>}
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="card">
          <h3>Transições CEP</h3>
          <ul className="plain small hist">
            {[...S.cep.historico].reverse().slice(0, 40).map((h, i) => (
              <li key={i}>
                <span className="mono">{clock(h.t)}</span> {CEP_KIND[h.kind] || h.kind}
                {h.alarme != null && <> · alarme {h.alarme}</>}
                {h.versao != null && <> · numMsg {h.versao}</>}
                {h.casas != null && <> · {int(h.casas)} casas</>}
                {(h.kind === 'fim_parada' || h.kind === 'fim_sincronizacao' || h.kind === 'sessao_substituida') && (
                  <div className="muted">{h.detalhe}</div>
                )}
              </li>
            ))}
          </ul>
        </div>
      </aside>
    </div>
  )
}
