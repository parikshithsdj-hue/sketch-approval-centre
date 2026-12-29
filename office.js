'use strict';
const el=id=>document.getElementById(id);
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const opts=values=>values.map(v=>'<option>'+esc(v)+'</option>').join('');
let state,selected=location.hash.slice(1),revision=null,batch='',sending=false,view='All';
const PER=9,BADGE={'Pending review':'pending','Approved':'approved','Needs revision':'revision','Rejected':'rejected'},drafts={};let layout=localStorage.getItem('layout')||'grid',page=0;
const TABS=[['All','All sketches'],['Pending review','Pending review'],['Approved','Approved'],['Needs revision','Needs revision'],['Rejected','Rejected']];
const STATS=[['Pending review','pending','<circle cx="10" cy="10" r="7"/><path d="M10 6v4l2.5 2"/>'],['Approved','approved','<path d="M3 10.5l3 3 6-6.5M9 13.5l7-7.5"/>'],['Needs revision','revision','<path d="M4 5v4h4"/><path d="M4.6 9A6 6 0 1 1 6 14.2"/>'],['Rejected','rejected','<circle cx="10" cy="10" r="7"/><path d="M7.5 7.5l5 5M12.5 7.5l-5 5"/>']];
const FILE_ICON='<svg viewBox="0 0 18 18" aria-hidden="true"><path d="M4 1.8h6.5L14 5.3v10.9H4z"/><path d="M10.3 1.8v3.6H14"/><circle cx="7.4" cy="8.6" r="1.1"/><path d="M5.2 13.6l2.6-2.6 1.6 1.5 1.5-1.3 2 2.4"/></svg>';
const grams=v=>String(+v);
// Jewellery type and weight range, e.g. "Rings · 4–6.5 g".
const weight=r=>{const lo=r.weight_min,hi=r.weight_max;return lo!=null&&hi!=null?(lo===hi?grams(lo):grams(lo)+'–'+grams(hi))+' g':lo!=null?'from '+grams(lo)+' g':hi!=null?'up to '+grams(hi)+' g':''};
// Product name · ring type · weight, e.g. "Lotus halo · Solitaire · 4–6.5 g"; the project is shown on its own line.
function spec(r){return [r.product_name,r.product,weight(r)].filter(Boolean).join(' · ')}
const project=r=>r.project?'Project: '+r.project:'';
// Every design carries its own details; these build, read and check one design's boxes.
const SPEC=[['project','Project name','text','maxlength="120" placeholder="For example Bridal 2027"'],['product_name','Product name','text','maxlength="120" placeholder="For example Lotus halo ring"'],['product','Ring type','text','list="products" maxlength="60" placeholder="For example Solitaire or Band"'],['weight_min','Weight from (g)','number','min="0.01" step="0.01" inputmode="decimal"'],['weight_max','to (g)','number','min="0.01" step="0.01" inputmode="decimal"']];
function specInputs(r,req){return '<div class="specrow">'+SPEC.map(([k,t,type,extra])=>'<label class="s-'+k+'">'+t+(req?' *':'')+'<input data-k="'+k+'" type="'+type+'" '+extra+' value="'+esc(r?.[k]??'')+'"'+(req?' required':'')+'></label>').join('')+'</div>'}
const readSpec=box=>Object.fromEntries(SPEC.map(([k])=>[k,box.querySelector('[data-k="'+k+'"]').value.trim()]));
function specProblem(f){const need=[['project','Enter the project name.'],['product_name','Enter the product name.'],['product','Enter the ring type, for example Solitaire.']].find(([k])=>!f[k]);if(need)return need;
 if(!f.weight_min||!f.weight_max)return [!f.weight_min?'weight_min':'weight_max','Enter the weight range in grams, from and to. For one exact weight, enter the same number twice.'];
 return +f.weight_min>+f.weight_max?['weight_max','The weight "from" must not be more than the weight "to".']:null}
function specMissing(boxes,names){for(const [n,box] of boxes.entries()){const bad=specProblem(readSpec(box));if(bad){message(names[n]+': '+bad[1]);box.querySelector('[data-k="'+bad[0]+'"]').focus();return true}}return false}
// Clear view of a pencil sketch: trims the empty paper around it and firms up the lines, in the browser only. The saved
// file is never changed ("Open original" shows it). Colour pictures and photos are left as they are.
const clearViews=new Map();
function clearView(img){const W=img.naturalWidth,H=img.naturalHeight,fit=Math.min(1,2000/Math.max(W,H)),w=Math.round(W*fit),h=Math.round(H*fit);
 const cv=document.createElement('canvas');cv.width=w;cv.height=h;const cx=cv.getContext('2d',{willReadFrequently:true});cx.fillStyle='#fff';cx.fillRect(0,0,w,h);cx.imageSmoothingQuality='high';cx.drawImage(img,0,0,w,h);
 let d=cx.getImageData(0,0,w,h).data,edge=0,white=0,colour=0,n=0;
 for(let x=0;x<w;x+=3)for(const y of [0,h-1]){edge++;if(d[(y*w+x)*4]>238)white++}
 for(let y=0;y<h;y+=3)for(const x of [0,w-1]){edge++;if(d[(y*w+x)*4]>238)white++}
 for(let i=0;i<d.length;i+=52){n++;if(Math.max(d[i],d[i+1],d[i+2])-Math.min(d[i],d[i+1],d[i+2])>24)colour++}
 if(white<edge*.9||colour>n*.01)return null;
 // Find the drawing and its writing in small squares; lone specks of dust do not count.
 const q=Math.max(6,Math.round(Math.max(w,h)/100)),bw=Math.ceil(w/q),bh=Math.ceil(h/q),ink=new Uint16Array(bw*bh);
 for(let y=0;y<h;y++)for(let x=0;x<w;x++)if(d[(y*w+x)*4]<215)ink[(y/q|0)*bw+(x/q|0)]++;
 const seen=new Uint8Array(bw*bh);let x0=bw,y0=bh,x1=-1,y1=-1;
 for(let s=0;s<ink.length;s++){if(seen[s]||!ink[s])continue;const part=[s];seen[s]=1;let sum=0;
  for(let k=0;k<part.length;k++){const b=part[k],bx=b%bw,by=b/bw|0;sum+=ink[b];
   for(let j=-1;j<2;j++)for(let i=-1;i<2;i++){const nx=bx+i,ny=by+j,m=ny*bw+nx;if(nx>=0&&ny>=0&&nx<bw&&ny<bh&&!seen[m]&&ink[m]){seen[m]=1;part.push(m)}}}
  if(part.length<3&&sum<q*q*.4)continue;
  for(const b of part){const bx=b%bw,by=b/bw|0;x0=Math.min(x0,bx);x1=Math.max(x1,bx);y0=Math.min(y0,by);y1=Math.max(y1,by)}}
 if(x1<0)return null;
 const m=Math.max(w,h)*.02;x0=Math.max(0,x0*q-m);y0=Math.max(0,y0*q-m);x1=Math.min(w,(x1+1)*q+m);y1=Math.min(h,(y1+1)*q+m);
 // Draw that part larger and sharpen it: each dot moves away from the average of its surroundings.
 const up=Math.max(1,1400/Math.max(x1-x0,y1-y0)),cw=Math.round((x1-x0)*up),ch=Math.round((y1-y0)*up),out=document.createElement('canvas');out.width=cw;out.height=ch;
 const ox=out.getContext('2d',{willReadFrequently:true});ox.fillStyle='#fff';ox.fillRect(0,0,cw,ch);ox.imageSmoothingQuality='high';ox.drawImage(img,x0/fit,y0/fit,(x1-x0)/fit,(y1-y0)/fit,0,0,cw,ch);
 const pic=ox.getImageData(0,0,cw,ch);d=pic.data;const g=new Float32Array(cw*ch);for(let i=0;i<g.length;i++)g[i]=d[i*4]*.3+d[i*4+1]*.6+d[i*4+2]*.1;
 const soft=blur(blur(g,cw,ch,SHARP.r),cw,ch,SHARP.r),table=Uint8ClampedArray.from({length:256},(_,v)=>255*Math.pow(v/255,SHARP.dark));
 for(let i=0;i<g.length;i++){const v=table[Math.max(0,Math.min(255,Math.round(g[i]+SHARP.amount*(g[i]-soft[i]))))];d[i*4]=d[i*4+1]=d[i*4+2]=v;d[i*4+3]=255}
 ox.putImageData(pic,0,0);return out}
const SHARP={r:3,amount:.8,dark:1.08};
function blur(a,w,h,r){const t=new Float32Array(a.length),o=new Float32Array(a.length),n=2*r+1,c=(v,m)=>v<0?0:v>m?m:v;
 for(let y=0;y<h;y++){let s=0;const b=y*w;for(let k=-r;k<=r;k++)s+=a[b+c(k,w-1)];for(let x=0;x<w;x++){t[b+x]=s/n;s+=a[b+c(x+r+1,w-1)]-a[b+c(x-r,w-1)]}}
 for(let x=0;x<w;x++){let s=0;for(let k=-r;k<=r;k++)s+=t[c(k,h-1)*w+x];for(let y=0;y<h;y++){o[y*w+x]=s/n;s+=t[c(y+r+1,h-1)*w+x]-t[c(y-r,h-1)*w+x]}}return o}
const sketch=(file,alt,extra='')=>'<img '+extra+' alt="'+esc(alt)+'" data-sketch="'+file+'" src="'+(clearViews.get(file)||file)+'">';
function clarify(box){box.querySelectorAll('img[data-sketch]').forEach(img=>{const file=img.dataset.sketch;if(clearViews.has(file))return;img.classList.add('waiting');
 const show=()=>img.classList.remove('waiting'),work=()=>setTimeout(()=>{try{const cv=clearView(img);if(!cv){clearViews.set(file,file);show();return}cv.toBlob(b=>{if(b){const url=URL.createObjectURL(b);clearViews.set(file,url);img.onload=show;img.src=url}else show()})}catch(e){show()}});
 img.onerror=show;if(img.complete&&img.naturalWidth)work();else img.addEventListener('load',work,{once:true})})}
// Full-screen view with zoom: buttons, mouse wheel, double-click, and drag to move around.
let zoomAt=1;
function openZoom(file,name){const box=el('zoom'),img=el('zoomimg');el('zoomname').textContent=name;img.alt=name;img.src=clearViews.get(file)||file;box.showModal();const start=()=>setZoom(1);if(img.complete&&img.naturalWidth)start();else img.onload=start}
function setZoom(z,cx,cy){const st=el('zoomstage'),img=el('zoomimg'),fit=Math.min((st.clientWidth-32)/img.naturalWidth,(st.clientHeight-32)/img.naturalHeight),old=img.getBoundingClientRect(),view=st.getBoundingClientRect();
 cx=cx??view.left+view.width/2;cy=cy??view.top+view.height/2;const fx=old.width?(cx-old.left)/old.width:.5,fy=old.height?(cy-old.top)/old.height:.5;
 zoomAt=Math.min(8,Math.max(1,z));img.style.width=img.naturalWidth*fit*zoomAt+'px';img.style.height=img.naturalHeight*fit*zoomAt+'px';
 const now=img.getBoundingClientRect();st.scrollLeft+=now.left+fx*now.width-cx;st.scrollTop+=now.top+fy*now.height-cy;
 el('zoomlevel').textContent=Math.round(zoomAt*100)+'%';el('zoomout').disabled=zoomAt<=1;el('zoomin').disabled=zoomAt>=8}
el('zoomin').onclick=()=>setZoom(zoomAt*1.5);el('zoomout').onclick=()=>setZoom(zoomAt/1.5);el('zoomfit').onclick=()=>setZoom(1);el('zoomclose').onclick=()=>el('zoom').close();
el('zoomstage').addEventListener('wheel',e=>{e.preventDefault();setZoom(zoomAt*Math.exp(-e.deltaY*(e.ctrlKey?.01:.002)),e.clientX,e.clientY)},{passive:false});
el('zoomstage').ondblclick=e=>setZoom(zoomAt>1.01?1:3,e.clientX,e.clientY);
{let from=null;const st=el('zoomstage');st.onpointerdown=e=>{if(e.pointerType!=='mouse'||e.button)return;from=[e.clientX+st.scrollLeft,e.clientY+st.scrollTop];st.setPointerCapture(e.pointerId)};
 st.onpointermove=e=>{if(from){st.scrollLeft=from[0]-e.clientX;st.scrollTop=from[1]-e.clientY}};st.onpointerup=st.onpointercancel=()=>from=null}
const updated=r=>[r.at,...r.history.map(h=>h.at)].map(t=>new Date(t)).reduce((a,b)=>b>a?b:a);
async function api(path,payload){let r;try{r=await fetch(path,payload?{method:'POST',headers:{'Content-Type':'application/json','X-Office-Request':'1'},body:JSON.stringify(payload)}:{})}catch(e){throw Error('The register is not running, so nothing was saved. Start it with the launcher, keep that window open, then try again.')}const data=await r.json();if(!r.ok){if(r.status===401){el('login').hidden=false;el('app').hidden=el('logout').hidden=el('changepw').hidden=el('pwform').hidden=true}if(r.status===428)askPassword(true);throw Error(data.error)}return data}
el('logo').onerror=()=>el('logo').remove();if(el('logo').complete&&!el('logo').naturalWidth)el('logo').remove();
function showPasswords(on){el('pwshow').checked=on;for(const id of ['pwcurrent','pwnew','pwagain'])el(id).type=on?'text':'password'}
function askPassword(first){el('pwform').reset();showPasswords(false);el('pwform').hidden=false;el('login').hidden=el('app').hidden=el('changepw').hidden=true;el('logout').hidden=false;el('pwcancel').hidden=first;
 el('pwnote').textContent=first?'This is your first sign-in. Choose a password only you know.':'Your other devices will be signed out.';el('pwcurrent').focus()}
function message(s){el('message').textContent=s}
async function refresh(initial=false){try{state=await api('/records');el('app').hidden=el('logout').hidden=el('changepw').hidden=false;el('pwform').hidden=true;el('login').hidden=true;el('identity').textContent=state.email+' · '+state.role;el('pwhint').hidden=!state.office_password;el('add').hidden=state.role==='overview';const names=[...new Set([...state.collections,...state.rows.map(x=>x.collection)])],old=el('collection').value;el('collections').innerHTML=opts(names);el('products').innerHTML=opts([...new Set([...state.rows.map(x=>x.product).filter(Boolean),...(state.products||[])])]);el('collection').innerHTML=opts(['All collections',...names]);el('collection').value=names.includes(old)?old:'All collections';if(initial&&!selected){if(state.role==='designer'&&state.rows.some(x=>x.status==='Needs revision'))view='Needs revision';if(state.role==='reviewer'&&state.rows.some(x=>x.status==='Pending review'))view='Pending review'}render()}catch(e){if(!initial||el('login').hidden)message(e.message)}}
const CHOICES=[['Approved','approve','Approved','<path d="M4 10.5l4 4 8-9"/>'],['Needs revision','revise','Needs revision','<path d="M4 5v4h4"/><path d="M4.6 9A6 6 0 1 1 6 14.2"/>'],['Rejected','reject','Rejected','<path d="M5 5l10 10M15 5L5 15"/>']];
// Who approves this revision now: each reviewer's latest decision counts (history is newest first).
function approvers(row){const last=new Map();row.history.forEach(h=>{if(h.rev===row.rev&&!last.has(h.actor))last.set(h.actor,h.verdict)});return [...last].filter(([,v])=>v==='Approved').map(([a])=>a)}
// The decisions this person can make now. A decision can be changed, except an approval by another reviewer.
function choices(row){if(state.role!=='reviewer')return [];const by=approvers(row);
 if(by.some(a=>a!==state.email))return by.includes(state.email)?[]:CHOICES.filter(c=>c[0]==='Approved');
 return CHOICES.filter(c=>c[0]!==row.status)}
// All three buttons, always: the current decision is marked, and only the ones this person can use now are live.
function choiceButtons(row,label){const open=choices(row);return CHOICES.map(([v,k,t,p])=>{const live=open.some(c=>c[0]===v),now=row.status===v;return '<button class="'+k+(now?' current':'')+'"'+(live?' data-result="'+v+'"':' disabled')+(now?' aria-current="true"':'')+' title="'+(now?'Current decision: ':'')+t+'"><svg viewBox="0 0 20 20" aria-hidden="true">'+p+'</svg>'+(now&&live?'Add approval':label(v,t))+'</button>'}).join('')}
// The reviewer's latest decision and comment. After a new revision it shows what was asked for on the one before.
function reviewNote(row){const h=row.history.find(x=>CHOICES.some(c=>c[0]===x.verdict));if(!h)return '';
 return '<div class="review '+(BADGE[h.verdict]||'')+'"><b>'+esc(h.verdict)+' · Revision '+h.rev+'</b>'+(h.feedback?'<p>'+esc(h.feedback)+'</p>':'')+'<span>'+esc(h.actor)+' · '+esc(new Date(h.at).toLocaleDateString('en-GB'))+'</span></div>'}
const revisionLine=row=>'Revision '+row.rev+(row.rev>1?' <button class="link" data-earlier="'+esc(row.id)+'">See earlier</button>':'');
function decision(row){
 const acts='<div class="actions">'+choiceButtons(row,(v,t)=>t)+'</div>';
 if(state.role!=='reviewer')return '<div class="decide locked"><label>Feedback<textarea disabled placeholder="Only reviewers write feedback here."></textarea></label>'+acts+'<p class="small"><b>'+esc(row.status)+'</b> · You are signed in as '+esc(state.email)+'. To decide, sign in as a reviewer: '+esc((state.reviewers||[]).join(', '))+'.</p></div>';
 const open=choices(row),adding=row.status==='Approved'&&open.length===1;
 if(!open.length)return '<div class="decide closed"><b>Approved</b> · You and another reviewer have approved this revision.</div>';
 return '<div class="decide"><label>Feedback <span class="small">(required to send back or reject)</span><textarea id="feedback" maxlength="8000" placeholder="Needed for Needs revision or Rejected: tell the designer what to change. Optional for Approve."></textarea></label>'+acts+(adding?'<p class="small">Already approved by another reviewer, so it can no longer be sent back. You can add your approval.</p>':row.status!=='Pending review'?'<p class="small">Now <b>'+esc(row.status)+'</b>. Choose another decision to change it.</p>':'')+'</div>'}
// Move to the design that is now shown, sliding in from the side it came from, instead of jumping to the top.
function slide(direction,note){const box=el('design');box.classList.remove('slide-next','slide-prev');void box.offsetWidth;box.classList.add(direction>0?'slide-next':'slide-prev');
 if(note){const p=document.createElement('p');p.className='saved';p.setAttribute('role','status');p.textContent=note;box.prepend(p)}
 box.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'start'})}
const zoomButton=(file,name)=>'<button class="zoomgo" data-zoom="'+file+'" data-name="'+esc(name)+'" aria-label="Zoom in on '+esc(name)+'" title="Zoom in"><svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="8.5" cy="8.5" r="5.5"/><path d="M12.7 12.7 17 17M8.5 6v5M6 8.5h5"/></svg></button>';
function zoomable(box){clarify(box);box.querySelectorAll('[data-zoom]').forEach(b=>b.onclick=()=>openZoom(b.dataset.zoom,b.dataset.name))}
// Nine designs on one page, each with its own decision buttons.
function tile(row){const file='/file?id='+row.id+'&rev='+row.rev;
 return '<div class="tile" data-id="'+esc(row.id)+'"><button class="thumb" data-show="'+esc(row.id)+'" title="Open '+esc(row.name)+'">'+(row.mime==='application/pdf'?'<span class="pdf">PDF</span>':sketch(file,row.name,'loading="lazy"'))+'</button>'+(row.mime==='application/pdf'?'':zoomButton(file,row.name))+'<b class="name">'+esc(row.name)+'</b><span class="spec'+(spec(row)?'':' unset')+'">'+esc(spec(row)||'Product details not set')+'</span><span class="small">'+esc([project(row),row.collection].filter(Boolean).join(' · '))+'</span><span class="rev">'+revisionLine(row)+'</span><span class="badge '+(BADGE[row.status]||'')+'">'+esc(row.status)+'</span>'+reviewNote(row)+tileDecision(row)+deleteButton(row)+'</div>'}
// Same decision box as the full view: reviewers can use it, everyone else sees it greyed out with the reason.
function tileDecision(row){const open=choices(row),mini='<div class="mini">'+choiceButtons(row,v=>({Approved:'Approve','Needs revision':'Revise',Rejected:'Reject'})[v])+'</div>';
 if(open.length)return '<div class="tdecide"><label>Feedback<textarea maxlength="8000" aria-label="Feedback for '+esc(row.name)+'" placeholder="Needed to send back or reject. Optional for Approve."></textarea></label>'+mini+(row.status==='Pending review'||row.status==='Approved'&&open.length===1?'':'<p class="note">Choose another decision to change this one.</p>')+'</div>';
 const why=state.role!=='reviewer'?'Only reviewers decide. You are signed in as '+state.email+'.':'You and another reviewer have approved this revision.';
 return '<div class="tdecide locked"><label>Feedback<textarea disabled placeholder="'+(state.role!=='reviewer'?'Only reviewers write feedback here.':'No decision needed now.')+'"></textarea></label>'+mini+'<p class="note">'+esc(why)+'</p></div>'}
// Only the designer deletes designs: one at a time, or the latest upload while nobody has reviewed it.
const trash='<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 6h12M8 6V4h4v2M6 6l.7 10h6.6L14 6M8.7 9v4.5M11.3 9v4.5"/></svg>';
const deleteButton=row=>state.role==='designer'?'<button class="del" data-delete="'+esc(row.id)+'" aria-label="Delete '+esc(row.name)+'">'+trash+'Delete design</button>':'';
function ask(title,text,yes){el('asktitle').textContent=title;el('asktext').textContent=text;el('askyes').textContent=yes;const box=el('ask');
 return new Promise(done=>{let ok=false;el('askyes').onclick=()=>{ok=true;box.close()};el('askno').onclick=()=>box.close();box.onclose=()=>done(ok);box.showModal();el('askno').focus()})}
async function removeDesigns(rows,title,text,yes){if(!await ask(title,text,yes))return;
 try{await api('/delete',{designs:rows.map(r=>({id:r.id,version:r.version}))});if(rows.some(r=>r.id===selected))selected='';await refresh();message(rows.length===1?'Deleted '+rows[0].name+'.':'Upload cancelled. '+rows.length+' designs were deleted.')}catch(e){message(e.message)}}
function deletable(box){box.querySelectorAll('[data-delete]').forEach(b=>b.onclick=()=>{const row=state.rows.find(r=>r.id===b.dataset.delete);
 removeDesigns([row],'Delete this design?',row.name+(row.status==='Pending review'?'':' is already marked '+row.status+'. It')+' will be removed from the register for everyone'+(row.rev>1?', with all '+row.rev+' revisions':'')+'.','Delete design')})}
function lastUpload(){const bar=el('lastupload'),fresh=state.role==='designer'?state.rows.filter(r=>r.upload&&r.rev===1&&r.status==='Pending review'):[];bar.hidden=!fresh.length;if(!fresh.length)return;
 const last=Math.max(...fresh.map(r=>r.upload)),rows=fresh.filter(r=>r.upload===last),n=rows.length+(rows.length===1?' design':' designs');
 bar.innerHTML='Last upload: <b>'+n+'</b> waiting for review, from '+esc(new Date(rows[0].at).toLocaleString('en-GB',{dateStyle:'medium',timeStyle:'short'}))+'. <button class="link" id="undoupload">Cancel this upload</button>';
 el('undoupload').onclick=()=>removeDesigns(rows,'Cancel this upload?',n+' will be removed from the register for everyone: '+rows.slice(0,3).map(r=>r.name).join(', ')+(rows.length>3?' and '+(rows.length-3)+' more':'')+'. Designs already reviewed are kept.','Delete '+n)}
function showEarlier(){const d=el('earlier');if(d){d.open=true;d.scrollIntoView({behavior:'smooth',block:'start'})}}
function grid(rows){const box=el('design'),pages=Math.ceil(rows.length/PER);page=Math.min(Math.max(page,0),pages-1);const shown=rows.slice(page*PER,page*PER+PER);delete box.dataset.row;
 box.innerHTML='<div class="nav"><button id="prev">Previous 9</button><span>Page '+(page+1)+' of '+pages+' · designs '+(page*PER+1)+'–'+(page*PER+shown.length)+' of '+rows.length+' · <button class="link" id="tosingle">One at a time</button></span><button id="next">Next 9</button></div><div class="grid9">'+shown.map(tile).join('')+'</div>';
 for(const [id,n] of [['prev',page-1],['next',page+1]]){el(id).disabled=n<0||n>=pages;el(id).onclick=()=>{const was=page;page=n;message('');render();slide(n>was?1:-1)}}
 el('tosingle').onclick=()=>{layout='single';localStorage.setItem('layout','single');selected=shown[0].id;message('');render()};
 box.querySelectorAll('[data-show]').forEach(b=>b.onclick=()=>{selected=b.dataset.show;layout='single';message('');render();box.scrollIntoView({block:'start'})});
 box.querySelectorAll('[data-earlier]').forEach(b=>b.onclick=()=>{selected=b.dataset.earlier;layout='single';message('');render();showEarlier()});
 deletable(box);zoomable(box);
 box.querySelectorAll('.tile textarea').forEach(t=>{const id=t.closest('.tile').dataset.id;t.value=drafts[id]||'';t.oninput=()=>drafts[id]=t.value});
 box.querySelectorAll('.tile [data-result]').forEach(b=>b.onclick=async()=>{const tileBox=b.closest('.tile'),row=shown.find(x=>x.id===tileBox.dataset.id),area=tileBox.querySelector('textarea'),feedback=area.value.trim(),verdict=b.dataset.result;
  if(!feedback&&verdict!=='Approved'){message('Enter feedback for '+row.name+' so the designer knows what to change.');area.focus();return}
  try{tileBox.querySelectorAll('button').forEach(x=>x.disabled=true);await api('/decision',{id:row.id,version:row.version,verdict,feedback});delete drafts[row.id];await refresh();const left=state.rows.filter(x=>x.status==='Pending review').length;message('Saved '+row.name+' as '+verdict+'. '+(left?left+' left to review.':'All designs are reviewed.'))}
  catch(e){message(e.message);tileBox.querySelectorAll('button').forEach(x=>x.disabled=false)}})}
// The uploaded design's details, laid out like its upload form and filled in.
function detailsForm(row){const edit=state.role!=='overview';
 return '<section class="filebox detailsbox" id="dspec"><h4>'+esc(row.name)+'</h4><label>Collection<input value="'+esc(row.collection)+'" readonly></label>'+(row.manual_code?'<label>Manual design ID (issued in the annual register)<input value="'+esc(row.manual_code)+'" readonly></label>':'')+specInputs(row,edit)+(edit?'<button id="dsave">Save details</button>':'<p class="small">Only the designer and reviewers can change these details.</p>')+'</section>'}
function render(){lastUpload();const k=el('collection').value,find=el('search').value.trim().toLowerCase();
 el('stats').innerHTML=STATS.map(([s,c,p])=>'<button class="stat" data-view="'+s+'" aria-pressed="'+(view===s)+'"><span class="icon '+c+'"><svg viewBox="0 0 20 20" aria-hidden="true">'+p+'</svg></span><span><b>'+state.rows.filter(x=>x.status===s).length+'</b>'+s+'</span></button>').join('');
 el('tabs').innerHTML=TABS.map(([v,t])=>'<button role="tab" data-view="'+v+'" aria-selected="'+(view===v)+'">'+t+'</button>').join('');
 document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>{view=view===b.dataset.view&&b.classList.contains('stat')?'All':b.dataset.view;page=0;message('');render()});
 const rows=state.rows.filter(x=>(view==='All'||x.status===view)&&(k==='All collections'||x.collection===k)&&(!find||[x.name,x.manual_code,x.collection,x.project,x.product_name,x.product].some(v=>String(v||'').toLowerCase().includes(find))));
 el('count').textContent=rows.length+(rows.length===1?' design':' designs');
 const row=rows.find(x=>x.id===selected)||rows[0],box=el('design');
 el('rows').innerHTML=rows.length?rows.map(x=>'<tr'+(row&&x.id===row.id?' class="on"':'')+'><td><button class="open" data-open="'+esc(x.id)+'">'+FILE_ICON+'<span>'+esc(x.name)+(spec(x)||x.project?'<small class="spec">'+esc([x.project,spec(x)].filter(Boolean).join(' · '))+'</small>':'')+'</span></button></td><td>R'+x.rev+'</td><td><span class="badge '+(BADGE[x.status]||'')+'">'+esc(x.status)+'</span></td><td>'+updated(x).toLocaleDateString('en-GB')+'</td></tr>').join(''):'<tr><td colspan="4" class="empty">No designs here yet.</td></tr>';
 {const on=el('rows').querySelector('tr.on'),sc=on&&on.closest('.scroll');if(sc){const top=on.offsetTop-sc.querySelector('thead').offsetHeight;if(top<sc.scrollTop||on.offsetTop+on.offsetHeight>sc.scrollTop+sc.clientHeight)sc.scrollTop=top}}
 el('rows').querySelectorAll('[data-open]').forEach(b=>b.onclick=()=>{selected=b.dataset.open;layout='single';message('');render();box.scrollIntoView({behavior:'smooth',block:'start'})});
 if(!row){box.replaceChildren();delete box.dataset.row;return}
 if(layout==='grid'){grid(rows);return}
 const draft=el('feedback')&&box.dataset.row===row.id?el('feedback').value:'';selected=box.dataset.row=row.id;const i=rows.indexOf(row),file='/file?id='+row.id+'&rev='+row.rev;
 const approvals=approvers(row);
 box.innerHTML='<div class="nav"><button id="prev">Previous design</button><span>Design '+(i+1)+' of '+rows.length+' · <button class="link" id="togrid">Show 9 per page</button></span><button id="next">Next design</button></div><h2>'+esc(row.name)+'</h2><p class="spec big'+(spec(row)?'':' unset')+'">'+esc(spec(row)||'Product details not set')+'</p><p>'+esc([project(row),row.collection].filter(Boolean).join(' · '))+' · '+revisionLine(row)+' · <span class="badge '+(BADGE[row.status]||'')+'">'+esc(row.status)+'</span></p>'+(row.mime==='application/pdf'?'<iframe title="Sketch PDF" src="'+file+'"></iframe>':'<div class="picture"><button class="look" data-zoom="'+file+'" data-name="'+esc(row.name)+'" title="Click to zoom in">'+sketch(file,'Uploaded design '+row.name)+'</button>'+zoomButton(file,row.name)+'</div>')+'<p><a target="_blank" href="'+file+'">Open original</a></p>'+reviewNote(row)+detailsForm(row)+decision(row)+'<h3>Brief and criteria</h3><blockquote>'+esc(row.brief||'No brief supplied.')+'</blockquote><p><b>Approved by on this revision</b> · '+esc(approvals.join(', ')||'No approvals yet')+'</p>'+(state.role!=='overview'?'<p class="rowacts"><button id="revision">Upload revision</button>'+deleteButton(row)+'</p>':'')+'<h3>Feedback history</h3><ul>'+row.history.map(h=>'<li><b>'+esc(h.verdict)+'</b> · R'+h.rev+' · '+esc(h.actor)+' · '+esc(new Date(h.at).toLocaleString())+(h.feedback?'<br>'+esc(h.feedback):'')+'</li>').join('')+'</ul><details id="earlier"><summary>All revisions</summary>'+'<div class="revs">'+row.revisions.map(r=>{const f='/file?id='+row.id+'&rev='+r.rev;return '<figure>'+(/\.pdf$/i.test(r.name)?'<a class="thumb pdf" target="_blank" href="'+f+'">PDF</a>':'<button class="thumb" data-zoom="'+f+'" data-name="'+esc(r.name)+' · Revision '+r.rev+'" title="Click to zoom in"><img loading="lazy" src="'+f+'" alt="Revision '+r.rev+' of '+esc(row.name)+'"></button>')+'<figcaption><b>Revision '+r.rev+(r.rev===row.rev?' (current)':'')+'</b><br>'+esc(r.actor)+' · '+esc(new Date(r.at).toLocaleDateString('en-GB'))+'<br><a target="_blank" href="'+f+'">Open original</a></figcaption></figure>'}).join('')+'</div>'+'</details>';
 box.querySelectorAll('[data-earlier]').forEach(b=>b.onclick=showEarlier);
 deletable(box);zoomable(box);
 if(el('feedback'))el('feedback').value=draft;
 if(state.role==='reviewer'&&row.status==='Pending review'){
   const button=document.createElement('button');button.textContent='Request local AI review';box.querySelector('blockquote').after(button);
   button.onclick=async()=>{button.disabled=true;button.textContent='Reviewing sketch…';try{await api('/ai-review',{id:row.id,version:row.version});await refresh();message('AI recommendation saved in feedback history.')}catch(e){message(e.message);button.disabled=false;button.textContent='Request local AI review'}};
 }
 if(row.manual_code){const link=document.createElement('a');link.href='/manual-folder?id='+encodeURIComponent(row.id);link.textContent='Download manual design folder';box.append(link)}
 for(const [id,n] of [['prev',i-1],['next',i+1]]){el(id).disabled=!rows[n];el(id).onclick=()=>{selected=rows[n].id;message('');render();slide(n>i?1:-1)}}
 if(el('revision'))el('revision').onclick=()=>start(row);
 if(state.role==='overview')el('dspec').querySelectorAll('input').forEach(i=>i.disabled=true);
 if(el('dsave')){el('dsave').onclick=async()=>{if(specMissing([el('dspec')],[row.name]))return;el('dsave').disabled=true;try{await api('/details',{id:row.id,...readSpec(el('dspec'))});await refresh();message('Saved details for '+row.name+'.')}catch(e){message(e.message);el('dsave').disabled=false}}}
 el('togrid').onclick=()=>{layout='grid';localStorage.setItem('layout','grid');page=Math.floor(i/PER);message('');render();box.scrollIntoView({block:'start'})};
 box.querySelectorAll('[data-result]').forEach(b=>b.onclick=async()=>{const feedback=el('feedback').value.trim();if(!feedback&&b.dataset.result!=='Approved'){message('Enter feedback so the designer knows what to change.');el('feedback').focus();return}try{b.disabled=true;const next=row.status==='Pending review'&&[...rows.slice(i+1),...rows.slice(0,i)].find(x=>x.status==='Pending review');await api('/decision',{id:row.id,version:row.version,verdict:b.dataset.result,feedback});el('feedback').value='';if(next)selected=next.id;await refresh();const left=state.rows.filter(x=>x.status==='Pending review').length;const note='Saved '+row.name+' as '+b.dataset.result+'. '+(left?left+' left to review.':'All designs are reviewed.');message(note);slide(1,note)}catch(e){message(e.message);b.disabled=false}});
}
el('uploadspec').innerHTML='<p class="small">Same details for every file (optional): fill in once here, then change any file below that differs.</p>'+specInputs(null,false);
el('uploadspec').oninput=e=>{const k=e.target.dataset.k;if(k)el('assign').querySelectorAll('.filebox [data-k="'+k+'"]').forEach(i=>i.value=e.target.value)};
function batchId(){return crypto.randomUUID()}
function start(row){revision=row;el('sheetwrap').hidden=Boolean(row);el('sheetmode').checked=false;el('sheetcheck').hidden=true;el('upload').hidden=false;el('manualguide').hidden=state.role!=='designer';batch=batchId();el('upload').reset();el('assign').replaceChildren();el('sameforall').hidden=true;el('brief').value=row?.brief||'';el('uploadspec').hidden=true;el('files').multiple=!row;el('uploadtitle').textContent=row?'Upload revision for '+row.name:'Upload designs';el('uploadbox').hidden=false;el('uploadbox').scrollIntoView()}
el('allcollection').oninput=()=>el('assign').querySelectorAll('.collection-input').forEach(i=>i.value=el('allcollection').value);
{let start=null;const box=el('design');  // swipe left or right on a phone to change design
 box.addEventListener('touchstart',e=>{start=/^(TEXTAREA|INPUT|BUTTON)$/.test(e.target.tagName)?null:[e.touches[0].clientX,e.touches[0].clientY]},{passive:true});
 box.addEventListener('touchend',e=>{if(!start)return;const dx=e.changedTouches[0].clientX-start[0],dy=e.changedTouches[0].clientY-start[1];start=null;
  if(Math.abs(dx)>70&&Math.abs(dy)<60){const b=el(dx<0?'next':'prev');if(b&&!b.disabled)b.click()}})}
onkeydown=e=>{if(el('ask').open)return;if(el('zoom').open){const z={'+':1.5,'=':1.5,'-':1/1.5}[e.key];if(z&&!e.ctrlKey&&!e.metaKey){e.preventDefault();setZoom(zoomAt*z)}return}if(e.altKey||e.ctrlKey||e.metaKey||/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)||el('app').hidden||!el('uploadbox').hidden)return;const b=el({ArrowLeft:'prev',ArrowRight:'next'}[e.key]||'-');if(b&&!b.disabled)b.click()};
el('sheetmode').onchange=()=>el('assign').querySelectorAll('.manual-code').forEach(i=>i.closest('label').hidden=el('sheetmode').checked);
el('files').onchange=()=>{batch=batchId();el('sameforall').hidden=el('files').files.length<2;el('allcollection').value='';el('uploadspec').hidden=el('files').files.length<2;el('uploadspec').querySelectorAll('input').forEach(i=>i.value='');el('assign').replaceChildren();for(const f of el('files').files){const box=document.createElement('div');box.className='filebox';box.innerHTML='<h4>'+esc(f.name)+'</h4>'+specInputs(revision,true);el('assign').append(box);const l=document.createElement('label'),i=document.createElement('input');l.textContent='Collection';i.className='collection-input';i.readOnly=Boolean(revision?.manual_code);i.setAttribute('list','collections');i.required=true;i.placeholder='Choose or enter a collection';i.value=revision?.collection||'';l.append(i);box.querySelector('.specrow').before(l);
 if(state.role==='designer'&&(!revision||revision.manual_code)){
   const label=document.createElement('label'),field=document.createElement('input');
   label.textContent='Manual design ID (issued in the annual register)';
   field.className='manual-code';field.maxLength=64;field.placeholder=state.example_id;
   field.value=revision?.manual_code||'';field.readOnly=Boolean(revision);
   label.append(field);label.hidden=el('sheetmode').checked;box.querySelector('.specrow').before(label);
 }
}};
function encode(f){return new Promise((resolve,reject)=>{let r=new FileReader;r.onerror=()=>reject(Error('Could not read '+f.name));r.onload=()=>resolve(r.result.split(',')[1]);r.readAsDataURL(f)})}
let pieces=[];
async function separate(files){const collections=el('assign').querySelectorAll('.collection-input'),specs=el('assign').querySelectorAll('.filebox');pieces=[];
 for(const [i,f] of files.entries()){message('Separating sheet '+(i+1)+' of '+files.length+' ('+f.name+')… this takes a few seconds.');
  const out=await api('/split',{data:await encode(f)});const base=f.name.replace(/\.[^.]+$/,'');
  out.designs.forEach((d,n)=>pieces.push({name:base+' – design '+String(n+1).padStart(2,'0')+'.png',data:d.data,collection:collections[i].value,...readSpec(specs[i]),keep:true}))}
 message('');el('upload').hidden=true;el('sheetcheck').hidden=false;showPieces()}
function showPieces(){const kept=pieces.filter(p=>p.keep).length;
 el('sheetnote').textContent=pieces.length+' designs found. Untick any that are wrong, then save. Only the single designs are kept, not the full sheet.';
 el('sheetgrid').innerHTML=pieces.map((p,i)=>'<div class="piece'+(p.keep?'':' off')+'"><label><img alt="'+esc(p.name)+'" src="data:image/png;base64,'+p.data+'"><span><input type="checkbox" data-piece="'+i+'"'+(p.keep?' checked':'')+'> '+esc(p.name)+'</span></label>'+(p.keep?'<div class="pspec" data-spec="'+i+'">'+specInputs(p,true)+'</div>':'')+'</div>').join('');
 el('sheetgrid').querySelectorAll('[data-spec]').forEach(b=>b.oninput=()=>Object.assign(pieces[b.dataset.spec],readSpec(b)));
 el('sheetgrid').querySelectorAll('[data-piece]').forEach(b=>b.onchange=()=>{pieces[b.dataset.piece].keep=b.checked;showPieces()});
 el('sheetsave').textContent='Save '+kept+' design'+(kept===1?'':'s');el('sheetsave').disabled=!kept}
el('sheetback').onclick=()=>{el('sheetcheck').hidden=true;el('upload').hidden=false;batch=batchId()};
el('sheetsave').onclick=async()=>{const boxes=[...el('sheetgrid').querySelectorAll('[data-spec]')];if(sending||specMissing(boxes,boxes.map(b=>pieces[b.dataset.spec].name)))return;sending=true;el('sheetsave').disabled=true;try{const files=pieces.filter(p=>p.keep).map(p=>({name:p.name,data:p.data,collection:p.collection,manual_code:'',...Object.fromEntries(SPEC.map(([k])=>[k,p[k]]))}));
 const ids=await api('/upload',{batch,files,brief:el('brief').value});selected=ids[0];el('uploadbox').hidden=true;view='All';el('search').value='';el('collection').value='All collections';message(ids.length+' design(s) saved from the sheet. Emails queued for the reviewers.');await refresh();scrollTo(0,0)}catch(e){message(e.message);el('sheetsave').disabled=false}finally{sending=false}};
el('upload').onsubmit=async e=>{e.preventDefault();if(sending||specMissing([...el('assign').querySelectorAll('.filebox')],Array.from(el('files').files,f=>f.name)))return;
 if(el('sheetmode').checked&&!revision){const files=Array.from(el('files').files);if(files.some(f=>f.size>12*1024*1024)){message('Each sheet must be 12 MB or smaller.');return}
  sending=true;el('uploadgo').disabled=true;try{await separate(files)}catch(e){message(e.message)}finally{sending=false;el('uploadgo').disabled=false}return}const files=Array.from(el('files').files);if(files.length>100||files.some(f=>f.size>12*1024*1024)||files.reduce((n,f)=>n+f.size,0)>48*1024*1024){message('Use up to 100 files, 12 MB per file and 48 MB per batch.');return}sending=true;try{const collections=el('assign').querySelectorAll('.collection-input');const payload=await Promise.all(files.map(async(f,i)=>({name:f.name,data:await encode(f),collection:collections[i].value,manual_code:el('assign').querySelectorAll('.manual-code')[i]?.value||'',...readSpec(el('assign').querySelectorAll('.filebox')[i])})));const ids=await api('/upload',{batch,files:payload,brief:el('brief').value,id:revision?.id,version:revision?.version});selected=ids[0];el('uploadbox').hidden=true;view='All';el('search').value='';el('collection').value='All collections';message(revision?'Revision saved. Emails queued for the reviewers and the designer.':ids.length+' design(s) saved. Emails queued for the reviewers.');await refresh();scrollTo(0,0)}catch(e){message(e.message)}finally{sending=false}};
el('login').onsubmit=async e=>{e.preventDefault();try{await api('/login',{email:el('email').value,password:el('password').value});el('password').value='';el('loginshow').checked=false;el('password').type='password';message('');await refresh(true)}catch(e){message(e.message)}};
el('pwshow').onchange=()=>showPasswords(el('pwshow').checked);
el('loginshow').onchange=()=>{el('password').type=el('loginshow').checked?'text':'password'};
el('changepw').onclick=el('pwhintgo').onclick=()=>{message('');askPassword(false)};
el('pwcancel').onclick=()=>{el('pwform').reset();showPasswords(false);message('');refresh()};
el('pwform').onsubmit=async e=>{e.preventDefault();if(el('pwnew').value!==el('pwagain').value){message('The two new passwords do not match.');return}
 try{await api('/password',{current:el('pwcurrent').value,new:el('pwnew').value});el('pwform').reset();showPasswords(false);await refresh(true);message('Your password is changed. Use the new one next time.')}catch(e){message(e.message)}};
el('logout').onclick=async()=>{try{await api('/logout',{});location.reload()}catch(e){message(e.message)}};
el('add').onclick=()=>start(null);el('cancel').onclick=el('sheetcancel').onclick=()=>{if(sending){message('Please wait until the current step finishes.');return}pieces=[];el('sheetcheck').hidden=true;el('upload').reset();el('assign').replaceChildren();el('uploadbox').hidden=true;message('Upload cancelled. Nothing was saved.')};el('refresh').onclick=()=>refresh();el('collection').onchange=el('search').oninput=()=>{page=0;render()};
el('createaccounts').onclick=async()=>{el('createaccounts').disabled=true;try{const list=await api('/first-setup',{});
 el('accountrows').innerHTML=list.map(a=>'<tr><td>'+esc(a.email)+'</td><td>'+esc(a.role)+'</td><td>'+esc(a.password)+'</td></tr>').join('');
 el('createaccounts').hidden=true;el('accounts').hidden=false;message('Accounts created. Save these passwords now.');
 el('copyaccounts').onclick=async()=>{try{await navigator.clipboard.writeText(list.map(a=>a.email+'\t'+a.password).join('\n'));message('Copied. Paste them somewhere safe.')}catch(e){message('Could not copy. Select the table and copy it.')}}}
 catch(e){message(e.message);el('createaccounts').disabled=false}};
el('setupdone').onclick=()=>location.reload();
(async()=>{try{const state=await api('/setup-state');if((state.links||[]).length){el('links').hidden=false;el('links').textContent='To open this on another device on the office Wi-Fi: '+state.links[0]+' If that does not open, use today’s number: '+state.links[1]}if(state.needed){el('login').hidden=true;el('firstsetup').hidden=false;return}}catch(e){message(e.message);return}refresh(true)})();
