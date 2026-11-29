/* Orca AI UI preview. All records in this file are illustrative local sample data. */
const sample = {
 projects:[
  {name:"Orca orchestration core",description:"Agent lifecycle and task coordination",progress:72,icon:"◈",branch:"feature/orchestration"},
  {name:"Workspace interface",description:"Command center and project experience",progress:48,icon:"▦",branch:"ui-ux/command-center"},
  {name:"Execution runtime",description:"Tool adapters and execution pipeline",progress:26,icon:"⌁",branch:"feature/runtime"}
 ],
 agents:[
  {id:"a-01",name:"Atlas",role:"Architecture analyst",task:"Mapping orchestration boundaries",status:"working",files:["docs/architecture.md","src/orchestrator/plan.ts"],initials:"AT"},
  {id:"a-02",name:"Pixel",role:"Frontend engineer",task:"Building command center UI",status:"working",files:["index.html","styles.css","app.js"],initials:"PX"},
  {id:"a-03",name:"Sage",role:"Test engineer",task:"Reviewing task lifecycle cases",status:"review",files:["tests/task-lifecycle.test.ts"],initials:"SG"},
  {id:"a-04",name:"Relay",role:"Integration specialist",task:"Waiting for runtime interface",status:"idle",files:["docs/runtime-contract.md"],initials:"RL"}
 ],
 tasks:[
  {title:"Define agent lifecycle contract",owner:"Atlas",status:"In progress",tag:"Architecture"},
  {title:"Build responsive command center",owner:"Pixel",status:"In progress",tag:"Frontend"},
  {title:"Review task dependency model",owner:"Sage",status:"Needs review",tag:"Review"},
  {title:"Connect runtime event stream",owner:"Relay",status:"Blocked",tag:"Blocked"}
 ],
 activity:[
  {icon:"↗",text:"<strong>Atlas</strong> shared an architecture finding with <strong>Pixel</strong>",time:"2 min ago"},
  {icon:"✓",text:"<strong>Pixel</strong> completed the navigation layout",time:"18 min ago"},
  {icon:"⇄",text:"<strong>Sage</strong> requested a review from <strong>Atlas</strong>",time:"34 min ago"},
  {icon:"⌁",text:"<strong>Manager</strong> assigned a new integration task to <strong>Relay</strong>",time:"51 min ago"}
 ]
};
const $=s=>document.querySelector(s);
const esc=s=>String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function renderProjects(){ $("#project-list").innerHTML=sample.projects.map(p=>`<div class="project-row"><div class="project-symbol">${p.icon}</div><div class="project-copy"><strong>${esc(p.name)}</strong><small>${esc(p.description)}</small><div class="project-progress"><span style="width:${p.progress}%"></span></div></div><span class="project-percent">${p.progress}%</span></div>`).join("");}
function renderAgents(){ $("#agent-list").innerHTML=sample.agents.slice(0,4).map(a=>`<div class="agent-row" data-agent="${esc(a.id)}"><div class="agent-avatar">${esc(a.initials)}</div><div class="agent-copy"><strong>${esc(a.name)} <span style="color:var(--faint);font-weight:400">· ${esc(a.role)}</span></strong><small>${esc(a.task)}</small></div><span class="agent-state ${a.status}"><i class="state-dot"></i>${a.status==="working"?"Working":a.status==="review"?"Review":"Idle"}</span></div>`).join("");$("#agent-nav-count").textContent=sample.agents.length;}
function renderTasks(){ $("#task-list").innerHTML=sample.tasks.map((t,i)=>`<div class="task-row"><span class="task-check"></span><div class="task-copy"><strong>${esc(t.title)}</strong><small>${esc(t.owner)} · ${esc(t.status)}</small></div><span class="task-tag ${t.status==="Blocked"?"blocked":""}">${esc(t.tag)}</span></div>`).join("");}
function renderActivity(){ $("#activity-list").innerHTML=sample.activity.map(a=>`<div class="activity-row"><div class="activity-symbol">${esc(a.icon)}</div><div class="activity-copy">${a.text}<small>${esc(a.time)}</small></div></div>`).join("");}
function toast(message){const el=$("#toast");el.textContent=message;el.classList.add("show");clearTimeout(toast.timer);toast.timer=setTimeout(()=>el.classList.remove("show"),2400);}
function showAgent(id){const a=sample.agents.find(x=>x.id===id);if(!a)return;$("#dialog-title").textContent=a.name;$("#dialog-body").innerHTML=`<div class="detail-line"><strong>Role</strong>${esc(a.role)}</div><div class="detail-line"><strong>Current assignment</strong>${esc(a.task)}</div><div class="detail-line"><strong>Status</strong>${esc(a.status)} · Sample preview state</div><div class="detail-line"><strong>Assigned files</strong>${a.files.map(esc).join("<br>")}</div><div class="detail-line">This agent record is illustrative. Live identity, task ownership and file access must come from the orchestration API.</div>`;$("#detail-dialog").showModal();}
const views={overview:["Command center","A clear view of your projects, agents and engineering activity."],projects:["Projects","Explore project health, progress and active workspaces."],tasks:["Task board","Track assignments, dependencies and execution state."],agents:["Agent roster","Inspect dynamically created agents and their responsibilities."],activity:["Activity stream","Review recent events and coordination history."],communication:["Agent network","Understand how agents exchange findings and hand off work."],files:["Files & changes","Explore ownership, recent edits and integration status."],settings:["Workspace settings","Configure your workspace and future runtime connections."]};
function switchView(view){const data=views[view]||views.overview;$("#page-title").innerHTML=esc(data[0])+'<span class="heading-period">.</span>';$("#page-subtitle").textContent=data[1];$("#breadcrumb-current").textContent=data[0];document.querySelectorAll(".nav-item[data-view]").forEach(b=>b.classList.toggle("active",b.dataset.view===view));if(view!=="overview")toast(data[0]+" view is part of the preview roadmap.");$("#sidebar").classList.remove("open");}
renderProjects();renderAgents();renderTasks();renderActivity();
document.addEventListener("click",e=>{
 const nav=e.target.closest("[data-view]");if(nav){switchView(nav.dataset.view);return;}
 const go=e.target.closest("[data-go]");if(go){switchView(go.dataset.go);return;}
 const agent=e.target.closest("[data-agent]");if(agent){showAgent(agent.dataset.agent);return;}
});
$("#theme-toggle").addEventListener("click",()=>{document.body.classList.toggle("light-theme");toast(document.body.classList.contains("light-theme")?"Light theme enabled":"Dark theme enabled");});
$("#mobile-menu").addEventListener("click",()=>$("#sidebar").classList.toggle("open"));
$("#refresh-button").addEventListener("click",()=>toast("Preview refreshed · sample data unchanged"));
$("#new-task-button").addEventListener("click",()=>toast("Task creation will be enabled when the task API is connected."));
$("#notice-dismiss").addEventListener("click",()=>$(".notice-bar").remove());
$("#dialog-close").addEventListener("click",()=>$("#detail-dialog").close());
$("#detail-dialog").addEventListener("click",e=>{if(e.target===$("#detail-dialog"))$("#detail-dialog").close();});
document.addEventListener("keydown",e=>{if(e.key==="Escape")$("#sidebar").classList.remove("open");});
