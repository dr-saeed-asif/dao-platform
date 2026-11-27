// T4: run the unmodified compiled verifier (depth 12, read-only DB) on one proposal and save the report.
// node research_evaluation/proposal32_repair_t4/verify_one.cjs <proposal-id> <out.json>
const path0=require('node:path');require(require.resolve('reflect-metadata',{paths:[path0.resolve(__dirname,'../../apps/api')]}));
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');const root=path.resolve(__dirname,'../..'),id=process.argv[2],out=process.argv[3];
const need=m=>require(require.resolve(m,{paths:[path.join(root,'apps/api')]}));
const {ConfigService}=need('@nestjs/config');const {createPostgresDatabase}=need('@dao-platform/database');
const compiled=path.join(root,'apps/api/dist/ai/blockchain-verification.service.js');
const {BlockchainVerificationService}=require(compiled);
const env={...need('dotenv').parse(fs.readFileSync(path.join(root,'.env'))),VERIFIER_FINALITY_DEPTH:'12'};
const dsn=new URL(env.POSTGRES_URL);dsn.searchParams.set('options','-c default_transaction_read_only=on');
const db=createPostgresDatabase(dsn.toString());
(async()=>{const r=await new BlockchainVerificationService({database:db},new ConfigService(env)).verify(id);
 const clean=v=>typeof v==='string'?v.replace(/https?:\/\/\S+/g,'[url]'):Array.isArray(v)?v.map(clean):v&&typeof v==='object'?Object.fromEntries(Object.entries(v).map(([k,x])=>[k,clean(x)])):v;
 fs.writeFileSync(out,JSON.stringify({compiled_sha256:crypto.createHash('sha256').update(fs.readFileSync(compiled)).digest('hex'),report:clean(r)},null,2));
 console.log(r.status,'pin',r.block_number,r.pin_source,'mismatched:',r.comparisons.filter(c=>c.status==='mismatched').map(c=>c.field+' db='+c.database+' chain='+c.blockchain).join('; '));
})().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>db.destroy());
