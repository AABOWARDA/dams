/* TRIAL (not linked from the tabs): tab 1 with the Sentinel-2 timeline at the bottom of the map and full site cards in the panel.
   Copy of assets/beta/rivers.js; the live page is unchanged. */
(function(){
"use strict";
const BASE='data/endisi/', PC='https://planetarycomputer.microsoft.com/api';
const $=id=>document.getElementById(id);
const esc=v=>String(v==null?'':v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const KIND={'bare/built rise':'bare ground or built','trees cleared, stays bare in rains':'trees cleared','built':'built-up area'};
const SYSN={blue:'Blue Nile (Abay)',baro:'Baro-Akobo-Sobat',tekeze:'Tekeze-Atbara'};
const V={gold:'Gold mining',dam:'Dam / water works',road:'Road / quarry',urban:'Urban growth',false:'False alarm',unclear:'Unclear'};
const fmt=n=>Number(n).toLocaleString('en-US');
const mon=d=>new Date(d+'T00:00:00Z').toLocaleString('en-GB',{month:'short',year:'numeric',timeZone:'UTC'});
let ALL=[],SYS='all',Q='',SEL=null,MAP=null,KM=0,TILESN=0,season='dry';
const MK={}, GROUPS={};
let ring=null,KIT=null,subLayer=null,rivLayer=null;
const TOOLON=()=>KIT&&KIT.tool();
const L_=window.L;

const TRI=(fill,s)=>L_.divIcon({className:'tri',iconSize:[s,s],iconAnchor:[s/2,s*0.62],
  html:`<svg width="${s}" height="${s}" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 2.2 18.6 17.4H1.4Z" fill="${fill}" stroke="#1b1d24" stroke-width="1.7" stroke-linejoin="round"/></svg>`});
const YEL=TRI('#ffd400',17), ORA=TRI('#ff8a00',24);

function store(){try{return JSON.parse(localStorage.getItem('endisi-review')||'{}')}catch(e){return {}}}
function save(s){try{localStorage.setItem('endisi-review',JSON.stringify(s))}catch(e){}}

function visible(){
  const k=$('fKind').value,a=+$('fArea').value,q=Q.toLowerCase();
  return ALL.filter(s=>(SYS==='all'||s.sys===SYS)&&(k==='all'||s.rule===k)&&s.ha>=a&&
    (!q||[s.run,s.river,s.sub,s.id,'site '+s.n].join(' ').toLowerCase().includes(q)));
}
function sysOnly(){return ALL.filter(s=>SYS==='all'||s.sys===SYS)}

// ---------- map ----------
function tiles(kind){
  const t=document.documentElement.getAttribute('data-theme')==='dark'?'Dark':'Light';
  return kind==='base'?`https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_${t}_Gray_Base/MapServer/tile/{z}/{y}/{x}`
                      :`https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_${t}_Gray_Reference/MapServer/tile/{z}/{y}/{x}`;
}
function initMap(){
  MAP=L_.map('map',{zoomControl:false,attributionControl:true}).setView([9.6,37.2],6);
  L_.control.zoom({position:'bottomleft'}).addTo(MAP);
  L_.control.scale({imperial:false,position:'bottomleft'}).addTo(MAP);
  [['sub',330],['riv',400],['lab',450],['s2',460],['pts',640]].forEach(([n,z])=>{MAP.createPane(n);MAP.getPane(n).style.zIndex=z});
  ['sub','riv','lab'].forEach(n=>MAP.getPane(n).style.pointerEvents='none');
  MAP.getPane('sub').style.pointerEvents='auto';
  KIT=NRMMap.attach(MAP,{kmlExtra:()=>visible().map(s=>({name:`Site ${s.n} · ${short(s.run)}`,lat:s.lat,lon:s.lon,desc:`${s.run}; ${KIND[s.rule]||s.rule}; ${s.ha} ha`})),kmlName:'Change sites, as filtered',kmlFile:'river-change-sites',fullEl:document.querySelector('.shell')});
  MAP.on('nrmbase',restyle);window.addEventListener('themechange',restyle);
  MAP.on('click',e=>{if(TOOLON())return;L_.popup().setLatLng(e.latlng).setContent(`<b class="num">${e.latlng.lat.toFixed(5)}, ${e.latlng.lng.toFixed(5)}</b><br><a href="#" data-s2>Sentinel‑2 images here</a>`).openOn(MAP)});
  MAP.on('popupopen',e=>{const a=e.popup.getElement().querySelector('[data-s2]');if(a)a.onclick=ev=>{ev.preventDefault();const p=e.popup.getLatLng();MAP.closePopup();goTo(p.lat,p.lng)}});
  layers();
}
const LAY={};let ethLayer=null;
const ethC=()=>onImg()?'#ffffff':document.documentElement.getAttribute('data-theme')==='dark'?'#eef4f6':'#16324f';
function onImg(){return !!KIT&&KIT.kind()!=='map'}
function restyle(){ethLayer&&ethLayer.setStyle({color:ethC()});rivLayer&&rivLayer.setStyle({color:onImg()?'#7fd4ff':'#3a86c8',weight:onImg()?1.6:1.3,opacity:.9});subLayer&&subLayer.eachLayer(l=>l.setStyle(subStyle(l.feature)))}
const subStyle=f=>onImg()?{color:f.properties.color,weight:2,opacity:.95,fillColor:f.properties.color,fillOpacity:.1}:{color:f.properties.color,weight:1,opacity:.9,fillColor:f.properties.color,fillOpacity:.2};
const get=u=>fetch(BASE+u,{cache:'no-store'}).then(r=>r.ok?r.json():Promise.reject(r.status));
function layers(){
  LAY.sites=L_.layerGroup().addTo(MAP);
  LAY.rivers=L_.layerGroup().addTo(MAP);LAY.sub=L_.layerGroup().addTo(MAP);LAY.eth=L_.layerGroup().addTo(MAP);
  LAY.branches=L_.layerGroup();LAY.tiles=L_.layerGroup();
  get('map/nile_subbasins.geojson').then(g=>subLayer=L_.geoJSON(g,{pane:'sub',style:subStyle,
    onEachFeature:(f,l)=>{const p=f.properties;l.bindTooltip(`<div dir="rtl" style="text-align:right"><b>${esc(p.name)}</b><br>${esc(p.major)}</div>`,{sticky:true});
      l.on('mouseover',()=>{if(TOOLON()){l.closeTooltip();return}l.setStyle({fillOpacity:.34})});l.on('mouseout',()=>l.setStyle(subStyle(f)))}}).addTo(LAY.sub)).catch(()=>{});
  get('map/nile_rivers.geojson').then(g=>{rivLayer=L_.geoJSON(g,{pane:'riv',interactive:false}).addTo(LAY.rivers);restyle()}).catch(()=>{});
  get('map/ethiopia.geojson').then(g=>{ethLayer=L_.geoJSON(g,{pane:'riv',interactive:false,style:()=>({color:ethC(),weight:2,opacity:.85,fill:false})}).addTo(LAY.eth)}).catch(()=>{});
  document.querySelectorAll('[data-lay]').forEach(c=>c.onchange=()=>toggle(c.dataset.lay,c.checked));
}
let branchesLoaded=false,tilesLoaded=false;
function toggle(k,on){
  if(k==='labels'){KIT&&KIT.labels(on);return}
  const g=LAY[k];if(!g)return;
  if(on){g.addTo(MAP);
    if(k==='branches'&&!branchesLoaded){branchesLoaded=true;get('map/rivers.geojson').then(j=>L_.geoJSON(j,{pane:'riv',interactive:false,style:()=>({color:'#0aa6a6',weight:1.4,opacity:.9})}).addTo(g)).catch(()=>{branchesLoaded=false})}
    if(k==='tiles'&&!tilesLoaded){tilesLoaded=true;Promise.all([get('map/runs.json'),get('map/tiles.json')]).then(([R,T])=>{
      const ids=new Set();Object.keys(R.runs).filter(x=>x.includes('_all_')||x.includes('_v2')).forEach(x=>R.runs[x].tiles.forEach(t=>ids.add(t)));
      L_.polygon([...ids].filter(t=>T[t]).map(t=>T[t].map(c=>[c[1],c[0]])),{pane:'sub',stroke:false,fillColor:'#2aa37f',fillOpacity:.22,interactive:false}).addTo(g)}).catch(()=>{tilesLoaded=false})}
  }else g.remove();
}
function drawSites(){
  LAY.sites.clearLayers();
  const show=new Set(visible().map(s=>s.id));
  ALL.forEach(s=>{if(!show.has(s.id))return;
    const m=MK[s.id]||(MK[s.id]=L_.marker([s.lat,s.lon],{pane:'pts',icon:YEL,title:`Site ${s.n} · ${s.run}`,keyboard:true}).on('click',e=>{if(TOOLON()){KIT.click(e)}else select(s.id,true)}));
    m.setIcon(SEL===s.id?ORA:YEL);m.setZIndexOffset(SEL===s.id?1000:0);m.addTo(LAY.sites)});
}

// ---------- panel ----------
const panel=$('panel'),openbtn=$('openbtn');
function panelOpen(){return !panel.hidden}
function openPanel(){panel.hidden=false;document.body.classList.add('popen');openbtn.setAttribute('aria-expanded','true');renderCards();if(SEL)fly(byId(SEL))}
function closePanel(){panel.hidden=true;document.body.classList.remove('popen');openbtn.setAttribute('aria-expanded','false');openbtn.focus()}
openbtn.onclick=openPanel;$('closebtn').onclick=closePanel;
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&panelOpen()&&!document.querySelector('dialog[open]'))closePanel()});
const byId=id=>ALL.find(s=>s.id===id);
function counts(){
  const v=visible();$('p-n').textContent=fmt(v.length);
  $('k-sites').textContent=fmt(sysOnly().length);
  $('openlbl').textContent=`Show the ${fmt(v.length)} change sites`;
  return v;
}
const RULEDESC={'bare/built rise':'bare ground or built rose','trees cleared, stays bare in rains':'trees cleared, stays bare in the rains','built':'built-up area rose'};
const sign=v=>v==null?'–':(v>0?'+':'')+(+v).toFixed(2);
let GALL=null;
function loadGroups(){
  if(!GALL)GALL=Promise.all([...new Set(ALL.map(s=>s.g))].map(g=>{if(!GROUPS[g])GROUPS[g]=get(g+'/sites/sites.json');return GROUPS[g].then(d=>[g,d],()=>[g,null])}))
    .then(r=>Object.fromEntries(r));
  return GALL;
}
function renderCards(){
  const v=counts(),ul=$('cards');ul.innerHTML='';
  if(!v.length){ul.innerHTML='<li class="none">No sites match these filters.</li>';return}
  const st=store(),frag=document.createDocumentFragment();
  v.forEach(s=>{const li=document.createElement('li');const t=st[s.id]||{};
    const gm=`https://www.google.com/maps/@${s.lat},${s.lon},1200m/data=!3m1!1e3`,wb=`https://livingatlas.arcgis.com/wayback/#mapCenter=${s.lon}%2C${s.lat}%2C17`;
    li.innerHTML=`<article class="fcard" data-id="${esc(s.id)}" aria-current="${SEL===s.id}">
      <header><h3>Site <span class="num">${s.n}</span> · ${esc(short(s.run))}</h3>
        <span class="acts2"><button type="button" class="btn ghost" data-a="map">Show on map</button><button type="button" class="btn out" data-a="s2">Sentinel‑2 timeline</button>
        <a class="btn ghost" href="${gm}" target="_blank" rel="noopener">Google Maps ↗</a><a class="btn ghost" href="${wb}" target="_blank" rel="noopener">Esri Wayback ↗</a></span></header>
      <div class="facts2"><div><span>Area</span><b class="num">${s.ha.toFixed(1)} ha</b></div><div><span>Kind</span><b>${esc(KIND[s.rule]||s.rule)}</b></div>
        <div><span>Location</span><b class="num">${s.lat.toFixed(4)}° N, ${s.lon.toFixed(4)}° E</b></div><div><span>River system</span><b>${esc(SYSN[s.sys]||'–')}</b></div>
        <div class="wide"><span>Sub-basin</span><b class="rtl" dir="rtl">${esc(s.sub||'–')}</b></div>${s.river?`<div><span>River</span><b>${esc(s.river)}</b></div>`:''}</div>
      <div class="imgs">${s.img.map((im,i)=>`<figure tabindex="0" role="button" aria-label="Enlarge ${i<2?'before':'after'}, ${esc(s.lbl[i])}"><span class="tag ${i<2?'b':'a'}">${i<2?'Before':'After'}</span><img loading="lazy" src="${BASE+im}" alt="Sentinel-2 ${esc(s.lbl[i])}, site ${s.n}"><span class="ovl"></span><figcaption>${esc(s.lbl[i])} · ${i%2?'rainy season':'dry season'}</figcaption></figure>`).join('')}</div>
      <div class="foot"><div class="metrics" data-m="${esc(s.id)}"><span>Loading the measurements…</span></div>
        <div class="verdict2"><label>Engineer's verdict<select><option value="">— choose —</option>${Object.entries(V).map(([k,tt])=>`<option value="${k}" ${k===t.v?'selected':''}>${tt}</option>`).join('')}</select></label>
          <textarea placeholder="Notes" aria-label="Notes, site ${s.n}">${esc(t.note||'')}</textarea><span class="saved" aria-live="polite"></span></div></div></article>`;
    const c=li.firstChild;
    c.querySelector('[data-a=map]').onclick=()=>select(s.id,false);
    c.querySelector('[data-a=s2]').onclick=()=>{select(s.id,false);goTo(s.lat,s.lon)};
    c.querySelector('select').onchange=e=>{const x=store();x[s.id]=Object.assign(x[s.id]||{},{v:e.target.value});save(x);c.querySelector('.saved').textContent='Saved on this device'};
    c.querySelector('textarea').onchange=e=>{const x=store();x[s.id]=Object.assign(x[s.id]||{},{note:e.target.value});save(x);c.querySelector('.saved').textContent='Saved on this device'};
    c.querySelectorAll('.imgs figure').forEach(f=>{const open=()=>zoom(f);f.onclick=open;f.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();open()}}});
    frag.append(li)});
  ul.append(frag);
  loadGroups().then(G=>{v.forEach(s=>{const g=G[s.g],x=g&&(g.sites||[]).find(y=>y.id===s.id),box=ul.querySelector(`[data-m="${CSS.escape(s.id)}"]`);if(!box)return;
    if(!x){box.innerHTML='<span>Measurements not available.</span>';return}
    const m=x.metrics||{};
    box.innerHTML=`<span>Bare+built change: <b>${sign(m.d_bare_built)}</b></span><span>Built (year 2): <b>${m.built_2==null?'–':m.built_2}</b></span><span>Tree change: <b>${sign(m.d_trees)}</b></span><span>Bare+built in rains: <b>${sign(m.d_wet_bare_built)}</b></span><span>Radar VV: <b>${sign(m.dVV_dB)} dB</b></span><span>Radar VH: <b>${sign(m.dVH_dB)} dB</b></span>${x.window_m?`<span>Image width: <b>${(x.window_m/1000).toFixed(1)} km</b></span>`:''}`;
    const mk=marks(x);if(mk)ul.querySelectorAll(`.fcard[data-id="${CSS.escape(s.id)}"] .ovl`).forEach(o=>o.outerHTML=mk);})});
}
const short=r=>r.replace(/\s*\(.*\)\s*$/,'').replace('Baro–Akobo–Sobat','Akobo').replace('Abay gaps','Abay');
function fly(s){
  if(!s||!MAP)return;
  const z=Math.max(MAP.getZoom(),11);let p=MAP.project([s.lat,s.lon],z);
  if(panelOpen())p=p.add([0,panel.offsetHeight/2]);
  MAP.flyTo(MAP.unproject(p,z),z,{duration:.8});
}
function select(id,fromMap){
  const s=byId(id);if(!s)return;SEL=id;
  if(!panelOpen())openPanel();else counts();
  document.querySelectorAll('#cards .fcard').forEach(b=>b.setAttribute('aria-current',b.dataset.id===id));
  let b=document.querySelector(`#cards .fcard[data-id="${CSS.escape(id)}"]`);
  if(!b){$('fKind').value='all';$('fArea').value='0';Q='';$('q').value='';renderCards();b=document.querySelector(`#cards .fcard[data-id="${CSS.escape(id)}"]`)}
  if(b&&fromMap)b.scrollIntoView({block:'start',behavior:'smooth'});
  if(ring)ring.remove();
  ring=L_.circleMarker([s.lat,s.lon],{pane:'pts',radius:17,color:'#ff8a00',weight:3,fill:false,interactive:false}).addTo(MAP);
  drawSites();fly(s);
  try{history.replaceState(null,'','#'+encodeURIComponent(id))}catch(e){}
}
async function detail(s){
  const d=$('detail'),v=(store()[s.id]||{}).v||'';
  const i0=season==='dry'?0:1,i1=season==='dry'?2:3;
  d.innerHTML=`<p class="eyebrow">Selected site</p><h3>Site ${s.n} · ${esc(short(s.run))}</h3><p class="sub">${esc(s.run)}</p>
   <div class="seg" role="group" aria-label="Season"><button type="button" data-se="dry" aria-pressed="${season==='dry'}">Dry season</button><button type="button" data-se="wet" aria-pressed="${season==='wet'}">Rainy season</button></div>
   <div class="big">${[i0,i1].map((i,k)=>`<figure tabindex="0" role="button" aria-label="Enlarge ${k?'after':'before'} image"><img src="${BASE+s.img[i]}" alt="Sentinel-2 ${esc(s.lbl[i])}, site ${s.n}"><span class="ovl"></span><figcaption>${k?'After':'Before'} · ${esc(s.lbl[i])}</figcaption></figure>`).join('')}</div>
   <div class="facts"><div><span>Area</span><b class="num">${s.ha.toFixed(1)} ha</b></div><div><span>Kind</span><b>${esc(KIND[s.rule]||s.rule)}</b></div>
    <div><span>Location</span><b class="num">${s.lat.toFixed(4)}° N, ${s.lon.toFixed(4)}° E</b></div><div><span>River system</span><b>${esc(SYSN[s.sys]||'–')}</b></div>
    <div style="grid-column:1/-1"><span>Sub-basin</span><b class="rtl" dir="rtl">${esc(s.sub||'–')}</b></div>
    ${s.river?`<div style="grid-column:1/-1"><span>River</span><b>${esc(s.river)}</b></div>`:''}</div>
   <div class="acts"><a class="btn" href="review-35972177.html?g=${encodeURIComponent(s.g)}#${encodeURIComponent(s.id)}">Open full card</a><button type="button" class="btn out" id="d-s2">Sentinel‑2 timeline</button></div>
   <label class="verdict">Engineer's verdict<select id="d-v"><option value="">— choose —</option>${Object.entries(V).map(([k,t])=>`<option value="${k}" ${k===v?'selected':''}>${t}</option>`).join('')}</select></label>
   <p class="links"><a href="https://www.google.com/maps/@${s.lat},${s.lon},1200m/data=!3m1!1e3" target="_blank" rel="noopener">Google Maps</a> · <a href="https://livingatlas.arcgis.com/wayback/#mapCenter=${s.lon}%2C${s.lat}%2C17" target="_blank" rel="noopener">Esri Wayback</a> · verdicts are kept on this device and shared with the full cards</p>`;
  d.querySelectorAll('[data-se]').forEach(b=>b.onclick=()=>{season=b.dataset.se;detail(s)});
  $('d-s2').onclick=()=>goTo(s.lat,s.lon);
  $('d-v').onchange=e=>{const t=store();t[s.id]=Object.assign(t[s.id]||{},{v:e.target.value});save(t)};
  d.querySelectorAll('.big figure').forEach(f=>{const open=()=>zoom(f);f.onclick=open;f.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();open()}}});
  // corner marks around the detected area, from the run's own site file
  try{
    if(!GROUPS[s.g])GROUPS[s.g]=get(s.g+'/sites/sites.json');
    const g=await GROUPS[s.g],x=(g.sites||[]).find(y=>y.id===s.id);
    if(x&&SEL===s.id)d.querySelectorAll('.ovl').forEach(o=>o.outerHTML=marks(x));
  }catch(e){}
}
function marks(x){
  if(!x.bounds||!x.outline)return '';
  const [w,s,e,n]=x.bounds,P=1000,px=([lo,la])=>[(lo-w)/(e-w)*P,(n-la)/(n-s)*P];
  const pts=x.outline.flatMap(r=>r.map(px));if(!pts.length)return '';
  let x0=Math.min(...pts.map(p=>p[0]))-40,x1=Math.max(...pts.map(p=>p[0]))+40,y0=Math.min(...pts.map(p=>p[1]))-40,y1=Math.max(...pts.map(p=>p[1]))+40;const L=45;
  const c=(a,b,dx,dy)=>`M${a+dx*L},${b}L${a},${b}L${a},${b+dy*L}`;
  const m=[c(x0,y0,1,1),c(x1,y0,-1,1),c(x0,y1,1,-1),c(x1,y1,-1,-1)].join('');
  return `<svg viewBox="0 0 ${P} ${P}" preserveAspectRatio="none" aria-hidden="true"><path d="${m}" fill="none" stroke="#000" stroke-opacity=".6" stroke-width="9"/><path d="${m}" fill="none" stroke="#fff" stroke-width="5"/></svg>`;
}
function zoom(f){
  let dl=document.getElementById('dlg');
  if(!dl){dl=document.createElement('dialog');dl.id='dlg';dl.onclick=()=>dl.close();document.body.append(dl)}
  const im=f.querySelector('img');dl.innerHTML=`<img src="${im.src}" alt="${esc(im.alt)}"><p>${esc(im.alt)} · click to close</p>`;dl.showModal();
}

// ---------- filters, chips, search ----------
$('fKind').onchange=$('fArea').onchange=()=>{renderCards();drawSites()};
document.querySelectorAll('.chips button').forEach(b=>b.onclick=()=>{
  SYS=b.dataset.sys;document.querySelectorAll('.chips button').forEach(x=>x.setAttribute('aria-pressed',x===b));
  renderCards();drawSites();
  const v=visible();if(v.length&&MAP){const bb=L_.latLngBounds(v.map(s=>[s.lat,s.lon]));
    MAP.flyToBounds(bb,{paddingTopLeft:[40,230],paddingBottomRight:[40,panelOpen()?panel.offsetHeight+30:90],maxZoom:9,duration:.8})}});
$('nrmSearch').onsubmit=e=>{e.preventDefault();
  const t=$('q').value.trim(),m=t.match(/^\s*(-?\d+(?:\.\d+)?)\s*[, ]\s*(-?\d+(?:\.\d+)?)\s*$/);
  if(m){const la=+m[1],lo=+m[2];if(la>=-90&&la<=90&&lo>=-180&&lo<=180){Q='';goTo(la,lo);return}}
  Q=t;if(!panelOpen())openPanel();else renderCards();drawSites()};
$('q').oninput=e=>{if(!e.target.value){Q='';renderCards();drawSites()}};

// ---------- Sentinel-2 timeline at a point (same as the full cards page) ----------
const s2={items:[],i:-1,layer:null,pt:null,marker:null};let s2tok=0,s2deb=0;
function goTo(la,lo){
  s2.pt=[la,lo];if(s2.marker)s2.marker.remove();
  s2.marker=L_.circleMarker([la,lo],{pane:'pts',radius:9,color:'#ffe600',weight:2.5,fill:false,interactive:false}).addTo(MAP);
  const z=Math.max(MAP.getZoom(),14);let p=MAP.project([la,lo],z);if(panelOpen())p=p.add([0,panel.offsetHeight/2]);
  MAP.setView(MAP.unproject(p,z),z);s2search();
}
async function s2search(){
  if(!s2.pt)return;const tok=++s2tok,[la,lo]=s2.pt;
  $('s2bar').hidden=false;$('s2lbl').textContent='Searching Sentinel‑2 images…';showS2(-1);
  const months=+$('s2per').value,cc=+$('s2cc').value,end=new Date(),start=new Date();start.setMonth(start.getMonth()-months);
  let body={collections:['sentinel-2-l2a'],intersects:{type:'Point',coordinates:[lo,la]},datetime:start.toISOString().slice(0,10)+'T00:00:00Z/'+end.toISOString(),limit:250,sortby:[{field:'datetime',direction:'desc'}]};
  if(cc<=100)body.query={'eo:cloud_cover':{lte:cc}};
  const items=[];let url=PC+'/stac/v1/search',method='POST',pages=0;
  try{while(url&&pages<12){
      const r=await fetch(url,method==='POST'?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{});
      if(!r.ok)throw new Error('HTTP '+r.status);
      const j=await r.json();items.push(...(j.features||[]));pages++;
      const nx=(j.links||[]).find(l=>l.rel==='next');if(!nx)break;
      url=nx.href;method=(nx.method||'GET').toUpperCase();if(nx.body)body=nx.merge?Object.assign(body,nx.body):nx.body;}}
  catch(e){if(tok===s2tok)$('s2lbl').textContent='Could not reach the Sentinel‑2 catalogue ('+e.message+'). Try again in a minute.';return}
  if(tok!==s2tok)return;
  const by={};items.forEach(f=>{const d=f.properties.datetime.slice(0,10),c=f.properties['eo:cloud_cover'];if(!by[d]||c<by[d].properties['eo:cloud_cover'])by[d]=f});
  s2.items=Object.values(by).sort((a,b)=>a.properties.datetime<b.properties.datetime?-1:1);
  const n=s2.items.length;$('s2rng').max=Math.max(0,n-1);
  if(!n){$('s2lbl').textContent='No images in this period under this cloud limit.';return}
  showS2(n-1);
}
function tileUrl(id){
  const a=$('s2bd').value==='fc'?'assets=B08&assets=B04&assets=B03&rescale=0%2C4500&nodata=0':'assets=visual&asset_bidx=visual%7C1%2C2%2C3&nodata=0';
  return `${PC}/data/v1/item/tiles/WebMercatorQuad/{z}/{x}/{y}@1x?collection=sentinel-2-l2a&item=${encodeURIComponent(id)}&${a}&format=png`;
}
function showS2(i){
  if(s2.layer){s2.layer.remove();s2.layer=null}
  const n=s2.items.length;$('s2prev').disabled=i<=0;$('s2next').disabled=i<0||i>=n-1;$('s2rng').disabled=i<0;
  if(i<0)return;
  s2.i=i;$('s2rng').value=i;const f=s2.items[i],p=f.properties,d=p.datetime.slice(0,10);
  s2.layer=L_.tileLayer(tileUrl(f.id),{pane:'s2',minZoom:8,maxNativeZoom:15,maxZoom:19,attribution:'Contains modified Copernicus Sentinel‑2 data, via Microsoft Planetary Computer'}).addTo(MAP);
  $('s2lbl').innerHTML=`<b class="num">${d}</b> · cloud ${Math.round(p['eo:cloud_cover'])} % · ${i+1} of ${n}`;
  const [la,lo]=s2.pt;
  $('s2cop').href=`https://browser.dataspace.copernicus.eu/?zoom=14&lat=${la}&lng=${lo}&fromTime=${d}T00%3A00%3A00.000Z&toTime=${d}T23%3A59%3A59.999Z&datasetId=S2_L2A_CDAS`;
}
$('s2prev').onclick=()=>showS2(s2.i-1);$('s2next').onclick=()=>showS2(s2.i+1);
$('s2rng').oninput=e=>{clearTimeout(s2deb);const v=+e.target.value;s2deb=setTimeout(()=>showS2(v),220)};
$('s2cc').onchange=$('s2per').onchange=()=>s2search();
$('s2bd').onchange=()=>showS2(s2.i);
$('s2x').onclick=()=>{s2tok++;showS2(-1);s2.items=[];$('s2bar').hidden=true;if(s2.marker){s2.marker.remove();s2.marker=null}};


// ---------- start ----------
async function init(){
  if(L_)initMap();
  let d;
  try{d=await get('map/sites_all.json')}catch(e){$('cards').innerHTML='<li class="none">The sites could not be loaded.</li>';return}
  ALL=d.sites;KM=d.km;TILESN=d.tiles;
  $('k-km').textContent=fmt(KM);$('k-tiles').textContent=fmt(TILESN);
  $('period').textContent=`${mon(d.base[0])}–${mon(d.base[1])} compared with ${mon(d.comp[0])}–${mon(d.comp[1])}`;
  get('sites_index.json').then(x=>{const g=(x.groups||[]).map(y=>y.generated).sort().pop();if(g)$('lastrun').textContent='Last run '+new Date(g.replace(' UTC','Z').replace(' ','T')).toLocaleDateString('en-GB',{day:'numeric',month:'short',year:'numeric'})}).catch(()=>{});
  counts();if(MAP)drawSites();
  const h=decodeURIComponent(location.hash.slice(1));if(h&&byId(h))select(h,true);
}
init();
})();
