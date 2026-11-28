/* Privileged local HTTP relay; never exposes token to RaterHub page JS. */
importScripts("config.js");
chrome.runtime.onMessage.addListener((msg,sender,respond)=>{
 let u;try{u=new URL(sender.tab?.url||"")}catch{respond({error:"Unknown tab"});return}
 if(u.protocol!=="https:" || !["raterhub.com","www.raterhub.com"].includes(u.hostname) ||
    !u.pathname.startsWith("/evaluation/rater/task/")){respond({error:"Not a RaterHub task"});return}
 if(msg?.kind!=="local-api"||!/^\/api\/live\/[a-zA-Z0-9_\/-]+$/.test(msg.path||"")){
  respond({error:"Invalid operation"});return
 }
 const method=msg.method==="POST"?"POST":"GET";
 const opts={method,headers:{"X-Rateragent-Token":RATERAGENT_LOCAL_TOKEN}};
 if(method==="POST"){opts.headers["Content-Type"]="application/json";opts.body=JSON.stringify(msg.data||{})}
 fetch("http://127.0.0.1:8765"+msg.path,opts).then(async r=>{
  const s=await r.text();let b;try{b=JSON.parse(s)}catch{b={message:s.slice(0,300)}}
  respond({ok:r.ok,status:r.status,body:b});
 }).catch(e=>respond({error:String(e)}));
 return true;
});