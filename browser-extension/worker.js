chrome.runtime.onMessage.addListener((msg,sender,reply)=>{
 if(!sender.tab || sender.frameId!==0 || sender.id!==chrome.runtime.id ||
    !['https://chatgpt.com','https://gemini.google.com'].includes(sender.origin)) return;
 const url=new URL(sender.url);
 if(url.origin+url.pathname!==msg.url && msg.op!=='stop') return;
 fetch('http://127.0.0.1:49736/pet',{method:'POST',headers:{'X-Pet':'3','Content-Type':'application/json'},
   body:JSON.stringify(msg),signal:AbortSignal.timeout(3500),redirect:'error'})
 .then(r=>r.json()).then(reply).catch(()=>reply({error:'Pet unavailable. Pair again.'}));
 return true;
});
