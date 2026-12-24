// Run with node tests/browser_queue.cjs. No accounts or real messages.
const assert=require('node:assert/strict'), vm=require('node:vm'),fs=require('node:fs');
const code=fs.readFileSync(__dirname+'/../browser-extension/watch.js','utf8');
async function check(gem,scenario){
 let busy=true, ticks=0, ack=0, pending=false, stopped=false, user=null, sent=[];
 const element=extra=>({getClientRects:()=>[1],style:{},compareDocumentPosition:()=>4,getAttribute:()=>null,remove(){},...extra});
 const box=element({innerText:scenario==='draft'?'existing':'',focus(){}});
 const out=element({innerText:'Done'});
 const send=element({click(){
  sent.push(box.innerText);
  if(scenario!=='uncertain')user=element({innerText:box.innerText});
  box.innerText='';busy=true;out.innerText+='!';
 }});
 const location={origin:'https://'+(gem?'gemini.google.com':'chatgpt.com'),hostname:gem?'gemini.google.com':'chatgpt.com',pathname:gem?'/app/test':'/c/test'};
 const noop=()=>{};
 const doc={createElement:()=>element({}),body:{append:noop},addEventListener:noop,removeEventListener:noop,
  execCommand:(cmd,f,text)=>{box.innerText=text;return true},
  querySelectorAll(s){
   if(s.startsWith(gem?'button.stop':'button[data-testid="stop'))return busy?[out]:[];
   if(s.startsWith(gem?'button.send':'button[data-testid="send'))return [send];
   if(s.startsWith(gem?'rich-textarea':'#prompt'))return [box];
   if(s.includes(gem?'model-response':'"assistant"'))return [out];
   if(s.includes(gem?'user-query':'"user"'))return user?[user]:[];
   return [];
  }};
 const ctx={location,document:doc,crypto:{randomUUID:()=> 'id'},getComputedStyle:()=>({visibility:'visible'}),
  window:{addEventListener:noop,removeEventListener:noop},setTimeout:(fn,ms)=>setImmediate(fn),
  chrome:{runtime:{sendMessage:async({op})=>{
   if(op==='poll'){
    if(++ticks>35)return {error:'test timeout'};
    if(ticks===2||ticks===10)busy=false;
    if(scenario==='change'&&ticks===3)location.pathname='/other';
    if(scenario==='stop'&&pending)return {error:'cancelled'};
   }
   if(op==='claim'){pending=true;return {ticket:'ticket',text:['first','second'][ack]}}
   if(op==='ack'){ack++;pending=false}
   if(op==='stop')stopped=true;
   return {count:2-ack,pending};
  }}}};
 vm.runInNewContext(code,ctx);
 await ctx.petWatch('a'.repeat(32),false);
 for(let i=0;i<200&&!stopped&&ack<2;i++)await new Promise(r=>setImmediate(r));
 await ctx.petWatch('',true);
 assert.deepEqual(sent,scenario==='ok'?['first','second']:scenario==='uncertain'?['first']:[]);
 assert.equal(ack,scenario==='ok'?2:0);
 if(scenario==='draft')assert.equal(box.innerText,'existing');
}
(async()=>{for(const gem of [true,false])for(const scenario of ['ok','draft','change','stop','uncertain'])await check(gem,scenario);
console.log('10 browser simulations passed')})().catch(e=>{console.error(e);process.exitCode=1});


