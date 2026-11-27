"""Real isolated SQL/Redis cache checks; deterministic fixture answers, no LLM/PDF/chain claims."""
import asyncio,csv,hashlib,json,os,secrets,selectors,sys
from pathlib import Path
H=Path(__file__).resolve().parent;AI=Path('E:/DAO/cyber-chain-work/api-ai-server1/api-ai-server');sys.path.insert(0,str(AI))
import psycopg
from psycopg_pool import AsyncConnectionPool
import redis.asyncio as redis
from app.model.database.evidence_fingerprint import evidence_fingerprint
from app.business.assist.answer_cache import AnswerCache,cache_key
from app.business.assist.store import RedisStore

def completed(text):
 r={'question_id':'q1','question':'Fixture question','agent':'governance','status':'completed','answer':text,'errors':[]}
 return {'status':'completed','results':[dict(r)],'final_response':dict(r),'metrics':{},'trace':[]}

async def main():
 setup=json.loads((H/'RUN_SETUP.json').read_text());os.environ['PGSERVICEFILE']=str(Path(setup['private_directory'])/'pg_service.conf')
 pool=AsyncConnectionPool('service=cyberdao_assist_eval',min_size=1,max_size=2,open=False);await pool.open(wait=True)
 client=redis.Redis(host='127.0.0.1',port=6379,db=15,decode_responses=True);store=RedisStore(client);cache=AnswerCache(store,120);keys=set();records=[]
 async def execute(query,args=None,one=False):
  async with pool.connection() as c:
   cur=await c.execute(query,args)
   return await cur.fetchone() if one else None
 def sha(text):return hashlib.sha256(text.encode()).hexdigest()
 async def seed():
  await execute('TRUNCATE public.proposal_artefacts,public.artefacts,public.proposal_assignments,public.votes,public.proposals RESTART IDENTITY')
  for p in ['p1','p2']:
   await execute("INSERT INTO public.proposals VALUES (%s,'test-dao','Fixture','Purpose','Description','ACTIVE',now(),now(),3)",[p])
  for option in [0,0,1]:await execute("INSERT INTO public.votes(proposal_id,option_index) VALUES ('p1',%s)",[option])
  await execute("INSERT INTO public.proposal_assignments(proposal_id,assigned,member_address) VALUES ('p1',true,%s)",['0x'+'11'*20])
  text='Budget: EUR 100';h=sha(text)
  await execute("INSERT INTO public.artefacts(evidence_id,computed_hash,verification_status,lifecycle_state,expected_hash,document_text) VALUES ('doc1',%s,'VERIFIED','LINKED',%s,%s)",[h,h,text])
  await execute("INSERT INTO public.proposal_artefacts VALUES ('p1','doc1')")
 async def truth(kind):
  if kind=='vote':return 'Recorded vote rows: '+str((await execute("SELECT count(*) FROM public.votes WHERE proposal_id='p1'",one=True))[0])
  if kind=='status':return 'Stored status: '+(await execute("SELECT status FROM public.proposals WHERE id='p1'",one=True))[0]
  if kind=='dao':return 'DAO proposals: '+str((await execute("SELECT count(*) FROM public.proposals WHERE dao_id='test-dao'",one=True))[0])
  if kind=='member':return 'Wallet assigned: '+str((await execute("SELECT EXISTS(SELECT 1 FROM public.proposal_assignments WHERE proposal_id='p1' AND assigned AND member_address=%s)",['0x'+'11'*20],one=True))[0])
  h,e,text=await execute("SELECT computed_hash,expected_hash,document_text FROM public.artefacts WHERE evidence_id='doc1'",one=True)
  return text if h==e==sha(text) else 'Document unverified; do not use its contents.'
 async def ask(question,kind):
  fp=await evidence_fingerprint(pool,'test-dao','p1');assert fp
  key=cache_key(dao_id='test-dao',proposal_id='p1',questions=[question],top_k=4,models=('fixture',),fingerprint=fp);keys.add(key)
  hit=await cache.get(key)
  if hit:return hit['final_response']['answer'],True,key
  answer=await truth(kind);assert await cache.put(key,completed(answer));return answer,False,key
 try:
  # Reuse only the schema text from the preserved component harness; never its main routine.
  import ast
  tree=ast.parse((H/'run_cache_correctness.py').read_text())
  schema=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='SCHEMA' for t in n.targets))
  assert (await execute("SELECT to_regclass('public.proposals')",one=True))[0] is None
  await execute(schema);await execute('ALTER TABLE public.proposal_assignments ADD COLUMN member_address text');await execute('ALTER TABLE public.artefacts ADD COLUMN expected_hash text,ADD COLUMN document_text text')
  cases=[('required_new_vote','vote','How many database votes are recorded?'),('required_changed_document','document','Summarize the linked document.'),('required_changed_status','status','What is the proposal status?'),('boundary_new_dao_proposal','dao','How many proposals are in this DAO?'),('boundary_member_replacement','member','Is wallet '+('0x'+'11'*20)+' assigned?'),('boundary_expected_hash_change','document','Is the linked document verified?')]
  for name,kind,question in cases:
   await seed();question+=' ['+name+']'
   before,initial_hit,oldkey=await ask(question,kind);assert not initial_hit
   repeated,control_hit,_=await ask(question,kind);assert control_hit and repeated==before
   if name=='required_new_vote':await execute("INSERT INTO public.votes(proposal_id,option_index) VALUES ('p1',1)")
   elif name=='required_changed_document':
    text='Budget: EUR 200';h=sha(text);await execute("UPDATE public.artefacts SET computed_hash=%s,expected_hash=%s,document_text=%s WHERE evidence_id='doc1'",[h,h,text])
   elif name=='required_changed_status':await execute("UPDATE public.proposals SET status='FINALIZED' WHERE id='p1'")
   elif name=='boundary_new_dao_proposal':await execute("INSERT INTO public.proposals(id,dao_id,status) VALUES ('p3','test-dao','ACTIVE')")
   elif name=='boundary_member_replacement':await execute("UPDATE public.proposal_assignments SET member_address=%s WHERE proposal_id='p1'",['0x'+'22'*20])
   elif name=='boundary_expected_hash_change':await execute("UPDATE public.artefacts SET expected_hash=%s WHERE evidence_id='doc1'",['00'*32])
   expected=await truth(kind);after,hit,newkey=await ask(question,kind)
   records.append({'case':name,'before_answer':before,'expected_after':expected,'served_after':after,'post_change_cache_hit':hit,'key_changed':oldkey!=newkey,'old_entry_still_present':await client.exists(oldkey)==1,'stale_answer_served':after!=expected,'scope':'Synthetic SQL fixture + real Redis; deterministic answer renderer'})
  payload=completed('A fallback answer.');payload['final_response'].update(status='failed',errors=['synthetic synthesis failure'])
  key='cyberdao:verification:final-error:'+secrets.token_hex(12);keys.add(key)
  stored=await cache.put(key,payload)
  records.append({'case':'boundary_final_response_failure','expected_cache_store':False,'observed_cache_store':stored,'scope':'Synthetic inconsistent result-envelope policy probe, not a production run'})
  (H/'cache_boundary_results.json').write_text(json.dumps({'real_postgres':True,'real_redis':True,'llm_used':False,'synthetic_documents_no_pdf_admission':True,'records':records},indent=2)+'\n')
  print(json.dumps({'required_cases':3,'required_stale_answers':sum(r.get('stale_answer_served',False) for r in records if r['case'].startswith('required')),'boundary_stale_answers':sum(r.get('stale_answer_served',False) for r in records if r['case'].startswith('boundary')),'failed_final_result_admitted':stored}))
 finally:
  if keys:await client.delete(*keys)
  await store.close();await pool.close()

if __name__=='__main__':asyncio.run(main(),loop_factory=lambda:asyncio.SelectorEventLoop(selectors.SelectSelector()))
