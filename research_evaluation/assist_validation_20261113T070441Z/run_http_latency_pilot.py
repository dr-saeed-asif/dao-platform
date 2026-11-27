"""32-request real-model FastAPI pilot; isolated cache DBs, no governance writes.

Includes HTTP, C4 identity, PostgreSQL nonce/conversation persistence and the real
planner/workflow. Excludes Nest wallet login, UI and signing-client elapsed time.
All labels/questions/workload are fixed before requests. No production flags change.
"""
import argparse,base64,collections,datetime,hashlib,json,math,os,platform,secrets,socket,statistics,subprocess,sys,time
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit
import httpx,psycopg,redis
from dotenv import dotenv_values
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
H=Path(__file__).resolve().parent;AI=Path('E:/DAO/cyber-chain-work/api-ai-server1/api-ai-server');DAO=AI.parent.parent/'dao-platform';sys.path.insert(0,str(AI))
from app.model.config.settings import settings
from app.business.assist.answer_cache import cache_key,is_cacheable_question
from app.model.database.evidence_fingerprint import QUERY
QUESTIONS=['How many votes are recorded in the database for this proposal?','How many members are assigned to this proposal?']
assert all(is_cacheable_question([q]) for q in QUESTIONS)
RAW=H/'http_latency_raw.jsonl';assert not RAW.exists(),'Never overwrite a completed pilot; choose a new output version'
setup=json.loads((H/'RUN_SETUP.json').read_text());private=Path(setup['private_directory'])
issuer=dotenv_values(DAO/'.env');original=dotenv_values(Path(os.environ['LOCALAPPDATA'])/'CyberDAO/private-backups/local-setup-20261112-183009/dao.env.before')
key=Ed25519PrivateKey.from_private_bytes(bytes.fromhex(issuer['DAO_IDENTITY_SIGNING_KEY']))
with psycopg.connect(original['POSTGRES_URL'],options='-c default_transaction_read_only=on') as c:
 scope=c.execute("SELECT p.dao_id,p.id,array_agg(DISTINCT lower(a.member_address) ORDER BY lower(a.member_address)) FROM public.proposals p JOIN public.proposal_assignments a ON a.proposal_id=p.id WHERE a.assigned IS TRUE AND lower(a.member_address) ~ '^0x[0-9a-f]{40}$' GROUP BY p.dao_id,p.id HAVING count(DISTINCT lower(a.member_address))>=4 ORDER BY p.id LIMIT 1").fetchone()
assert scope,'No proposal with four authorized identities; cannot run this workload'
dao,proposal,wallets=str(scope[0]),str(scope[1]),scope[2][:4]
experiment='assist-http-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
models=tuple(getattr(settings,k) for k in ['ollama_chat_model','ollama_fast_model','ollama_planner_model','ollama_embed_model'])
hashes={p.relative_to(AI).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in (AI/'app').rglob('*.py')}
def sign(method,target,body,wallet):
 now=int(time.time());claims={'aud':'cyberdao-ai','sub':wallet,'dao':dao,'proposal':proposal,'jti':secrets.token_hex(16),'iat':now,'exp':now+30,'method':method,'target':target,'body':hashlib.sha256(body).hexdigest()}
 encoded=base64.urlsafe_b64encode(json.dumps(claims,separators=(',',':')).encode()).rstrip(b'=')
 return {'Authorization':'Bearer '+settings.rag_dev_token.get_secret_value(),'X-DAO-Identity':encoded.decode()+'.'+key.sign(b'cyberdao-ai-identity-v1.'+encoded).hex(),'Content-Type':'application/json'}
def sanitize(x):
 import re
 if isinstance(x,str):
  x=re.sub(r'0x[0-9a-fA-F]{40}(?![0-9a-fA-F])','[wallet-or-contract withheld]',x)
  x=re.sub(r'(?i)(?:postgres(?:ql)?(?:\+\w+)?|https?)://\S+','[endpoint withheld]',x)
  return re.sub(r'(?i)[a-z0-9_.+-]+@[a-z0-9.-]+\.[a-z]{2,}','[email withheld]',x)
 if isinstance(x,list):return [sanitize(v) for v in x]
 if isinstance(x,dict):return {k:sanitize(v) for k,v in x.items()}
 return x
def fingerprint():
 with psycopg.connect(settings.postgres_url,options='-c default_transaction_read_only=on') as c:
  row=c.execute(QUERY,[proposal,dao]).fetchone()
 return hashlib.sha256('|'.join('' if v is None else str(v) for v in row).encode()).hexdigest()
workers={};redis_clients={};owned_keys=collections.defaultdict(set);handles=[];records=[];cleanup=[]
client=httpx.Client(timeout=600,trust_env=False)
try:
 for label,port,enabled,db in [('off',18001,False,12),('on_one',18002,True,14),('on_four',18003,True,13)]:
  with socket.socket() as s:assert s.connect_ex(('127.0.0.1',port))!=0,'Evaluation port occupied'
  u=urlsplit(settings.redis_url or 'redis://127.0.0.1:6379/0');url=urlunsplit((u.scheme,u.netloc,'/'+str(db),u.query,u.fragment))
  r=redis.Redis.from_url(url,decode_responses=True);assert r.dbsize()==0,f'Cache DB{db} is not empty; do not reuse it'
  assert r.set('cyberdao:evaluation:lock',experiment,nx=True,ex=7200)
  redis_clients[label]=r
  env=dict(os.environ,RAG_PORT=str(port),ANSWER_CACHE_ENABLED=str(enabled).lower(),REDIS_URL=url)
  out=(private/(label+'.log')).open('w');err=(private/(label+'-error.log')).open('w');handles.extend([out,err])
  p=subprocess.Popen([sys.executable,'-X','utf8','run_rag.py'],cwd=AI,env=env,stdout=out,stderr=err,creationflags=subprocess.CREATE_NO_WINDOW)
  workers[label]={'pid':p.pid,'port':port,'cache_enabled':enabled,'redis_db':db,'process':p}
  deadline=time.monotonic()+45
  while time.monotonic()<deadline:
   if p.poll() is not None:raise RuntimeError('Evaluation worker startup failed; private logs retained')
   try:
    if client.get(f'http://127.0.0.1:{port}/health',timeout=2).json().get('status')=='ok':break
   except httpx.HTTPError:pass
   time.sleep(.5)
  else:raise RuntimeError('Evaluation worker health deadline')
 tags=client.get(settings.ollama_base_url+'/api/tags').json()['models'];version=client.get(settings.ollama_base_url+'/api/version').json()
 config={'classification':'Exploratory HTTP pilot; not the previous1862-run campaign','planned_requests':32,'questions':QUESTIONS,'question_sequence':'Q1,Q2 repeated four times in each8-request cell','cell_order':['off_one','on_one','on_four','off_four'],'nominal_global_repeat_rate':.75,'per_wallet_repeat_rate':{'one_wallet':.75,'four_wallets':.5},'concurrency':1,'wallet_counts':[1,4],'scope':{'dao':dao,'proposal':proposal},'models':dict(zip(['chat','fast','planner','embedding'],models)),'model_digests':{m['name']:m['digest'] for m in tags},'ollama':version,'cache_ttl_seconds':settings.answer_cache_ttl_sec,'assistant_rate_limit':settings.assistant_rate_limit_per_minute,'python':platform.python_version(),'platform':platform.platform(),'source_sha256':hashes,'cold_definition':'Observed answer-cache miss; model process is not unloaded. No artificial inference delay or mock generation.','warm_definition':'Only responses with metrics.cache.hit=true count as observed warm hits.','transport':'Loopback FastAPI with valid scoped single-use assertions and actual PG persistence. Trusted local issuer; Nest wallet-login/UI/signing-client time excluded.','source_data':'Governance reads only; only experiment-created AI conversations are deleted. Real private headers/identities are not recorded.'}
 (H/'http_latency_configuration.json').write_text(json.dumps(config,indent=2)+'\n')
 for cell,label,nwallet in [('off_one','off',1),('on_one','on_one',1),('on_four','on_four',4),('off_four','off',4)]:
  worker=workers[label];base=f"http://127.0.0.1:{worker['port']}";r=redis_clients[label]
  for i in range(8):
   wallet=wallets[i%nwallet];question=QUESTIONS[i%2];fp=fingerprint()
   for q in QUESTIONS:owned_keys[label].add(cache_key(dao_id=dao,proposal_id=proposal,questions=[q],top_k=4,models=models,fingerprint=fp))
   owned_keys[label].add('cyberdao:rate:'+wallet)
   body=json.dumps({'question':question,'dao_id':dao,'proposal_id':proposal,'title':experiment,'concurrency':1},separators=(',',':')).encode();target='/rag/agents/ask'
   headers=sign('POST',target,body,wallet);started=time.perf_counter();error=None
   try:
    response=client.post(base+target,content=body,headers=headers);http=response.status_code
    try:data=response.json()
    except ValueError:data={'unparseable_response':True}
   except httpx.HTTPError as exc:http=None;data={};error=type(exc).__name__
   wall=(time.perf_counter()-started)*1000;post=fingerprint()
   cached=bool((data.get('metrics',{}).get('cache') or {}).get('hit'))
   row={'cell':cell,'request_index':i,'wallet_tag':'wallet_'+str(i%nwallet),'question_index':i%2,'question':question,'http':http,'status':data.get('status'),'cache_enabled':worker['cache_enabled'],'cache_hit':cached,'wall_ms':wall,'error':error,'fingerprint_before':fp,'fingerprint_after':post,'read_model_changed_during_request':fp!=post,'response':sanitize(data),'recorded_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()}
   with RAW.open('a',encoding='utf8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n');f.flush();os.fsync(f.fileno())
   records.append(row);print(json.dumps({k:row[k] for k in ['cell','request_index','http','status','cache_hit','wall_ms']}),flush=True)
   if error:raise RuntimeError('HTTP timeout/transport failure: stop rather than create uncontrolled overlapping requests')
except Exception as exc:
 (H/'http_latency_blocker.json').write_text(json.dumps({'error_type':type(exc).__name__,'reason':str(exc)[:180],'records_preserved':len(records)},indent=2)+'\n')
 print(json.dumps({'pilot_stopped':True,'error_type':type(exc).__name__,'records':len(records)}),flush=True)
finally:
 # Read only this experiment's unique-title AI records; no broad deletion.
 try:
  with psycopg.connect(settings.postgres_url,options='-c default_transaction_read_only=on') as c:created=c.execute('SELECT id,owner_id FROM ai.conversations WHERE title=%s',[experiment]).fetchall()
  for cid,owner in created:
   assert owner in wallets
   target='/rag/conversations/'+str(cid);worker=next(iter(workers.values()));body=b''
   response=client.delete(f"http://127.0.0.1:{worker['port']}"+target,headers=sign('DELETE',target,body,owner))
   cleanup.append({'experiment_conversation_deleted':response.status_code in (200,204),'http':response.status_code})
 except Exception as exc:cleanup.append({'cleanup_error_type':type(exc).__name__})
 for label,worker in workers.items():
  subprocess.run(['taskkill','/PID',str(worker['pid']),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 for label,r in redis_clients.items():
  keys=list(owned_keys[label])
  if keys:r.delete(*keys)
  if r.get('cyberdao:evaluation:lock')==experiment:r.delete('cyberdao:evaluation:lock')
  r.close()
 for handle in handles:handle.close()
 client.close()
 def describe(rs):
  times=sorted(r['wall_ms']/1000 for r in rs)
  return {'n':len(times),'median_seconds':statistics.median(times) if times else None,'p95_seconds':times[math.ceil(.95*len(times))-1] if times else None,'http_failures':sum(r['http']!=200 for r in rs),'cache_hits':sum(r['cache_hit'] for r in rs),'non_completed_responses':sum(r['status']!='completed' for r in rs),'source_drift_requests':sum(r['read_model_changed_during_request'] for r in rs)}
 groups={cell:describe([r for r in records if r['cell']==cell]) for cell in sorted({r['cell'] for r in records})}
 summary={'recorded_requests':len(records),'planned_requests':32,'complete':len(records)==32,'per_cell':groups,'observed_warm':describe([r for r in records if r['cache_hit']]),'observed_cache_on_misses':describe([r for r in records if r['cache_enabled'] and not r['cache_hit']]),'cleanup':cleanup,'source_unchanged':all(hashlib.sha256((AI/n).read_bytes()).hexdigest()==v for n,v in hashes.items()),'limits':'n8 per cell; nearest-rank p95 is the observed maximum. Single run/host/model, sequential clients, shared model server, nonrandom source scope and no independent latency significance claim. Cache-on failures and ineligible answers remain; nominal75% repetition is not an assumed75% hit rate.'}
 (H/'http_latency_summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary),flush=True)
