import cytoscape from "cytoscape";

"use strict";
const main=document.querySelector("#content"), dlg=document.querySelector("#search-dialog"), search=document.querySelector("#search-field"), sf=document.querySelector("#scope-form");
const featured="itunes:artist:1492872981", scope={snapshot:"knowledge_graph",policy:"working",projection:"music_credit"};
const portraits = {
  [featured]:{
    name:"tlinh",
    image:"https://is1-ssl.mzstatic.com/image/thumb/AMCArtistImages221/v4/2f/f0/aa/2ff0aa86-8ead-18b4-da0c-2affa8492dc4/file_cropped.png/800x800bb.jpg",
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
let neo4jFeatured=[];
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
  const portrait=portraits[node.id]||neo4jFeatured.find(artist=>artist.id===node.id);
  const catalog=!["expanded_research","neo4j_primary"].includes(scope.snapshot)&&(node.itunes_artist_id||(/^itunes:artist:\d+$/.test(node.id)));
  const source=portrait?.image||(catalog?`/api/v1/artists/${enc(node.id)}/portrait?snapshot=${enc(scope.snapshot)}`:null);
  const initials=node.name.split(/\s+/).filter(Boolean).slice(0,2).map(word=>word[0]).join("").toLocaleUpperCase("vi");
  return `<span class="portrait-art"><span class="portrait-fallback" aria-hidden="true">${E(initials)}</span>
    ${source?`<img data-portrait src="${E(source)}" alt="Ảnh nghệ sĩ ${E(node.name)}" referrerpolicy="no-referrer" ${priority?'fetchpriority="high"':'loading="lazy" decoding="async"'}>`:""}</span>`;
}
const fold=s=>s.normalize("NFD").replace(/\p{M}/gu,"").toLowerCase().replaceAll("đ","d").trim();
function overview(){
  main.innerHTML=head("Toàn cảnh nhạc Việt","Mỗi điểm là một nghệ sĩ. Màu sắc phân biệt cộng đồng, điểm càng lớn càng có nhiều đối tác.",E(projectionNames[scope.projection]))+'<section id="world"></section>';
  load(get("#world"),()=>api("explore/network"),(box,data)=>{
    if(!data.edges.length){box.innerHTML=empty("Chưa có liên kết trong phạm vi này. Hãy thử Credit chung · Working.");return;}
    box.innerHTML=`<div class="toolbar"><input type="search" id="pin" placeholder="Tìm trên bản đồ…" aria-label="Tìm trên bản đồ">
      <label>Hiển thị <select id="limit"><option value="0">Tất cả có liên kết</option><option>100</option><option>50</option></select></label>
      <div class="actions">${btn("−","out")}${btn("+","in")}${btn("Vừa khung","fit")}</div></div>
      <div class="workbench"><div><div id="sky"></div><p class="caption" id="tally"></p></div>
      <aside class="inspector" aria-live="polite"></aside></div>`;
    const sky=get("#sky"), side=get(".inspector",box), pin=get("#pin"), limit=get("#limit");
    const nodes=new Map(data.nodes.map(n=>[n.id,{...n,count:0}]));
    for(const e of data.edges){nodes.get(e.source).count++;nodes.get(e.target).count++;}
    const ranked=[...nodes.values()].sort((a,b)=>b.count-a.count);
    const palette=["#dbfa55","#ff986d","#87cdff","#d1afff","#69e6b6","#ff91cb","#ffd269"];
    let cy;
    function list(items,title,weights=null){
      side.innerHTML=`<h2>${title}</h2><ul class="plain-list">${items.slice(0,10).map(n=>`<li><button class="text-button" data-pin="${E(n.id)}">${E(n.name)}</button> · ${weights?fmt(weights.get(n.id),2):n.count}</li>`).join("")||"<li>Không tìm thấy.</li>"}</ul>`;
      side.querySelectorAll("[data-pin]").forEach(b=>b.onclick=()=>focus(nodes.get(b.dataset.pin)));
    }
    function focus(n){
      const node=cy.getElementById(n.id);
      if(!node.length && n.count){limit.value="0";draw();return focus(n);}
      cy.elements().removeClass("dim hot");
      if(node.length){
        cy.elements().difference(node.closedNeighborhood()).addClass("dim");
        node.addClass("hot");cy.zoom(Math.max(cy.zoom(),1.2));cy.center(node);
      }
      const links=data.edges.filter(e=>e.source===n.id||e.target===n.id).sort((a,b)=>b.weight-a.weight);
      list(links.map(e=>nodes.get(e.source===n.id?e.target:e.source)),"Đối tác · trọng số",new Map(links.map(e=>[e.source===n.id?e.target:e.source,e.weight])));
      side.insertAdjacentHTML("afterbegin",`<p class="kicker">${n.count} đối tác</p><h2>${E(n.name)}</h2><div class="actions">${link("Hồ sơ ↗",route("artist",n.id),"primary")}${link("Đồ thị riêng",route("graph",n.id))}</div>`);
    }
    function reset(){
      pin.value="";cy.elements().removeClass("dim hot");cy.fit(undefined,38);list(ranked,"Nhiều đối tác nhất");
    }
    function draw(){
      if(cy){charts=charts.filter(c=>c!==cy);cy.destroy();}
      const selected=ranked.filter(n=>n.count).slice(0,+limit.value||Infinity);
      const ids=new Set(selected.map(n=>n.id)), groups=new Map();
      for(const n of selected){
        if(!groups.has(n.community))groups.set(n.community,[]);
        groups.get(n.community).push(n);
      }
      const elements=[], circles=[];
      [...groups.values()].sort((a,b)=>b.length-a.length).forEach((group,i)=>{
        const r=24*Math.sqrt(group.length)+20;
        let x=0,y=0;
        for(let t=0;circles.some(c=>Math.hypot(c.x-x,c.y-y)<r+c.r);t++){
          x=12*Math.sqrt(t)*Math.cos(t*2.4);y=9*Math.sqrt(t)*Math.sin(t*2.4);
        }
        circles.push({x,y,r});
        group.forEach((n,j)=>{
          const d=23*Math.sqrt(j),a=j*2.4;
          elements.push({data:{...n,color:palette[i%palette.length],size:10+Math.sqrt(n.count)*2.8,label:j===0&&i<12?n.name:""},
            position:{x:x+d*Math.cos(a),y:y+d*Math.sin(a)}});
        });
      });
      const edges=data.edges.filter(e=>ids.has(e.source)&&ids.has(e.target));
      cy=cytoscape({container:sky,elements:[...elements,...edges.map(data=>({data}))],layout:{name:"preset"},maxZoom:5,
        style:[
          {selector:"node",style:{"background-color":"data(color)",width:"data(size)",height:"data(size)",label:"data(label)",color:"#fff","font-size":27,"font-weight":700,"text-outline-color":"#191d23","text-outline-width":4,"text-margin-y":-6}},
          {selector:"edge",style:{width:1.5,"line-color":"#bed0df",opacity:.15}},
          {selector:".dim",style:{opacity:.07}},
          {selector:"node.hot, node:selected",style:{label:"data(name)","border-width":3,"border-color":"white"}},
          {selector:"edge:selected",style:{opacity:1,"line-color":"#fff",width:4}}
        ]});
      charts.push(cy);
      get("#tally").textContent=`${selected.length} / ${nodes.size} nghệ sĩ · ${fmt(edges.length)} liên kết · Chọn điểm để xem đối tác, chọn đường nối để xem tác phẩm.`;
      cy.on("tap","node",e=>focus(nodes.get(e.target.id())));
      cy.on("tap","edge",e=>{
        const edge=e.target.data();
        side.innerHTML=`<h2>${[edge.source,edge.target].map(id=>`<a href="${route("artist",id)}">${E(nodes.get(id).name)}</a>`).join(" × ")}</h2>${productLinks(data,edge)||empty("Chưa có tác phẩm đính kèm.")}`;
      });
      cy.on("tap",e=>{if(e.target===cy)reset();});
      reset();
    }
    limit.onchange=draw;action("fit",reset);
    for(const [name,factor] of [["in",1.4],["out",.7]])action(name,()=>cy.zoom({level:cy.zoom()*factor,renderedPosition:{x:cy.width()/2,y:cy.height()/2}}));
    pin.oninput=()=>pin.value.trim()?list(ranked.filter(n=>[n.name,...n.aliases].some(s=>fold(s).includes(fold(pin.value)))),"Kết quả"):reset();
    pin.onkeydown=e=>{if(e.key==="Enter")get("[data-pin]",side)?.click();};
    draw();
  });
}
function productLinks(data,edge){
  return edge.products.map(id=>`<a class="song-link" href="${route("graph",id)}">${E(data.products[id])} ↗</a>`).join("");
}
function releaseCover(node,album=false){
  const linked=!["expanded_research","neo4j_primary"].includes(scope.snapshot)&&(album?node.itunes_collection_id:node.itunes_track_id);
  const source=`/api/v1/graph/nodes/${enc(node.id)}/artwork?snapshot=${enc(scope.snapshot)}`;
  return `<span class="release-cover" aria-hidden="true"><span class="release-placeholder">♪</span>
    ${linked?`<img src="${E(source)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" data-artwork>`:""}</span>`;
}
function songList(rows,withCovers=false){
  return rows.map(song=>`<a class="song-link${withCovers?" track-link":""}" href="${route("graph",song.id)}">
    ${withCovers?releaseCover(song):""}<span>${E(song.name)}</span>
    <time datetime="${E(song.date)}">${E(song.date.split("-").reverse().join("/"))}</time>
  </a>`).join("");
}
async function quickReply(question,queryScope,signal){
  const q=fold(question).replace(/[?!.]+$/,"").replace(/["“”]/g,"");
  const duo=q.match(/^(.+?) (?:va|voi|&) (.+?) (?:co bai gi chung|co bai nao chung|co nhung bai hat nao chung|tung hop tac chua|hat chung bai gi)$/);
  const recent=q.match(/^(?:bai|bai hat|ca khuc) moi nhat cua (.+?)(?: la (?:gi|bai nao))?$/)||q.match(/^(.+?) co bai gi moi$/);
  const partners=q.match(/^(.+?) (?:da |tung )?(?:hop tac|hat chung|ket hop|lam nhac) (?:voi |cung )?ai$/);
  const bio=q.match(/^(.+?) la ai$/);
  const match=duo||recent||partners||bio;
  if(!match)return;
  if(recent){
    const key=recent[1];
    const candidates=await api("artists",{...queryScope,q:key},null,signal);
    const exact=candidates.filter(n=>fold(n.name)===key);
    const found=exact.length?exact:candidates.filter(n=>n.aliases.some(alias=>fold(alias)===key));
    if(found.length!==1)return;
    const a=found[0];
    const profile=await api("artists/"+enc(a.id),queryScope,null,signal);
    const latest=profile.recent_songs[0];
    const link=`<a href="${route("artist",a.id)}">${E(a.name)}</a>`;
    return {a,html:link+(latest?" · Bài mới nhất có ngày phát hành trong dữ liệu"+songList([latest]):" chưa có bài hát kèm ngày phát hành trong dữ liệu.")};
  }
  const data=await api("explore/network",{...queryScope,projection:"music_credit"},null,signal);
  function resolve(key){
    const exact=data.nodes.filter(n=>fold(n.name)===key);
    const found=exact.length?exact:data.nodes.filter(n=>n.aliases.some(a=>fold(a)===key));
    if(found.length===1)return found[0];
  }
  const a=resolve(match[1]),b=duo&&resolve(match[2]);
  if(!a||(duo&&!b)||(!data.available&&(duo||partners||bio)))return;
  const artistLink=n=>`<a href="${route("artist",n.id)}">${E(n.name)}</a>`;
  const rows=data.edges.filter(e=>e.source===a.id||e.target===a.id).sort((x,y)=>y.weight-x.weight);
  const other=e=>e.source===a.id?e.target:e.source;
  let html;
  if(duo){
    const edge=rows.find(e=>other(e)===b.id);
    html=`${artistLink(a)} và ${artistLink(b)} `+(edge?.products.length?`có ${edge.products.length} tác phẩm chung trong dữ liệu.${productLinks(data,edge)}`:"chưa có tác phẩm chung được ghi nhận trong phạm vi này.");
  }else if(partners){
    html=`${artistLink(a)} có ${rows.length} đối tác trong mạng credit chung.`+rows.slice(0,6).map(e=>{
      const n=data.nodes.find(n=>n.id===other(e));
      return `<div class="pair">${artistLink(n)} · ${e.products.length} tác phẩm${productLinks(data,{products:e.products.slice(0,1)})}</div>`;
    }).join("");
  }else{
    const profile=await api("artists/"+enc(a.id),queryScope,null,signal);
    html=artistLink(a)+` · ${E(roles[profile.artist.primary_role]||"Nghệ sĩ")}<p>${E(profile.artist.profile_facts?.join(" · ")||profile.biography?.text?.slice(0,300)||"")}</p>${profile.counts.Song||0} bài hát · ${rows.length} đối tác. ${external(profile.artist.wiki_revision||profile.biography?.url)}`;
  }
  return {html,a};
}
const sleeveColors=["#b7a1f6","#ffa979","#86d5c0","#ed9eb6"];
const featuredArtists=Object.entries(portraits).map(([id,data],index)=>({...data,id,color:sleeveColors[index]}));
function record(artist,priority=false,href=""){
  const image=mediaImage(artist,priority);
  return href?`<a class="record" href="${href}">${image}</a>`:`<span class="record">${image}</span>`;
}
function renderRankings(target){
  const labels={
    degree:["Nhiều cộng tác","Số nghệ sĩ có kết nối trực tiếp"," đối tác"],
    betweenness:["Cầu nối","Vị trí trên các đường đi ngắn nhất trong mạng",""],
    pagerank:["Trung tâm mạng","Điểm PageRank theo các kết nối trong mạng",""],
  };
  target.innerHTML=`<div class="discovery-head"><h2>BXH cộng tác</h2><a href="#atlas">Atlas mạng ↗</a></div>
    <div class="rank-filters" role="group" aria-label="Chỉ số xếp hạng">${Object.entries(labels).map(([id,[name]])=>`<button type="button" data-metric="${id}" aria-pressed="false">${name}</button>`).join("")}</div>
    <p class="caption rank-description"></p><div class="chart-results"></div>`;
  const result=get(".chart-results",target);
  const filters=[...target.querySelectorAll("[data-metric]")];
  let selected;
  function show(metric){
    selected=metric;
    const [,description,unit]=labels[metric];
    filters.forEach(button=>button.setAttribute("aria-pressed",String(button.dataset.metric===metric)));
    get(".rank-description",target).textContent=description+" · "+projectionNames[scope.projection];
    result.innerHTML="";
    const list=document.createElement("div");
    result.append(list);
    load(list,()=>api("analytics/rankings",{limit:5,metric}),(box,{artists})=>{
      if(selected!==metric)return;
      const ranked=artists.filter(artist=>Number(artist[metric])>0);
      box.innerHTML=ranked.length?`<ol class="chart-list">${ranked.map(artist=>`<li>
        <a href="${route("artist",artist.id)}"><span>${E(artist.name)}</span><small>${fmt(artist[metric],metric==="degree"?0:6)}${unit}</small></a>
      </li>`).join("")}</ol>`:empty("Chưa có thứ hạng cho chỉ số này.");
    });
  }
  filters.forEach(button=>button.onclick=()=>show(button.dataset.metric));
  show("degree");
}
const askLink=question=>"#ask?q="+enc(question);
function renderDiscoverPair(target,network){
  load(target,network,(box,data)=>{
    const artists=new Map(data.nodes.map(node=>[node.id,node]));
    const pairs=data.edges.filter(edge=>edge.products.length>=2&&artists.has(edge.source)&&artists.has(edge.target))
      .sort((a,b)=>b.products.length-a.products.length).slice(0,100);
    if(!pairs.length){box.innerHTML=empty("Chưa đủ dữ liệu để gợi ý cặp cộng tác.");return;}
    let index=Math.floor(Date.now()/86400000)%pairs.length;
    box.innerHTML=`<div class="discovery-head"><h2>Cùng làm nhạc</h2>${pairs.length>1?btn("Cặp khác ↻","next-pair"):""}</div><div class="pair-result" aria-live="polite"></div>`;
    const result=get(".pair-result",box);
    function showPair(){
      const edge=pairs[index];
      const [a,b]=[artists.get(edge.source),artists.get(edge.target)];
      result.innerHTML=`<div class="duet">
        <a href="${route("artist",a.id)}">${mediaImage(a)}<strong>${E(a.name)}</strong></a>
        <span aria-hidden="true">×</span>
        <a href="${route("artist",b.id)}">${mediaImage(b)}<strong>${E(b.name)}</strong></a>
      </div><div class="duet-songs"><p>${fmt(edge.products.length)} tác phẩm chung trong dữ liệu</p>${productLinks(data,{products:edge.products.slice(0,2)})}</div>
      ${link("Hỏi về cặp này",askLink(a.name+" và "+b.name+" có bài gì chung?"))}`;
    }
    action("next-pair",()=>{index=(index+1)%pairs.length;showPair();},box);
    showPair();
  });
}
function discover(){
  const picks=scope.snapshot==="neo4j_primary"?neo4jFeatured:featuredArtists;
  main.innerHTML=`<div class="landing"><section class="hero"><div class="hero-copy">
    <h1>Bản đồ<br>nhạc Việt<span>.</span></h1><p>Tìm bài hát yêu thích và gặp những người đã cùng làm nên nó.</p>
    <div class="actions">${btn("Tìm nghệ sĩ, bài hát","search","primary")}${link("Mở bản đồ","#graph")}</div></div>
    <div class="deck"><div class="press"></div><div class="transport"><div id="track" aria-live="polite"></div><div>${btn("←","prev")}${btn("→","next")}</div></div></div></section>
    <section class="section spotlight"><div class="discovery-head"><h2>Nghệ sĩ tiêu điểm</h2>${btn("Nghệ sĩ ngẫu nhiên ⤨","shuffle")}</div>
      <ul class="sleeves">${picks.map(artist=>`<li><a href="${route("artist",artist.id)}" style="--sleeve:${artist.color}">
        <span class="mini-cover">${mediaImage(artist)}</span><strong>${E(artist.name)}</strong>
      </a></li>`).join("")}</ul><p class="state" id="shuffle-state" hidden></p>
    </section>
    <div class="actions">${link("Khám phá các mùa thi","#competitions")}</div><div class="discover-lower section"><section id="artist-index"></section><section id="duet-index"></section></div></div>`;
  action("search",()=>openSearch());
  let index=0;
  function showPick(step){
    if(!picks.length)return;
    index=(index+step+picks.length)%picks.length;
    const artist=picks[index];
    const linkToArtist=route("artist",artist.id);
    get(".press").innerHTML=record(artist,true,linkToArtist);
    get("#track").innerHTML=`<small>Tiêu điểm · ${index+1} / ${picks.length}</small><a href="${linkToArtist}">${E(artist.name)} ↗</a>`;
    get(".deck").style.backgroundColor=artist.color;
  }
  showPick(0);
  get('[data-do="prev"]').setAttribute("aria-label","Nghệ sĩ trước");
  get('[data-do="next"]').setAttribute("aria-label","Nghệ sĩ tiếp theo");
  action("prev",()=>showPick(-1));action("next",()=>showPick(1));
  let network;
  function getNetwork(){
    network??=api("explore/network",{projection:"music_credit"}).catch(error=>{
      network=null;
      throw error;
    });
    return network;
  }
  action("shuffle",async e=>{
    const button=e.currentTarget, state=get("#shuffle-state");
    button.disabled=true;
    state.hidden=true;
    try{
      const {nodes}=await getNetwork();
      if(!nodes.length)throw new Error("Chưa có nghệ sĩ để khám phá.");
      if(button.isConnected)location.hash=route("artist",nodes[Math.floor(Math.random()*nodes.length)].id);
    }catch{
      state.hidden=false;
      state.textContent="Chưa tải được danh sách nghệ sĩ. Thử lại sau.";
    }finally{
      button.disabled=false;
    }
  });
  renderRankings(get("#artist-index"));
  renderDiscoverPair(get("#duet-index"),getNetwork);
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
function albumShelf(profile){
  const albums=profile.groups?.Album||[];
  if(!albums.length)return "";
  const cards=items=>`<ul class="album-grid">${items.map(({node})=>`<li>
    <a class="album-tile" href="${route("graph",node.id)}">
      ${releaseCover(node,true)}
      <span class="album-caption"><strong>${E(node.name)}</strong>${node.album_type==="ep"&&!/\bEP$/i.test(node.name)?"<small>EP</small>":""}</span>
    </a></li>`).join("")}</ul>`;
  return `<section class="section album-shelf">
    <div class="section-head"><h2>Album và EP</h2><span>${fmt(profile.counts.Album)} ấn phẩm</span></div>
    ${cards(albums.slice(0,4))}
    ${albums.length>4?`<details class="graph-access"><summary>Xem thêm album và EP</summary>${cards(albums.slice(4))}</details>`:""}
    ${profile.counts.Album>albums.length?link("Xem các quan hệ trong đồ thị",route("graph",profile.artist.id)):""}
  </section>`;
}
function artistGroup(profile,type,title){
  const entries=profile.groups?.[type]||[], count=profile.counts?.[type]||0;
  if(!entries.length)return "";
  const item=({node,relations:links})=>`<li>
    ${type==="Song"?`<a class="track-link" href="${route("graph",node.id)}">${releaseCover(node)}<span>${E(node.name)}</span></a>`:
      `<a href="${route("graph",node.id)}">${E(node.name)}</a>`}
    <span class="profile-relation">${[...new Set(links.map(edge=>rel(edge.relation)))].join(" · ")}</span></li>`;
  return `<section class="editorial"><h2>${title} <small>${fmt(count)}</small></h2>
    <ul class="plain-list profile-items${type==="Song"?" track-items":""}">${entries.slice(0,5).map(item).join("")}</ul>
    ${entries.length>5?`<details class="graph-access"><summary>Xem thêm trong hồ sơ</summary>
    <ul class="plain-list profile-items${type==="Song"?" track-items":""}">${entries.slice(5).map(item).join("")}</ul></details>`:""}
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
    const sleeve=featuredArtists.find(item=>item.id===id)?.color||sleeveColors[[...id].reduce((sum,c)=>sum+c.codePointAt(0),0)%sleeveColors.length];
    target.innerHTML=`<div class="profile-back"><a href="#discover">← Khám phá</a></div>
      <section class="profile-lead"><figure class="profile-sleeve deck" style="background-color:${sleeve}"><div class="press">${record(artist,true)}</div>
      ${appleID?`<figcaption><a href="https://music.apple.com/us/artist/${E(appleID)}" target="_blank" rel="noreferrer">Hồ sơ Apple Music ↗</a></figcaption>`:""}</figure>
      <div class="profile-copy"><p class="kicker">Hồ sơ nghệ sĩ</p><h1>${E(artist.name)}</h1>
      ${role?`<p class="profile-roles">${E(role)}</p>`:""}
      ${aliases.length?`<p class="profile-aliases">Còn được biết đến với tên ${aliases.map(E).join(" · ")}</p>`:""}
      ${artist.profile_facts?.length?`<p>${artist.profile_facts.map(E).join("<br>")}<br>${external(artist.wiki_revision)} · CC BY-SA</p>`:profile.biography?.text?`<p>${E(profile.biography.text.slice(0,260))} ${external(profile.biography.url)}</p>`:""}
      ${highlights.length?`<dl class="profile-counts">${highlights.map(([type,label])=>`<div><dt>${label}</dt><dd>${fmt(profile.counts[type])}</dd></div>`).join("")}</dl>`:""}
      <div class="actions">${link("Mở bản đồ quan hệ",route("graph",id),"primary")}${link("Hỏi về nghệ sĩ",route("ask",id))}</div></div></section>
      ${artist.contest_details?.length?`<section class="section"><div class="section-head"><h2>Hành trình thi đấu</h2></div>
        ${artist.contest_details.map(item=>`<article class="editorial"><h3>${E(item.season)}</h3>
        <ul>${item.details.map(detail=>`<li>${E(detail)}</li>`).join("")}</ul>${external(item.url)}</article>`).join("")}</section>`:""}
      ${albumShelf(profile)}
      ${profile.recent_songs?.length?`<section class="section latest"><div class="section-head"><h2>Mới phát hành</h2><span>Theo ngày phát hành trong dữ liệu</span></div><div>${songList(profile.recent_songs,true)}</div></section>`:""}
      <div class="secondary-grid profile-library">
        ${artistGroup(profile,"Song","Bài hát")}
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
function competitionsView(){
  main.innerHTML=head("Cuộc thi âm nhạc","Chọn một mùa để xem thí sinh và hồ sơ nghệ sĩ.")+'<section class="season-index"></section>';
  load(get(".season-index"),()=>api("competitions"),(box,seasons)=>{
    box.innerHTML=seasons.map(s=>`<a class="song-link" href="${route("graph",s.id)}"><strong>${E(s.name)}</strong><span>${fmt(s.count)} thí sinh</span></a>`).join("")||empty("Chưa có mùa thi.");
  });
}
function graphView(id){
  main.innerHTML=head("Đồ thị chi tiết","Lần theo từng quan hệ và mở bằng chứng ngay tại cạnh.",`<a href="#graph">← Toàn cảnh</a>`)+`<div class="toolbar"><label>Hiển thị <select id="layer"><option value="kg">Đồ thị tri thức</option><option value="net">Mạng chiếu đang chọn</option></select></label>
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
      }else{
        graph=data;show();
        const center=data.nodes.find(n=>n.id===key);
        if(center){
          get(".page-title",main).textContent=center.name;
          if(center.type==="Competition"){
            let roster=get("#contestants");
            if(!roster){main.insertAdjacentHTML("beforeend",'<section class="section" id="contestants"></section>');roster=get("#contestants");}
            load(roster,()=>api("competitions/"+enc(key)+"/contestants"),(box,rows)=>{
              box.innerHTML=`<div class="section-head"><h2>Thí sinh</h2><span>${fmt(rows.length)} hồ sơ</span></div><ul class="contestant-list">${rows.map(n=>`<li><a href="${route("artist",n.id)}">${E(n.name)}</a></li>`).join("")}</ul>`;
            });
          }
          if(center.type==="Artist")side.insertAdjacentHTML("afterbegin",link("Mở hồ sơ ↗",route("artist",key),"primary"));
        }
      }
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
const conversations=new Map();
let refreshChat=()=>{};
const chatAvatar='<span class="chat-avatar" aria-hidden="true"></span>';

function askView(id,draft){
  const queryScope={...scope};
  const key=JSON.stringify(queryScope);
  const turns=conversations.get(key)||[];
  conversations.set(key,turns);
  main.innerHTML=`<div class="chat-layout">
    <section class="chat-shell" aria-labelledby="chat-title">
      <header class="chat-header">${chatAvatar}<div><h1 id="chat-title">Hỏi đồ thị</h1><p>Trợ lý khám phá nhạc Việt</p></div>${btn("Đoạn chat mới","clear")}</header>
      <div class="chat-log" role="log" aria-label="Tin nhắn" aria-relevant="additions text"></div>
      <div class="chat-bottom">
        <div class="chat-prompts" role="group" aria-label="Câu hỏi gợi ý"></div>
        <form class="chat-composer">
          <textarea id="question" aria-label="Tin nhắn" rows="1" minlength="3" maxlength="350" required placeholder="Nhắn cho Hỏi đồ thị…"></textarea>
          <button class="button primary" type="submit">Gửi <span aria-hidden="true">↑</span></button>
        </form>
      </div>
    </section>
    <aside class="chat-proof" hidden aria-labelledby="proof-title">
      <header><h2 id="proof-title">Căn cứ trả lời</h2>${btn("Đóng","close-proof")}</header>
      <div class="proof-content"></div>
    </aside>
  </div>`;
  const log=get(".chat-log"), input=get("#question"), form=input.form, send=get("[type=submit]",form);
  const layout=get(".chat-layout"), proof=get(".chat-proof"), detail=get(".proof-content",proof);
  let chart=null,lastProofButton=null, artistName="tlinh";
  input.value=(draft||"").slice(0,350);

  function closeProof(restoreFocus=false){
    proof.hidden=true;
    layout.classList.remove("with-proof");
    chart?.destroy();
    charts=charts.filter(item=>item!==chart);
    chart=null;
    if(restoreFocus)lastProofButton?.focus();
  }
  action("close-proof",()=>closeProof(true));

  function showProof(turn,trigger){
    closeProof();
    lastProofButton=trigger;
    proof.hidden=false;
    layout.classList.add("with-proof");
    const {quick,result}=turn;
    detail.innerHTML=`<p class="proof-question">${E(turn.question)}</p>`;
    if(quick){
      detail.insertAdjacentHTML("beforeend",`<p>Từ dữ liệu đồ thị và hồ sơ nghệ sĩ.</p><div class="actions">
        ${link("Hồ sơ "+E(quick.a.name),route("artist",quick.a.id))}${link("Xem quan hệ",route("graph",quick.a.id),"primary")}
      </div>`);
    }else{
      const sources=[...new Set(result.sources.map(source=>external(source.url||source.source_url)||E(source.artifact)).filter(Boolean))];
      detail.insertAdjacentHTML("beforeend",sources.length?`<ul class="plain-list">${sources.map(source=>`<li>${source}</li>`).join("")}</ul>`:empty("Phản hồi này chưa đính kèm nguồn."));
      if(result.graph?.nodes?.length){
        const names=new Map(result.graph.nodes.map(node=>[node.id,node.name]));
        detail.insertAdjacentHTML("beforeend",`<div class="path-list">${result.paths.map((path,i)=>`<button class="button quiet" type="button" data-path="${i}" aria-pressed="false">${path.entity_ids.map(id=>E(names.get(id)||id)).join(" → ")}</button>`).join("")}</div><div class="graph-frame small"></div><div class="map-list"></div><div class="proof-edge"></div>`);
        const select=(kind,id)=>inspect(get(".proof-edge",detail),kind,id);
        chart=renderMap(get(".graph-frame",detail),get(".map-list",detail),result.graph,null,select);
        detail.querySelectorAll("[data-path]").forEach(button=>button.onclick=()=>{
          const path=result.paths[Number(button.dataset.path)];
          detail.querySelectorAll("[data-path]").forEach(item=>item.setAttribute("aria-pressed",String(item===button)));
          chart?.elements().removeClass("path");
          for(const id of [...path.entity_ids,...path.relationship_ids])chart?.getElementById(id).addClass("path");
          if(path.relationship_ids.length)select("edge",path.relationship_ids[0]);
        });
      }
    }
    get("[data-do=close-proof]",proof).focus();
  }

  function prompts(){
    const box=get(".chat-prompts",layout);
    const latestArtist=turns.findLast(turn=>turn.quick)?.quick.a.name||artistName;
    const options=[
      [latestArtist+" hợp tác với ai?",latestArtist+" hợp tác với ai?"],
      ["Bài mới của "+latestArtist,"Bài mới nhất của "+latestArtist+"?"],
      ["Bài chung của MCK và tlinh","MCK và tlinh có bài gì chung?"],
      ["Tìm đường kết nối",'Tìm đường đi giữa "RPT MCK" và "tlinh" trong đồ thị âm nhạc.'],
    ];
    box.innerHTML=options.map(([label],i)=>btn(E(label),"prompt"+i)).join("");
    options.forEach(([,question],i)=>action("prompt"+i,()=>{
      input.value=question;
      form.requestSubmit();
    },box));
    box.querySelectorAll("button").forEach(button=>button.disabled=send.disabled);
  }

  function update(){
    if(!layout.isConnected)return;
    send.disabled=turns.some(turn=>turn.pending);
    const intro=`<div class="chat-intro">${chatAvatar}<h2>Bạn muốn tìm ai?</h2><p>Hỏi về bài mới, người từng cộng tác hoặc cách hai nghệ sĩ kết nối với nhau.</p></div>`;
    log.innerHTML=turns.length?turns.map((turn,i)=>{
      const {question,pending,failed,quick,result}=turn;
      const body=pending?'<p role="status" class="chat-typing"><i></i><i></i><i></i><span>Đang tra đồ thị…</span></p>':
        failed?`<p>Chưa tải được câu trả lời. Bạn có thể thử lại.</p>${btn("Thử lại","retry"+i)}`:
        quick?quick.html:result.abstained?`<p>Chưa tìm được đủ dữ liệu. ${E(result.abstention_reason||"Bạn thử nêu tên nghệ sĩ hoặc bài hát cụ thể hơn nhé.")}</p>`:
        `<p class="chat-answer-text">${E(result.answer)}</p>`;
      let source="Đồ thị";
      if(result?.execution_mode==="slm_verified_verbalization"){
        source="Đồ thị · "+(result.llm_provider==="9Router"
          ? (/(?:^|\/)gpt-6-luna$/i.test(result.router_model||"")?"GPT-6 Luna":"9Router")
          : "Mô hình cục bộ");
      }
      return `<div class="chat-question"><span>Bạn</span><div class="bubble mine">${E(question)}</div></div>
        <div class="chat-reply">${chatAvatar}<div><span>Hỏi đồ thị</span><div class="bubble">${body}</div>
        ${quick||(result&&!result.abstained)?`<div class="chat-citation"><small>${source}</small>${btn("Xem căn cứ","proof"+i)}</div>`:""}</div></div>`;
    }).join(""):intro;
    turns.forEach((turn,i)=>{
      action("proof"+i,e=>showProof(turn,e.currentTarget),log);
      action("retry"+i,()=>{if(!send.disabled)void reply(turn);},log);
    });
    prompts();
    log.scrollTop=log.scrollHeight;
  }
  refreshChat=state=>{if(state===turns)update();};

  async function reply(turn){
    turn.pending=true;
    turn.failed=false;
    const controller=new AbortController();
    turn.controller=controller;
    refreshChat(turns);
    try{
      turn.quick=await quickReply(turn.question,queryScope,controller.signal).catch(()=>null);
      if(!turn.quick&&!controller.signal.aborted){
        turn.result=await api("chat/query",queryScope,{...queryScope,question:turn.question,max_hops:4},controller.signal);
      }
    }catch{
      turn.failed=true;
    }finally{
      turn.pending=false;
      delete turn.controller;
      if(!controller.signal.aborted)refreshChat(turns);
    }
  }

  action("clear",()=>{
    closeProof();
    turns.forEach(turn=>turn.controller?.abort());
    turns.length=0;
    input.value="";
    update();
    input.focus();
  });
  input.onkeydown=event=>{
    if(event.key==="Enter"&&!event.shiftKey&&!event.isComposing){
      event.preventDefault();
      if(!send.disabled)form.requestSubmit();
    }
  };
  form.onsubmit=event=>{
    event.preventDefault();
    const question=input.value.trim();
    if(question.length<3||send.disabled)return;
    const turn={question};
    turns.push(turn);
    input.value="";
    void reply(turn);
    input.focus();
  };
  if(id)api("graph/nodes/"+enc(id),queryScope).then(({node})=>{
    if(!layout.isConnected)return;
    artistName=node.name;
    if(!input.value&&!turns.length)input.value=artistName+" hợp tác với ai?";
    prompts();
  }).catch(()=>{});
  update();
}

function render(focus=false){
  refreshChat=()=>{};
  charts.forEach(c=>{if(!c.destroyed())c.destroy();});charts=[];
  const [path,query]=location.hash.slice(1).split("?");
  const draft=new URLSearchParams(query).get("q");
  let [view,id]=path.split("/");
  if(!["discover","artist","graph","atlas","ask","competitions"].includes(view))view="discover";
  try{id=id?decodeURIComponent(id):undefined;}catch{id=undefined;}
  if(view==="artist" && id)lastArtist=id;
  document.querySelectorAll("[data-tab]").forEach(a=>{
    if(a.dataset.tab===view)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current");
    if(a.dataset.tab==="artist")a.href=route(a.dataset.tab,lastArtist);
  });
  ({discover,competitions:competitionsView,artist:artistView,graph:id?graphView:overview,atlas:atlasView,ask:askView})[view](view==="ask"?id:(id||lastArtist),draft);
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
sf.onsubmit=async e=>{
  e.preventDefault();
  const previous=scope.snapshot;
  const fields=new FormData(sf);
  if(fields.get("snapshot")==="neo4j_primary"){
    const apply=sf.querySelector("button[type=submit]");
    apply.disabled=true;
    try{await loadNeo4jFeatured();}
    catch(cause){sf.elements.snapshot.value=previous;error(main,cause,initialize);return;}
    finally{apply.disabled=false;}
  }
  for(const key of Object.keys(scope))scope[key]=fields.get(key);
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
  if(event.target instanceof HTMLImageElement && event.target.matches("[data-portrait],[data-artwork]"))event.target.hidden=true;
},true);
document.addEventListener("load",event=>{
  if(event.target instanceof HTMLImageElement && event.target.hasAttribute("data-portrait")){
    if(event.target.previousElementSibling)event.target.previousElementSibling.hidden=true;
  }
},true);
async function loadNeo4jFeatured(){
    if(neo4jFeatured.length)return;
    const matches=await Promise.all(featuredArtists.map(async artist=>{
      const rows=await api("artists",{snapshot:"neo4j_primary",q:artist.name,limit:4});
      const match=rows.find(item=>fold(item.name)===fold(artist.name));
      return match?{...artist,...match}:null;
    }));
    neo4jFeatured=matches.filter(Boolean);
    neo4jArtist=neo4jFeatured[0];
    if(!neo4jArtist){
      const ranking=await api("analytics/rankings",{snapshot:"neo4j_primary",projection:"music_credit",limit:1});
      if(ranking.artists[0]){
        neo4jArtist={...ranking.artists[0],type:"Artist",color:sleeveColors[0]};
        neo4jFeatured=[neo4jArtist];
      }
    }
}
async function initialize(){
  try {
    const result=await api("graph/defaults");
    for(const [name, enabled] of [["expanded_research",result.expanded_research_enabled],["neo4j_primary",result.neo4j_primary_enabled]]){
      if(enabled&&!sf.elements.snapshot.querySelector(`[value="${name}"]`)){
        sf.elements.snapshot.add(new Option(snapshotLabels[name],name));
      }
    }
    const versions=sf.elements.snapshot;
    if(result.g0_label){
      snapshotLabels.G0=result.g0_label;
      versions.querySelector('[value="G0"]').textContent=result.g0_label;
    }
    versions.querySelector('[value="knowledge_graph"]').disabled=result.official_available===false&&result.snapshot!=="knowledge_graph";
    scope.snapshot=versions.value=result.snapshot;
    get("#scope-label").textContent=snapshotLabels[scope.snapshot];
    if(scope.snapshot==="neo4j_primary"){
      await loadNeo4jFeatured();
      lastArtist=neo4jArtist?.id;
    }
  }catch(e){
    error(main,e,initialize);return;
  }
  void scopeOptions();
  render();
}
void initialize();
