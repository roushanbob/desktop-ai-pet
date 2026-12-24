const statusText=document.querySelector('#status');
async function act(stop){
 try{
  const [tab]=await chrome.tabs.query({active:true,currentWindow:true});
  const u=new URL(tab.url);
  if(!['https://chatgpt.com','https://gemini.google.com'].includes(u.origin)) throw Error('Select a ChatGPT or Gemini tab.');
  await chrome.scripting.executeScript({target:{tabId:tab.id},files:['watch.js']});
  const [r]=await chrome.scripting.executeScript({target:{tabId:tab.id},
    func:(key,stop)=>globalThis.petWatch(key,stop),args:[document.querySelector('#code').value.trim(),stop]});
  statusText.textContent=r.result || 'Pairing failed. Check pet and tab.';
 }catch(e){statusText.textContent=e.message}
}
document.querySelector('#pair').onclick=()=>act(false);
document.querySelector('#stop').onclick=()=>act(true);
