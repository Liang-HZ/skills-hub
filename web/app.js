const $=s=>document.querySelector(s);
const esc=s=>(s||"").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/"/g,"&quot;").replace(/'/g,"&#39;");
const base=p=>p.split(/[\\/]/).filter(Boolean).pop();
const TOKEN="__CSRF__";
let S=null, TAB=localStorage.getItem("tab")||"skills", FILTER="all", ED=null, SE_ORIG=null;
let SKILL_SORT=localStorage.getItem("sk_sort")||"name";
if(SKILL_SORT==="default")SKILL_SORT="name";   // 兼容旧 localStorage
const SORT_DEFAULT_DIR={name:"asc",refs:"desc",uses:"desc",created:"desc",updated:"desc"};
let SKILL_DIR=localStorage.getItem("sk_dir")||SORT_DEFAULT_DIR[SKILL_SORT]||"desc";
let USAGE=null, USAGE_LOADING=false;
let VIEW=localStorage.getItem("sk_view")||"cards";   // 技能页视图:cards | matrix
/* 行内小图标:统一 24 视口、描边风格;不用 emoji/符号字,深浅色都能跟 currentColor */
const I={
check:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5L20 7"/></svg>',
x:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
folder:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z"/></svg>',
plus:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
chev:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M6 9l6 6 6-6"/></svg>',
search:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>',
refresh:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M23 4v6h-6"/><path d="M1 20v-6h6"/><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"/></svg>',
lint:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M9 12l2 2 4-4"/><circle cx="12" cy="12" r="9"/></svg>',
edit:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/></svg>',
eye:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7S1 12 1 12z"/><circle cx="12" cy="12" r="3"/></svg>',
fork:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><rect x="8" y="8" width="13" height="13" rx="2"/><path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3"/></svg>',
ref:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M7 17l10-10M9 7h8v8"/></svg>',
bolt:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M13 2L4 14h7l-1 8 9-12h-7l1-8z"/></svg>',
warn:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/></svg>',
grid:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="8" height="8" rx="1.5"/><rect x="13" y="3" width="8" height="8" rx="1.5"/><rect x="3" y="13" width="8" height="8" rx="1.5"/><rect x="13" y="13" width="8" height="8" rx="1.5"/></svg>',
list:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 6h16M4 12h16M4 18h16"/></svg>',
copy:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/></svg>',
};
let LANG=localStorage.getItem("lang")||detectLang();
function detectLang(){
  const bl=(navigator.language||navigator.languages?.[0]||"").toLowerCase();
  return bl.startsWith("en")?"en":"zh";
}

/* I18N 文案表见 i18n.js */
function t(k){return (I18N[LANG]&&I18N[LANG][k])||I18N.zh[k]||k}
function tf(k,vars){let s=t(k);if(vars)for(const[k2,v]of Object.entries(vars))s=s.replace(k2,v);return s}
function applyI18n(){
  document.title=t('app_name');
  document.documentElement.lang=LANG==='en'?'en':'zh-CN';
  document.querySelectorAll('[data-i18n]').forEach(e=>e.textContent=t(e.dataset.i18n));
  document.querySelectorAll('[data-i18n-ph]').forEach(e=>e.placeholder=t(e.dataset.i18nPh));
  document.querySelectorAll('[data-i18n-title]').forEach(e=>e.title=t(e.dataset.i18nTitle));
}
function toggleLang(){LANG=LANG==="zh"?"en":"zh";localStorage.setItem("lang",LANG);render();applyI18n()}

function toast(m){const t=$("#toast");t.textContent=m;t.classList.add("show");
  clearTimeout(t._h);t._h=setTimeout(()=>t.classList.remove("show"),3600)}

async function api(p,b){const r=await fetch(p,{method:"POST",
  headers:{"Content-Type":"application/json","X-Hub-Token":TOKEN,"X-Hub-Lang":LANG},
  body:JSON.stringify(b)});return await r.json()}
async function post(p,b){const j=await api(p,b);if(j.out)toast(j.out);await load();return j}

function typing(){ // 正在页面内的输入框里打字时,刷新不要重渲染把内容吞掉
  const a=document.activeElement;
  return a&&["INPUT","TEXTAREA","SELECT"].includes(a.tagName)&&$("#page").contains(a);
}
async function load(){S=await (await fetch("/api/state")).json();
  if(typing())renderNav();else render()}
async function refreshSkills(btn){ // 重新扫库,拿到磁盘上新增/改动的技能,不用整页刷新
  if(btn){btn.classList.add("spin");btn.disabled=true}
  try{await load()}finally{toast(t('toast_refreshed'))} // load() 会重渲染,btn 随之消失,spin/disabled 无需手动还原
}

function show(t){TAB=t;localStorage.setItem("tab",t);if(t==="insights")loadUsage();render()}
async function loadUsage(){
  if(USAGE_LOADING)return;
  USAGE_LOADING=true;
  try{const j=await fetch("/api/usage").then(r=>r.json());if(j.ok)USAGE=j.skills}
  catch(e){}
  finally{USAGE_LOADING=false}
  if(!typing())render();
}

/* ---------- 徽章 ---------- */
function trunc(s,n){return s&&s.length>n?s.slice(0,n)+"…":s||""}
function sourceUrl(name){
  const src=S.sources.find(s=>s.name===name);
  if(!src||!src.url)return "";
  let u=src.url.replace(/\.git$/,"");
  // SSH 格式 git@github.com:owner/repo -> https://github.com/owner/repo
  const m=u.match(/^git@([^:]+):(.+)$/);
  return m?`https://${m[1]}/${m[2]}`:u;
}
function originTag(o){
  if(!o||o.type==="own")return `<span class="tag src-own">${t('chip_own')}</span>`;
  const url=o.source?sourceUrl(o.source):"";
  const name=esc(trunc(o.source||"",12));
  const link=url?`<a class="src-link" href="${esc(url)}" target="_blank" rel="noopener" title="${esc(o.source||"")}">${name}</a>`:`<span>${name}</span>`;
  if(o.type==="ref")return `<span class="tag src-ref" title="${t('tag_imported_ref')}">${I.ref}${link}</span>`;
  return `<span class="tag src-copy" title="${t('tag_imported_copy')}">${I.fork}${link}</span>`;
}
function pill(skill,target,label,state,title,isProj){
  const offLabel=LANG==='en'?'Click to disable':'点击关闭';
  const onLabel=LANG==='en'?'Click to enable':'点击开启';
  const ico=isProj?I.folder:"";
  if(state==="hub-link"||state==="copy-synced")
    return `<span class="pill on" title="${offLabel} · ${esc(title)}" onclick="toggle('${esc(target)}','${skill}',false)">${isProj?I.folder:I.check}${esc(label)}</span>`;
  if(state==="absent")
    return `<span class="pill" title="${onLabel} · ${esc(title)}" onclick="toggle('${esc(target)}','${skill}',true)">${ico}${esc(label)}</span>`;
  const warnTitle=LANG==='en'?'Not managed by this library - see top notice':'这一处不归本库管,见顶部提示';
  return `<span class="pill warn" title="${state}: ${warnTitle}">${esc(label)} ⚠</span>`;
}

/* ---------- 侧边栏 ---------- */
const ICONS={
skills:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>',
sets:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2l9 5-9 5-9-5 9-5z"/><path d="M3 12l9 5 9-5"/><path d="M3 17l9 5 9-5"/></svg>',
usage:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 12h6l2-7 4 14 2-7h4"/></svg>',
sources:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.6 3.8 5.7 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.7-3.8-9S9.5 5.6 12 3z"/></svg>',
settings:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1 1.55V21a2 2 0 1 1-4 0v-.09a1.7 1.7 0 0 0-1-1.55 1.7 1.7 0 0 0-1.87.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.7 1.7 0 0 0 .34-1.87 1.7 1.7 0 0 0-1.55-1H3a2 2 0 1 1 0-4h.09a1.7 1.7 0 0 0 1.55-1 1.7 1.7 0 0 0-.34-1.87l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.7 1.7 0 0 0 1.87.34h.01a1.7 1.7 0 0 0 1-1.55V3a2 2 0 1 1 4 0v.09a1.7 1.7 0 0 0 1 1.55h.01a1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.7 1.7 0 0 0-.34 1.87v.01a1.7 1.7 0 0 0 1.55 1H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.55 1z"/></svg>',
insights:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 3v16a2 2 0 0 0 2 2h16"/><rect x="7" y="13" width="3" height="5" rx="1"/><rect x="12.5" y="8" width="3" height="10" rx="1"/><rect x="18" y="4" width="3" height="14" rx="1"/></svg>'};

function renderNav(){
  const items=[
    ["skills",t('nav_skills'),`<span class="cnt">${S.skills.length}</span>`],
    ["sets",t('nav_sets'),`<span class="cnt">${Object.keys(S.sets).length||""}</span>`],
    ["usage",t('nav_usage'),""],
    ["insights",t('nav_insights'),""],
    ["sources",t('nav_sources'),""],
    ["settings",t('nav_settings'),""]];
  $("#nav").innerHTML=items.map(([id,label,extra])=>
    `<button class="${TAB===id?'active':''}" onclick="show('${id}')">${ICONS[id]}${label}${extra}</button>`).join("");
  const v=S.app_version||{};
  const sf=(S.platform==="darwin"
    ?`<div class="st ${S.autostart?'on':''}">${S.autostart?t('autostart_on'):t('autostart_off')}</div>`:"")
    +`<div class="ver" title="${t('h_update')}" onclick="show('settings')">${esc(v.tag||"")}${v.head?" · "+esc(v.head.split(" ")[0]):""}</div>`;
  $("#sidefoot").innerHTML=sf;
}

/* ---------- 技能页 ---------- */
/* 目录族(.claude/.codex/.zcode/…)一律从 S.kinds 取,前端不再各处硬写族名。
   visibleKinds():本机装了的 + always 的 + 这个技能已经放进去的(传 k 时),空位置不占版面。 */
function allKinds(){return (S.kinds||[]).map(x=>x.kind)}
function isKind(target){return allKinds().includes(target)}
function kindMeta(kind){return (S.kinds||[]).find(x=>x.kind===kind)}
function kindRoot(kind){const m=kindMeta(kind);return (m&&m.root)||("~/."+kind+"/skills")}
function projRel(kind){const m=kindMeta(kind);return (m&&m.proj_rel)||("."+kind+"/skills")}
function visibleKinds(k){
  return (S.kinds||[]).filter(x=>x.always||(S.kind_roots&&S.kind_roots[x.kind])
    ||(k&&k.places[x.kind]&&k.places[x.kind]!=="absent"));
}
function placeLabel(target){       // 机器码(如 "claude" 或 "path::kind")-> 当前语言下的展示名
  if(isKind(target))return t('pill_'+target);
  const [p,kind]=target.split("::");
  return tf('t_place_project',{PATH:esc(p),KIND:esc(projRel(kind).split("/")[0].replace(/^\./,""))});
}
function fewNames(names){          // 截断展示 + 语言相应的分隔符/后缀,如 "a、b、c 等" / "a, b, c and more"
  const shown=names.slice(0,3).map(esc).join(LANG==='en'?', ':'、');
  return names.length>3?shown+t('few_more_suffix'):shown;
}
function warningsHtml(){
  let html = S.warnings.filter(w=>w.kind!=="diverged").map(w=>{
    if(w.kind==="broken")
      return tf('w_broken_msg',{PLACE:placeLabel(w.target),COUNT:w.names.length,NAMES:fewNames(w.names)});
    if(w.kind==="unmanaged")
      return tf('w_unmanaged_msg',{PLACE:placeLabel(w.target),COUNT:w.names.length,NAMES:fewNames(w.names),SCANBTN:t('btn_scan')});
    if(w.kind==="aliased")
      return tf('w_aliased_msg',{PLACE:placeLabel(w.target),ROOT:esc(kindRoot(w.target)),PATHR:esc(w.path),
        SAME:w.names.length?tf('w_aliased_same',{NAMES:w.names.map(k=>placeLabel(k)).join(LANG==='en'?', ':'、')}):""});
    return tf('w_stale_msg',{PATH:esc(w.target),CLEANBTN:t('btn_clean')});   // kind==="stale"
  }).map(msg=>`<div class="warnbox">${I.warn}<span>${msg}</span></div>`).join("");
  if(S.divergences && S.divergences.length){
    const byTarget = {};
    for(const d of S.divergences){ (byTarget[d.target]=byTarget[d.target]||[]).push(d); }
    for(const [target, ds] of Object.entries(byTarget)){
      const items = ds.map(d=>
        `<span class="dv-item">${esc(d.name)}
           <a class="dv-link" onclick="showDiff('${esc(d.name)}','${esc(d.target)}')">${t('w_view_diff')}</a>
           <a class="dv-link" onclick="relink('${esc(d.name)}','${esc(d.target)}')">${t('w_relink')}</a>
         </span>`).join("");
      html += `<div class="warnbox">${I.warn}<span>${tf('w_diverged_msg',{PLACE:placeLabel(target),COUNT:ds.length})}${items}</span></div>`;
    }
  }
  return html;
}
function skillMatch(k){
  const kw=(window._kw||"").toLowerCase();
  if(kw&&!k.name.includes(kw)&&!(k.desc||"").toLowerCase().includes(kw))return false;
  if(FILTER==="own")return !k.origin||k.origin.type==="own";
  if(FILTER==="ext")return k.origin&&(k.origin.type==="ref"||k.origin.type==="copy");
  return true;
}
function projLabel(t){ // "path::kind" -> "目录名(·kind,claude 不标)"
  const [p,kind]=t.split("::");
  return base(p)+(kind&&kind!=="claude"?" ·"+kind:"");
}
function skillUses(k){return (USAGE&&USAGE[k.name]&&USAGE[k.name].total)||0}
function skillRefs(k){const r=refCounts(k);return r.g+r.p}
function fmtDate(ts){if(!ts)return "";const d=new Date(ts*1000),p=n=>String(n).padStart(2,"0");
  return d.getFullYear()+"-"+p(d.getMonth()+1)+"-"+p(d.getDate())}
function fmtDateTime(ts){if(!ts)return "";const d=new Date(ts*1000),p=n=>String(n).padStart(2,"0");
  return fmtDate(ts)+" "+p(d.getHours())+":"+p(d.getMinutes())}
function fmtDateTimeSec(ts){if(!ts)return "";const d=new Date(ts*1000),p=n=>String(n).padStart(2,"0");
  return fmtDateTime(ts)+":"+p(d.getSeconds())}
function skillMeta(k){
  const parts=[];
  if(k.created)parts.push(`<span title="${t('meta_created')} ${fmtDateTimeSec(k.created)}"><b>${t('meta_created')}</b>${fmtDateTime(k.created)}</span>`);
  // 只有确实晚于创建 60 秒以上才算"更新过"——避开建库时写文件带来的几秒抖动
  if(k.updated&&(!k.created||k.updated-k.created>60))
    parts.push(`<span title="${t('meta_updated')} ${fmtDateTimeSec(k.updated)}"><b>${t('meta_updated')}</b>${fmtDateTime(k.updated)}</span>`);
  return parts.length?`<div class="sk-meta">${parts.join("")}</div>`:"";
}
function sortSkills(list){
  const cmp={
    name:(a,b)=>a.name.localeCompare(b.name),
    refs:(a,b)=>skillRefs(a)-skillRefs(b),
    uses:(a,b)=>skillUses(a)-skillUses(b),
    created:(a,b)=>(a.created||0)-(b.created||0),
    updated:(a,b)=>(a.updated||0)-(b.updated||0),
  }[SKILL_SORT]||((a,b)=>a.name.localeCompare(b.name));
  const dir=SKILL_DIR==="asc"?1:-1;
  // 方向只作用于主键;并列一律按名称 A→Z,稳定不抖
  return [...list].sort((a,b)=>{const c=cmp(a,b)*dir;return c!==0?c:a.name.localeCompare(b.name)});
}
function setSkillSort(v){SKILL_SORT=v;SKILL_DIR=SORT_DEFAULT_DIR[v]||"desc";
  localStorage.setItem("sk_sort",v);localStorage.setItem("sk_dir",SKILL_DIR);render()}
function toggleSkillDir(){SKILL_DIR=SKILL_DIR==="asc"?"desc":"asc";
  localStorage.setItem("sk_dir",SKILL_DIR);render()}
function skillActs(k){
  const isRef=k.origin&&k.origin.type==="ref";
  return `<span class="sk-acts">
    <button title="${isRef?t('t_view'):t('t_edit')}" onclick="editSkill('${k.name}')">${isRef?I.eye:I.edit}</button>
    ${isRef?`<button title="${t('t_check_update')}" onclick="checkSource('${esc(k.origin.source)}')">${I.refresh}</button>`:""}
    ${isRef?`<button title="${t('t_fork')}" onclick="post('/api/source/fork',{name:'${k.name}'})">${I.fork}</button>`:""}
    <button class="danger" title="${t('t_delete')}" onclick="delSkill('${k.name}')">${I.x}</button></span>`;
}
function setView(v){VIEW=v;localStorage.setItem("sk_view",v);render()}
/* 矩阵视图:一行一个技能、一列一个放置点(全局族 + 已登记的项目目录),格子即开关 */
function matrixCell(k,target,st,title){
  if(st==="hub-link"||st==="copy-synced")
    return `<span class="cell on" title="${esc(title)}" onclick="toggle('${esc(target)}','${k.name}',false)">${I.check}</span>`;
  if(st==="absent")
    return `<span class="cell" title="${esc(title)}" onclick="toggle('${esc(target)}','${k.name}',true)"></span>`;
  if(st==="broken-link")
    return `<span class="cell warn" title="${st} · ${t('w_relink')}" onclick="toggle('${esc(target)}','${k.name}',false)">${I.x}</span>`;
  return `<span class="cell warn" title="${st}">${I.warn}</span>`;
}
function skillMatrix(){
  const list=sortSkills(S.skills.filter(skillMatch));
  if(!list.length)return `<div class="empty">${t('empty_skills')}</div>`;
  const kinds=visibleKinds();
  const projs=S.proj_targets;
  const head=`<tr><th>${t('col_skill')}</th><th>${t('col_desc')}</th>
    ${kinds.map(x=>`<th class="c" title="${esc(x.root)}">${t('pill_'+x.kind)}</th>`).join("")}
    ${projs.map(p=>`<th class="c" title="${esc(p.path)}/${esc(projRel(p.kind))}">${I.folder} ${esc(projLabel(p.target))}</th>`).join("")}
    <th class="c" title="${t('sort_uses')}">${I.bolt}</th></tr>`;
  const rows=list.map(k=>`<tr>
    <td class="name"><span title="${k.name}">${k.name}</span>${skillActs(k)}</td>
    <td class="desc" title="${esc(k.desc)}">${esc(k.desc)||`<i>${t('m_no_desc_i')}</i>`}</td>
    ${kinds.map(x=>`<td class="c">${matrixCell(k,x.kind,k.places[x.kind],t('pill_'+x.kind))}</td>`).join("")}
    ${projs.map(p=>`<td class="c">${matrixCell(k,p.target,k.places.projects[p.target]||"absent",projLabel(p.target))}</td>`).join("")}
    <td class="num">${skillUses(k)||"–"}</td></tr>`).join("");
  return `<div class="matrix-wrap"><table class="matrix"><thead>${head}</thead><tbody>${rows}</tbody></table></div>`;
}
function skillCards(){
  return sortSkills(S.skills.filter(skillMatch)).map(k=>{
    const projPills=Object.entries(k.places.projects).filter(([t,st])=>st!=="absent")
      .map(([t,st])=>{const [pp,kk]=t.split("::");return pill(k.name,t,projLabel(t),st,pp+"/"+projRel(kk),true)}).join("");
    const isRef=k.origin&&k.origin.type==="ref";
    return `<div class="skcard">
      <div class="sk-head"><span class="sk-name" title="${k.name}">${k.name}</span>${originTag(k.origin)}${skillUsageBadge(k)}
        ${skillActs(k)}</div>
      <div class="sk-desc" title="${esc(k.desc)}">${esc(k.desc)||`<i>${t('m_no_desc_i')}</i>`}</div>
      <div class="pills">
        ${visibleKinds(k).map(x=>pill(k.name,x.kind,t('pill_'+x.kind),k.places[x.kind],x.root)).join("")}
        ${projPills}
        <span class="pill add" title="${t('t_add_proj_title')}" onclick="addProject('${k.name}')">${t('pill_add_proj')}</span>
      </div>
      ${skillMeta(k)}</div>`}).join("")||`<div class="empty" style="grid-column:1/-1">${t('empty_skills')}</div>`;
}
function pageSkills(){
  const chips=[["all",t('chip_all')],["own",t('chip_own')],["ext",t('chip_ext')]];
  const sortOpts=["name","refs","uses","created","updated"];
  return `
  <div class="pagehead"><h1>${t('h_skills')}</h1>
    <span class="acts">
      <button class="icon refreshbtn" title="${esc(t('t_refresh_hint'))}" aria-label="${t('btn_refresh')}" onclick="refreshSkills(this)">${I.refresh}</button>
      <button title="${t('btn_lint')}" onclick="runLint()">${I.lint}${t('btn_lint')}</button>
      <details class="dropdown"><summary class="btn" title="${t('dd_add_hint')}">${t('dd_add')}${I.chev}</summary>
        <div class="dropdown-menu">
          <button title="${esc(scanRangeTitle())}" onclick="this.closest('details').open=false;scanLocal('all')">${t('btn_scan')}<span class="dd-sub">${esc(scanRangeTitle().split("\n")[0])}</span></button>
          <button onclick="this.closest('details').open=false;scanLocal('global')">${t('dd_scan_global')}<span class="dd-sub">${esc(globalSkillDirs().join(LANG==='en'?', ':'、'))}</span></button>
          <button onclick="this.closest('details').open=false;scanLocal('project')">${t('dd_scan_project')}<span class="dd-sub">${esc(projRangeHint())}</span></button>
          <hr>
          <button onclick="this.closest('details').open=false;importDialog()">${t('btn_import')}<span class="dd-sub">${esc(t('t_import_hint'))}</span></button>
          <button onclick="this.closest('details').open=false;show('sources')">${t('btn_add_online')}<span class="dd-sub">${t('dd_sources_sub')}</span></button>
          <hr>
          <button onclick="this.closest('details').open=false;post('/api/open',{})">${t('btn_open_lib')}</button>
        </div>
      </details>
      <button class="primary" onclick="newSkill()">${I.plus}${t('btn_new_skill')}</button></span>
    <span class="sub">${t('sub_skills')}</span>
  </div>
  ${onboard()}
  ${warningsHtml()}
  <div class="toolbar">
    <span class="search">${I.search}<input type="text" id="search" placeholder="${t('ph_search')}"
      value="${esc(window._kw||"")}" oninput="window._kw=this.value;$('#sklist').innerHTML=VIEW==='matrix'?skillMatrix():skillCards()"></span>
    <span class="segmented">${chips.map(([id,l])=>
      `<button class="${FILTER===id?'active':''}" onclick="FILTER='${id}';render()">${l}</button>`).join("")}</span>
    <span class="right">
      <span>${t('sort_label')}</span>
      <select onchange="setSkillSort(this.value)">${sortOpts.map(v=>`<option value="${v}" ${SKILL_SORT===v?'selected':''}>${t('sort_'+v)}</option>`).join("")}</select>
      <button class="icon" title="${t('sort_dir_'+SKILL_DIR)}" onclick="toggleSkillDir()">${SKILL_DIR==='asc'?'↑':'↓'}</button>
      <span class="segmented">
        <button class="ic ${VIEW==='cards'?'active':''}" title="${t('view_cards')}" onclick="setView('cards')">${I.grid}</button>
        <button class="ic ${VIEW==='matrix'?'active':''}" title="${t('view_matrix')}" onclick="setView('matrix')">${I.list}</button>
      </span>
    </span>
  </div>
  <div id="sklist" class="${VIEW==='matrix'?'':'skgrid'}">${VIEW==='matrix'?skillMatrix():skillCards()}</div>`;
}

/* ---------- 组合页 ---------- */
function pageSets(){
  return `
  <div class="pagehead"><h1>${t('h_sets')}</h1>
    <span class="acts"><button class="primary" onclick="newSet()">${t('btn_new_set')}</button></span>
    <span class="sub">${t('sub_sets')}</span></div>
  ${Object.entries(S.sets).map(([n,list])=>`<div class="card">
    <div class="row" style="justify-content:space-between">
      <h2 style="margin:0">${esc(n)} <span class="hint" style="font-weight:400">${list.length} ${t('n_skills')}</span></h2>
      <span class="row">
        <button onclick="applySet('${esc(n)}',true)">${t('btn_apply')}</button>
        <button class="ghost" onclick="applySet('${esc(n)}',false)">${t('btn_close')}</button>
        <button class="ghost" onclick="editSet('${esc(n)}')">${t('btn_edit')}</button>
        <button class="ghost danger" onclick="delSet('${esc(n)}')">${t('btn_delete')}</button></span></div>
    <div class="pills" style="margin-top:8px">${list.map(s=>{
      const k=S.skills.find(x=>x.name===s);
      return `<span class="tag ${k?"":"miss"}" title="${k?esc(k.desc):t('set_missing')}">${esc(s)}${k?"":" ?"}</span>`}).join("")
      ||`<span class="hint">${t('empty_set_hint')}</span>`}</div>
  </div>`).join("")||`<div class="empty">${t('empty_sets')}</div>`}`;
}
async function delSet(n){
  if(confirm(tf('m_del_set',{NAME:n})))
    await post("/api/set-delete",{name:n});
}
function onboard(){
  if(localStorage.getItem("onboarded4"))return "";
  return `<div class="banner"><div><b>${t('ob_title')}</b>
  ${t('ob_1')}<br>${t('ob_2')}<br>${t('ob_3')}</div>
  <a href="#" onclick="localStorage.setItem('onboarded4','1');render();return false">${t('ob_gotit')}</a></div>`;
}

/* ---------- 使用情况页 ---------- */
function useCard(icon,label,path,target,get){
  const used=S.skills.filter(k=>{const st=get(k);return st&&st!=="absent"});
  return `<div class="usecard">
    <h3><span class="loc-ico">${icon}</span>${esc(label)}<span class="n">${used.length} ${t('use_n_skills')}</span></h3>
    <div class="path">${esc(path)}</div>
    <div class="pills">${used.map(k=>pill(k.name,target,k.name,get(k),t('use_close_title'))).join("")||`<span class="hint">${t('use_no_skill')}</span>`}
      <span class="pill add" onclick="pickSkill('${esc(target)}','${esc(label)}')">${t('use_pick')}</span></div></div>`;
}
function projCards(){
  const q=(window._pq||"").toLowerCase();
  const pts=S.proj_targets.filter(t=>t.path.toLowerCase().includes(q));
  return pts.map(t=>useCard(I.folder,projLabel(t.target),t.path+"/"+projRel(t.kind),
    t.target,k=>k.places.projects[t.target])).join("")
    ||`<div class="empty" style="grid-column:1/-1">${q?t('empty_proj_match'):t('empty_proj_new')}</div>`;
}
function pageUsage(){
  return `
  <div class="pagehead"><h1>${t('h_usage')}</h1>
    <span class="acts"><button onclick="post('/api/targets/clean',{})">${t('btn_clean')}</button></span>
    <span class="sub">${t('sub_usage')}</span></div>
  <h2 class="sect">${t('h_global')}</h2>
  <div class="usegrid">
    ${visibleKinds().map(x=>useCard(x.icon,t('cc_'+x.kind),x.root,x.kind,k=>k.places[x.kind])).join("")}
  </div>
  <div class="row" style="margin:20px 0 0">
    <h2 class="sect" style="margin:0">${t('h_projects')} <span class="hint" style="font-weight:400;text-transform:none">${S.proj_targets.length} ${t('n_places')}</span></h2>
    ${S.proj_targets.length>4?`<input type="text" id="projq" placeholder="${t('ph_search_proj')}" style="width:180px;margin-left:auto"
      value="${esc(window._pq||"")}" oninput="window._pq=this.value;$('#projgrid').innerHTML=projCards()">`:""}
  </div>
  <div class="usegrid" id="projgrid">${projCards()}</div>
  ${S.stale_targets.length?`<div class="warnbox">${I.warn}<span>${t('stale_proj')}${S.stale_targets.map(esc).join("、")}</span></div>`:""}`;
}

/* ---------- 用量分析页 ---------- */
const REF_ACTIVE=new Set(["hub-link","copy-synced","copy-diverged"]);
let RANGE=localStorage.getItem("ins_range")||"total", SORT_REFS=false;
function refCounts(k){
  const g=allKinds().filter(kind=>REF_ACTIVE.has(k.places[kind])).length;
  const p=Object.values(k.places.projects).filter(st=>REF_ACTIVE.has(st)).length;
  return {g,p};
}
function usageRows(){
  return S.skills.map(k=>{
    const u=(USAGE&&USAGE[k.name])||{total:0,d7:0,d30:0,today:0,last_day:null,by_agent:{}};
    const r=refCounts(k);
    return {name:k.name,refG:r.g,refP:r.p,total:u.total||0,d7:u.d7||0,d30:u.d30||0,today:u.today||0,
            last_day:u.last_day,by_agent:u.by_agent||{}};
  });
}
function metricFor(row){return {today:row.today,d7:row.d7,d30:row.d30,total:row.total}[RANGE]}
const AGENT_COLOR={claude:"var(--accent)",codex:"var(--warn)",opencode:"var(--info)",zcode:"var(--ok)",workbuddy:"var(--agent-alt)",workbuddy_ai:"var(--agent-wbai)",qoder:"var(--agent-qoder)"};
const AGENT_ORDER=["claude","codex","opencode","zcode","workbuddy","workbuddy_ai","qoder"];
function usageHovercard(byAgent,metricKey,total){
  if(!total)return "";
  const rows=AGENT_ORDER.map(a=>({a,n:(byAgent&&byAgent[a]&&byAgent[a][metricKey])||0})).filter(r=>r.n>0);
  if(!rows.length)return "";
  return `<div class="usage-hovercard">
    <div class="uhc-bar">${rows.map(r=>`<span style="width:${Math.round(r.n/total*100)}%;background:${AGENT_COLOR[r.a]}"></span>`).join("")}</div>
    ${rows.map(r=>`<div class="uhc-row"><span class="uhc-dot" style="background:${AGENT_COLOR[r.a]}"></span>${t('agent_'+r.a)}<b>${r.n}</b><span class="uhc-pct">${Math.round(r.n/total*100)}%</span></div>`).join("")}
  </div>`;
}
function skillUsageBadge(k){
  if(!USAGE)return "";
  const u=USAGE[k.name],total=(u&&u.total)||0;
  if(!total)return "";
  return `<span class="usage-badge">${I.bolt}${total}${usageHovercard(u.by_agent,"total",total)}</span>`;
}
function setRange(v){RANGE=v;localStorage.setItem("ins_range",v);render()}
function toggleSortRefs(){SORT_REFS=!SORT_REFS;render()}
function insightsKpis(rows){
  let period=0,withData=0,top=null;
  for(const r of rows){
    const v=metricFor(r);
    period+=v;
    if(v>0){withData++;if(!top||v>metricFor(top))top=r}
  }
  const everTriggered=rows.filter(r=>r.total>0).length;
  const totalSkills=rows.length;
  const never=totalSkills-everTriggered;
  const pct=totalSkills?Math.round(never/totalSkills*100):0;
  return {period,withData,top,everTriggered,never,pct,totalSkills};
}
function animateKpis(){
  document.querySelectorAll(".kpi-num[data-target]").forEach(el=>{
    const to=parseInt(el.dataset.target,10)||0,dur=550,t0=performance.now();
    (function step(now){
      const p=Math.min(1,(now-t0)/dur),eased=1-Math.pow(1-p,3);
      el.textContent=Math.round(eased*to).toLocaleString();
      if(p<1)requestAnimationFrame(step);
    })(t0);
  });
}
function gotoSkill(name){window._kw=name;FILTER="all";show("skills")}
async function runLint(){
  let j;
  try{j=await (await fetch("/api/lint")).json()}catch(e){toast(String(e));return}
  if(!j.ok){toast(j.out||"error");return}
  if(!j.issues.length){toast(t('lint_pass'));return}
  const by={};j.issues.forEach(i=>(by[i.skill]=by[i.skill]||[]).push(i));
  const html=Object.entries(by).map(([name,list])=>`
    <div style="margin-bottom:8px">
      <b style="font:12.5px ui-monospace,Menlo,Consolas,monospace;cursor:pointer"
         onclick="ask.close();gotoSkill('${esc(name)}')">${esc(name)}</b>
      ${list.map(i=>`<div class="hint" style="margin:2px 0 0 12px">· ${esc(tf('lint_'+i.kind,{DET:i.detail}))}</div>`).join("")}
    </div>`).join("");
  askDialog(t('lint_title'),t('lint_hint'),`<div style="max-height:55vh;overflow:auto">${html}</div>`,async()=>{});
}
function descTokens(s){
  // 粗估:CJK 每字≈1 token,其余≈4 字符 1 token。只用于量级提示,不追求精确。
  let cjk=0,other=0;
  for(const ch of s||""){if(/[　-鿿豈-﫿＀-￯]/.test(ch))cjk++;else other++}
  return cjk+Math.ceil(other/4);
}
function daysSinceDay(day){
  if(!day)return Infinity;
  return Math.max(0,Math.floor((Date.now()-new Date(day+"T23:59:59"))/864e5));
}
function adviceData(rows){
  const byName={};S.skills.forEach(k=>byName[k.name]=k);
  const nowSec=Date.now()/1000,zombies=[],promotes=[];
  for(const r of rows){
    const k=byName[r.name];if(!k)continue;
    if(r.refG+r.refP>0){
      if(r.total===0){
        // 新技能给 30 天观察期,不急着判僵尸
        if(!k.created||nowSec-k.created>30*86400)zombies.push({r,days:Infinity,label:t('adv_never_used')});
      }else{
        const d=daysSinceDay(r.last_day);
        if(d>=30)zombies.push({r,days:d,label:tf('adv_stale_days',{DAYS:d})});
      }
    }
    const u=USAGE&&USAGE[r.name];
    if(r.refG===0&&r.refP>0&&r.d30>0&&u&&u.projects>=2)promotes.push({r,projects:u.projects});
  }
  zombies.sort((a,b)=>b.days-a.days||a.r.name.localeCompare(b.r.name));
  promotes.sort((a,b)=>b.r.d30-a.r.d30||a.r.name.localeCompare(b.r.name));
  const globalOn=rows.filter(r=>r.refG>0);
  const tokensOf=r=>descTokens((byName[r.name]||{}).desc);
  const zset=new Set(zombies.map(z=>z.r.name));
  return {zombies,promotes,
          taxCount:globalOn.length,
          tax:globalOn.reduce((s,r)=>s+tokensOf(r),0),
          zombieTax:globalOn.filter(r=>zset.has(r.name)).reduce((s,r)=>s+tokensOf(r),0)};
}
function adviceCard(rows){
  const a=adviceData(rows);
  const item=(name,tag,tagCls,sub)=>`<div class="adv-item">
    <b onclick="gotoSkill('${esc(name)}')">${esc(name)}</b>
    <span class="adv-tag${tagCls}">${tag}</span><span class="hint">${sub}</span>
    <button class="ghost" style="margin-left:auto;font-size:12px" onclick="gotoSkill('${esc(name)}')">${t('adv_goto')}</button>
  </div>`;
  const secs=[];
  if(a.zombies.length)secs.push(`<div class="adv-sec">
    <h3>${t('adv_zombie')}<span class="hint">${t('adv_zombie_hint')}</span></h3>
    ${a.zombies.map(z=>item(z.r.name,z.label,"",
      tf('adv_refs_sub',{G:z.r.refG,MAX:visibleKinds().length,P:z.r.refP}))).join("")}</div>`);
  if(a.promotes.length)secs.push(`<div class="adv-sec">
    <h3>${t('adv_promote')}<span class="hint">${t('adv_promote_hint')}</span></h3>
    ${a.promotes.map(p=>item(p.r.name,tf('adv_promote_line',{PROJ:p.projects,CNT:p.r.d30}),
      " info","")).join("")}</div>`);
  const tax=a.taxCount?`<div class="adv-tax">${t('adv_tax')} ${tf('adv_tax_line',{CNT:a.taxCount,TOK:a.tax.toLocaleString()})}${a.zombieTax?tf('adv_tax_zombie',{TOK:a.zombieTax.toLocaleString()}):""}</div>`:"";
  const body=secs.length?secs.join(""):`<div class="hint" style="margin-top:8px">${t('adv_none')}</div>`;
  return `<div class="card adv-card"><h2>${t('h_advice')}</h2>${body}${tax}</div>`;
}
function untrackedNote(){
  if(!USAGE)return "";
  const known=new Set(S.skills.map(k=>k.name));
  let count=0,n=0;
  for(const[name,u]of Object.entries(USAGE)){if(!known.has(name)){count++;n+=u.total||0}}
  return count?`<div class="pendbox untracked-note">${tf('lb_untracked',{COUNT:count,N:n})}</div>`:"";
}
function leaderboardTable(rows){
  const max=Math.max(1,...rows.map(metricFor));
  return `<table class="lb-table"><thead><tr>
    <th>${t('col_skill')}</th><th class="num">${t('col_ref_global')}</th><th class="num">${t('col_ref_proj')}</th>
    <th class="bar-cell">${t('range_'+RANGE)}</th><th>${t('col_last')}</th>
  </tr></thead><tbody>
  ${rows.map((r,i)=>{
    const v=metricFor(r),pct=Math.round(v/max*100);
    const badge=(i<3&&v>0)?`<span class="rank-badge ${i===0?"r1":"r2"}">${i+1}</span>`:`<span class="rank-badge" style="visibility:hidden">·</span>`;
    return `<tr class="${v===0?"muted-row":""}">
      <td><div class="lb-name">${badge}<b title="${esc(r.name)}">${esc(r.name)}</b></div></td>
      <td class="num">${r.refG}/${visibleKinds().length}</td>
      <td class="num">${r.refP}</td>
      <td class="bar-cell"><div class="bar-row"><div class="bar-track"><div class="bar-fill" style="width:${v?pct:0}%"></div></div><span class="bar-num">${v}${usageHovercard(r.by_agent,RANGE,v)}</span></div></td>
      <td class="hint">${r.last_day||t("lb_never")}</td>
    </tr>`;
  }).join("")}
  </tbody></table>`;
}
function pageInsights(){
  if(USAGE===null){
    return `<div class="pagehead"><h1>${t('h_insights')}</h1><span class="sub">${t('sub_insights')}</span></div>
    <div class="card" style="margin-top:16px;text-align:center;padding:32px 0"><div class="hint">${t('lb_scanning')}</div></div>`;
  }
  const rows=usageRows();
  if(!rows.length){
    return `<div class="pagehead"><h1>${t('h_insights')}</h1><span class="sub">${t('sub_insights')}</span></div>
    <div class="empty">${t('lb_empty')}</div>`;
  }
  const kpi=insightsKpis(rows);
  const sortKey=SORT_REFS?(r=>r.refG+r.refP):metricFor;
  const sorted=[...rows].sort((a,b)=>sortKey(b)-sortKey(a)||a.name.localeCompare(b.name));
  const ranges=["today","d7","d30","total"];
  return `
  <div class="pagehead"><h1>${t('h_insights')}</h1>
    <span class="acts"><button class="ghost" onclick="loadUsage()">${t('btn_refresh_usage')}</button></span>
    <span class="sub">${t('sub_insights')}</span></div>
  <div class="row" style="margin:16px 0 0;align-items:center">
    <div class="segmented">${ranges.map(r=>`<button class="${RANGE===r?"active":""}" onclick="setRange('${r}')">${t('range_'+r)}</button>`).join("")}</div>
    <button class="ghost" style="margin-left:auto;font-size:12px" onclick="toggleSortRefs()">${SORT_REFS?t('sort_by_metric'):t('sort_by_refs')}</button>
  </div>
  <div class="kpi-grid">
    <div class="kpi-card hero"><div class="kpi-label">${t('kpi_period')}</div>
      <div class="kpi-num" data-target="${kpi.period}">0</div>
      <div class="kpi-sub">${tf('kpi_period_sub',{COUNT:kpi.withData})}</div></div>
    <div class="kpi-card"><div class="kpi-label">${t('kpi_top')}</div>
      <div class="kpi-num"${kpi.top?` data-target="${metricFor(kpi.top)}"`:""}>${kpi.top?0:"–"}</div>
      <div class="kpi-sub">${kpi.top?tf('kpi_top_sub',{COUNT:metricFor(kpi.top),NAME:esc(kpi.top.name)}):t('kpi_none')}</div></div>
    <div class="kpi-card"><div class="kpi-label">${t('kpi_covered')}</div>
      <div class="kpi-num" data-target="${kpi.everTriggered}">0</div>
      <div class="kpi-sub">${tf('kpi_covered_sub',{HIT:kpi.everTriggered,TOTAL:kpi.totalSkills})}</div></div>
    <div class="kpi-card"><div class="kpi-label">${t('kpi_never')}</div>
      <div class="kpi-num" data-target="${kpi.never}">0</div>
      <div class="kpi-sub">${tf('kpi_never_sub',{PCT:kpi.pct})}</div></div>
  </div>
  ${adviceCard(rows)}
  <div class="card">${leaderboardTable(sorted)}</div>
  ${untrackedNote()}`;
}

/* ---------- 来源页 ---------- */
let SRC_COLLAPSED={};   // 来源名 -> 是否收起技能列表
function pageSources(){
  return `
  <div class="pagehead"><h1>${t('h_sources')}</h1>
    <span class="sub">${t('sub_sources')}<b>${t('sub_sources_b')}</b></span></div>
  <div class="card">
    <h2>${t('h_add_repo')}</h2>
    <div class="row" style="margin-top:8px">
      <input type="text" id="srcUrl" placeholder="https://github.com/xxx/skills.git" style="flex:1;min-width:260px">
      <button class="primary" id="srcAddBtn" onclick="addSource()">${t('btn_download')}</button></div></div>
  ${S.sources.map(s=>{
    const hasImp=s.skills.some(k=>k.imported_as);
    const collapsed=SRC_COLLAPSED[s.name]!==undefined?SRC_COLLAPSED[s.name]:hasImp;
    return `<div class="card">
    <div class="row" style="justify-content:space-between">
      <h2 style="margin:0">${esc(s.name)} <span class="hint" style="font-weight:400">${s.skills.length} ${t('n_skills').replace('skills','skill(s)')}${hasImp?` · ${s.skills.filter(k=>k.imported_as).length} ${t('n_imported')}`:""}</span></h2>
      <span class="row">${s.is_git?`<button class="ghost" onclick="checkSource('${s.name}')">${t('btn_check_remote')}</button>`:""}
        <button class="ghost" onclick="toggleSrcList('${s.name}')" id="tog-${s.name}">${collapsed?t('btn_expand'):t('btn_collapse')}${t('skill_list_suffix')}</button>
        <button class="ghost danger" onclick="removeSource('${s.name}')">${t('btn_remove_src')}</button></span></div>
    <div class="hint mono">${esc(s.url||t('local_dir'))}${s.head?' · '+esc(s.head):''}</div>
    <div id="chk-${s.name}"></div>
    <div id="list-${s.name}" style="margin-top:8px;${collapsed?"display:none":""}">${s.skills.map(k=>`<div class="srcskill">
      <b>${esc(k.name)}</b><span class="hint" style="flex:1">${esc(k.desc)}</span>
      ${k.imported_as?`<span class="tag done">${t('tag_imported_prefix')} ${k.imported_as}(${k.imported_type==="ref"?t('tag_imported_ref'):t('tag_imported_copy')})</span>`
        :`<button class="ghost" onclick="importSkill('${s.name}','${esc(k.subpath)}','ref')" title="${t('imp_ref_title')}">${t('imp_ref')}</button>
          <button class="ghost" onclick="importSkill('${s.name}','${esc(k.subpath)}','copy')" title="${t('imp_copy_title')}">${t('imp_copy')}</button>`}
    </div>`).join("")||`<span class="hint">${t('empty_src_skills')}</span>`}</div></div>`}).join("")
  ||`<div class="empty">${t('empty_src')}</div>`}`;
}
function toggleSrcList(name){
  const list=$("#list-"+name),tog=$("#tog-"+name);
  const now=list.style.display==="none";
  list.style.display=now?"":"none";
  tog.textContent=(now?t('btn_expand'):t('btn_collapse'))+t('skill_list_suffix');
  SRC_COLLAPSED[name]=!now;
}

/* ---------- 设置页 ---------- */
function pageSettings(){
  return `
  <div class="pagehead"><h1>${t('h_settings')}</h1></div>
  <div class="card">
    <h2>${t('h_behavior')}</h2>
    <label class="hint" style="display:block;margin-top:4px"><input type="checkbox" id="cleanEmpty" ${S.clean_empty_dirs?"checked":""}
      onchange="post('/api/settings',{clean_empty_dirs:this.checked})">
      ${t('clean_empty_label')}</label>
  </div>
  <div class="card">
    <h2>${t('h_update')}</h2>
    <div class="hint" style="margin-top:4px">${t('upd_cur')}:<b> ${esc((S.app_version||{}).tag||"")}</b><span class="mono"> ${esc((S.app_version||{}).head||"?")}</span>${(S.app_version||{}).branch?` · ${esc(S.app_version.branch)}`:""}</div>
    <div class="hint" style="line-height:1.9;margin-top:4px">${t('upd_hint')}</div>
    <div class="row" style="margin-top:8px"><button onclick="checkAppUpdate()">${t('btn_upd_check')}</button></div>
    <div id="updResult" style="margin-top:8px"></div>
  </div>
  <div class="card">
    <h2>${t('h_sync')}</h2>
    <div class="hint" style="line-height:1.9;margin-top:4px">${t('sync_intro')}</div>
    ${!S.sync_remote||window._rebind?`
    <div class="hint" style="margin-top:12px"><b>${t('sync_bind_label')}</b></div>
    <div class="row" style="margin-top:6px">
      <input type="text" id="syncUrl" placeholder="${t('sync_url_ph')}" style="flex:1;min-width:260px" value="${esc(S.sync_remote||"")}">
      <button class="primary" onclick="bindSync()">${t('btn_sync_bind')}</button></div>`:`
    <div class="row" style="margin-top:14px;align-items:center">
      <span class="hint">${t('sync_bound')}<span class="mono"> ${esc(S.sync_remote)}</span></span>
      <button class="primary" onclick="syncNow(this)">${t('btn_sync_now')}</button>
      <button class="ghost" onclick="window._rebind=true;render()">${t('btn_rebind')}</button></div>
    <div class="hint" style="margin-top:8px">${t('sync_conflict_note')}</div>
    <div class="pendbox" style="margin-top:12px"><b>${t('sync_other')}</b>
      <pre class="mono" id="cloneCmds" style="margin:8px 0;white-space:pre-wrap;word-break:break-all;font-size:12px">git clone ${esc(S.sync_remote)} skills-hub</pre>
      <button class="ghost" style="font-size:12px" onclick="copyText('#cloneCmds',this)">${t('btn_copy')}</button></div>`}
    ${S.has_profile_file?`
    <div class="hint" style="margin-top:14px;line-height:1.9">${t('sync_restore_label')}</div>
    <div class="row" style="margin-top:6px"><button onclick="post('/api/profile-restore',{})">${t('btn_profile_restore')}</button></div>`:""}
  </div>
  <div class="card">
    <h2>${t('h_boundary')}</h2>
    <div class="hint" style="line-height:2">
      ${t('bnd_1')}<br>
      ${t('bnd_2')}<br>
      ${t('bnd_3')}</div>
  </div>
  ${S.platform==="darwin"?`<div class="card">
    <h2>${t('h_service')}</h2>
    <div class="hint" style="line-height:2.2">
      ${S.autostart?t('svc_on'):t('svc_off')}
    </div>
  </div>`:""}`;
}

async function checkAppUpdate(){
  const el=$("#updResult");
  if(el)el.innerHTML=`<div class="hint">…</div>`;
  let j;
  try{j=await api("/api/update-check",{})}catch(e){toast(String(e));return}
  if(!el)return;
  if(!j.ok){el.innerHTML=`<div class="pendbox">${esc(j.out||"error")}</div>`;return}
  if(!j.commits.length){el.innerHTML=`<div class="hint">${t('upd_none')}</div>`;return}
  const head=j.latest?tf('upd_new_ver',{VER:esc(j.latest),CNT:j.commits.length})
                     :tf('upd_avail',{CNT:j.commits.length});
  el.innerHTML=`<div class="pendbox"><b>${head}</b>
    ${j.commits.slice(0,12).map(c=>`<div class="hint mono">${esc(c)}</div>`).join("")}
    ${j.commits.length>12?`<div class="hint">…</div>`:""}
    <div class="row" style="margin-top:8px"><button class="primary" onclick="applyAppUpdate()">${t('btn_upd_apply')}</button></div></div>`;
}
async function applyAppUpdate(){
  const j=await api("/api/update-apply",{});
  const el=$("#updResult");
  if(!j.ok){toast(j.out||"error");return}
  if(!j.restarting){toast(j.out||"");if(el)el.innerHTML="";await load();return}
  if(el)el.innerHTML=`<div class="pendbox restart-note"><span class="spin"></span>${t('upd_restarting')}</div>`;
  // 服务正在原地重启:等它重新应答后整页刷新,拿到新代码
  await new Promise(r=>setTimeout(r,1500));
  for(let i=0;i<40;i++){
    try{const r=await fetch("/api/state",{cache:"no-store"});if(r.ok){location.reload();return}}catch(e){}
    await new Promise(r=>setTimeout(r,500));
  }
  if(el)el.innerHTML=`<div class="warnbox">${I.warn}<span>${t('upd_restart_fail')}</span></div>`;
}
/* ---------- 备份·多机同步 ---------- */
async function bindSync(){
  const u=$("#syncUrl").value.trim();if(!u)return;
  window._rebind=false;
  await post("/api/sync-bind",{url:u});
}
async function syncNow(btn){
  if(btn){btn.disabled=true}
  try{await post("/api/sync-now",{})}finally{if(btn)btn.disabled=false}
}
async function copyText(sel,btn){
  const txt=$(sel).textContent;
  try{await navigator.clipboard.writeText(txt)}
  catch(e){const ta=document.createElement("textarea");ta.value=txt;document.body.appendChild(ta);ta.select();document.execCommand("copy");ta.remove()}
  if(btn){const o=btn.textContent;btn.textContent=t('copied');setTimeout(()=>btn.textContent=o,1500)}
  else toast(t('copied'));
}
/* ---------- 渲染入口 ---------- */
function render(){
  if(!S)return;
  renderNav();
  $("#page").classList.toggle("wide",TAB==="skills"&&VIEW==="matrix");
  $("#page").innerHTML={skills:pageSkills,sets:pageSets,usage:pageUsage,insights:pageInsights,
                        sources:pageSources,settings:pageSettings}[TAB]();
  // 语言切换按钮:注入到每个页面顶部 pagehead 右侧
  let acts=document.querySelector(".pagehead .acts");
  if(!acts){const ph=document.querySelector(".pagehead");if(ph){acts=document.createElement("span");acts.className="acts";ph.appendChild(acts)}}
  if(acts&&!acts.querySelector(".lang-toggle")){
    const b=document.createElement("button");b.className="ghost sm lang-toggle";
    b.style.cssText="font-weight:600";
    b.textContent=t('lang_switch');b.onclick=toggleLang;
    acts.appendChild(b);
  }
  applyI18n();
  if(TAB==="insights")animateKpis();
}

/* ---------- 交互 ---------- */
async function toggle(target,skill,on){await post("/api/toggle",{target,skill,on})}
const ask=$("#ask");
function askDialog(title,hint,bodyHtml,onOk){
  $("#askTitle").textContent=title;$("#askHint").textContent=hint;
  $("#askBody").innerHTML=bodyHtml;$("#askOk").onclick=async()=>{await onOk();ask.close()};
  ask.showModal();
}
function newSkill(){askDialog(t('m_new_skill_t'),t('m_new_skill_h'),
  `<input type="text" id="askIn" style="width:100%" placeholder="my-skill">`,
  async()=>{const n=$("#askIn").value.trim();if(!n)return;
    const j=await post("/api/new",{name:n});if(j.ok)editSkill(n)})}
function checkRow(f,extra){
  const bad=f.conflict?t('m_row_conflict'):!f.valid?t('m_row_invalid'):"";
  const adopt=f.willAdopt?`<span class="tag" title="${t('m_row_adopt_hint')}">${t('m_row_adopt')}</span>`:"";
  return `<label class="srcskill" style="cursor:${bad?"default":"pointer"}">
    <input type="checkbox" data-p="${esc(f.path)}" ${bad?"disabled":"checked"}>
    <b>${esc(f.name)}</b><span class="hint" style="flex:1">${esc(extra||"")}</span>
    ${adopt}${bad?`<span class="tag miss">${bad}</span>`:""}</label>`;
}
function checkedPaths(sel){return [...document.querySelectorAll(sel+' input:checked')].map(x=>x.dataset.p)}
function globalSkillDirs(){return (S.kinds||[]).map(x=>x.root)}
function projScanPattern(){
  const rels=[...new Set((S.kinds||[]).map(x=>projRel(x.kind)))];
  if(rels.length&&rels.every(r=>r.startsWith(".")&&r.endsWith("/skills")&&r.split("/").length===2))
    return `.{${rels.map(r=>r.slice(1,-7)).join(",")}}/skills`;
  return `{${rels.join(",")}}`;
}
function scanRangeTitle(){
  let lines=[t('t_scan_range'),...globalSkillDirs()];
  if(S.projects&&S.projects.length){
    const pat=projScanPattern();
    lines.push(t('t_scan_range_proj'));
    lines=lines.concat(S.projects.map(p=>`${p}/${pat}`));
  }
  return lines.join("\n");
}
function projRangeHint(){
  return S.projects&&S.projects.length?S.projects.join("、"):t('dd_scan_project_empty');
}
async function scanLocal(scope){
  if(scope==="project"&&(!S.projects||!S.projects.length)){toast(t('dd_scan_project_empty'));return}
  toast(t('m_scan_toast'));
  const r=await post("/api/scan",{scope});
  const list=r.found||[];
  if(!list.length){toast(t('m_scan_none'));return}
  askDialog(tf('m_scan_t',{COUNT:list.length}),t('m_scan_h'),
    list.map(f=>checkRow(f,placeLabel(f.target))).join(""),
    async()=>{const ps=checkedPaths("#askBody");if(ps.length)await post("/api/adopt-bulk",{paths:ps})});
}
function importDialog(){
  askDialog(t('m_import_t'),t('m_import_h'),
   `<div class="row"><input type="text" id="impPath" style="flex:1;min-width:0" placeholder="${t('m_imp_ph')}">
    <button onclick="pickImportDir()">${t('btn_browse')}</button>
    <button onclick="impProbe()">${t('m_import_find')}</button></div><div id="impList" style="margin-top:8px"></div>`,
   async()=>{const ps=checkedPaths("#impList");if(ps.length)await post("/api/import",{paths:ps})});
}
async function browseInto(sel){
  const el=$(sel);
  const r=await post("/api/pick-dir",{start:el.value.trim()});
  if(!r.ok){if(r.out)toast(r.out);return null}
  if(!r.path)return null;  // 用户取消
  el.value=r.path;
  return r.path;
}
async function pickImportDir(){
  if(await browseInto("#impPath"))await impProbe();
}
async function impProbe(){
  const p=$("#impPath").value.trim();if(!p)return;
  const r=await post("/api/import",{path:p,probe:true});
  if(!r.ok)return;
  $("#impList").innerHTML=(r.found||[]).map(f=>checkRow(f,f.desc)).join("")
    ||`<div class="empty">${t('m_import_empty')}</div>`;
}
/* 项目里放哪个目录族:项目下的 .<kind> 目录多半还不存在(选了才建),所以这里列全部族,
   不像全局那样按目录是否存在过滤 */
function kindRadios(){
  return `<div class="row" style="margin-top:10px;flex-wrap:wrap">${
    (S.kinds||[]).map((x,i)=>`<label class="hint"><input type="radio" name="pkind" value="${x.kind}"${
      i===0?" checked":""}> ${t('radio_'+x.kind)}</label>`).join("")}</div>`;
}
function addProject(skill){
  const opts=S.projects.map(p=>`<option value="${esc(p)}">`).join("");
  askDialog(tf('m_addproj_t',{SKILL:skill}),t('m_addproj_h'),
  `<div class="row"><input type="text" id="askIn" list="projList" style="flex:1;min-width:0" placeholder="${t('m_addproj_ph')}">
   <button onclick="browseInto('#askIn')">${t('btn_browse')}</button></div>
   <datalist id="projList">${opts}</datalist>
   ${kindRadios()}`,
  async()=>{const p=$("#askIn").value.trim();if(!p)return;
    const kind=document.querySelector('input[name=pkind]:checked').value;
    await toggle(p+"::"+kind,skill,true)})}
function pickSkill(target,label){
  const here=S.skills.filter(k=>{
    const st=isKind(target)?k.places[target]:(k.places.projects[target]||"absent");
    return st==="absent"});
  askDialog(tf('m_pick_t',{LABEL:label}),t('m_pick_h'),
    here.map(k=>`<div class="srcskill"><b>${k.name}</b><span class="hint" style="flex:1">${esc(k.desc).slice(0,60)}</span>
      <button class="ghost" onclick="toggle('${esc(target)}','${k.name}',true).then(()=>ask.close())">${t('m_pick_open')}</button></div>`).join("")
    ||`<div class="empty">${t('m_pick_empty')}</div>`,
    async()=>{});
  $("#askOk").style.display="none";
  ask.addEventListener("close",()=>{$("#askOk").style.display=""},{once:true});
}
function applySet(name,on){
  const opts=S.projects.map(p=>`<option value="${esc(p)}">`).join("");
  askDialog(tf('m_apply_t',{ACT:on?t('btn_apply'):t('btn_close'),NAME:name}),t('m_apply_h'),
  `<div class="hint" style="margin-bottom:4px">${t('m_apply_sel')}</div>
   <select id="askSel" style="width:100%">
    ${visibleKinds().map(x=>`<option value="${x.kind}">${t('pill_'+x.kind)}</option>`).join("")}
    ${S.proj_targets.map(t2=>`<option value="${esc(t2.target)}">${t('m_proj_label')}:${esc(t2.path)}(${esc(projRel(t2.kind).split("/")[0])})</option>`).join("")}</select>
   <div class="hint" style="margin:12px 0 4px">${t('m_apply_custom')}</div>
   <input type="text" id="askProj" list="projList2" style="width:100%" placeholder="${t('m_addproj_ph')}">
   <datalist id="projList2">${opts}</datalist>
   ${kindRadios()}`,
  async()=>{
    const p=$("#askProj").value.trim();
    let target;
    if(p){
      const kind=document.querySelector('input[name=pkind]:checked').value;
      target=p+"::"+kind;
    }else{
      target=$("#askSel").value;
    }
    await post("/api/set-apply",{set:name,target,on})})}
async function delSkill(n){
  if(confirm(tf('m_del_skill',{NAME:n})))
    await post("/api/delete",{name:n})}
async function removeSource(n){
  const src=S.sources.find(s=>s.name===n);
  const refs=(src&&src.skills||[]).filter(k=>k.imported_type==="ref");
  if(refs.length){
    const el=$("#chk-"+n);
    if(el) el.innerHTML=`<div class="warnbox" style="margin-top:8px">
      ${tf('m_remove_blocked',{COUNT:refs.length})}
      ${refs.map(k=>`<div class="row" style="margin:4px 0"><b>${esc(k.imported_as)}</b>
        <button class="ghost" style="font-size:11px;padding:1px 8px" onclick="post('/api/source/fork',{name:'${esc(k.imported_as)}'}).then(()=>removeSource('${esc(n)}'))">${t('m_remove_fork')}</button>
        <span class="hint" style="font-size:11px">${t('m_remove_fork_hint')}</span></div>`).join("")}
      <div class="hint" style="margin-top:4px">${t('m_remove_hint')}</div></div>`;
    toast(t('m_remove_toast'));
    return;
  }
  if(confirm(tf('m_remove_src_c',{NAME:n})))
    await post("/api/source/remove",{source:n})}
async function importSkill(source,subpath,mode){await post("/api/source/import",{source,subpath,mode})}
async function addSource(){const u=$("#srcUrl").value.trim();if(!u)return;
  const b=$("#srcAddBtn");b.disabled=true;b.textContent=t('m_dl_ing');
  try{await post("/api/source/add",{url:u})}finally{b.disabled=false;b.textContent=t('btn_download')}}
async function checkSource(name){
  const body=$("#srcChkBody");
  $("#srcChkTitle").textContent=tf('m_chk_remote_t',{NAME:name});
  body.innerHTML=`<div class="hint"><span class="spin"></span> ${t('m_chk_ing')}</div>`;
  srcCheck.showModal();
  const r=await api("/api/source/check",{source:name});
  if(!r.ok){body.innerHTML='<div class="warnbox">'+esc(r.out||t('m_chk_fail'))+'</div>';return}
  if(r.note){body.innerHTML='<div class="hint">'+esc(r.note)+'</div>';return}
  if(!r.behind){body.innerHTML=`<div class="hint">${t('m_chk_latest')}</div>`;return}
  body.innerHTML=`<div class="pendbox"><b>${tf('m_chk_behind',{COUNT:r.behind,VER:esc(r.target)})}</b>
    ${tf('m_chk_affect',{COUNT:r.affected.length,NAMES:r.affected.map(a=>a.skill).join("、")||"—"})}
    ${r.affected.length?`<pre>${esc(r.affected.map(a=>a.skill+":\n  "+a.files.join("\n  ")).join("\n"))}</pre>`:""}
    <pre>${esc(r.commits)}</pre>
    <div class="row" style="margin-top:8px">
      <button class="primary" onclick="updateSource('${name}','${esc(r.token)}')">${t('m_chk_update_btn')}</button>
    </div></div>`;
}
async function updateSource(name,token){
  const body=$("#srcChkBody");
  body.innerHTML=`<div class="hint"><span class="spin"></span> ${t('m_sync_ing')}</div>`;
  await post("/api/source/update",{source:name,token});
  body.innerHTML=`<div class="hint">${t('m_sync_done')}</div>`;
}
const editor=$("#editor");
async function showDiff(name,target){
  const d=$("#diffBody");
  $("#diffTitle").textContent=tf('m_diff_title',{NAME:name});
  d.innerHTML=`<span class="spin"></span> ${t('m_diff_ing')}`;
  $("#diff").showModal();
  const j=await api("/api/diff",{name,target});
  if(!j.ok){d.innerHTML='<div class="warnbox">'+esc(j.out||t('m_diff_fail'))+'</div>';return}
  const colored=esc(j.diff).split("\n").map(l=>{
    if(l.startsWith("---")||l.startsWith("+++")||l.startsWith("@@"))return '<span class="df-h">'+l+'</span>';
    if(l.startsWith("-"))return '<span class="df-del">'+l+'</span>';
    if(l.startsWith("+"))return '<span class="df-add">'+l+'</span>';
    return l;
  }).join("\n");
  d.innerHTML=colored||t('m_diff_none');
  $("#diffRelink").onclick=()=>{diff.close();relink(name,target)};
}
async function relink(name,target){
  if(!confirm(tf('m_relink_c',{NAME:name,WHERE:placeLabel(target)})))
    return;
  await post("/api/relink",{name,target});
}
async function editSkill(name){
  const j=await (await fetch("/api/skill?name="+encodeURIComponent(name)+"&lang="+LANG)).json();
  if(!j.ok){toast(j.out);return}
  ED={type:"skill",name};
  $("#edTitle").textContent=j.readonly?tf('m_ed_ref',{NAME:name}):tf('m_ed_edit',{NAME:name});
  $("#edHint").textContent=j.readonly?t('m_ed_hint_ref'):t('m_ed_hint_own');
  $("#edSave").style.display=j.readonly?"none":"";
  $("#edOpen").style.display="";
  $("#edBody").value=j.content;editor.showModal();
}
function editSet(name){openSetEditor(name,S.sets[name]||[])}
function newSet(){openSetEditor(null,[])}
function openSetEditor(name,preset){
  SE_ORIG=name;
  $("#seTitle").textContent=name?t('m_se_edit'):t('m_se_new');
  $("#setName").value=name||"";
  $("#seCards").innerHTML=setEditorCards(preset);
  setEditor.showModal();
}
function setEditorCards(preset){
  const pre=new Set(preset);
  if(!S.skills.length)return `<div class="empty" style="grid-column:1/-1">${t('m_se_empty')}</div>`;
  return S.skills.map(k=>{
    const on=pre.has(k.name);
    return `<label class="skcard sel ${on?"on":""}" data-n="${esc(k.name)}">
      <div class="se-head">
        <input type="checkbox" ${on?"checked":""}>
        <span class="sk-name" title="${esc(k.name)}">${esc(k.name)}</span>
      </div>
      <div class="sk-desc" title="${esc(k.desc||"")}">${esc(k.desc)||`<i>${t('m_no_desc_i')}</i>`}</div>
    </label>`}).join("");
}
async function saveSetEditor(){
  const name=$("#setName").value.trim();
  if(!/^[a-z0-9][a-z0-9._-]*$/.test(name)){toast(t('m_se_name_err'));return}
  if(name!==SE_ORIG && S.sets[name]){toast(tf('m_se_dup',{NAME:name}));return}
  const picked=[...document.querySelectorAll("#seCards .skcard.on")].map(e=>e.dataset.n);
  await post("/api/set",{name,content:picked.join("\n")+(picked.length?"\n":"")});
  setEditor.close();
}
// 卡片整行点击切换勾选(复选框本身的事件会冒泡,这里防双触发)
document.addEventListener("change",e=>{
  const card=e.target.closest("#seCards .skcard.sel");
  if(!card)return;
  card.classList.toggle("on",e.target.checked);
});
document.addEventListener("click",e=>{
  const card=e.target.closest("#seCards .skcard.sel");
  if(!card||e.target.tagName==="INPUT")return;   // 点复选框交给 change 处理
  const cb=card.querySelector('input[type=checkbox]');
  cb.checked=!cb.checked;
  card.classList.toggle("on",cb.checked);
});
async function saveEditor(){await post("/api/skill",{name:ED.name,content:$("#edBody").value});editor.close()}
// 点下拉外面收起(<details> 默认不会自己收)
document.addEventListener("click",e=>{
  document.querySelectorAll("details.dropdown[open]").forEach(d=>{
    if(!d.contains(e.target))d.open=false;
  });
});

load();
loadUsage();
