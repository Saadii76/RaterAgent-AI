/* Supervised Chrome content script. Never clicks Acquire, Submit or Cancel. */
(() => {
"use strict";
if(location.pathname!=="/evaluation/rater/task/show")return;
const taskId=new URL(location.href).searchParams.get("taskIds");
if(!/^\d{4,32}$/.test(taskId||""))return;
let captured=false, busy=false;
const api=(path,method="GET",data=null)=>new Promise((resolve,reject)=>{
  chrome.runtime.sendMessage({kind:"local-api",path,method,data},r=>{
    if(chrome.runtime.lastError)return reject(Error(chrome.runtime.lastError.message));
    if(!r||r.error||!r.ok)return reject(Error(r?.error||r?.body?.detail||"Bridge unavailable"));
    resolve(r.body);
  });
});
const cards=()=>[...document.querySelectorAll(".ewok-buds-card.ewok-buds-result")];
function idFor(card){const m=/^(left|right)\.result\.(\d+)$/.exec(card.id);
 return m?(m[1]==="left"?"L":"R")+(Number(m[2])+1):null;}
function snapshot(){
 const body=document.body.innerText||"";
 const query=(body.match(/(?:^|\n)\s*Query:\s*([^\n]+)/i)?.[1]||"").trim().slice(0,1600);
 const blocks=cards().map(card=>{
  const block=card.querySelector(".ewok-buds-result-html")||card;
  const hrefs=[...block.querySelectorAll("a[href]")].slice(0,8).map(a=>({
   href:a.href,title:(a.textContent||a.getAttribute("aria-label")||"").trim().slice(0,170)}));
  const read=(block.innerText||"").replace(/\s+/g," ").slice(0,6000);
  let image=null;
  for(const el of [block,...block.querySelectorAll("[style]")]){
   const m=(el.getAttribute("style")||"").match(/data:image\/(png|jpeg|webp);base64,([a-zA-Z0-9+/=]+)/);
   if(m&&m[2].length<800000){image={media_type:"image/"+m[1],base64:m[2]};break;}
  }
  return {id:idFor(card),card_id:card.id,result_text:read,hrefs,image};
 });
 return {url:location.href,query,cards:blocks,captured:new Date().toISOString(),
   extra_fields:{clarity:!!document.querySelector('input[name="clear_need"]'),
    acknowledgement:!!document.querySelector('input[name="acknowledgement"]'),
    dupes:!!document.querySelector('input[name="nomoredupes"]')}};
}
const P="rateragent-supervised-";
function status(msg,error=false){const el=document.getElementById(P+"status");
 if(el){el.textContent=msg;el.style.color=error?"#b91c1c":"#1f2937";}}
function mount(){
 if(document.getElementById(P+"panel"))return;
 const panel=document.createElement("div");panel.id=P+"panel";
 Object.assign(panel.style,{position:"fixed",top:"100px",right:"15px",zIndex:"2147483646",
  border:"2px solid #2563eb",borderRadius:"8px",padding:"10px",font:"13px Arial",
  background:"white",color:"#111827",width:"220px",boxShadow:"0 6px 24px #0003"});
 const label=document.createElement("strong");label.textContent="RaterAgent AI · Live";
 const info=document.createElement("div");info.id=P+"status";info.style.margin="8px 0";info.textContent="Connecting…";
 const button=document.createElement("button");button.id=P+"apply";button.type="button";
 button.textContent="Apply reviewed Python draft";button.disabled=true;
 button.style.cssText="padding:8px;cursor:pointer";
 const note=document.createElement("small");note.textContent="Never acquires or submits tasks.";
 note.style.display="block";note.style.marginTop="7px";
 button.addEventListener("click",async()=>{
  if(busy)return;busy=true;button.disabled=true;
  try{
   const draft=await api("/api/live/review/"+taskId);
   if(!confirm("Apply ratings and comments to this exact task? Python fills and verifies; no submission."))return;
   await applyDraft(draft);
   await api("/api/live/fill-result/"+taskId,"POST",
    {task_url:location.href,ok:true,details:"All fields verified"});
   status("Filled and verified. Review before submitting.");
  }catch(e){const details=String(e);status(details,true);
   try{await api("/api/live/fill-result/"+taskId,"POST",
    {task_url:location.href,ok:false,details})}catch{}}
  finally{busy=false;button.disabled=false;}
 });

 const warning=document.createElement("div");
 warning.id=P+"warning";warning.style.cssText="font-size:11px;color:#991b1b;font-weight:bold;margin-top:8px";
 panel.append(label,info,button,warning,note);document.body.append(panel);

}
const numeric=n=>{
 if(typeof n!=="number"||n<1||n>5||Math.abs(n*2-Math.round(n*2))>0.0001)
  throw Error("Invalid rating: "+n);
 return n;
};
function parts(card){const m=/^(left|right)\.result\.(\d+)$/.exec(card.id);
 if(!m)throw Error("Invalid card ID");return {side:m[1],idx:m[2]};}
function sliderParts(card,n){
 const {side,idx}=parts(card);
 const root=document.getElementById("ewok-buds-validation-slider-"+side+"-"+idx+"-"+n);
 const track=root?.querySelector(".evl-slider2-slider");
 const hidden=root?.querySelector("input.evl-slider2-value-field");
 if(!track||!hidden)throw Error(card.id+" missing custom slider "+n);
 return {track,hidden};
}
async function fillSlider(card,n,rating,allowReset=false){
 if(rating===0 && allowReset){}else numeric(rating);
 const {track,hidden}=sliderParts(card,n);
 track.scrollIntoView({block:"center"});await new Promise(r=>setTimeout(r,75));
 const b=track.getBoundingClientRect();
 if(b.width<60||b.height<3)throw Error("Invisible slider "+card.id);
 const x=b.left+b.width*rating/5, y=b.top+b.height/2;
 for(const type of ["mousedown","mouseup","click"]){
  track.dispatchEvent(new MouseEvent(type,{bubbles:true,cancelable:true,
    clientX:x,clientY:y,button:0,buttons:type==="mouseup"?0:1,view:window}));
 }
 await new Promise(r=>setTimeout(r,170));
 if(hidden.value===""||Math.abs(Number(hidden.value)-rating)>0.01)
  throw Error(card.id+" custom slider rejected "+rating+"; value="+hidden.value);
}
async function fillComment(card,text){
 const {side,idx}=parts(card);
 const textarea=document.getElementById("ewok-buds-comment-"+side+"-"+idx);
 if(!textarea)throw Error("Missing textarea "+card.id);
 const opener=card.querySelector(".ewok-buds-comment-link");
 if(getComputedStyle(textarea).display==="none"){
  if(!opener)throw Error("Missing comment opener "+card.id);
  opener.click();
 }
 if(getComputedStyle(textarea).display==="none")throw Error("Comment stayed hidden");
 textarea.value=text;
 textarea.dispatchEvent(new Event("input",{bubbles:true}));
 textarea.dispatchEvent(new Event("change",{bubbles:true}));
 if(textarea.value!==text)throw Error("Comment not retained");
}
async function applyDraft(draft){
 if(draft.task_id!==taskId||draft.task_url!==location.href||
    draft.submitted||draft.approval_required!==true)throw Error("Wrong task/draft");
 const blocks=cards().map(card=>({id:idFor(card),card}));
 if(blocks.length===0||blocks.length!==Object.keys(draft.ratings).length||
    blocks.some(({id})=>!id||!draft.ratings[id]))throw Error("Missing result blocks");
 // Check all selectors and ratings before making any UI changes.
 for(const {id,card} of blocks){
  const entry=draft.ratings[id];numeric(entry.needs);
  if(entry.quality!==null)numeric(entry.quality);
  if(typeof entry.comment!=="string"||entry.comment.trim().length<25)
   throw Error("Missing comment "+id);
  sliderParts(card,0);
  if(entry.quality!==null)sliderParts(card,1);
  const {side,idx}=parts(card);
  if(!document.getElementById("ewok-buds-comment-"+side+"-"+idx))
   throw Error("Missing comment control "+id);
 }
 for(const {id,card} of blocks){
  const entry=draft.ratings[id];
  await fillSlider(card,0,entry.needs);
  if(entry.quality!==null)await fillSlider(card,1,entry.quality);
  await fillComment(card,entry.comment);
  status(id+" filled; checking next block");
 }
 for(const {id,card} of blocks){
  const entry=draft.ratings[id];
  for(const [field,n] of [["needs",0],["quality",1]]){
   if(entry[field]===null)continue;
   const value=sliderParts(card,n).hidden.value;
   if(!value||Math.abs(Number(value)-entry[field])>0.01)
    throw Error("Verification failed "+id+"/"+field);
  }
  const {side,idx}=parts(card);
  if(document.getElementById("ewok-buds-comment-"+side+"-"+idx)?.value!==entry.comment)
   throw Error("Comment mismatch "+id);
 }
}
async function poll(){
 if(busy)return;
 try{
  if(!captured){
   const r=await api("/api/live/snapshot","POST",snapshot());
   if(r.task_id!==taskId)throw Error("Snapshot task mismatch");
   captured=true;
  }
  const state=await api("/api/live/task/"+taskId);
  const button=document.getElementById(P+"apply");
  if(button)button.disabled=state.state!=="draft_ready";
  const warning=document.getElementById(P+"warning");
  if(state.calibration_dirty){
    if(warning)warning.textContent="WARNING: Temporary technical ratings remain in this task. DO NOT SUBMIT. Replace them with a fully reviewed evaluation or release the task.";
    status("Calibration values could not be cleared on this task.",true);
  }else{
    if(warning)warning.textContent="";
    status(state.state==="draft_ready"?"Python draft ready. Review before applying.":
      "Task captured. Python evidence evaluation pending.");
  }
 }catch(e){status("Local Python bridge: "+String(e).slice(0,90),true);}
}
mount();poll();setInterval(poll,5000);
})();
