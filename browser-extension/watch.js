if (!globalThis.petWatch) {
 const path=()=>location.origin+location.pathname;
 const gem=location.hostname==='gemini.google.com';
 const visible=e=>e && e.getClientRects().length && getComputedStyle(e).visibility!=='hidden';
 const all=s=>Array.from(document.querySelectorAll(s)).filter(visible);
 const one=s=>{const a=all(s);return a.length===1?a[0]:null};
 const editor=()=>one(gem?'rich-textarea [contenteditable="true"]':'#prompt-textarea');
 const stopSel=gem?'button.stop-button,button[aria-label*="Stop response" i],button[aria-label*="Stop generating" i]':'button[data-testid="stop-button"],button[aria-label="Stop streaming"]';
 const sendSel=gem?'button.send-button,button[aria-label="Send message"]':'button[data-testid="send-button"],button[aria-label="Send prompt"]';
 const response=()=>all(gem?'model-response':'[data-message-author-role="assistant"]').at(-1);
 const users=()=>all(gem?'user-query':'[data-message-author-role="user"]');
 const norm=t=>String(t||'').trim().replace(/\s+/g,' ');
 const value=e=>norm(e.value??e.innerText);
 const busy=()=>all(stopSel).length>0;
 const unsafe=()=>all('[role="dialog"],[aria-modal="true"],[data-testid="attachment"],[data-testid="remove-file-button"],file-preview,button[aria-label*="Remove file" i],[data-testid="error-message"],button[aria-label="Retry"]').length>0;
 const sleep=n=>new Promise(r=>setTimeout(r,n));
 let session=null;
 function note(text){
  const box=document.createElement('div');
  box.textContent='Desktop AI Pet • '+text;
  box.style.cssText='position:fixed;top:8px;right:8px;z-index:2147483647;background:#123047;color:white;padding:12px;border-radius:10px;pointer-events:none';
  document.body.append(box);setTimeout(()=>box.remove(),6000);
 }
 globalThis.petWatch=async(token,stop)=>{
  if(stop){if(session)await session.stop();return 'Stopped on this tab.'}
  if(session)return 'Already paired. Stop before pairing again.';
  if(!/^[a-f0-9]{32}$/.test(token))return 'Paste the full pairing code.';
  const url=path(), id=crypto.randomUUID();
  const ask=async(op,ticket)=>{
   const r=await chrome.runtime.sendMessage({token,url,id,op,ticket});
   if(!r||r.error)throw Error(r?.error||'Session lost');
   return r;
  };
  let armed=false,working=false,last='',stable=0,halt=false,interrupted=false;
  const current=()=>!halt&&url===path()&&!interrupted;
  const guard=e=>{
   if(!e.isTrusted)return;
   if(e.type==='click' && e.target.closest?.(stopSel))interrupted=true;
   if(armed && e.type==='input' && editor()?.contains(e.target))interrupted=true;
  };
  async function end(){
   if(halt)return;
   halt=true;session=null;
   document.removeEventListener('click',guard,true);document.removeEventListener('input',guard,true);
   window.removeEventListener('pagehide',end);
   try{await ask('stop')}catch{}
  }
  try{await ask('pair')}catch(e){return e.message}
  session={stop:end};
  document.addEventListener('click',guard,true);document.addEventListener('input',guard,true);
  window.addEventListener('pagehide',end);
  async function tick(){
   if(!current())throw Error('Conversation changed or manual input detected');
   const q=await ask('poll');
   if(!current())return;
   armed=!!q.count;
   if(busy()){working=true;stable=0;return}
   if(!working)return;
   const out=response(), box=editor();
   const text=norm(out?.innerText);
   const lastUser=users().at(-1);
   if(!text||!box||unsafe()||value(box)){stable=0;return}
   if(lastUser && !(lastUser.compareDocumentPosition(out)&4)){stable=0;return}
   if(text!==last){last=text;stable=0;return}
   if(++stable<4)return;
   if(!q.count){working=false;return}
   if(q.pending)throw Error('Unverified send');
   const task=await ask('claim');
   const valid=()=>users().at(-1)===lastUser&&response()===out&&current()&&!busy()&&!unsafe()&&box===editor()&&norm(response()?.innerText)===last;
   if(!task.ticket||!valid()||value(box))throw Error('Composer changed');
   const before=users().at(-1);
   box.focus();
   if(!valid()||value(box))throw Error('Draft changed');
   document.removeEventListener('input',guard,true);
   try{
    if(box.tagName==='TEXTAREA'){
     Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(box,task.text);
     box.dispatchEvent(new Event('input',{bubbles:true}));
    }else if(!document.execCommand('insertText',false,task.text))throw Error('Could not insert text');
   }finally{document.addEventListener('input',guard,true)}
   await sleep(450);
   const check=await ask('poll');
   const send=one(sendSel);
   if(!check.pending||!valid()||value(box)!==norm(task.text)||!send||send.disabled||send.getAttribute('aria-disabled')==='true')
     throw Error('Review unsent draft');
   working=false;stable=0;last='';
   send.click();
   for(let i=0;i<30;i++){
    await sleep(400);
    if(!current())throw Error('Changed tab or stopped');
    if(busy())working=true;
    const item=users().at(-1);
    if(item&&item!==before&&norm(item.innerText).endsWith(norm(task.text))&&editor()&&!value(editor())){
     const r=await ask('ack',task.ticket);
     armed=!!r.count;
     note(r.count?'Sent • '+r.count+' waiting':'All messages sent');
     return;
    }
   }
   throw Error('Send not verified. No automatic retry');
  }
  (async()=>{
   try{while(!halt){await tick();await sleep(800)}}
   catch(e){if(!halt){note(e.message+'. Stopped.');await end()}}
  })();
  return 'Paired. Queue messages in Pet chat before the current response ends.';
 };
}
