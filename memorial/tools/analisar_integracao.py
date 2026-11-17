"""Analise offline do perfil CEP acordado e hipoteses de recursos. Nao abre UDP, UI ou um M6.

O codec em partes abaixo demonstra tamanhos e montagem dos exemplos sinteticos.
O formato foi aceito pelo M5 em S-06; implementacao e capacidade nao foram ensaiadas.
"""
from pathlib import Path
import copy
import json
import math

ROOT = Path(__file__).resolve().parents[1]
PROFILE = json.loads((ROOT/'contratos/profiles/m5_cep_v0_4.json').read_text())
LIMITS = PROFILE['proposed_limits']
AREA = json.loads((ROOT/'contratos/config/area.demo.m3_m5.json').read_text())
OUT = ROOT/'contratos/examples_cep'
OUT.mkdir(exist_ok=True)


def wire(x):
    return json.dumps(x,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')


def message(n):
    houses=[{'id':1021+i,'lat':round(-18.919+(i//32-16)*.0001,6),
             'lon':round(-48.277+(i%32-16)*.0001,6)} for i in range(n)]
    return {'tipo':'ALARME_CEP','idSessao':'c1a7e3b2-6d0f-4a8e-9b51-2f6c0d9e7a14',
            'idAlarme':7,'numMsg':41,'regra':1,'codEvento':1,'qtdPacotes':n+n//2,
            'idsCasas':[x['id'] for x in houses],'casas':houses,
            'centroLat':-18.919,'centroLon':-48.277,'raioM':300,
            'timestamp':'2026-10-29T18:30:00Z'}


def split_example(msg):
    """Reserva tres digitos para os indices; cada datagrama e JSON completo."""
    assert len(wire(msg))<=LIMITS['logical_message_bytes']
    assert 1<=len(msg['casas'])<=LIMITS['houses_per_alarm']
    base={k:v for k,v in msg.items() if k not in ('casas','idsCasas')}
    parts=[];chunk=[]
    def payload(houses):
        return {**base,'parte':128,'totalPartes':128,
                'idsCasas':[x['id'] for x in houses],'casas':houses}
    for house in msg['casas']:
        candidate=chunk+[house]
        if len(candidate)>16 or len(wire(payload(candidate)))>LIMITS['udp_json_bytes']:
            if not chunk:raise ValueError('Uma casa/metadados nao cabem no datagrama')
            parts.append(payload(chunk));chunk=[house]
        else:chunk=candidate
    if chunk:parts.append(payload(chunk))
    if len(parts)>LIMITS['parts_per_message']:raise ValueError('Partes excedidas')
    for i,p in enumerate(parts,1):p['parte']=i;p['totalPartes']=len(parts)
    assert all(len(wire(p))<=LIMITS['udp_json_bytes'] for p in parts)
    return parts


def assemble_example(parts):
    """Oraculo offline: exige um conjunto completo e sem partes conflitantes."""
    unique={}
    for p in parts:
        i=p['parte']
        if i in unique and wire(p)!=wire(unique[i]):raise ValueError('Parte conflitante')
        unique[i]=p
    first=next(iter(unique.values()))
    total=first['totalPartes']
    if set(unique)!=set(range(1,total+1)):raise ValueError('Conjunto incompleto')
    ignored={'parte','totalPartes','casas','idsCasas'}
    common={k:v for k,v in first.items() if k not in ignored}
    houses=[]
    for i in range(1,total+1):
        p=unique[i]
        if p['totalPartes']!=total or {k:v for k,v in p.items() if k not in ignored}!=common:
            raise ValueError('Metadados divergentes')
        if p['idsCasas']!=[h['id'] for h in p['casas']]:raise ValueError('IDs divergentes')
        houses.extend(p['casas'])
    if len({h['id'] for h in houses})!=len(houses):raise ValueError('Casa repetida')
    return {**common,'idsCasas':[h['id'] for h in houses],'casas':houses}


def save(name,x):
    (OUT/name).write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')


rows=[]
for n in (50,1000):
    m=message(n);parts=split_example(m)
    assert assemble_example(list(reversed(parts))+[parts[0]])==m
    try:assemble_example(parts[:-1])
    except ValueError:pass
    else:raise AssertionError('Montagem incompleta admitida')
    b=AREA['limitesGeracaoCasas']
    assert all(b['latMin']<=h['lat']<=b['latMax'] and b['lonMin']<=h['lon']<=b['lonMax'] for h in m['casas'])
    assert len(m['idsCasas'])==len(set(m['idsCasas']))==n
    sizes=[len(wire(p)) for p in parts]
    network=sum(sizes)+66*len(parts)
    rows.append({'houses':n,'logical_bytes':len(wire(m)),'datagrams':len(parts),
                 'maximum_json_datagram_bytes':max(sizes),'sum_udp_json_bytes':sum(sizes),
                 'network_equivalent_bytes_no_ack':network,
                 'reserved_mbps_at_1_update_per_second':network*8/1e6*2,
                 'reserved_mbps_at_10_updates_per_second':network*8/1e6*2*10,
                 'input_cpu_fraction_if_1ms_per_datagram_at_1_update_per_second':len(parts)*.001,
                 'input_cpu_fraction_if_1ms_per_datagram_at_10_updates_per_second':len(parts)*.01})
    save(f'alarme_{n}_casas.json',m)
    if n==50:
        save('parte_exemplo.json',parts[0])
        update=copy.deepcopy(m);update.update(tipo='ATUALIZACAO_CEP',numMsg=42)
        update['casas']=update['casas'][:-1];update['idsCasas']=update['idsCasas'][:-1]
        save('atualizacao_49_casas.json',update)
        short=copy.deepcopy(update);short['casas']=short['casas'][:2];short['idsCasas']=short['idsCasas'][:2]
        save('atualizacao_2_casas.json',short)
        save('alarme_adicional_2_casas.json',{**short,'tipo':'ALARME_CEP','idAlarme':8,'numMsg':44})
for rule,name in [(0,'fim_por_parada.json'),(2,'fim_por_retomada.json')]:
    save(name,{'tipo':'FIM_ALARME_CEP','idSessao':message(1)['idSessao'],
               'idAlarme':7,'numMsg':43,'regra':rule,'parte':1,'totalPartes':1,'timestamp':'2026-10-29T18:42:10Z'})

start={'tipo':'INICIO_SESSAO_CEP','idSessao':message(1)['idSessao'],
       'numMsg':1,'parte':1,'totalPartes':1,'timestamp':'2026-10-29T18:30:00Z'}
save('inicio_sessao.json',start)
assert len(wire(start))<=LIMITS['udp_json_bytes']
assert rows[0]['datagrams']==4 and rows[1]['datagrams']==63
capacity=[]
for alarms in (50,100):
    rate=alarms  # One logical update per alarm per second; ALARME/FIM bursts are additional.
    parts=math.ceil(1000/16)
    dgrams=rate*parts
    data=dgrams*(LIMITS['udp_json_bytes']+66)
    capacity.append({'active_alarms':alarms,'house_alarm_links':alarms*1000,
        'logical_updates_per_second':rate,'parts_per_update_reference':parts,
        'data_datagrams_per_second':dgrams,'acknowledgements_per_second':0,
        'data_upper_mbps':data*8/1e6,
        'total_network_upper_mbps':data*8/1e6,
        'reserved_network_upper_mbps':2*data*8/1e6,
        'cpu_fraction_at_old_1ms_per_part':dgrams*.001,
        'average_service_us_for_70_percent_cep_cpu':.7/dgrams*1e6,
        'backend_active_houses_budget_mib':alarms*1000*512/1024**2,
        'browser_full_houses_budget_mib':alarms*1000*1024/1024**2,
        'completed_ids_for_120_seconds_with_20pct_margin':math.ceil(rate*120*1.2),
        'fragment_debug_log_30min_mib_at_80bytes':dgrams*80*1800/1024**2,
        'logical_log_30min_mib_at_80bytes':rate*80*1800/1024**2})
    assert capacity[-1]['completed_ids_for_120_seconds_with_20pct_margin']<=LIMITS['m5_completed_message_cache_entries']
mi=1024**2
memory={'raw_assembly_capacity_mib':LIMITS['parallel_assemblies']*LIMITS['parts_per_message']*LIMITS['udp_json_bytes']/mi,
        'active_houses_backend_hypothesis_mib':LIMITS['active_alarms']*LIMITS['houses_per_alarm']*512/mi,
        'cep_completed_cache_hypothesis_mib':LIMITS['m5_completed_message_cache_entries']*512/mi,
        'four_maximum_ui_delta_buffers_mib':4*LIMITS['ui_delta_bytes']/mi,
        'two_maximum_ui_snapshot_buffers_mib':2*LIMITS['ui_snapshot_bytes']/mi,
        'active_houses_browser_hypothesis_mib':LIMITS['active_alarms']*LIMITS['houses_per_alarm']*1024/mi}
report={'scope':'Offline arithmetic and example packetization for the agreed CEP format. No product/network/map tests.',
        'status':'CEP profile 0.4, no acknowledgements/retransmissions; resource hypotheses unproven',
        'source_estimate':'M5 interface reference: approximately 3-54 KB; computed sizes refer to synthetic fixtures only.',
        'rows':rows,'limits_candidate':LIMITS,'memory_hypotheses':memory,
        'urgent_reference_sensitivity':{'mus':10,'packets_per_second_per_mu':1000,
          'packets_per_second':10000,'cpu_fraction_if_1ms_each':10,
          'status':'ten-MU sensitivity using M1 specified urgent cadence; not measured; old average-cost model cannot support this load'},
        'reassembly_example_properties':['all houses within demonstration rectangle','whole-message IDs consistent',
          'JSON datagrams fit 1200 bytes','reversed order and repeated part reconstruct same snapshot',
          'missing part is not accepted by the offline oracle'],
        'product_tests_executed':0, 'capacity_scenarios':capacity,
        'sizing_notes':['1200-byte part limit includes UTF-8 metadata; 16 houses is approximate, not a universal packing rule',
            '3150 parts/s = 50 updates/s times 63 parts; 3000/s is the peer approximate estimate',
            '50 logical updates/s excludes unquantified ALARME/FIM/start bursts',
            '100 alarms is design margin requested by peer, not measured product support',
            'CPU threshold is amortized and must include all CEP work; no service times measured',
            'No CEP acknowledgements or retransmissions; the receiver uses a 1-second assembly deadline']}
long_message=message(1000)
for i,house in enumerate(long_message['casas']):
    house['id']=1000000000000+i
    house['lat']+=.00000001234567
    house['lon']+=.00000002345678
long_message['idsCasas']=[house['id'] for house in long_message['casas']]
long_parts=split_example(long_message)
assert assemble_example(list(reversed(long_parts)))==long_message
report['socket_buffer_design']={'requested_bytes':4194304,'minimum_bytes':262144,'effective_bytes':None,'measurement_status':'requires Windows runtime test','logical_burst_63_parts_bytes':63*1200,'payload_only_pause_cover_ms_at_3150_parts_per_second':262144/(3150*1200)*1000}
report['producer_internal_telemetry']={'packets_per_10_seconds':300000,'packets_per_second':30000,'reaches_m3':False}
report['long_id_precision_sensitivity']={'scope':'extra synthetic values, not M5 real packets',
    'logical_bytes':len(wire(long_message)),'parts':len(long_parts),
    'maximum_part_bytes':max(len(wire(v)) for v in long_parts)}
# Sincronização periódica: controle completo e separado das partes de alarme.
session={'tipo':'SESSAO_CEP','idSessao':message(1)['idSessao'],'numMsg':120,
         'idsAlarmesAtivos':[7,8],'timestamp':'2026-10-30T21:10:00Z'}
save('sessao_ativa.json',session)
save('sessao_vazia.json',{**session,'numMsg':121,'idsAlarmesAtivos':[]})
maximum={**session,'numMsg':2147483647,'idsAlarmesAtivos':list(range(2147483548,2147483648))}
save('sessao_100_ids.json',maximum)
assert len(wire(maximum))<=LIMITS['session_manifest_max_bytes']
report['periodic_sync']={'period_seconds':10,'manifest_datagrams_per_second':.1,
 'normal_manifest_json_bytes':len(wire(session)),
 'empty_manifest_json_bytes':len(wire({**session,'numMsg':121,'idsAlarmesAtivos':[]})),
 'synthetic_100_10digit_ids_json_bytes':len(wire(maximum)),
 'maximum_id_digits_in_sensitivity':10,
 'control_receive_limit_bytes':LIMITS['session_manifest_max_bytes'],
 'quiet_50_alarms_reference_parts_per_second':50*63/10,
 'quiet_100_alarms_reference_parts_per_second':100*63/10,
 'hard_recovery_deadline_guaranteed':False,
 'stale_seconds_candidate':LIMITS['cep_sync_stale_seconds']}
report['m1_source_sensitivity']={'source':'S-09 plus ten-MU scenario from S-10',
 'mus':10,'rms_channels_per_mu':3,'normal_datagrams_per_second':100,
 'urgent_datagrams_per_second':10000,'urgent_rms_values_per_second':30000,
 'internal_adc_samples_per_second_per_phase':7680,
 'internal_adc_is_m3_network_rate':False,
 'urgent_plus_peer_cep_datagrams_per_second':13150,
 'average_service_us_for_70_percent_one_cpu':.7/13150*1e6,
 'rms_bucket_seconds_candidate':.05,'maximum_extrema_points_per_bucket':3,
 'points_per_series_60_seconds':3601,'points_10_mus_3_channels':108030,
 'status':'calculated thresholds and bounded-retention design; no measured runtime'}
(ROOT/'calculos/integracao_m5.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
macros=[]
for label,row in zip(['Fifty','Thousand'],rows):
    for key,v in [('Bytes',row['logical_bytes']),('Parts',row['datagrams']),('MaxPart',row['maximum_json_datagram_bytes'])]:
        macros.append('\\newcommand{\\Cep'+label+key+'}{'+str(v)+'}')
    for key,v in [('RateOne',row['reserved_mbps_at_1_update_per_second']),('RateTen',row['reserved_mbps_at_10_updates_per_second'])]:
        macros.append('\\newcommand{\\Cep'+label+key+'}{'+f'{v:.3f}'.replace('.','{,}')+'}')
for label,row in zip(['Peer','Margin'],capacity):
    for key,value,decimals in [('Alarms',row['active_alarms'],0),('Parts',row['data_datagrams_per_second'],0),
        ('Links',row['house_alarm_links'],0),('Wire',row['total_network_upper_mbps'],2),
        ('Reserve',row['reserved_network_upper_mbps'],2),
        ('Cpu',row['cpu_fraction_at_old_1ms_per_part']*100,0),
        ('Service',row['average_service_us_for_70_percent_cep_cpu'],1),
        ('Mem',row['backend_active_houses_budget_mib'],2),('Cache',row['completed_ids_for_120_seconds_with_20pct_margin'],0)]:
        formatted=f'{value:.{decimals}f}'.replace('.', '{,}')
        macros.append('\\newcommand{\\Cep'+label+key+'}{'+formatted+'}')
(ROOT/'calculos/valores_integracao.tex').write_text('\n'.join(macros)+'\n')
for row in rows:print(row)
print('Hipoteses de memoria (MiB):',memory)
for scenario in capacity:print('CAPACITY', scenario)
print('Analise offline concluida; produto sem ensaios.')

# Readable complete objects for the appendix; array items retain valid JSON.
for name in ("atualizacao_2_casas", "fim_por_parada", "inicio_sessao"):
    obj = json.loads((OUT/(name+".json")).read_text())
    lines = ["{"]
    items = list(obj.items())
    for i, (key, value) in enumerate(items):
        comma = "," if i < len(items)-1 else ""
        if key == "casas":
            lines.append('  "casas": [')
            for j, house in enumerate(value):
                lines.append("    "+json.dumps(house,ensure_ascii=False,separators=(", ", ": "))+("," if j<len(value)-1 else ""))
            lines.append("  ]"+comma)
        else:
            lines.append("  "+json.dumps(key)+": "+json.dumps(value,ensure_ascii=False)+comma)
    lines.append("}")
    (OUT/(name+".tex.json")).write_text("\n".join(lines)+"\n")
