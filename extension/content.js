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
 const estimate=(document.querySelector(".ewok-estimated-task-weight")?.textContent||"").trim();
 return {url:location.href,query,cards:blocks,estimated_time:estimate,captured:new Date().toISOString(),
   extra_fields:{clarity:!!document.querySelector('input[name="clear_need"]'),
    acknowledgement:!!document.querySelector('input[name="acknowledgement"]'),
    dupes:!!document.querySelector('input[name="nomoredupes"]')}};
}
// No task-page overlays, calibration controls, or modal dialogs.
const notify=(state,detail="")=>{
  chrome.runtime.sendMessage({kind:"rating-status",state,detail,taskId},()=>{void chrome.runtime.lastError;});
};
let ready=false;
async function onApprovedToolbarClick(){
  if(busy)return;
  busy=true;
  try{
    const draft=await api("/api/live/review/"+taskId);
    if(draft.task_id!==taskId || draft.task_url!==location.href || draft.submitted)
      throw Error("Task mismatch; fill refused");
    await applyDraft(draft);
    await api("/api/live/fill-result/"+taskId,"POST",
      {task_url:location.href,ok:true,details:"All fields verified"});
    notify("filled","All fields verified; review before submitting.");
  }catch(e){
    const details=String(e);
    notify("error",details);
    try{
      await api("/api/live/fill-result/"+taskId,"POST",
        {task_url:location.href,ok:false,details});
    }catch{}
  }finally{busy=false;}
}
chrome.runtime.onMessage.addListener((message,sender,sendResponse)=>{
  if(message?.kind!=="apply-reviewed-draft")return;
  if(!ready){sendResponse({ok:false,error:"Python draft not ready"});return;}
  // A genuine click on the Chrome extension toolbar is the operator's
  // explicit, per-task approval. Never submit or acquire a task.
  sendResponse({ok:true,accepted:true});
  void onApprovedToolbarClick();
});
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
  notify("filling",id+" checked");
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
  const expiry=document.getElementById("ewok-task-expire");
  const countdown=document.getElementById("ewok-task-expire-timer");
  let budget=null;
  if(expiry && countdown && expiry.getClientRects().length &&
     getComputedStyle(expiry).visibility!=="hidden"){
    budget=await api("/api/live/clock/"+taskId,"POST",{
      task_url:location.href,
      actual_expiration_countdown:(countdown.textContent||"").trim()
    });
  }
  const state=await api("/api/live/task/"+taskId);
  budget=budget||state.time_budget;
  ready=state.state==="draft_ready";
  if(state.calibration_dirty) {
   notify("error","Temporary calibration values must be reviewed before submission.");
  } else if(budget?.warning_seconds){
   const n=Math.ceil(budget.warning_seconds/60);
   notify("warning"+n, n+" minute time-budget warning: review and submit the task manually.");
  } else if(state.state==="review_now" || budget?.analysis_stopped){
   notify("warning1","Time reserved for your review. No further AI work will start.");
  } else if(ready){
   notify("ready","Click the RaterAgent toolbar icon to apply the reviewed draft.");
  } else if(state.state==="needs_page_evidence"){
   notify("error","Landing-page evidence incomplete. Review directly in task.");
  } else {
   notify("pending","Python reviewing task within time budget.");
  }
 }catch(e){
  ready=false;
  notify("error","Local Python bridge: "+String(e).slice(0,90));
 }
}
// Background-only collection/status; RaterHub page is left visually untouched.
void poll();
setInterval(poll,5000);
})();
