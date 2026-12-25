"use strict";
const $=id=>document.getElementById(id);
const el=(tag,cls,text)=>{let n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n};
let token=null,user=null,patient=null,busy=false,pending=null,chosen=null,recorder=null,stream=null,timer=null,chunks=[],auditData=[];
const initials=n=>n.split(" ").map(v=>v[0]).slice(0,2).join("");
const nodeNames={guardrails:"Guardrails",authorize:"Access & identity",llm_agent:"LLM decision",tool_executor:"Authorized tool",grounded_response:"Grounded response",audit:"Persistent audit"};
async function api(url,options={}){
 let headers={...(options.headers||{})};if(token)headers.Authorization="Bearer "+token;
 if(options.body&&!(options.body instanceof FormData))headers["Content-Type"]="application/json";
 let r=await fetch(url,{...options,headers}),d=await r.json();
 if(!r.ok)throw new Error(typeof d.detail==="string"?d.detail:"Request failed.");
 return d;
}
function setBusy(b){busy=b;const blocked=b||!user||user.role==="auditor";$("send").disabled=blocked;$("mic").disabled=blocked;$("query").disabled=blocked;$("reset").disabled=blocked;$("logout").disabled=b;document.querySelectorAll(".patient,.suggestions button").forEach(n=>n.disabled=blocked);const clear=$("clearChart");if(clear)clear.disabled=blocked}
function banner(){
 const root=$("patientBanner");root.replaceChildren(el("div","avatar",patient?initials(patient.name):"+"));const detail=el("div");
 detail.append(el("div","eyebrow","CURRENT CHART"),el("h2","",patient?patient.name:"No patient selected"),el("small","",patient?patient.id+" · DOB "+patient.dob+" · "+patient.department:"Select a patient or ask for one by name."));root.append(detail);
 if(patient){const clear=el("button","ghost","Clear chart");clear.id="clearChart";clear.onclick=async()=>{if(busy)return;setBusy(true);try{await api("/api/patient",{method:"DELETE"});patient=null;banner();clearMessages()}catch(e){showError(e.message)}finally{setBusy(false)}};root.append(clear)}
 document.querySelectorAll(".patient").forEach(n=>n.classList.toggle("selected",n.dataset.id===patient?.id))
}
function clearMessages(){
 const w=el("div","welcome");w.append(el("div","pulse-icon","♧"),el("h2","",user?.role==="auditor"?"Audit workspace":patient?"Review "+patient.name.split(" ")[0]+"'s chart":"How can I help?"),el("p","",user?.role==="auditor"?"Open Access audit to review authorized metadata.":patient?"Ask for documented information or permitted operations.":"Ask to find a synthetic patient, then verify their identity."));
 $("messages").replaceChildren(w);$("trace").replaceChildren(el("div","trace-empty","Ask a question to see the actual workflow run."));$("sources").replaceChildren(el("p","muted","Record citations will appear here."));$("evidenceCount").textContent="0";$("latency").textContent="Ready";$("query").value="";if("speechSynthesis" in window)speechSynthesis.cancel()
}
async function loadRoster(){
 let list=await api("/api/patients");$("roster").replaceChildren();
 if(!list.length)$("roster").append(el("div","muted","No clinical patients assigned to this role."));
 list.forEach(p=>{let b=el("button","patient");b.dataset.id=p.id;b.append(el("div","avatar",initials(p.name)));let d=el("div");d.append(el("strong","",p.name),el("small","",p.id+" · "+p.department));b.append(d);b.onclick=()=>{if(busy)return;pending={kind:"manual",candidates:[p]};showConfirm(pending)};$("roster").append(b)});banner();setBusy(busy)
}
function suggestions(){
 const prompts=user?.role==="doctor"?[["Find Asha","Find Asha Rao"],["Chart summary","Give me a chart summary"],["Latest labs","Show latest labs"],["Previous result","What was her previous result?"],["Allergies + meds","Show allergies and medications"]]:user?.role==="receptionist"?[["Find Asha","Find Asha Rao"],["Availability","Show available appointment slots"],["Appointments","Show patient appointments"]]:[];
 $("suggestions").replaceChildren();for(const [label,q] of prompts){let b=el("button","",label);b.onclick=()=>{if(!busy){$("query").value=q;$("askForm").requestSubmit()}};$("suggestions").append(b)}
}
$("loginForm").onsubmit=async e=>{e.preventDefault();$("loginButton").disabled=true;$("loginError").textContent="";try{
 let r=await api("/api/login",{method:"POST",body:JSON.stringify({username:$("username").value,password:$("password").value})});token=r.token;user=await api("/api/me");patient=user.patient;$("userName").textContent=user.name;$("userRole").textContent=user.role.toUpperCase()+" · "+user.id;
 let h=await api("/api/health");$("llm").checked=h.cloud_configured;$("model").textContent="Groq · "+h.model;$("engine").textContent=h.cloud_configured?"Native tool calling enabled":"No API key; read-only rule fallback";
 await loadRoster();suggestions();clearMessages();$("loginDialog").close();$("password").value="";setBusy(false);if(user.role==="auditor")await openAudit()
 }catch(e){$("loginError").textContent=e.message}finally{$("loginButton").disabled=false}};
document.querySelectorAll("[data-login]").forEach(b=>{b.onclick=()=>{$("username").value=b.dataset.login;$("password").value="MedVoiceDemo!26"}});
$("loginDialog").addEventListener("cancel",e=>e.preventDefault());
$("logout").onclick=async()=>{if(busy)return;try{await api("/api/logout",{method:"POST"})}catch(e){}token=null;user=null;patient=null;pending=null;$("userName").textContent="Not signed in";$("userRole").textContent="";$("roster").replaceChildren();banner();clearMessages();suggestions();setBusy(false);$("loginDialog").showModal()};
$("reset").onclick=async()=>{if(busy)return;setBusy(true);try{await api("/api/conversation/reset",{method:"POST"});pending=null;clearMessages()}catch(e){showError(e.message)}finally{setBusy(false)}};
function appendMessage(kind,text,status){
 $("messages").querySelector(".welcome")?.remove();let m=el("div","message "+kind+(status?" "+status:""));m.append(el("div","byline",kind==="user"?"YOU":"MEDVOICE"));if(text)m.append(el("p","",text));$("messages").append(m);$("messages").scrollTop=$("messages").scrollHeight;return m
}
function showError(text){appendMessage("assistant",text,"clarify")}
function showConfirm(p){
 pending=p;chosen=null;$("confirmTitle").textContent=p.kind==="write"?"Approve administrative change":"Verify patient identity";$("confirmDescription").textContent=p.kind==="write"?"Review the exact proposed change. Nothing is written until you approve.":"Select the right patient using name, patient ID and date of birth.";let box=$("confirmData");box.replaceChildren();
 if(p.kind==="write"){box.append(el("strong","",p.operation.replaceAll("_"," ")),el("div","","Patient: "+(p.patient_id||"new registration")));Object.entries(p.arguments).forEach(([k,v])=>box.append(el("div","",k+": "+v)));$("confirmPatient").disabled=false}
 else{for(const candidate of p.candidates){let b=el("button","",candidate.name+" · "+candidate.id+" · DOB "+candidate.dob);b.onclick=()=>{chosen=candidate.id;box.querySelectorAll("button").forEach(v=>v.classList.remove("chosen"));b.classList.add("chosen");$("confirmPatient").disabled=false};box.append(b);if(p.candidates.length===1){chosen=candidate.id;b.classList.add("chosen")}}$("confirmPatient").disabled=!chosen}
 $("confirmDialog").showModal()
}
$("confirmDialog").addEventListener("cancel",e=>{e.preventDefault();finishConfirm(false)});
async function finishConfirm(approved){
 if(!pending||busy)return;let p=pending;pending=null;let selected=chosen;$("confirmDialog").close();setBusy(true);
 try{if(p.kind==="manual"){if(approved&&selected){patient=await api("/api/patient",{method:"POST",body:JSON.stringify({patient_id:selected,confirmed:true})});banner();clearMessages()}}
 else{let r=await api("/api/resume",{method:"POST",body:JSON.stringify({approved,patient_id:selected})});display(r);await loadRoster()}}
 catch(e){showError(e.message)}finally{setBusy(false)}
}
$("confirmPatient").onclick=()=>finishConfirm(true);$("cancelConfirm").onclick=()=>finishConfirm(false);
function display(r){
 patient=r.patient||null;banner();let content=r.status==="pending"?"Human confirmation required.":r.status==="ok"&&r.sections.length?"Authorized tool results:":r.answer;
 const msg=appendMessage("assistant",content,r.status==="pending"?"clarify":r.status);
 for(const s of r.sections||[]){let box=el("div","section");box.append(el("h4","",s.label));if(!s.rows.length)box.append(el("div","muted","No matching record documented."));for(const row of s.rows){let rr=el("div","record-row");rr.append(el("strong","",row.title),el("span","citation",row.id),el("div","",row.value));if(row.date)rr.append(el("small","",row.date));box.append(rr)}msg.append(box)}
 $("messages").scrollTop=$("messages").scrollHeight;$("trace").replaceChildren();
 for(const s of r.trace||[]){let row=el("div","trace-node");row.append(el("div","trace-icon "+s.status,s.status==="ok"?"✓":"!"));let d=el("div");d.append(el("strong","",nodeNames[s.node]||s.node),el("small","",s.detail));row.append(d,el("span","ms",s.ms+" ms"));$("trace").append(row)}
 if(r.status==="pending")$("trace").append(el("div","trace-empty","LangGraph interrupted · waiting for human confirmation"));
 $("latency").textContent=r.latency_ms+" ms";$("engine").textContent="Engine: "+r.engine+" · "+r.tool_names.length+" tool request(s)";$("sources").replaceChildren();$("evidenceCount").textContent=String(r.sources.length);
 for(const s of r.sources){let c=el("div","source");c.append(el("strong","",s.id+" · "+s.title),el("small","",s.date||"Record registry"));$("sources").append(c)}if(!r.sources.length)$("sources").append(el("p","muted","No records returned."));
 if(r.pending)showConfirm(r.pending);else if($("speakToggle").checked)speak(r.answer)
}
$("askForm").onsubmit=async e=>{e.preventDefault();if(busy||pending)return;let q=$("query").value.trim();if(!q)return;$("query").value="";appendMessage("user",q);setBusy(true);$("latency").textContent="Running…";try{display(await api("/api/ask",{method:"POST",body:JSON.stringify({query:q,use_llm:$("llm").checked})}))}catch(e){showError(e.message);$("latency").textContent="Error"}finally{setBusy(false)}};
$("llm").onchange=()=>{$("engine").textContent=$("llm").checked?"Native Groq tool calling selected":"Read-only rule fallback selected"};
function speak(text){if(!("speechSynthesis" in window))return;let voices=speechSynthesis.getVoices().filter(v=>v.localService&&v.lang.toLowerCase().startsWith("en"));if(!voices.length){$("voiceStatus").textContent="No local English speech voice found.";return}let u=new SpeechSynthesisUtterance(text);u.voice=voices[0];speechSynthesis.cancel();speechSynthesis.speak(u)}
$("mic").onclick=async()=>{if(recorder?.state==="recording"){recorder.stop();return}if(busy||pending)return;if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){$("voiceStatus").textContent="Microphone unavailable; use text.";return}try{
 stream=await navigator.mediaDevices.getUserMedia({audio:true});chunks=[];recorder=new MediaRecorder(stream);
 recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)}
 recorder.onstop=async()=>{clearTimeout(timer);stream.getTracks().forEach(t=>t.stop());$("mic").classList.remove("recording");$("mic").textContent="●";setBusy(true);$("voiceStatus").textContent="Transcribing synthetic demo audio with Groq…";try{let type=recorder.mimeType||"audio/webm",form=new FormData();form.append("audio",new Blob(chunks,{type}),"demo."+ (type.includes("mp4")?"m4a":"webm"));let r=await api("/api/transcribe",{method:"POST",body:form});$("query").value=r.transcript.slice(0,500);$("voiceStatus").textContent="Review transcript, then send."; $("query").focus()}catch(e){$("voiceStatus").textContent=e.message}finally{chunks=[];recorder=null;setBusy(false)}};
 recorder.start();setBusy(true);$("mic").disabled=false;$("mic").classList.add("recording");$("mic").textContent="■";$("voiceStatus").textContent="Recording demo audio… click stop (max 45 seconds).";timer=setTimeout(()=>{if(recorder?.state==="recording")recorder.stop()},45000)
 }catch(e){stream?.getTracks().forEach(t=>t.stop());setBusy(false);$("voiceStatus").textContent="Microphone permission denied or unavailable."}};
function renderAudit(){let filter=$("auditFilter").value.toLowerCase(),rows=auditData.filter(r=>JSON.stringify(r).toLowerCase().includes(filter));$("auditRows").replaceChildren();if(!rows.length)$("auditRows").append(el("p","muted","No matching events."));for(let r of rows){let row=el("div","audit-row");row.append(el("strong","",r.operation+" · "+(r.actor||"unknown")),el("span",r.status,r.status),el("span","",(r.patient_id||"No chart")+" · "+(r.tool||r.reason||"")),el("span","",new Date(r.ts).toLocaleString()));$("auditRows").append(row)}}
async function openAudit(){if(!user||busy)return;try{auditData=await api("/api/audit");renderAudit();if(!$("auditDialog").open)$("auditDialog").showModal()}catch(e){showError(e.message)}}
$("auditNav").onclick=openAudit;$("auditFilter").oninput=renderAudit;$("closeAudit").onclick=()=>$("auditDialog").close();
if("speechSynthesis" in window)speechSynthesis.getVoices();banner();clearMessages();setBusy(false);$("loginDialog").showModal();
