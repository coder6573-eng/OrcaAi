/* Orca AI frontend — live backend data only. No fixtures or generated records. */
const $ = (selector) => document.querySelector(selector);
const state = {
  apiBase: localStorage.getItem("orca.apiBase") || "http://127.0.0.1:8000",
  runId: localStorage.getItem("orca.runId") || "",
  run: null, agents: [], tasks: [], messages: [], activeView: "overview",
  timer: null, loading: false, error: ""
};
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, c => ({
  "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"
}[c]));
const date = (value) => value ? new Date(value).toLocaleString() : "—";
const statusLabel = (value) => String(value || "unknown").replaceAll("_"," ");
function apiUrl(path) { return state.apiBase.replace(/\/$/,"") + path; }
async function api(path, options={}) {
  const response = await fetch(apiUrl(path), {
    ...options, headers: { "Content-Type":"application/json", ...(options.headers || {}) }
  });
  if (!response.ok) {
    const body = await response.text();
    throw new Error(`${response.status} ${response.statusText}: ${body.slice(0,240)}`);
  }
  return response.status === 204 ? null : response.json();
}
function toast(message) {
  const node=$("#toast"); node.textContent=message; node.classList.add("show");
  clearTimeout(toast.timer); toast.timer=setTimeout(()=>node.classList.remove("show"),2800);
}
function empty(title, detail) {
  return `<div class="empty-state"><strong>${esc(title)}</strong><p>${esc(detail)}</p></div>`;
}
function statusPill(status) {
  return `<span class="status-pill ${esc(status)}"><i></i>${esc(statusLabel(status))}</span>`;
}
function shellStatus() {
  $("#runtime-status").textContent = state.loading ? "Loading backend records" : state.run ? `Run · ${statusLabel(state.run.status)}` : "No run connected";
  $("#run-cancel").hidden = !(state.run && ["planning","running"].includes(state.run.status));
  $("#runtime-indicator").classList.toggle("connected", !!state.run);
  $("#connection-copy").textContent = state.loading
    ? "Fetching persisted run, agent, task and message records."
    : state.error ? `Backend unavailable: ${state.error}`
    : state.run ? `Connected to run ${state.run.id}` : "Connect to the backend and start a run, or enter an existing run ID.";
  if(state.error) $("#runtime-status").textContent = "Backend unavailable";
}
function renderOverview() {
  const counts = {
    agents: state.agents.length,
    working: state.agents.filter(a=>a.status==="working").length,
    tasks: state.tasks.length,
    completed: state.tasks.filter(t=>t.status==="completed").length
  };
  $("#content-root").innerHTML = `
    ${state.loading?`<section class="panel"><p class="muted">Loading persisted backend records…</p></section>`:""}
    <div class="metric-grid">
      <article class="metric-card"><span>Agents created</span><strong>${state.run?counts.agents:"—"}</strong><small>From this run</small></article>
      <article class="metric-card"><span>Working agents</span><strong>${state.run?counts.working:"—"}</strong><small>Backend lifecycle state</small></article>
      <article class="metric-card"><span>Tasks recorded</span><strong>${state.run?counts.tasks:"—"}</strong><small>From this run</small></article>
      <article class="metric-card"><span>Completed tasks</span><strong>${state.run?counts.completed:"—"}</strong><small>Backend-confirmed completion</small></article>
    </div>
    ${state.error?`<section class="panel"><p class="error-text">Backend connection error: ${esc(state.error)}</p></section>`:""}
    <div class="overview-grid">
      <section class="panel"><div class="panel-heading"><div><span class="panel-kicker">MANAGER RUN</span><h2>Current execution</h2></div>${state.run?statusPill(state.run.status):""}</div>
        ${state.run?`<p class="run-request">${esc(state.run.request)}</p><p class="muted">Created ${date(state.run.created_at)} · Updated ${date(state.run.updated_at)}</p>${state.run.error?`<p class="error-text">${esc(state.run.error)}</p>`:""}` : empty("No run connected","Start a request or connect using an existing run ID. No workspace records are shown until then.")}
      </section>
      <section class="panel"><div class="panel-heading"><div><span class="panel-kicker">PROJECTS</span><h2>Project information</h2></div></div>
        ${empty("Project API unavailable","The current backend contract does not expose project listing or project metadata.")}
      </section>
    </div>
    <div class="overview-grid">
      <section class="panel"><div class="panel-heading"><div><span class="panel-kicker">DYNAMIC TEAM</span><h2>Agents</h2></div><button class="text-button" data-view="agents">View agents →</button></div>${renderAgentRows(4)}</section>
      <section class="panel"><div class="panel-heading"><div><span class="panel-kicker">EXECUTION</span><h2>Tasks</h2></div><button class="text-button" data-view="tasks">View tasks →</button></div>${renderTaskRows(4)}</section>
    </div>
    <section class="panel"><div class="panel-heading"><div><span class="panel-kicker">COLLABORATION</span><h2>Recent messages</h2></div><button class="text-button" data-view="network">Open network →</button></div>${renderMessages(4)}</section>`;
}
function renderAgentRows(limit=state.agents.length) {
  if (state.loading) return empty("Loading agent records","Waiting for the backend response.");
  if (!state.run) return empty("Agents not connected","Connect to a run to load agents created by the Main Manager.");
  if (!state.agents.length) return empty("No agents returned","The backend has not returned any agent records for this run yet.");
  return state.agents.slice(0,limit).map(a=>`<article class="record-row"><div class="record-main"><strong>${esc(a.name)}</strong><small>${esc(a.role)} · ${esc(a.expertise)}</small><small class="record-id">${esc(a.id)}</small></div>${statusPill(a.status)}</article>`).join("");
}
function renderTaskRows(limit=state.tasks.length) {
  if (state.loading) return empty("Loading task records","Waiting for the backend response.");
  if (!state.run) return empty("Tasks not connected","Connect to a run to load actual task records.");
  if (!state.tasks.length) return empty("No tasks returned","No task records are available for this run yet.");
  return state.tasks.slice(0,limit).map(t=>{
    const owner=state.agents.find(a=>a.id===t.agent_id);
    return `<article class="record-row"><div class="record-main"><strong>${esc(t.title)}</strong><small>${esc(owner?.name || t.agent_id || "Unassigned")} · ${esc(t.description)}</small><small class="record-id">${esc(t.id)}</small></div>${statusPill(t.status)}</article>`;
  }).join("");
}
function renderMessages(limit=state.messages.length) {
  if (state.loading) return empty("Loading communications","Waiting for the backend response.");
  if (!state.run) return empty("Communications not connected","Connect to a run to load persisted agent messages.");
  if (!state.messages.length) return empty("No communications recorded","No messages have been returned for this run.");
  return state.messages.slice(-limit).reverse().map(m=>{
    const sender=state.agents.find(a=>a.id===m.sender_id);
    const recipient=state.agents.find(a=>a.id===m.recipient_id);
    return `<article class="message-row"><div class="message-route"><strong>${esc(sender?.name || m.sender_id)}</strong><span>→</span><strong>${esc(recipient?.name || m.recipient_id || "Broadcast")}</strong><span class="message-kind">${esc(m.kind)}</span></div><p>${esc(m.content)}</p><small>${date(m.created_at)}</small></article>`;
  }).join("");
}
function renderView(view) {
  state.activeView=view;
  const meta={
    overview:["Command center","Live records from the selected Orca Manager run."],
    agents:["Agent roster","Dynamically created agents and their backend lifecycle states."],
    tasks:["Task board","Persisted tasks, assignments, dependencies and results."],
    network:["Agent network","Communication relationships derived from persisted messages."],
    activity:["Activity","The current backend exposes message history; a unified event feed is not available yet."],
    projects:["Projects","Project metadata is not exposed by the current backend API."],
    files:["Files & changes","A project file listing endpoint is not exposed by the current backend API."],
    settings:["Connection settings","Configure the backend address and connect to a run."]
  };
  const [title,subtitle]=meta[view]||meta.overview;
  $("#page-title").textContent=title; $("#heading-label").textContent=title+"."; $("#page-subtitle").textContent=subtitle;
  document.querySelectorAll("[data-view]").forEach(el=>el.classList.toggle("active",el.dataset.view===view));
  if(view==="overview") renderOverview();
  else if(view==="agents") $("#content-root").innerHTML=`<section class="panel"><div class="panel-heading"><h2>Agents · ${state.agents.length}</h2></div>${renderAgentRows()}</section>`;
  else if(view==="tasks") $("#content-root").innerHTML=`<section class="panel"><div class="panel-heading"><h2>Tasks · ${state.tasks.length}</h2></div>${renderTaskRows()}</section>`;
  else if(view==="network") {
    const links=new Map();
    state.messages.forEach(m=>{
      const fromAgent=state.agents.some(a=>a.id===m.sender_id);
      const toAgent=state.agents.some(a=>a.id===m.recipient_id);
      if(fromAgent && toAgent) { const key=[m.sender_id,m.recipient_id].sort().join("::"); links.set(key,(links.get(key)||0)+1); }
    });
    const edges=[...links.entries()].map(([key,count])=>{
      const [a,b]=key.split("::");
      const aa=state.agents.find(x=>x.id===a), bb=state.agents.find(x=>x.id===b);
      return `<article class="network-link"><strong>${esc(aa?.name||a)}</strong><span>↔</span><strong>${esc(bb?.name||b)}</strong><small>${count} persisted message(s)</small></article>`;
    }).join("");
    $("#content-root").innerHTML=`<section class="panel"><div class="panel-heading"><div><span class="panel-kicker">DERIVED FROM BACKEND MESSAGES</span><h2>Communication links</h2></div></div>
      ${!state.run?empty("No run connected","Connect to a run to build the network from actual agent and message records."):!state.agents.length?empty("No agents returned","The backend has not returned agent records for this run."):!edges?empty("No communication links yet","No addressed agent-to-agent messages are recorded. Agent cards below are real backend records."): `<div class="network-list">${edges}</div>`}
      <h2 class="subheading">Agents in this run</h2>${renderAgentRows()}</section>
      <section class="panel"><div class="panel-heading"><h2>Communication history</h2></div>${renderMessages()}</section>`;
  } else if(view==="activity") $("#content-root").innerHTML=`<section class="panel"><div class="panel-heading"><h2>Persisted messages</h2></div>${renderMessages()}</section>`;
  else if(view==="projects") $("#content-root").innerHTML=`<section class="panel">${empty("Projects are not connected","The backend currently has no workspace/project listing endpoint. No project cards or statistics are fabricated.")}</section>`;
  else if(view==="files") $("#content-root").innerHTML=`<section class="panel">${empty("File explorer unavailable","The backend currently exposes no file-list or diff endpoint. The run result may include a final workspace manifest after completion, but there is no live file browser API.")}</section>`;
  else $("#content-root").innerHTML=`
    <section class="panel settings-panel"><h2>Backend connection</h2><label for="api-base">API base URL</label><input id="api-base" value="${esc(state.apiBase)}" inputmode="url" autocomplete="url"><p class="muted">On a phone connecting to a backend running on your laptop, use the laptop's LAN IP and port 8000, not 127.0.0.1.</p><button class="button button-primary" id="save-api">Save address and check health</button><p id="health-result" class="muted"></p></section>
    <section class="panel settings-panel"><h2>Connect to a run</h2><label for="run-id">Existing run ID</label><input id="run-id" value="${esc(state.runId)}" placeholder="Paste a run ID"><button class="button button-secondary" id="connect-run">Connect run</button></section>`;
  $("#sidebar").classList.remove("open");
}
async function refreshRun() {
  if(!state.runId) { state.loading=false; state.error=""; state.run=null; state.agents=[]; state.tasks=[]; state.messages=[]; shellStatus(); renderView(state.activeView); return; }
  state.loading=true; shellStatus(); renderView(state.activeView);
  try {
    const [run,agents,tasks,messages]=await Promise.all([
      api(`/api/runs/${encodeURIComponent(state.runId)}`),
      api(`/api/runs/${encodeURIComponent(state.runId)}/agents`),
      api(`/api/runs/${encodeURIComponent(state.runId)}/tasks`),
      api(`/api/runs/${encodeURIComponent(state.runId)}/messages`)
    ]);
    state.run=run; state.agents=agents; state.tasks=tasks; state.messages=messages; state.error="";
  } catch(error) {
    state.error=error.message;
    state.run=null; state.agents=[]; state.tasks=[]; state.messages=[];
  } finally {state.loading=false; shellStatus(); renderView(state.activeView);}
}
async function startRun(request) {
  try {
    const result=await api("/api/runs",{method:"POST",body:JSON.stringify({request})});
    state.runId=result.run_id; localStorage.setItem("orca.runId",state.runId);
    $("#run-dialog").close(); toast("Run accepted by backend"); await refreshRun(); startPolling();
  } catch(error){toast("Could not start run: "+error.message);}
}
function startPolling() {
  clearInterval(state.timer);
  if(!state.runId)return;
  state.timer=setInterval(async()=>{
    await refreshRun();
    if(state.run && ["completed","failed","cancelled"].includes(state.run.status)) clearInterval(state.timer);
  },3000);
}
function bind() {
  document.addEventListener("click",e=>{
    const nav=e.target.closest("[data-view]"); if(nav){renderView(nav.dataset.view);return;}
    if(e.target.closest("#mobile-menu")) $("#sidebar").classList.toggle("open");
    if(e.target.closest("#start-run")) $("#run-dialog").showModal();
    if(e.target.closest("#save-api")) saveApiSettings();
    if(e.target.closest("#connect-run")) connectRun();
    if(e.target.closest("#dialog-close")) $("#detail-dialog")?.close();
  });
  $("#run-form").addEventListener("submit",e=>{e.preventDefault();const request=$("#run-request").value.trim();if(request.length<8){toast("Enter a development request of at least 8 characters.");return;}startRun(request);});
  $("#run-cancel").addEventListener("click",async()=>{
    if(!state.runId)return;
    try{await api(`/api/runs/${encodeURIComponent(state.runId)}/cancel`,{method:"POST"});toast("Cancellation requested");await refreshRun();}
    catch(error){toast("Cancellation unavailable: "+error.message);}
  });
  $("#refresh-button").addEventListener("click",()=>refreshRun());
  $("#theme-toggle").addEventListener("click",()=>{document.body.classList.toggle("light-theme");});
}
async function connectRun() {
  const id=$("#run-id")?.value.trim();if(!id)return;
  state.runId=id;localStorage.setItem("orca.runId",id);await refreshRun();startPolling();
}
async function saveApiSettings() {
  const value=$("#api-base")?.value.trim().replace(/\/$/,"");if(!value)return;
  if(!/^https?:\/\//i.test(value)){toast("Enter a valid http:// or https:// URL");return;}
  state.apiBase=value;localStorage.setItem("orca.apiBase",value);
  try{const health=await api("/health");$("#health-result").textContent=`Backend healthy · provider configured: ${health.provider_configured?"yes":"no"}`;toast("Backend address saved");}
  catch(error){$("#health-result").textContent="Connection failed: "+error.message;}
}
bind(); shellStatus(); renderView("overview"); refreshRun(); startPolling();
