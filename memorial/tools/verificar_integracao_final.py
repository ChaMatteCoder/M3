"""Verifica especificacoes e oraculos de projeto. Nao implementa/ensaia o M3.

O pequeno modelo CEP expressa as guardas de sequencia para revisar o contrato.
Nao recebe UDP, nao possui filas/socket e nao mede comportamento do produto.
"""
from pathlib import Path
import contextlib
import copy
import csv
import io
import json
import math
import runpy

ROOT=Path(__file__).resolve().parents[1]
checks=[]
def load(p):return json.loads((ROOT/p).read_text())
def check(name,condition):
    assert condition,name
    checks.append({'id':f'IF-{len(checks)+1:02d}','name':name,'result':'passed'})

m1=load('contratos/examples_peers/m1_heitor_documentado.json')
p1=load('contratos/profiles/m1_heitor_rms_v0_1.json')
p2=load('contratos/profiles/m2_uri_v0_1.json')
cep=load('contratos/profiles/m5_cep_v0_4.json')
check('M1 exact illustrated field names',set(m1)==set(p1['wire_fields']))
check('M1 three finite nonnegative RMS values in ampere',p1['quantity']=='current_rms' and p1['unit']=='A' and all(type(m1[k]) in (int,float) and math.isfinite(m1[k]) and m1[k]>=0 for k in p1['channel_paths'].values()))
check('M1 flags retain boolean semantics',type(m1['anomalia']) is bool and type(m1['pickup_ativo']) is bool)
check('M1 local clock is not declared Unix UTC',p1['clock']['unit'] is None and p1['clock']['epoch'] is None and p1['clock']['raw_value_preserved'])
check('M1 no invented MU identifier',p1['identity']['id_field'] is None and 'idMU' not in m1)
check('M1 normal and urgent cadence keep RMS',p1['rate']=={'normal_ms':100,'urgent_ms':1,'urgent_quantity_stays_rms':True})
for uri,file in [('200/3','m2_200_3_exemplo_proposto.json'),('200/4','m2_200_4_exemplo_sintetico.json')]:
    obj=load('contratos/examples_peers/'+file)
    check('M2 field table '+uri,set(obj)==set(p2['inputs_to_m3'][uri]['fields']) and obj['URI']==uri and type(obj['idMU']) is int)
check('M2 unknown event labels are not mapped to trip',p2['inputs_to_m3']['200/3']['event_value_map']=={})
req=load('contratos/examples_peers/m3_100_11_solicitacao_proposta.json')
check('M2 parameter request shape',set(req)==set(p2['output_100_11']['fields']) and req['URI']=='100/11' and type(req['valor']) is float and type(req['reconhecimento']) is bool)
check('M2 curve encoding remains explicitly undefined',p2['output_100_11']['curve_encoding'] is None)
check('M2 parameter no automatic retry',p2['output_100_11']['automatic_retries']==0)

class CepOracle:
    """Modelo finito de referencia para a ordem; nao e o receptor de produto."""
    def __init__(self):
        self.session=None;self.retired=set();self.alarms={};self.versions={}
        self.manifest_n=-1;self.manifest_ids=set();self.last_sync=None
    def select(self,session):
        if session in self.retired:return False
        if session!=self.session:
            if self.session is not None:self.retired.add(self.session)
            self.session=session;self.alarms={};self.versions={}
            self.manifest_n=-1;self.manifest_ids=set();self.last_sync=None
        return True
    def full(self,session,n,alarm,geometry):
        if not self.select(session):return False
        if n<=self.versions.get(alarm,-1):return False
        if n<=self.manifest_n and alarm not in self.manifest_ids:return False
        self.versions[alarm]=n;self.alarms[alarm]=copy.deepcopy(geometry)
        return True
    def manifest(self,session,n,ids,now):
        if not self.select(session) or n<=self.manifest_n:return False
        self.manifest_n=n;self.manifest_ids=set(ids);self.last_sync=now
        for alarm in list(self.alarms):
            if alarm not in ids and self.versions.get(alarm,-1)<=n:
                del self.alarms[alarm];self.versions[alarm]=n
        for alarm in ids:
            if alarm not in self.alarms and self.versions.get(alarm,-1)<=n:
                self.alarms[alarm]=None;self.versions[alarm]=n
        return True
    def end(self,session,n,alarm):
        if not self.select(session) or n<=self.versions.get(alarm,-1):return False
        self.versions[alarm]=n;self.alarms.pop(alarm,None);return True
    def stale(self,now):return self.last_sync is None or now-self.last_sync>25

c=CepOracle()
check('Lost INICIO recovered by complete state',c.full('A',41,7,[1021]) and c.session=='A')
check('Periodic full update can create missed alarm',c.full('A',42,8,[1022]) and 8 in c.alarms)
c.full('A',121,9,[1023]);c.manifest('A',120,[7,8],10)
check('Older manifest cannot remove newer alarm',c.alarms[9]==[1023])
c.manifest('A',130,[8],20)
check('Manifest absence recovers missed FIM',7 not in c.alarms and 9 not in c.alarms)
check('Older full state cannot reopen absent alarm',not c.full('A',129,7,[1021]) and 7 not in c.alarms)
check('Older manifest is ignored',not c.manifest('A',125,[],21) and 8 in c.alarms)
c.manifest('A',140,[8,10],30)
check('Manifest-only ID has no invented geometry',10 in c.alarms and c.alarms[10] is None)
check('Later full state resolves pending geometry',c.full('A',141,10,[1050]) and c.alarms[10]==[1050])
c.end('A',142,8)
check('Late data cannot reverse explicit end',not c.full('A',141,8,[1022]) and 8 not in c.alarms)
before=copy.deepcopy(c.alarms)
check('Sync silence degrades quality without deleting alarms',c.stale(56) and c.alarms==before)
c.manifest('A',150,[],60)
check('Empty coherent manifest clears eligible alarms',c.alarms=={})
c.full('B',1,11,[2000])
check('New complete session retires previous known session',c.session=='B' and 'A' in c.retired)
check('Known retired session cannot return',not c.full('A',999,7,[1]) and c.session=='B')

with contextlib.redirect_stdout(io.StringIO()):codec=runpy.run_path(str(ROOT/'tools/analisar_integracao.py'))
parts=codec['split_example'](codec['message'](1000))
check('1000-house reference multipart reverses order and accepts equal duplicate',codec['assemble_example'](parts[::-1]+[parts[0]])==codec['message'](1000))
bad=copy.deepcopy(parts);bad[1]['regra']=2
try:codec['assemble_example'](bad)
except ValueError:rejected=True
else:rejected=False
check('Conflicting repeated metadata rejected by assembly oracle',rejected)
deadline=10+cep['proposed_limits']['assembly_timeout_seconds']
check('Fixed first-part deadline independent of duplicate arrivals',deadline==11 and 11.01>=deadline)
check('CEP no ACK/retries and local design limits match profile',not cep['agreed_multipart']['acknowledgements'] and cep['agreed_multipart']['retries']==0 and load('contratos/config/network.local.json')['m5_cep_limits']==cep['proposed_limits'])
sync=load('calculos/integracao_m5.json')['periodic_sync']
check('100-ID synthetic manifest fits candidate single datagram',sync['synthetic_100_10digit_ids_json_bytes']<=cep['proposed_limits']['session_manifest_max_bytes'])
rows=list(csv.DictReader((ROOT/'contratos/traceability.csv').open()))
check('24 distinct requirements traced with planned product status',len(rows)==len({r['requirement_id'] for r in rows})==24 and all(r['status']=='planned' for r in rows))
figs=sorted((ROOT/'diagramas').glob('*.tex'))
check('Eight source diagrams are present',len(figs)==8)
report={'scope':'Offline specification checks and reference-model scenarios; not the product implementation',
        'document_revision':'2.0','date':'2026-10-31','checks_passed':len(checks),'checks':checks,
        'canonical_checks_separate':33,'planned_product_cases':20,'executed_product_cases':0,
        'oracle_limitations':['no real UDP, timers, queues, UI, peer executable, physical state or performance tested',
         'session oracle uses a small finite scenario; actual cache capacity/retention must be tested',
         'fixed-deadline arithmetic checks policy only, not a runtime timer implementation']}
(ROOT/'calculos/verificacao_integracao_final.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
print(f'{len(checks)} verificacoes offline de interface/modelo aprovadas; produto: 0 ensaios executados.')
