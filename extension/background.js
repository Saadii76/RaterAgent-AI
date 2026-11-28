/* Local bridge: no cookies, no external navigation, no task-page overlays. */
importScripts("config.js");
const allowedTab=(url)=>{
  try{
    const u=new URL(url||"");
    return u.protocol==="https:" &&
      ["raterhub.com","www.raterhub.com"].includes(u.hostname) &&
      u.pathname==="/evaluation/rater/task/show";
  }catch{return false}
};
chrome.runtime.onMessage.addListener((msg,sender,respond)=>{
  if(!allowedTab(sender.tab?.url)){
    respond({error:"Not a RaterHub task"});return;
  }
  if(msg?.kind==="rating-status"){
    const badges={
      pending:{text:"",color:"#64748b"},
      ready:{text:"READY",color:"#2563eb"},
      filling:{text:"...",color:"#2563eb"},
      filled:{text:"OK",color:"#15803d"},
      error:{text:"!",color:"#b91c1c"},
      warning5:{text:"5m",color:"#a16207"},
      warning2:{text:"2m",color:"#c2410c"},
      warning1:{text:"1m",color:"#b91c1c"}
    };
    const badge=badges[msg.state]||badges.error;
    const tabId=sender.tab.id;
    chrome.action.setBadgeText({tabId,text:badge.text});
    chrome.action.setBadgeBackgroundColor({tabId,color:badge.color});
    chrome.action.setTitle({tabId,title:"RaterAgent AI: "+String(msg.detail||msg.state).slice(0,150)});
    respond({ok:true});return;
  }
  if(msg?.kind!=="local-api"||!/^\/api\/live\/[a-zA-Z0-9_\/-]+$/.test(msg.path||"")){
    respond({error:"Invalid bridge request"});return;
  }
  const method=msg.method==="POST"?"POST":"GET";
  const opts={method,headers:{"X-Rateragent-Token":RATERAGENT_LOCAL_TOKEN}};
  if(method==="POST"){opts.headers["Content-Type"]="application/json";opts.body=JSON.stringify(msg.data||{})}
  fetch("http://127.0.0.1:8765"+msg.path,opts).then(async r=>{
    const raw=await r.text();let body;
    try{body=JSON.parse(raw)}catch{body={message:raw.slice(0,250)}}
    respond({ok:r.ok,status:r.status,body});
  }).catch(e=>respond({error:String(e)}));
  return true;
});
// Clicking the extension icon is the only UI-based fill approval.
// It never opens a tab, DevTools, View Source, a popup, or a task overlay.
chrome.action.onClicked.addListener(tab=>{
  if(!allowedTab(tab.url))return;
  chrome.tabs.sendMessage(tab.id,{kind:"apply-reviewed-draft"},()=>{void chrome.runtime.lastError;});
});
