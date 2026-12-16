import cytoscape from "cytoscape";

"use strict";
const main=document.querySelector("#content"), dlg=document.querySelector("#search-dialog"), search=document.querySelector("#search-field"), sf=document.querySelector("#scope-form");
const featured="itunes:artist:1492872981", scope={snapshot:"knowledge_graph",policy:"working",projection:"music_credit"};
const portraits = {
  [featured]:{
    name:"tlinh",
    image:"https://yt3.googleusercontent.com/eSCjmWVjeqkl-WzWPtQt2jRPCA8L7Nc0EBNseWlNa1yY3sPC3VVMWcdsDn19t6qRlFco9OaF=s900-c-k-c0x00ffffff-no-rj",
  },
  "itunes:artist:400263502":{
    name:"Suboi",
    image:"https://is1-ssl.mzstatic.com/image/thumb/AMCArtistImages221/v4/81/e6/a6/81e6a607-1751-5f94-a28a-042a31b24a24/file_cropped.png/800x800bb.jpg",
  },
  "itunes:artist:385693827":{
    name:"Hoàng Thùy Linh",
    image:"https://is1-ssl.mzstatic.com/image/thumb/AMCArtistImages221/v4/c5/b9/ba/c5b9ba88-c294-925d-aeec-22043021b956/file_cropped.png/800x800bb.jpg",
  },
  "itunes:artist:1492507625":{
    name:"Mỹ Tâm",
    image:"https://is1-ssl.mzstatic.com/image/thumb/AMCArtistImages126/v4/6a/81/86/6a818672-77bb-27eb-9eef-31d4b91a3944/6b812141-fda6-4db8-866f-b57d3dc682c9_ami-identity-ddb84d4df355787010c520bd6fa1f59a-2023-11-08T12-55-55.036Z_cropped.png/800x800bb.jpg",
  },
};
const projectionNames={music_credit:"Credit chung",direct_artists:"Quan hệ trực tiếp",combined_artists:"Mạng kết hợp",management:"Quản lý",artist_collective_membership:"Thành viên",exclusive_songwriting:"Sáng tác riêng",performance:"Cùng biểu diễn",mentorship:"Cố vấn",music_credit_pairs_only:"Credit theo cặp",music_credit_fractional:"Credit phân số"};
const types={Artist:"Nghệ sĩ",Song:"Bài hát",Album:"Album",Competition:"Cuộc thi",Organization:"Tổ chức",Genre:"Thể loại",Collective:"Nhóm nhạc"};
const nodeColors={Artist:"#d7f942",Song:"#a5c9ff",Album:"#ffca85",Competition:"#ffa0a5",Organization:"#d3bff5",Genre:"#dfdecf",Collective:"#9de1c4"};
const roles={rapper:"Rapper",singer:"Ca sĩ",performer:"Nghệ sĩ biểu diễn",songwriter:"Nhạc sĩ",producer:"Nhà sản xuất"};
const relations={SHARED_PRODUCTS:"Credit chung",PERFORMED:"Biểu diễn",PERFORMED_WITH:"Biểu diễn cùng",FEATURED_ON:"Góp giọng",PRODUCED:"Sản xuất",RELEASED:"Phát hành",COACHED_BY:"Được hướng dẫn bởi",MEMBER_OF:"Thành viên",SIGNED_TO_LABEL:"Gắn với hãng đĩa",MANAGED_BY:"Được quản lý bởi",HAS_GENRE:"Thể loại",CONTESTANT_IN:"Dự thi",AFFILIATED_WITH:"Tham gia nhóm"};
const status={source_supported_candidate:"Ứng viên có nguồn",inferred_candidate:"Ứng viên suy ra",human_verified:"Đã được người duyệt xác minh",strict:"Đủ điều kiện Strict",working_only:"Chỉ có trong Working",projection:"Cạnh chiếu"};
const enc=encodeURIComponent, fmt=(n,d=0)=>n==null?"—":new Intl.NumberFormat("vi-VN",{maximumFractionDigits:d}).format(n);
const E=(s)=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
const route=(view,id)=>`#${view}${id?"/"+enc(id):""}`, rel=(r)=>E(relations[r]||r);
const link=(text,url,style="quiet")=>`<a class="button ${style}" href="${E(url)}">${text}</a>`;
const btn=(text,action,style="quiet")=>`<button type="button" class="button ${style}" data-do="${action}">${text}</button>`;
const empty=(s)=>`<p class="state" role="status">${E(s)}</p>`, wait=empty("Đang tải dữ liệu…");
const head=(title,desc,tag="")=>`<header class="page-head">${tag?`<p class="kicker">${tag}</p>`:""}<h1 class="page-title">${title}</h1><p>${desc}</p></header>`;
const get=(p,s=document)=>s.querySelector(p);
const action=(p,callback,where=main)=>{const element=get(`[data-do="${p}"]`,where);if(element)element.onclick=callback;};
let lastArtist=featured, charts=[];
let neo4jArtist=null;
const baselineLabel="Mạng cơ sở";
const snapshotLabels={knowledge_graph:"Knowledge Graph",G0:baselineLabel,expanded_research:"Đồ thị mở rộng · nghiên cứu",neo4j_primary:"Neo4j cục bộ"};
function error(target,e,retry) {
  if(!target.isConnected)return;
  target.innerHTML=`<p class="state error" role="alert">${E(e.message)}</p>${retry?btn("Thử lại","retry"):""}`;
  action("retry",retry,target);
}
function load(target,fetchData,render){
  async function run(){
    target.innerHTML=wait;
    try{const data=await fetchData();if(target.isConnected)render(target,data);}catch(e){error(target,e,run);}
  }
  void run();
}
async function api(path,extra={},body,signal){
  const query=new URLSearchParams(Object.entries({...scope,...extra}).filter(([,value])=>value!==null && value!==""));
  const response=await fetch(`/api/v1/${path}?${query}`,{signal,...(body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{})});
  const data=await response.json().catch(()=>null);
  if(!response.ok)throw new Error(typeof data?.detail==="string"?data.detail:"Không thể tải dữ liệu từ máy chủ.");
  return data;
}
function external(raw){
  try{const url=new URL(raw);if(["https:","http:"].includes(url.protocol))return `<a href="${E(url.href)}" target="_blank" rel="noreferrer">${E(url.hostname)} ↗</a>`;}catch{}
  return "";
}
function mediaImage(node,priority=false){
  const portrait=portraits[node.id];
  const catalog=!["expanded_research","neo4j_primary"].includes(scope.snapshot)&&(node.itunes_artist_id||(/^itunes:artist:\d+$/.test(node.id)));
  const source=portrait?.image||node.wiki_image||(catalog?`/api/v1/artists/${enc(node.id)}/portrait?snapshot=${enc(scope.snapshot)}`:null);
  const initials=node.name.split(/\s+/).filter(Boolean).slice(0,2).map(word=>word[0]).join("").toLocaleUpperCase("vi");
  return `<span class="portrait-art"><span class="portrait-fallback" aria-hidden="true">${E(initials)}</span>
    ${source?`<img data-portrait src="${E(source)}" alt="Ảnh nghệ sĩ ${E(node.name)}" referrerpolicy="no-referrer" ${priority?'fetchpriority="high"':'loading="lazy" decoding="async"'}>`:""}</span>`;
}
function photo(artist,hero=false){
  return `<figure class="feature">${mediaImage(artist,true)}
  ${hero?`<figcaption><div><span class="feature-label">Hồ sơ nghệ sĩ</span><a class="feature-name" href="${route("artist",artist.id)}">${E(artist.name)}</a></div>
  <a class="feature-network" href="${route("graph",artist.id)}">Xem quan hệ ↗</a></figcaption>`:""}</figure>`;
}
function renderPortraitShelf(target){
  const entries=Object.entries(portraits).filter(([id])=>id!==featured);
  load(target,()=>Promise.all(entries.map(async ([id,portrait])=>{
    const response=await api("graph/search",{q:portrait.name,kind:"Artist",limit:6});
    return response.find(artist=>artist.id===id);
  })),(shelf,results)=>{
    const artists=results.filter(Boolean);
    shelf.innerHTML=artists.length?`<div class="section-head"><h2>Thêm nghệ sĩ để khám phá</h2></div>
      <div class="portrait-shelf">${artists.map(artist=>{
        return `<article class="portrait-tile"><a class="portrait-profile" href="${route("artist",artist.id)}">
          <span class="portrait-image">${mediaImage(artist)}</span>
          <h3>${E(artist.name)} <span aria-hidden="true">↗</span></h3></a></article>`;
      }).join("")}</div>`:empty("Chưa có hồ sơ ảnh trong phạm vi này.");
  });
}
function discover(){
  const artist=scope.snapshot==="neo4j_primary"?neo4jArtist:{id:featured,name:portraits[featured].name,type:"Artist"};
  main.innerHTML=`<div class="landing"><section class="hero"><div class="hero-copy"><p class="product-name">The Vietnamese Music Atlas</p>
  <h1>Bản đồ<br>nhạc Việt.</h1><p>Từ một nghệ sĩ, lần theo những người đã cùng họ làm nhạc.</p>
  <div class="actions">${artist?link("Khám phá "+artist.name+" ↗",route("artist",artist.id),"primary"):""}${btn("Tìm nghệ sĩ","search")}</div></div>${artist?photo(artist,true):""}</section>
  <section class="section" id="graph-overview" aria-label="Knowledge Graph"></section>
  <section class="section" id="portrait-shelf"></section>
  <section class="section"><div class="section-head"><h2>Chọn một lối vào</h2></div><div class="route-grid">
  <a class="route" href="${artist?route("graph",artist.id):"#atlas"}"><h3>Ai đứng sau một bài hát?</h3><p>Lần theo tên nghệ sĩ, ca khúc và credit trong đồ thị.</p><span class="route-arrow" aria-hidden="true">↗</span></a>
  <a class="route" href="#atlas"><h3>Những cụm cộng tác</h3><p>Đọc mạng nhạc Việt qua cộng đồng và vị trí nghệ sĩ.</p><span class="route-arrow" aria-hidden="true">↗</span></a></div></section><section id="artist-index" class="section"></section></div>`;
  action("search",()=>openSearch());
  load(get("#graph-overview"),()=>api("graph/statistics"),(target,data)=>{
    target.innerHTML=`<div class="stat-pair"><div>Nút<strong>${fmt(data.nodes)}</strong></div><div>Cạnh theo chính sách bằng chứng<strong>${fmt(data.policy_relationships)}</strong></div></div>`;
  });
  renderPortraitShelf(get("#portrait-shelf"));
  load(get("#artist-index"),()=>api("analytics/rankings",{limit:5}),(target,result)=>{
    target.innerHTML=`<div class="section-head"><h2>Đi từ một cái tên</h2><span>PageRank · ${E(projectionNames[scope.projection])}</span></div>
      ${result.artists.length?`<ul class="plain-list">${result.artists.map(n=>`<li><a href="${route("artist",n.id)}">${E(n.name)}</a></li>`).join("")}</ul>`:empty("Chưa có thứ hạng trong phạm vi này.")}`;
  });
}
function records(items){
  return items?.length?items.map(e=>`<div class="source-record"><p class="caption">${E(status[e.status]||e.status||"")}</p>
  ${e.text?`<blockquote>${E(e.text)}</blockquote>`:""}<dl>${[["Revision",e.source_revision],["Bản ghi",e.source_record],["Quyền nguồn",e.source_rights]].filter(([,v])=>v).map(([k,v])=>`<dt>${k}</dt><dd>${E(v)}</dd>`).join("")}</dl>${external(e.source_url)}</div>`).join(""):empty("Bản ghi chưa có trích đoạn bằng chứng.");
}
async function inspect(target,kind,id,projection=null){
  function addClose(){
    if(!target.classList.contains("evidence-open"))return;
    target.insertAdjacentHTML("afterbegin",'<button type="button" class="button evidence-close" aria-label="Đóng bằng chứng">× Đóng</button>');
    get(".evidence-close",target).onclick=()=>target.classList.remove("evidence-open");
  }
  if(matchMedia("(max-width: 730px)").matches && target.matches(".inspector")){
    target.classList.add("evidence-open");
  }
  const request=Symbol();target.activeRequest=request;target.innerHTML=wait;
  addClose();
  try{
    const data=await api(`graph/${kind==="edge"?"edges":"nodes"}/${enc(id)}`,{projection:kind==="edge"?projection:scope.projection,limit:4});
    if(!target.isConnected || target.activeRequest!==request)return;
    if(kind==="edge"){
      const e=data.edge, projected=e.eligibility==="projection";
      const symmetric=["PERFORMED_WITH","CO_FOUNDED_GROUP_WITH","SHARED_PRODUCTS"].includes(e.relation)
        || (projected && !["management","exclusive_songwriting","mentorship"].includes(projection));
      target.innerHTML=`<p class="kicker">${projected?"Cạnh chiếu":"Cạnh tri thức"}</p><h2>${data.endpoints.map(n=>E(n.name)).join(symmetric?" ↔ ":" → ")}</h2>
      <p>${rel(e.relation)} · ${E(status[e.status||e.eligibility]||e.eligibility)}</p>
      ${projected?`<h3>Cạnh tri thức hỗ trợ</h3>${data.supporting_edges.length?`<ul class="plain-list">${data.supporting_edges.map(p=>`<li><button class="text-button" data-evidence="${E(p.id)}">${rel(p.relation)}</button></li>`).join("")}</ul>`:empty("Chưa có cạnh hỗ trợ trong phản hồi.")}`:records(e.evidence)}`;
    }else{
      const n=data.node;
      target.innerHTML=`<p class="kicker">${E(types[n.type]||n.type)}</p><h2>${E(n.name)}</h2><p>${fmt(data.incident_edge_count)} quan hệ trong phạm vi này</p>
      <div class="actions">${link("Lấy làm trọng tâm",route("graph",n.id))}${n.type==="Artist"?link("Mở hồ sơ",route("artist",n.id)):""}</div>
      <h3>Nguồn thực thể</h3><ul class="plain-list">${data.source_links.map(s=>`<li>${external(s.source_url)}</li>`).join("")}</ul>
      <h3>Bằng chứng liên quan</h3><ul class="plain-list">${data.incident_evidence.map(e=>`<li><button class="text-button" data-evidence="${E(e.edge_id)}">${rel(e.relation)}</button></li>`).join("")}</ul>`;
    }
    addClose();
    target.querySelectorAll("[data-evidence]").forEach(b=>b.onclick=async()=>{
      await inspect(target,"edge",b.dataset.evidence);
      if(target.isConnected){target.insertAdjacentHTML("beforeend",btn("Quay lại","parent"));action("parent",()=>inspect(target,kind,id,projection),target);}
    });
  }catch(e){if(target.activeRequest===request){error(target,e,()=>inspect(target,kind,id,projection));addClose();}}
}
function renderMap(frame,list,data,root,onSelect,onContext){
  if(!data?.nodes?.length){frame.innerHTML=empty("Không có đồ thị để hiển thị trong phạm vi này.");return null;}
  const visibleTypes=[...new Set(data.nodes.map(node=>node.type))];
  frame.innerHTML=`<div class="graph-controls">
    <label>Bố cục <select class="graph-layout"><option value="preset">Hướng tâm</option><option value="cose">Theo liên kết</option><option value="grid">Lưới</option></select></label>
    <label><input type="checkbox" class="graph-labels"> Tên quan hệ</label>
  </div><div class="canvas" aria-label="Bản đồ tương tác"></div>
  <div class="graph-controls graph-bottom"><ul class="graph-legend" aria-label="Chú giải">${visibleTypes.map(type=>`<li><span style="--node-color:${nodeColors[type]||"#dfdecf"}"></span>${E(types[type]||type)}</li>`).join("")}
  ${data.edges.some(edge=>edge.eligibility==="working_only")?'<li><span class="inferred-key"></span>Suy luận</li>':""}</ul>
  <div class="graph-tools"><button data-zoom="1" aria-label="Phóng to">+</button><button data-zoom="-1" aria-label="Thu nhỏ">−</button><button data-zoom="0" aria-label="Vừa khung">↺</button></div></div>`;
  const others=data.nodes.filter(n=>n.id!==root);
  const positions=new Map(others.map((node,index)=>{
    const angle=index*2*Math.PI/Math.max(1,others.length)-Math.PI/2;
    return [node.id,{x:300*Math.cos(angle),y:171*Math.sin(angle)}];
  }));
  const startPosition=node=>positions.get(node.id())||{x:0,y:0};
  const cy=cytoscape({container:get(".canvas",frame),
    elements:[...data.nodes.map(n=>({group:"nodes",data:{...n,label:n.name,color:nodeColors[n.type]||"#dfdecf"},position:positions.get(n.id)||{x:0,y:0},classes:n.id===root?"root":""})),
      ...data.edges.map(e=>({group:"edges",data:{...e,label:relations[e.relation]||e.relation},classes:e.eligibility==="working_only"?"inferred":""}))],
    layout:{name:"preset",padding:30},minZoom:.15,maxZoom:2.8,wheelSensitivity:.15,style:[
      {selector:"node",style:{label:"data(label)","font-family":"Be Vietnam Pro","font-size":14,"font-weight":700,color:"#f6f3e5","text-margin-y":7,"text-valign":"bottom","text-outline-color":"#25251f","text-outline-width":2,"text-wrap":"ellipsis","text-max-width":128,"min-zoomed-font-size":7,width:19,height:19,"background-color":"data(color)"}},
      {selector:"node[type != 'Artist']",style:{shape:"round-rectangle"}},
      {selector:".root",style:{width:33,height:33,"border-width":3,"border-color":"#f6f3e5","font-size":19}},
      {selector:"edge",style:{width:1.6,"line-color":"#aaa98f","curve-style":"bezier","target-arrow-shape":"triangle","target-arrow-color":"#aaa98f"}},
      {selector:"edge[eligibility = 'projection']",style:{"target-arrow-shape":"none"}},
      {selector:".inferred",style:{"line-style":"dashed"}},
      {selector:"edge:selected, edge.path",style:{width:3,"line-color":"#d7f942","target-arrow-color":"#d7f942"}},
      {selector:"edge.show-label, edge:selected",style:{label:"data(label)",color:"#f6f3e5","font-size":11,"min-zoomed-font-size":6,"text-background-color":"#25251f","text-background-opacity":.96,"text-background-padding":3}},
      {selector:"node:selected, node.path",style:{width:23,height:23,"background-color":"#d7f942"}},
    ]});
  charts.push(cy);
  cy.fit(cy.elements(),34);
  cy.on("tap","node,edge",e=>onSelect(e.target.isNode()?"node":"edge",e.target.id()));
  cy.on("cxttap","node",e=>onContext ? onContext(e.target.id()) : onSelect("node",e.target.id()));
  get(".graph-labels",frame).onchange=event=>cy.edges().toggleClass("show-label",event.target.checked);
  get(".graph-layout",frame).onchange=event=>{
    const name=event.target.value;
    const options=name==="preset"?{positions:startPosition}:name==="cose"?{nodeRepulsion:9500,idealEdgeLength:85}:{};
    cy.layout({name,padding:34,animate:false,...options}).run();
  };
  frame.querySelectorAll("[data-zoom]").forEach(b=>b.onclick=()=>{
    const delta=Number(b.dataset.zoom);
    if(!delta)cy.fit(cy.elements(),34);
    else cy.zoom({level:cy.zoom()*(delta>0?1.25:.8),renderedPosition:{x:cy.width()/2,y:cy.height()/2}});
  });
  const names=new Map(data.nodes.map(node=>[node.id,node.name]));
  const items=[...data.nodes.map(n=>["node",n.id,n.name]),...data.edges.map(e=>["edge",e.id,`${names.get(e.source)} · ${relations[e.relation]||e.relation} · ${names.get(e.target)}`])];
  list.innerHTML=`<details class="graph-access"><summary>Danh sách nút và cạnh</summary><ul class="plain-list">${items.map(([kind,id,name])=>`<li><button class="text-button" type="button" data-kind="${kind}" data-id="${E(id)}">${E(name)}</button></li>`).join("")}</ul></details>`;
  list.querySelectorAll("[data-kind]").forEach(b=>{
    b.onclick=()=>onSelect(b.dataset.kind,b.dataset.id);
    if(onContext && b.dataset.kind==="node") b.onkeydown=e=>{
      if(e.key==="ContextMenu" || (e.shiftKey && e.key==="F10")){
        e.preventDefault();
        onContext(b.dataset.id,b);
      }
    };
  });
  return cy;
}
function artistGroup(profile,type,title){
  const entries=profile.groups?.[type]||[], count=profile.counts?.[type]||0;
  if(!entries.length)return "";
  const item=({node,relations:links})=>`<li><a href="${route("graph",node.id)}">${E(node.name)}</a>
    <span class="profile-relation">${[...new Set(links.map(edge=>rel(edge.relation)))].join(" · ")}</span></li>`;
  return `<section class="editorial"><h2>${title} <small>${fmt(count)}</small></h2>
    <ul class="plain-list profile-items">${entries.slice(0,5).map(item).join("")}</ul>
    ${entries.length>5?`<details class="graph-access"><summary>Xem thêm trong hồ sơ</summary>
    <ul class="plain-list profile-items">${entries.slice(5).map(item).join("")}</ul></details>`:""}
    ${count>entries.length?link("Xem các quan hệ trong đồ thị",route("graph",profile.artist.id)):""}</section>`;
}
function artistView(id){
  main.innerHTML=`<div id="artist-page"></div>`;
  load(main.firstElementChild,()=>Promise.all([api("artists/"+enc(id)),api("artists/"+enc(id)+"/network").catch(()=>null),api("artists/"+enc(id)+"/metrics").catch(()=>null)]),(target,[profile,network,metrics])=>{
    const artist=profile.artist, score=metrics?.metrics;
    const role=[...new Set([artist.primary_role,...(artist.secondary_roles||[])])].map(r=>roles[r]).filter(Boolean).join(" · ");
    const events=Object.values(profile.topic_groups||{}).flat();
    const credit=profile.credits||[], aliases=(artist.aliases||[]).filter(alias=>alias!==artist.name);
    const appleID=artist.itunes_artist_id||/^itunes:artist:(\d+)$/.exec(artist.id)?.[1];
    const highlights=[["Song","Bài hát"],["Album","Album / EP"],["Competition","Cuộc thi"]].filter(([type])=>profile.counts?.[type]);
    target.innerHTML=`<section class="profile-lead"><figure class="feature profile-photo">${mediaImage(artist,true)}
      ${artist.wiki_image&&!portraits[artist.id]?`<figcaption>Ảnh · ${external(artist.image_source)}</figcaption>`:appleID&&!portraits[artist.id]?`<figcaption><a href="https://music.apple.com/us/artist/${appleID}" target="_blank" rel="noreferrer">Hồ sơ Apple Music ↗</a></figcaption>`:""}</figure>
      <div class="profile-copy"><p class="kicker">Hồ sơ nghệ sĩ</p><h1>${E(artist.name)}</h1>
      ${role?`<p class="profile-roles">${E(role)}</p>`:""}
      ${aliases.length?`<p class="profile-aliases">Còn được biết đến với tên ${aliases.map(E).join(" · ")}</p>`:""}
      ${artist.profile_facts?.length?`<p>${artist.profile_facts.map(E).join("<br>")}<br>${external(artist.wiki_revision)} · CC BY-SA</p>`:profile.biography?.text?`<p>${E(profile.biography.text.slice(0,260))} ${external(profile.biography.url)}</p>`:""}
      ${highlights.length?`<dl class="profile-counts">${highlights.map(([type,label])=>`<div><dt>${label}</dt><dd>${fmt(profile.counts[type])}</dd></div>`).join("")}</dl>`:""}
      <div class="actions">${link("Mở bản đồ quan hệ",route("graph",id),"primary")}${link("Hỏi về nghệ sĩ",route("ask",id))}</div></div></section>
      <div class="secondary-grid profile-library">
        ${artistGroup(profile,"Album","Album và EP")}${artistGroup(profile,"Song","Bài hát")}
        ${artistGroup(profile,"Competition","Cuộc thi")}${artistGroup(profile,"Collective","Nhóm và đội")}
      </div>
      <section class="section"><div class="section-head"><h2>Mạng cộng tác</h2><span>${E(projectionNames[scope.projection])}</span></div>
      <div class="workbench"><div><div class="graph-frame small"></div><div class="map-list"></div></div><aside class="inspector" aria-live="polite"><h2>Vị trí trong mạng</h2>
      ${score?`<dl><dt>Bậc</dt><dd>${fmt(score.degree)}</dd><dt>PageRank</dt><dd>${fmt(score.pagerank,6)}</dd><dt>Lõi k</dt><dd>${fmt(score.core)}</dd></dl>`:empty("Chưa có chỉ số cho phạm vi này.")}
      <p>Chọn nút hoặc cạnh để mở bằng chứng.</p></aside></div></section>
      <div class="secondary-grid"><section class="editorial"><h2>Sự nghiệp</h2>${events.length?`<ul class="plain-list timeline">${events.slice(0,8).map(r=>`<li><time>${E(r.relation.start_date||r.relation.event_year||"—")}</time><button class="text-button" data-record="${E(r.relation.id)}">${rel(r.relation.relation)} · ${E(r.node.name)}</button></li>`).join("")}</ul>`:empty("Chưa ghi nhận quan hệ sự nghiệp.")}</section>
      <section class="editorial"><h2>Credit chọn lọc</h2>${credit.length?`<ul class="plain-list">${credit.slice(0,6).map(r=>`<li><a href="${route("graph",r.product.id)}">${E(r.product.name)}</a> · <button class="text-button" data-record="${E(r.relation.id)}">${E(r.node.name)}</button></li>`).join("")}</ul>`:empty("Chưa ghi nhận credit.")}</section></div>`;
    if(profile.sources?.length){
      target.insertAdjacentHTML("beforeend",`<details class="graph-access profile-sources"><summary>Nguồn hồ sơ</summary>
        <ul class="plain-list">${profile.sources.map(url=>`<li>${external(url)}</li>`).join("")}</ul></details>`);
    }
    const inspector=get(".inspector",target);
    renderMap(get(".graph-frame",target),get(".map-list",target),network?.graph,id,(kind,key)=>inspect(inspector,kind,key,scope.projection));
    target.querySelectorAll("[data-record]").forEach(b=>b.onclick=()=>{inspect(inspector,"edge",b.dataset.record);inspector.scrollIntoView({block:"nearest"});});
  });
}
function graphView(id){
  main.innerHTML=head("Đồ thị","Lần theo từng quan hệ và mở bằng chứng ngay tại cạnh.")+`<div class="toolbar"><label>Hiển thị <select id="layer"><option value="kg">Đồ thị tri thức</option><option value="net">Mạng chiếu đang chọn</option></select></label>
  <div class="actions">${btn("‹ Quay lại","back")}${btn("Tìm nút","search")}${btn("Tập trung","focus")}</div></div>
  <div class="workbench" id="work"><div id="map-region">${wait}</div><aside class="inspector" aria-live="polite"><h2>Bằng chứng</h2><p>Chọn một nút hoặc một cạnh.</p></aside></div>`;
  const where=get("#map-region"), side=get(".inspector",main), layer=get("#layer"), projection=()=>layer.value==="net"?scope.projection:null;
  let graph, chart, focusNode, token=0, opened=new Set();
  function show(previous=null){
    if(chart && !chart.destroyed())chart.destroy();
    const sourceLabel={hybrid:"Neo4j Aura + danh mục cục bộ",neo4j:scope.snapshot==="neo4j_primary"?"Neo4j cục bộ":"Neo4j Aura",snapshot:"Snapshot cục bộ",snapshot_fallback:"Snapshot cục bộ · kết nối Neo4j gián đoạn"};
    where.innerHTML=`<div class="graph-frame"></div><p class="graph-note"><strong>${sourceLabel[graph.data_source]||sourceLabel.snapshot}</strong> · ${fmt(graph.nodes.length)} nút đang hiển thị${graph.omitted_edges?` · ${fmt(graph.omitted_edges)} cạnh ngoài giới hạn tải`:""}. Nhấp phải vào nút để mở hành động của nó.</p>
    <div class="actions">${btn("Mở lân cận nút đã chọn","expand","primary")}</div><div class="map-list"></div>`;
    const expand=get("[data-do=expand]",where);
    const selectNode=(kind,id)=>{
      focusNode=kind==="node"?id:null;
      expand.disabled=!focusNode || opened.has(focusNode);
      inspect(side,kind,id,projection());
    };
    const frame=get(".graph-frame",where);
    const contextMenu=(key,returnFocus)=>{
      frame.querySelector(".graph-context")?.remove();
      const node=graph.nodes.find(n=>n.id===key);
      frame.insertAdjacentHTML("beforeend",`<div class="graph-context" role="group" aria-label="Hành động với ${E(node.name)}"><strong>${E(node.name)}</strong>
        ${btn("Mở lân cận","context-expand")}${link("Lấy làm trọng tâm",route("graph",key))}${btn("Xem bằng chứng","context-evidence")}
        ${node.type==="Artist"?link("Mở hồ sơ",route("artist",key)):""}${btn("Đóng","context-close")}</div>`);
      const menu=get(".graph-context",frame);
      const close=()=>{menu.remove();returnFocus?.focus();};
      action("context-expand",()=>{close();loadMap(key,true);},menu);
      get("[data-do=context-expand]",menu).disabled=opened.has(key);
      action("context-evidence",()=>{close();selectNode("node",key);},menu);
      action("context-close",close,menu);
      menu.onkeydown=e=>{if(e.key==="Escape"){e.stopPropagation();close();}};
      get("button:not(:disabled),a",menu)?.focus();
    };
    chart=renderMap(frame,get(".map-list",where),graph,id,selectNode,contextMenu);
    if(previous && chart){
      chart.nodes().forEach(n=>{if(previous.positions.has(n.id()))n.position(previous.positions.get(n.id()));});
      chart.viewport({zoom:previous.zoom,pan:previous.pan});
    }
    expand.disabled=!focusNode || opened.has(focusNode);
    expand.onclick=()=>loadMap(focusNode,true);
  }
  async function loadMap(key=id,append=false){
    const version=++token;
    if(!append){where.innerHTML=wait;opened=new Set();focusNode=null;side.innerHTML="<h2>Bằng chứng</h2><p>Chọn một nút hoặc một cạnh.</p>";}
    else get("[data-do=expand]",where).disabled=true;
    try{
      const data=await api("graph/neighborhood",{id:key,projection:projection(),hops:1,limit:append?12:16});
      if(token!==version || !where.isConnected)return;
      opened.add(key);
      const merge=(a,b)=>[...new Map([...a,...b].map(x=>[x.id,x])).values()];
      if(append){
        const previous=chart && {positions:new Map(chart.nodes().map(n=>[n.id(),n.position()])),zoom:chart.zoom(),pan:chart.pan()};
        const data_source=graph.data_source===data.data_source?data.data_source:[graph.data_source,data.data_source].includes("snapshot_fallback")?"snapshot_fallback":"hybrid";
        graph={...data,data_source,nodes:merge(graph.nodes,data.nodes),edges:merge(graph.edges,data.edges)};
        show(previous);
      }else{graph=data;show();}
    }catch(e){if(token===version){if(append){error(side,e,()=>loadMap(key,true));get("[data-do=expand]",where).disabled=false;}else error(where,e,()=>loadMap());}}
  }
  layer.onchange=()=>loadMap();
  action("search",()=>openSearch("graph"));action("back",()=>history.back());
  action("focus",e=>{const focus=get("#work").classList.toggle("focus");e.currentTarget.setAttribute("aria-pressed",String(focus));chart?.resize();if(chart)chart.fit(chart.elements(),34);});
  void loadMap();
}
function atlasView(){
  main.innerHTML=head("Atlas mạng","Đọc cấu trúc cộng tác qua thứ hạng, cộng đồng và lõi mạng.")+`<div class="reading-grid"><section class="editorial"><h2 class="story-title">Vị trí trong mạng</h2><div class="filters">
  <label>Chỉ số <select id="metric"><option value="pagerank">PageRank</option><option value="degree">Bậc</option><option value="betweenness">Trung gian</option><option value="core">Lõi k</option></select></label>
  <label>Lõi k tối thiểu <input type="number" id="floor" value="0" min="0" max="99"></label></div><p id="metric-context" class="caption"></p><div id="ranks"></div></section>
  <section class="editorial"><h2 class="story-title">So sánh mạng</h2><p class="subtle">Số cạnh chiếu theo cùng chính sách bằng chứng.</p><div id="compare"></div><h3>Cộng đồng</h3><div id="groups"></div></section></div>
  <section class="section" id="community-focus"></section>`;
  const experiment=document.createElement("section");
  experiment.className="section";
  main.append(experiment);
  api("analytics/atlas-experiment").then(result=>{
    if(!experiment.isConnected)return;
    experiment.innerHTML=`<div class="section-head"><h2>Đồ thị mở rộng</h2></div>
      <p>Số liệu nghiên cứu tổng hợp. Danh sách xếp hạng và cộng đồng phía trên dùng đồ thị đang chọn.</p>
      <div class="stat-pair"><div>Nút mở rộng<strong>${fmt(result.nodes)}</strong></div>
      <div>Cạnh ứng viên (working)<strong>${fmt(result.working_edges)}</strong></div>
      <div>Cạnh ứng viên (strict)<strong>${fmt(result.strict_edges)}</strong></div>
      <div>Loại quan hệ<strong>${fmt(result.relation_types)}</strong></div></div>
      <p>Số cặp nghệ sĩ trong phép chiếu credit chung (working).</p>
      <div class="stat-pair"><div>Knowledge Graph<strong>${fmt(result.official_credit_edges)}</strong></div>
      <div>Đồ thị mở rộng<strong>${fmt(result.candidate_credit_edges)}</strong></div></div>`;
  }).catch(()=>{});
  const ranking=get("#ranks"), metric=get("#metric"), floor=get("#floor");
  let epoch=0;
  async function ranks() {
    const k=metric.value, min=Number(floor.value)||0, req=++epoch; ranking.innerHTML=wait;
    get("#metric-context").textContent={
      pagerank:"Ai kết nối với những nghệ sĩ có nhiều liên kết trong mạng?",
      degree:"Ai có nhiều kết nối trực tiếp nhất?",
      betweenness:"Ai thường nằm trên đường đi ngắn nhất giữa các nghệ sĩ?",
      core:"Ai thuộc những phần liên kết dày nhất của mạng?",
    }[k];
    try{
      const query=api("analytics/rankings",{metric:k,min_core:min,limit:10}).then(d=>d.artists);
      const rows=(await query).slice(0,10), max=Math.max(0,...rows.map(r=>Number(r[k])||0));
      if(!ranking.isConnected || epoch!==req)return;
      ranking.innerHTML=rows.length?rows.map(r=>`<div class="rank-row"><a href="${route("artist",r.id)}">${E(r.name)}</a><div class="bar" aria-hidden="true"><span style="width:${max?100*Number(r[k]||0)/max:0}%"></span></div><strong>${fmt(r[k],["pagerank","betweenness"].includes(k)?6:0)}</strong></div>`).join(""):empty("Không có nghệ sĩ phù hợp.");
    }catch(e){if(epoch===req)error(ranking,e,ranks);}
  }
  metric.onchange=ranks;floor.onchange=ranks;void ranks();
  const comparisonScopes=["expanded_research","neo4j_primary"].includes(scope.snapshot)?["knowledge_graph",scope.snapshot]:["G0","knowledge_graph"];
  load(get("#compare"),()=>Promise.allSettled(comparisonScopes.map(snapshot=>api("analytics/overview",{snapshot}))),(target,data)=>{
    target.innerHTML=`<div class="stat-pair">${data.map((item,i)=>`<div>${E(snapshotLabels[comparisonScopes[i]])}<strong>${item.status==="fulfilled"?fmt(item.value.network?.edges):"Chưa có dữ liệu"}</strong></div>`).join("")}</div>`;
  });
  load(get("#groups"),()=>api("analytics/communities"),(target,data)=>{
    const groups=data.communities.filter(g=>g.size>1).slice(0,6);
    target.innerHTML=groups.length?`<ul class="plain-list">${groups.map(g=>`<li><button class="text-button" data-community="${g.community}">Cộng đồng ${g.community} · ${fmt(g.size)} thành viên</button></li>`).join("")}</ul>`:empty("Chưa có cộng đồng nhiều thành viên.");
    target.querySelectorAll("[data-community]").forEach(b=>b.onclick=()=>load(get("#community-focus"),()=>api("analytics/communities/"+enc(b.dataset.community)),(region,result)=>{
      region.innerHTML=`<div class="section-head"><h2>Cộng đồng ${E(b.dataset.community)}</h2></div><div class="workbench"><div><div class="graph-frame small"></div><div class="map-list"></div></div><aside class="inspector"><h2>Nghệ sĩ trong cụm</h2><ul class="plain-list">${result.members.slice(0,8).map(n=>`<li><a href="${route("artist",n.id)}">${E(n.name)}</a></li>`).join("")}</ul></aside></div>`;
      renderMap(get(".graph-frame",region),get(".map-list",region),result.graph,null,(kind,id)=>inspect(get(".inspector",region),kind,id,scope.projection));region.scrollIntoView({block:"nearest"});
    }));
  });
}
function askView(id){
  main.innerHTML=head("Hỏi đồ thị","Câu trả lời đi cùng đường suy luận và nguồn để bạn tự kiểm tra.","GraphRAG")+`<div class="reading-grid"><section class="notebook"><h2>Câu hỏi của bạn</h2><form class="query-form"><label for="question">Hỏi bằng tiếng Việt</label>
  <textarea id="question" rows="2" minlength="3" maxlength="350" required placeholder="Ví dụ: tlinh từng biểu diễn cùng ai?"></textarea><button class="button primary" type="submit">Tra cứu</button></form>
  <div class="actions">${btn("Thử một câu hỏi về đường đi","example")}</div>
  <div class="answer" aria-live="polite"></div></section><aside class="inspector" id="chat-source" aria-live="polite"><h2>Nguồn và bằng chứng</h2><p>Đường suy luận và nguồn sẽ hiện ở đây khi có kết quả.</p></aside></div><div id="answer-graph"></div>`;
  const input=get("#question"), answer=get(".answer"), side=get("#chat-source"), map=get("#answer-graph");
  if(id)api("graph/nodes/"+enc(id)).then(r=>{if(input.isConnected&&!input.value)input.value=`"${r.node.name}" từng biểu diễn cùng ai?`;}).catch(()=>{});
  let token=0, current=null;
  input.form.onsubmit=async event=>{
    event.preventDefault();
    const question=input.value.trim(), currentToken=++token;
    if(question.length<3)return;
    answer.innerHTML=wait;map.innerHTML="";
    if(current && !current.destroyed())current.destroy();
    try{
      const result=await api("chat/query",{}, {...scope,question,max_hops:4});
      if(token!==currentToken || !answer.isConnected)return;
      const mode=result.execution_mode==="slm_verified_verbalization"
        ?(result.llm_provider==="9Router"?"9Router · Câu trả lời có nguồn từ đồ thị":"Mô hình cục bộ · Câu trả lời có nguồn từ đồ thị")
        :"Truy vấn đồ thị";
      answer.innerHTML=result.abstained?`<h2>Chưa đủ bằng chứng</h2><p>${E(result.abstention_reason||"Thử nêu tên một thực thể cụ thể.")}</p>`:`<p>${E(result.answer)}</p><p class="caption">${mode}</p>`;
      side.innerHTML=`<h2>Nguồn và bằng chứng</h2><ul class="plain-list">${result.sources.map(s=>{const a=external(s.url||s.source_url);return a?`<li>${a}</li>`:s.artifact?`<li>${E(s.artifact)}</li>`:"";}).join("")||"<li>Không có nguồn trong phản hồi.</li>"}</ul><div id="chat-evidence"></div>`;
      if(!result.graph?.nodes?.length)return;
      const names=new Map(result.graph.nodes.map(n=>[n.id,n.name]));
      map.innerHTML=`<div class="section"><div class="section-head"><h2>Đường suy luận</h2><span>Đồ thị tri thức</span></div><div class="path-list">${result.paths.map((p,i)=>`<button class="button quiet" type="button" data-path="${i}" aria-pressed="false">${p.entity_ids.map(id=>E(names.get(id)||id)).join(" → ")}</button>`).join("")}</div><div class="graph-frame small"></div><div class="map-list"></div></div>`;
      const select=(kind,key)=>inspect(get("#chat-evidence",side),kind,key);
      current=renderMap(get(".graph-frame",map),get(".map-list",map),result.graph,null,select);
      map.querySelectorAll("[data-path]").forEach(b=>b.onclick=()=>{
        const path=result.paths[Number(b.dataset.path)];
        map.querySelectorAll("[data-path]").forEach(p=>p.setAttribute("aria-pressed",String(p===b)));
        current?.elements().removeClass("path");
        for(const key of [...path.entity_ids,...path.relationship_ids])current?.getElementById(key).addClass("path");
        if(path.relationship_ids.length)select("edge",path.relationship_ids[0]);
      });
      get("[data-path]",map)?.click();
    }catch(e){if(token===currentToken)error(answer,e,()=>input.form.requestSubmit());}
  };
  action("example",async()=>{
    const targetScope={...scope};
    answer.innerHTML=wait;
    try{
      const examples=await api("chat/examples",targetScope);
      if(!input.isConnected || Object.keys(targetScope).some(key=>targetScope[key]!==scope[key]))return;
      const question=examples.find(value=>value.startsWith("Đường đi "))||examples[0];
      if(!question){answer.innerHTML=empty("Chưa có câu hỏi mẫu cho phạm vi này.");return;}
      input.value=question;
      input.form.requestSubmit();
    }catch(e){if(answer.isConnected)error(answer,e,()=>get("[data-do=example]").click());}
  });
}
function render(focus=false){
  charts.forEach(c=>{if(!c.destroyed())c.destroy();});charts=[];
  let [view,id]=location.hash.slice(1).split("/");
  if(!["discover","artist","graph","atlas","ask"].includes(view))view="discover";
  try{id=id?decodeURIComponent(id):undefined;}catch{id=undefined;}
  if(view==="artist" && id)lastArtist=id;
  document.querySelectorAll("[data-tab]").forEach(a=>{
    if(a.dataset.tab===view)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current");
    if(a.dataset.tab==="artist" || a.dataset.tab==="graph")a.href=route(a.dataset.tab,lastArtist);
  });
  ({discover,artist:artistView,graph:graphView,atlas:atlasView,ask:askView})[view](view==="ask"?id:(id||lastArtist));
  if(focus){window.scrollTo(0,0);main.focus({preventScroll:true});}
}
let searchMode, timer, request;
function openSearch(mode){
  searchMode=mode;dlg.showModal();search.focus();search.select();find();
}
function find(){
  clearTimeout(timer);request?.abort();
  const field=get("#search-results",dlg), query=search.value.trim();
  if(!query){field.innerHTML=empty("Nhập tên để tìm trong phạm vi hiện tại.");return;}
  field.innerHTML=wait;
  timer=setTimeout(async()=>{
    const active=new AbortController();request=active;
    try{
      const rows=await api("graph/search",{q:query,limit:8},null,active.signal);
      if(!dlg.open || active!==request)return;
      field.innerHTML=rows.length?rows.map(n=>`<button type="button" data-choice><span>${E(n.name)}</span><small>${E(types[n.type]||n.type)}</small></button>`).join(""):empty("Không tìm thấy kết quả.");
      field.querySelectorAll("[data-choice]").forEach((b,i)=>b.onclick=()=>{dlg.close();location.hash=route(searchMode||(rows[i].type==="Artist"?"artist":"graph"),rows[i].id);});
    }catch(e){if(e.name!=="AbortError")error(field,e,find);}
  },140);
}
search.oninput=find;
dlg.onkeydown=e=>{
  const buttons=[...dlg.querySelectorAll("[data-choice]")], i=buttons.indexOf(document.activeElement);
  if(e.key==="ArrowDown" && buttons.length){e.preventDefault();buttons[Math.min(i+1,buttons.length-1)].focus();}
  if(e.key==="ArrowUp" && buttons.length){e.preventDefault();(i>0?buttons[i-1]:search).focus();}
  if(e.key==="Enter" && document.activeElement===search && buttons.length){e.preventDefault();buttons[0].click();}
};
get("#search-open").onclick=()=>openSearch();
document.addEventListener("keydown",e=>{
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"){e.preventDefault();if(dlg.open)dlg.close();else openSearch();}
});
let scopeRequest=0;
async function scopeOptions(){
  const token=++scopeRequest, p=sf.elements.projection, apply=sf.querySelector("button[type=submit]");
  apply.disabled=true;
  try{
    const result=await api("analytics/projections",{snapshot:sf.elements.snapshot.value,policy:sf.elements.policy.value});
    if(token!==scopeRequest)return;
    const ids=result.projections.map(x=>x.id), old=p.value;
    if(!ids.includes(result.default_projection))ids.unshift(result.default_projection);
    p.innerHTML=ids.map(id=>`<option value="${E(id)}">${E(projectionNames[id]||id)}</option>`).join("");
    p.value=ids.includes(old)?old:result.default_projection;
  }catch{}finally{
    if(token===scopeRequest)apply.disabled=false;
  }
}
sf.elements.snapshot.onchange=scopeOptions;sf.elements.policy.onchange=scopeOptions;
sf.onsubmit=e=>{
  e.preventDefault();
  const previous=scope.snapshot;
  const fields=new FormData(sf);for(const key of Object.keys(scope))scope[key]=fields.get(key);
  if(["expanded_research","neo4j_primary"].includes(scope.snapshot))scope.projection="music_credit";
  get("#scope-label").textContent=snapshotLabels[scope.snapshot];
  get("#policy-label").textContent=scope.policy==="working"?"Working":"Strict";
  get("#projection-label").textContent=projectionNames[scope.projection]||scope.projection;
  get("#scope-control").open=false;
  if(previous!==scope.snapshot && [previous,scope.snapshot].includes("neo4j_primary")){
    lastArtist=scope.snapshot==="neo4j_primary"?neo4jArtist?.id:featured;
    if(location.hash)history.replaceState(null,"","#discover");
  }
  render(true);
};
window.addEventListener("hashchange",()=>render(true));
document.addEventListener("error",event=>{
  if(event.target instanceof HTMLImageElement && event.target.hasAttribute("data-portrait"))event.target.hidden=true;
},true);
document.addEventListener("load",event=>{
  if(event.target instanceof HTMLImageElement && event.target.hasAttribute("data-portrait")){
    if(event.target.previousElementSibling)event.target.previousElementSibling.hidden=true;
  }
},true);
async function initialize(){
  try {
  const result=await api("graph/defaults");
  if(result.expanded_research_enabled){
    sf.elements.snapshot.add(new Option(snapshotLabels.expanded_research,"expanded_research"));
  }
  if(result.snapshot==="neo4j_primary"){
    sf.elements.snapshot.add(new Option(snapshotLabels.neo4j_primary,"neo4j_primary"));
    scope.snapshot=sf.elements.snapshot.value="neo4j_primary";
    get("#scope-label").textContent=snapshotLabels.neo4j_primary;
    const matches=await api("artists",{q:"tlinh",limit:1});
    neo4jArtist=matches[0];
    if(!neo4jArtist){
      const ranking=await api("analytics/rankings",{limit:1});
      if(ranking.artists[0])neo4jArtist={...ranking.artists[0],type:"Artist"};
    }
    lastArtist=neo4jArtist?.id;
  }
  }catch(e){
    if(scope.snapshot==="neo4j_primary"){error(main,e,initialize);return;}
  }
  void scopeOptions();
  render();
}
void initialize();
