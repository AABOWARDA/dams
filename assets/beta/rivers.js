/* Trial design of tab 3: full-screen map, bottom panel of change sites. Reads the same data as review-35972177.html. */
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
let ring=null,base=null,labels=null,BASE_ID='esri',subLayer=null,rivLayer=null;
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
  try{const b=localStorage.getItem('nrm-base');if(b&&BASES[b])BASE_ID=b}catch(e){}
  setBase(BASE_ID);bgMenu();
  window.addEventListener('themechange',()=>{if(BASES[BASE_ID].kind==='map')setBase(BASE_ID);restyle()});
  const showLL=ll=>{$('coords').textContent=`${ll.lat.toFixed(5)}° N, ${ll.lng.toFixed(5)}° E`};showLL(MAP.getCenter());
  MAP.on('mousemove',e=>showLL(e.latlng));
  MAP.on('click',e=>{if(TOOL)return;L_.popup().setLatLng(e.latlng).setContent(`<b class="num">${e.latlng.lat.toFixed(5)}, ${e.latlng.lng.toFixed(5)}</b><br><a href="#" data-s2>Sentinel‑2 images here</a>`).openOn(MAP)});
  MAP.on('popupopen',e=>{const a=e.popup.getElement().querySelector('[data-s2]');if(a)a.onclick=ev=>{ev.preventDefault();const p=e.popup.getLatLng();MAP.closePopup();goTo(p.lat,p.lng)}});
  layers();
}
const LAY={};let ethLayer=null;
const ethC=()=>BASES[BASE_ID].kind!=='map'?'#ffffff':document.documentElement.getAttribute('data-theme')==='dark'?'#eef4f6':'#16324f';
const onImg=()=>BASES[BASE_ID].kind!=='map';
function restyle(){ethLayer&&ethLayer.setStyle({color:ethC()});rivLayer&&rivLayer.setStyle({color:onImg()?'#7fd4ff':'#3a86c8',weight:onImg()?1.6:1.3,opacity:.9});subLayer&&subLayer.eachLayer(l=>l.setStyle(subStyle(l.feature)))}
const subStyle=f=>onImg()?{color:f.properties.color,weight:2,opacity:.95,fillColor:f.properties.color,fillOpacity:.1}:{color:f.properties.color,weight:1,opacity:.9,fillColor:f.properties.color,fillOpacity:.2};
const get=u=>fetch(BASE+u,{cache:'no-store'}).then(r=>r.ok?r.json():Promise.reject(r.status));
function layers(){
  LAY.sites=L_.layerGroup().addTo(MAP);
  LAY.rivers=L_.layerGroup().addTo(MAP);LAY.sub=L_.layerGroup().addTo(MAP);LAY.eth=L_.layerGroup().addTo(MAP);
  LAY.branches=L_.layerGroup();LAY.tiles=L_.layerGroup();
  get('map/nile_subbasins.geojson').then(g=>subLayer=L_.geoJSON(g,{pane:'sub',style:subStyle,
    onEachFeature:(f,l)=>{const p=f.properties;l.bindTooltip(`<div dir="rtl" style="text-align:right"><b>${esc(p.name)}</b><br>${esc(p.major)}</div>`,{sticky:true});
      l.on('mouseover',()=>{if(TOOL){l.closeTooltip();return}l.setStyle({fillOpacity:.34})});l.on('mouseout',()=>l.setStyle(subStyle(f)))}}).addTo(LAY.sub)).catch(()=>{});
  get('map/nile_rivers.geojson').then(g=>{rivLayer=L_.geoJSON(g,{pane:'riv',interactive:false}).addTo(LAY.rivers);restyle()}).catch(()=>{});
  get('map/ethiopia.geojson').then(g=>{ethLayer=L_.geoJSON(g,{pane:'riv',interactive:false,style:()=>({color:ethC(),weight:2,opacity:.85,fill:false})}).addTo(LAY.eth)}).catch(()=>{});
  document.querySelectorAll('[data-lay]').forEach(c=>c.onchange=()=>toggle(c.dataset.lay,c.checked));
}
let branchesLoaded=false,tilesLoaded=false;
function toggle(k,on){
  if(k==='labels'){if(on)labels&&labels.addTo(MAP);else labels&&labels.remove();return}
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
    const m=MK[s.id]||(MK[s.id]=L_.marker([s.lat,s.lon],{pane:'pts',icon:YEL,title:`Site ${s.n} · ${s.run}`,keyboard:true}).on('click',e=>{if(TOOL){toolClick(e)}else select(s.id,true)}));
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
function renderCards(){
  const v=counts(),ul=$('cards');ul.innerHTML='';
  if(!v.length){ul.innerHTML='<li class="none">No sites match these filters.</li>';return}
  const frag=document.createDocumentFragment();
  v.forEach(s=>{const li=document.createElement('li');
    li.innerHTML=`<button type="button" data-id="${esc(s.id)}" aria-pressed="${SEL===s.id}">
      <div class="pair"><figure><img loading="lazy" src="${BASE+s.img[0]}" alt=""><figcaption>Before</figcaption></figure>
        <figure><img loading="lazy" src="${BASE+s.img[2]}" alt=""><figcaption>After</figcaption></figure></div>
      <h3><span>Site ${s.n} · ${esc(short(s.run))}</span><span class="ha num">${s.ha.toFixed(1)} ha</span></h3>
      <p>${esc(s.run)} · ${esc(KIND[s.rule]||s.rule)}</p></button>`;
    li.firstChild.onclick=()=>select(s.id,false);frag.append(li)});
  ul.append(frag);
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
  document.querySelectorAll('#cards button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.id===id));
  const b=document.querySelector(`#cards button[data-id="${CSS.escape(id)}"]`);
  if(b&&fromMap)b.scrollIntoView({block:'nearest',behavior:'smooth'});
  if(!b&&fromMap){$('fKind').value='all';$('fArea').value='0';Q='';$('q').value='';renderCards();const c=document.querySelector(`#cards button[data-id="${CSS.escape(id)}"]`);c&&c.scrollIntoView({block:'nearest'})}
  if(ring)ring.remove();
  ring=L_.circleMarker([s.lat,s.lon],{pane:'pts',radius:17,color:'#ff8a00',weight:3,fill:false,interactive:false}).addTo(MAP);
  drawSites();fly(s);detail(s);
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
$('search').onsubmit=e=>{e.preventDefault();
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


// ---------- backgrounds ----------
const ESRI='https://server.arcgisonline.com/ArcGIS/rest/services/';
const yday=(()=>{const d=new Date(Date.now()-86400000*1.5);return d.toISOString().slice(0,10)})();
const BASES={
  esri:{name:'Esri World Imagery',note:'Sharp satellite photos, default',kind:'img',url:ESRI+'World_Imagery/MapServer/tile/{z}/{y}/{x}',max:18,attr:'Imagery © Esri, Maxar, Earthstar Geographics'},
  clarity:{name:'Esri Clarity',note:'Same photos, crisper processing',kind:'img',url:'https://clarity.maptiles.arcgis.com/arcgis/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',max:18,attr:'Imagery © Esri, Maxar, Earthstar Geographics (Clarity)'},
  s2c:{name:'Sentinel-2 cloudless',note:'Green, cloud-free 10 m mosaic (2024)',kind:'img',url:'https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/g/{z}/{y}/{x}.jpg',max:14,attr:'<a href="https://s2maps.eu" target="_blank" rel="noopener">Sentinel-2 cloudless</a> by EOX IT Services GmbH (contains modified Copernicus Sentinel data 2024)'},
  nasa:{name:'NASA daily',note:'MODIS true colour, '+yday+': smoke, floods',kind:'img',url:'https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/MODIS_Terra_CorrectedReflectance_TrueColor/default/'+yday+'/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg',max:9,attr:'NASA EOSDIS GIBS / Worldview'},
  topo:{name:'Terrain',note:'Relief and contours',kind:'topo',url:'https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png',max:17,attr:'© OpenStreetMap contributors, SRTM · style © OpenTopoMap (CC-BY-SA)'},
  map:{name:'Plain map',note:'Grey, light or dark with the theme',kind:'map',url:null,max:16,attr:'Basemap © Esri, HERE, Garmin, © OpenStreetMap contributors'}
};
const thumb=id=>{const b=BASES[id];return (b.url||tiles('base')).replace('{s}','a').replace('{z}','6').replace('{x}','38').replace('{y}','30')};
function setBase(id){
  BASE_ID=id;const b=BASES[id];
  if(base)base.remove();
  const labOn=!labels||MAP.hasLayer(labels);if(labels)labels.remove();
  base=L_.tileLayer(b.url||tiles('base'),{maxZoom:19,maxNativeZoom:b.max,attribution:b.attr,subdomains:'abc'}).addTo(MAP);
  base.bringToBack();
  labels=L_.tileLayer(b.kind==='map'?tiles('ref'):ESRI+'Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}',{pane:'lab',maxZoom:19,maxNativeZoom:b.kind==='map'?16:18});
  if(labOn)labels.addTo(MAP);
  $('bgsw').style.backgroundImage=`url("${thumb(id)}")`;
  try{localStorage.setItem('nrm-base',id)}catch(e){}
  document.querySelectorAll('#bggrid button').forEach(x=>x.setAttribute('aria-pressed',x.dataset.bg===id));
  restyle();
}
function bgMenu(){
  const g=$('bggrid');g.innerHTML='';
  Object.entries(BASES).forEach(([id,b])=>{const x=document.createElement('button');x.type='button';x.dataset.bg=id;x.setAttribute('aria-pressed',id===BASE_ID);
    x.innerHTML=`<span class="th" style="background-image:url('${thumb(id)}')"></span><b>${esc(b.name)}</b><small>${esc(b.note)}</small>`;
    x.onclick=()=>{setBase(id);showBg(false)};g.append(x)});
}
function showBg(on){$('bgmenu').hidden=!on;$('bgbtn').setAttribute('aria-expanded',on)}
$('bgbtn').onclick=()=>showBg($('bgmenu').hidden);
document.addEventListener('click',e=>{if(!$('bgmenu').hidden&&!e.target.closest('#bgmenu,#bgbtn'))showBg(false)});

// ---------- map tools ----------
let TOOL=null,cur=null,curPts=[],pinN=0;const DRAW=L_.featureGroup();
const TIPS={dist:['Measure distance','Click points along the way; double-click or press Esc to finish'],area:['Measure area','Click the corners; double-click or press Esc to finish'],
  coord:['Get coordinates','Click anywhere on the map'],pin:['Mark a point','Click to drop a numbered point']};
const R_=6371.0088,rad=d=>d*Math.PI/180;
function km(pts){let t=0;for(let i=1;i<pts.length;i++)t+=pts[i-1].distanceTo(pts[i])/1000;return t}
function km2(pts){if(pts.length<3)return 0;let a=0;for(let i=0;i<pts.length;i++){const p=pts[i],q=pts[(i+1)%pts.length];a+=rad(q.lng-p.lng)*(2+Math.sin(rad(p.lat))+Math.sin(rad(q.lat)))}return Math.abs(a*R_*R_/2)}
const fkm=v=>v<1?Math.round(v*1000)+' m':v.toLocaleString('en-US',{maximumFractionDigits:v<100?2:1})+' km';
const fa=v=>v<1?Math.round(v*100).toLocaleString('en-US')+' ha':v.toLocaleString('en-US',{maximumFractionDigits:v<100?2:0})+' km²'+(v<1000?` (${Math.round(v*100).toLocaleString('en-US')} ha)`:'');
const dms=(v,p,n)=>{const a=Math.abs(v),d=Math.floor(a),m=Math.floor((a-d)*60),s=((a-d)*60-m)*60;return `${d}° ${m}′ ${s.toFixed(1)}″ ${v>=0?p:n}`};
const PINK={color:'#ff4fa3',weight:3,dashArray:'8 6'};
function setTool(t){
  finish();TOOL=TOOL===t?null:t;
  document.querySelectorAll('#tools [data-tool]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.tool===TOOL));
  const tip=$('tip');
  if(TOOL){const b=document.querySelector(`#tools [data-tool="${TOOL}"]`);tip.innerHTML=`${TIPS[TOOL][0]}<small>${TIPS[TOOL][1]}</small>`;tip.style.top=(b.offsetTop+$('tools').offsetTop+2)+'px';tip.hidden=false;
    MAP.doubleClickZoom.disable();MAP.getContainer().style.cursor='crosshair';MAP.closePopup()}
  else{tip.hidden=true;MAP.doubleClickZoom.enable();MAP.getContainer().style.cursor=''}
}
function finish(){
  if(cur&&curPts.length<(cur instanceof L_.Polygon?3:2))DRAW.removeLayer(cur);
  cur=null;curPts=[];
}
function label(layer,text){layer.unbindTooltip().bindTooltip(text,{permanent:true,direction:'right',className:'mlabel',offset:[8,0]}).openTooltip()}
function toolClick(e){
  if(!TOOL)return;const p=e.latlng;
  if(TOOL==='coord'){
    const t=`${p.lat.toFixed(6)}, ${p.lng.toFixed(6)}`;
    L_.popup().setLatLng(p).setContent(`<b class="num">${t}</b><br><span class="num">${dms(p.lat,'N','S')}, ${dms(p.lng,'E','W')}</span><br><button type="button" class="copy" data-copy="${t}">Copy</button>`).openOn(MAP);return}
  if(TOOL==='pin'){pinN++;const m=L_.circleMarker(p,{radius:7,color:'#fff',weight:2.5,fillColor:'#ff4fa3',fillOpacity:1}).addTo(DRAW);
    m.feature={properties:{name:'Point '+pinN}};m.bindTooltip('Point '+pinN,{permanent:true,direction:'top',className:'pinlbl',offset:[0,-8]});
    m.bindPopup(`<b>Point ${pinN}</b><br><span class="num">${p.lat.toFixed(6)}, ${p.lng.toFixed(6)}</span>`);return}
  curPts.push(p);
  if(!cur){cur=(TOOL==='area'?L_.polygon(curPts,{...PINK,fillColor:'#ff4fa3',fillOpacity:.18}):L_.polyline(curPts,PINK)).addTo(DRAW);cur.feature={properties:{}}}
  else cur.setLatLngs(curPts);
  const txt=TOOL==='area'?fa(km2(curPts)):fkm(km(curPts));cur.feature.properties.name=(TOOL==='area'?'Area ':'Distance ')+txt;
  if(curPts.length>=(TOOL==='area'?3:2))label(cur,txt);
  L_.circleMarker(p,{radius:4,color:'#ff4fa3',weight:2,fillColor:'#fff',fillOpacity:1,interactive:false}).addTo(DRAW);
}
function kml(){
  const x=v=>esc(v),c=ll=>`${ll.lng.toFixed(6)},${ll.lat.toFixed(6)},0`;
  const sites=visible().map(s=>`<Placemark><name>Site ${s.n} · ${x(short(s.run))}</name><description>${x(s.run)}; ${x(KIND[s.rule]||s.rule)}; ${s.ha} ha</description><Point><coordinates>${s.lon},${s.lat},0</coordinates></Point></Placemark>`).join('');
  const own=[];DRAW.eachLayer(l=>{const n=(l.feature&&l.feature.properties.name)||'';if(!n)return;
    if(l instanceof L_.Polygon)own.push(`<Placemark><name>${x(n)}</name><Polygon><outerBoundaryIs><LinearRing><coordinates>${[...l.getLatLngs()[0],l.getLatLngs()[0][0]].map(c).join(' ')}</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>`);
    else if(l instanceof L_.Polyline)own.push(`<Placemark><name>${x(n)}</name><LineString><coordinates>${l.getLatLngs().map(c).join(' ')}</coordinates></LineString></Placemark>`);
    else if(l.getLatLng)own.push(`<Placemark><name>${x(n)}</name><Point><coordinates>${c(l.getLatLng())}</coordinates></Point></Placemark>`)});
  const doc=`<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>Nile Rivers Monitor export</name><Folder><name>My measurements and points</name>${own.join('')}</Folder><Folder><name>Change sites (${visible().length}, as filtered)</name>${sites}</Folder></Document></kml>`;
  const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([doc],{type:'application/vnd.google-earth.kml+xml'}));a.download='nile-rivers-monitor.kml';document.body.append(a);a.click();setTimeout(()=>{URL.revokeObjectURL(a.href);a.remove()},500);
}
document.querySelectorAll('#tools [data-tool]').forEach(b=>b.onclick=()=>setTool(b.dataset.tool));
document.querySelectorAll('#tools [data-act]').forEach(b=>b.onclick=()=>{const a=b.dataset.act;
  if(a==='kml')kml();else if(a==='print')window.print();
  else if(a==='full'){if(document.fullscreenElement)document.exitFullscreen();else document.documentElement.requestFullscreen&&document.documentElement.requestFullscreen()}
  else if(a==='clear'){finish();DRAW.clearLayers();pinN=0}});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&TOOL){const busy=!!cur;finish();if(!busy)setTool(TOOL)}});
document.addEventListener('click',e=>{const c=e.target.closest('[data-copy]');if(c&&navigator.clipboard){navigator.clipboard.writeText(c.dataset.copy).then(()=>{c.textContent='Copied'}).catch(()=>{})}});
function initTools(){DRAW.addTo(MAP);MAP.on('click',toolClick);MAP.on('dblclick',e=>{if(TOOL==='dist'||TOOL==='area'){finish()}})}

// ---------- start ----------
async function init(){
  if(L_){initMap();initTools()}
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
