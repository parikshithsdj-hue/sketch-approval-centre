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
const updated=r=>[r.at,...r.history.map(h=>h.at)].map(t=>new Date(t)).reduce((a,b)=>b>a?b:a);
async function api(path,payload){let r;try{r=await fetch(path,payload?{method:'POST',headers:{'Content-Type':'application/json','X-Office-Request':'1'},body:JSON.stringify(payload)}:{})}catch(e){throw Error('The register is not running, so nothing was saved. Start it with the launcher, keep that window open, then try again.')}const data=await r.json();if(!r.ok){if(r.status===401){el('login').hidden=false;el('app').hidden=el('logout').hidden=el('changepw').hidden=el('pwform').hidden=true}if(r.status===428)askPassword(true);throw Error(data.error)}return data}
el('logo').onerror=()=>el('logo').remove();if(el('logo').complete&&!el('logo').naturalWidth)el('logo').remove();
function showPasswords(on){el('pwshow').checked=on;for(const id of ['pwcurrent','pwnew','pwagain'])el(id).type=on?'text':'password'}
function askPassword(first){el('pwform').reset();showPasswords(false);el('pwform').hidden=false;el('login').hidden=el('app').hidden=el('changepw').hidden=true;el('logout').hidden=false;el('pwcancel').hidden=first;
 el('pwnote').textContent=first?'This is your first sign-in. Choose a password only you know.':'Your other devices will be signed out.';el('pwcurrent').focus()}
function message(s){el('message').textContent=s}
async function refresh(initial=false){try{state=await api('/records');el('app').hidden=el('logout').hidden=el('changepw').hidden=false;el('pwform').hidden=true;el('login').hidden=true;el('identity').textContent=state.email+' · '+state.role;el('pwhint').hidden=!state.office_password;el('add').hidden=state.role==='overview';const names=[...new Set([...state.collections,...state.rows.map(x=>x.collection)])],old=el('collection').value;el('collections').innerHTML=opts(names);el('products').innerHTML=opts([...new Set([...state.rows.map(x=>x.product).filter(Boolean),...(state.products||[])])]);el('collection').innerHTML=opts(['All collections',...names]);el('collection').value=names.includes(old)?old:'All collections';if(initial&&!selected){if(state.role==='designer'&&state.rows.some(x=>x.status==='Needs revision'))view='Needs revision';if(state.role==='reviewer'&&state.rows.some(x=>x.status==='Pending review'))view='Pending review'}render()}catch(e){if(!initial||el('login').hidden)message(e.message)}}
const CHOICES=[['Approved','approve','Approved','<path d="M4 10.5l4 4 8-9"/>'],['Needs revision','revise','Needs revision','<path d="M4 5v4h4"/><path d="M4.6 9A6 6 0 1 1 6 14.2"/>'],['Rejected','reject','Rejected','<path d="M5 5l10 10M15 5L5 15"/>']];
function decision(row,approvals,returned){
 if(state.role!=='reviewer')return '<div class="decide locked"><label>Feedback<textarea disabled placeholder="Only reviewers write feedback here."></textarea></label><div class="actions">'+CHOICES.map(([v,k,t,p])=>'<button disabled class="'+k+'"><svg viewBox="0 0 20 20" aria-hidden="true">'+p+'</svg>'+t+'</button>').join('')+'</div><p class="small"><b>'+esc(row.status)+'</b> · You are signed in as '+esc(state.email)+'. To decide, sign in as a reviewer: '+esc((state.reviewers||[]).join(', '))+'.</p></div>';
 if(returned)return '<div class="decide closed"><b>'+esc(row.status)+'</b> · Waiting for the designer to upload a new revision.</div>';
 if(row.status==='Approved'&&approvals.includes(state.email))return '<div class="decide closed"><b>Approved</b> · You have approved this revision.</div>';
 const open=CHOICES.filter(c=>row.status!=='Approved'||c[0]==='Approved');
 return '<div class="decide"><label>Feedback <span class="small">(required to send back or reject)</span><textarea id="feedback" maxlength="8000" placeholder="Needed for Needs revision or Rejected: tell the designer what to change. Optional for Approve."></textarea></label><div class="actions">'+open.map(([v,k,t,p])=>'<button class="'+k+'" data-result="'+v+'"><svg viewBox="0 0 20 20" aria-hidden="true">'+p+'</svg>'+(v==='Approved'&&row.status==='Approved'?'Add my approval':t)+'</button>').join('')+'</div>'+(row.status==='Approved'?'<p class="small">Already approved, so it can no longer be sent back. You can add your approval.</p>':'')+'</div>'}
// Move to the design that is now shown, sliding in from the side it came from, instead of jumping to the top.
function slide(direction,note){const box=el('design');box.classList.remove('slide-next','slide-prev');void box.offsetWidth;box.classList.add(direction>0?'slide-next':'slide-prev');
 if(note){const p=document.createElement('p');p.className='saved';p.setAttribute('role','status');p.textContent=note;box.prepend(p)}
 box.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'start'})}
// Nine designs on one page, each with its own decision buttons.
function tile(row){const file='/file?id='+row.id+'&rev='+row.rev,returned=['Rejected','Needs revision'].includes(row.status);
 const approvals=new Set(row.history.filter(h=>h.rev===row.rev&&h.verdict==='Approved').map(h=>h.actor));
 const can=state.role==='reviewer'&&!returned&&!(row.status==='Approved'&&approvals.has(state.email)),open=CHOICES.filter(c=>row.status!=='Approved'||c[0]==='Approved');
 return '<div class="tile" data-id="'+esc(row.id)+'"><button class="thumb" data-show="'+esc(row.id)+'" title="Open '+esc(row.name)+'">'+(row.mime==='application/pdf'?'<span class="pdf">PDF</span>':'<img loading="lazy" alt="'+esc(row.name)+'" src="'+file+'">')+'</button><b class="name">'+esc(row.name)+'</b><span class="spec'+(spec(row)?'':' unset')+'">'+esc(spec(row)||'Product details not set')+'</span><span class="small">'+esc([project(row),row.collection,'R'+row.rev].filter(Boolean).join(' · '))+'</span><span class="badge '+(BADGE[row.status]||'')+'">'+esc(row.status)+'</span>'+tileDecision(row,can,open,returned)+'</div>'}
// Same decision box as the full view: reviewers can use it, everyone else sees it greyed out with the reason.
function tileDecision(row,can,open,returned){const label=v=>v==='Approved'?(row.status==='Approved'&&can?'Add approval':'Approve'):v==='Needs revision'?'Revise':'Reject';
 const buttons=(list,live)=>'<div class="mini">'+list.map(([v,k,t,p])=>'<button class="'+k+'"'+(live?' data-result="'+v+'"':' disabled')+' title="'+t+'"><svg viewBox="0 0 20 20" aria-hidden="true">'+p+'</svg>'+label(v)+'</button>').join('')+'</div>';
 if(can)return '<div class="tdecide"><label>Feedback<textarea maxlength="8000" aria-label="Feedback for '+esc(row.name)+'" placeholder="Needed to send back or reject. Optional for Approve."></textarea></label>'+buttons(open,true)+'</div>';
 const why=state.role!=='reviewer'?'Only reviewers decide. You are signed in as '+state.email+'.':returned?'Waiting for the designer to upload a new revision.':'You have approved this revision.';
 return '<div class="tdecide locked"><label>Feedback<textarea disabled placeholder="'+(state.role!=='reviewer'?'Only reviewers write feedback here.':'No decision needed now.')+'"></textarea></label>'+buttons(CHOICES,false)+'<p class="note">'+esc(why)+'</p></div>'}
function grid(rows){const box=el('design'),pages=Math.ceil(rows.length/PER);page=Math.min(Math.max(page,0),pages-1);const shown=rows.slice(page*PER,page*PER+PER);delete box.dataset.row;
 box.innerHTML='<div class="nav"><button id="prev">Previous 9</button><span>Page '+(page+1)+' of '+pages+' · designs '+(page*PER+1)+'–'+(page*PER+shown.length)+' of '+rows.length+' · <button class="link" id="tosingle">One at a time</button></span><button id="next">Next 9</button></div><div class="grid9">'+shown.map(tile).join('')+'</div>';
 for(const [id,n] of [['prev',page-1],['next',page+1]]){el(id).disabled=n<0||n>=pages;el(id).onclick=()=>{const was=page;page=n;message('');render();slide(n>was?1:-1)}}
 el('tosingle').onclick=()=>{layout='single';localStorage.setItem('layout','single');selected=shown[0].id;message('');render()};
 box.querySelectorAll('[data-show]').forEach(b=>b.onclick=()=>{selected=b.dataset.show;layout='single';message('');render();box.scrollIntoView({block:'start'})});
 box.querySelectorAll('.tile textarea').forEach(t=>{const id=t.closest('.tile').dataset.id;t.value=drafts[id]||'';t.oninput=()=>drafts[id]=t.value});
 box.querySelectorAll('.tile [data-result]').forEach(b=>b.onclick=async()=>{const tileBox=b.closest('.tile'),row=shown.find(x=>x.id===tileBox.dataset.id),area=tileBox.querySelector('textarea'),feedback=area.value.trim(),verdict=b.dataset.result;
  if(!feedback&&verdict!=='Approved'){message('Enter feedback for '+row.name+' so the designer knows what to change.');area.focus();return}
  try{tileBox.querySelectorAll('button').forEach(x=>x.disabled=true);await api('/decision',{id:row.id,version:row.version,verdict,feedback});delete drafts[row.id];await refresh();const left=state.rows.filter(x=>x.status==='Pending review').length;message('Saved '+row.name+' as '+verdict+'. '+(left?left+' left to review.':'All designs are reviewed.'))}
  catch(e){message(e.message);tileBox.querySelectorAll('button').forEach(x=>x.disabled=false)}})}
// The uploaded design's details, laid out like its upload form and filled in.
function detailsForm(row){const edit=state.role!=='overview';
 return '<section class="filebox detailsbox" id="dspec"><h4>'+esc(row.name)+'</h4><label>Collection<input value="'+esc(row.collection)+'" readonly></label>'+(row.manual_code?'<label>Manual design ID (issued in the annual register)<input value="'+esc(row.manual_code)+'" readonly></label>':'')+specInputs(row,edit)+(edit?'<button id="dsave">Save details</button>':'<p class="small">Only the designer and reviewers can change these details.</p>')+'</section>'}
function render(){const k=el('collection').value,find=el('search').value.trim().toLowerCase();
 el('stats').innerHTML=STATS.map(([s,c,p])=>'<button class="stat" data-view="'+s+'" aria-pressed="'+(view===s)+'"><span class="icon '+c+'"><svg viewBox="0 0 20 20" aria-hidden="true">'+p+'</svg></span><span><b>'+state.rows.filter(x=>x.status===s).length+'</b>'+s+'</span></button>').join('');
 el('tabs').innerHTML=TABS.map(([v,t])=>'<button role="tab" data-view="'+v+'" aria-selected="'+(view===v)+'">'+t+'</button>').join('');
 document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>{view=view===b.dataset.view&&b.classList.contains('stat')?'All':b.dataset.view;page=0;message('');render()});
 const rows=state.rows.filter(x=>(view==='All'||x.status===view)&&(k==='All collections'||x.collection===k)&&(!find||[x.name,x.manual_code,x.collection,x.project,x.product_name,x.product].some(v=>String(v||'').toLowerCase().includes(find))));
 el('count').textContent=rows.length+(rows.length===1?' design':' designs');
 const row=rows.find(x=>x.id===selected)||rows[0],box=el('design');
 el('rows').innerHTML=rows.length?rows.map(x=>'<tr'+(row&&x.id===row.id?' class="on"':'')+'><td><button class="open" data-open="'+esc(x.id)+'">'+FILE_ICON+'<span>'+esc(x.name)+(spec(x)||x.project?'<small class="spec">'+esc([x.project,spec(x)].filter(Boolean).join(' · '))+'</small>':'')+'</span></button></td><td>R'+x.rev+'</td><td>'+esc(x.status)+'</td><td>'+updated(x).toLocaleDateString('en-GB')+'</td></tr>').join(''):'<tr><td colspan="4" class="empty">No designs here yet.</td></tr>';
 {const on=el('rows').querySelector('tr.on'),sc=on&&on.closest('.scroll');if(sc){const top=on.offsetTop-sc.querySelector('thead').offsetHeight;if(top<sc.scrollTop||on.offsetTop+on.offsetHeight>sc.scrollTop+sc.clientHeight)sc.scrollTop=top}}
 el('rows').querySelectorAll('[data-open]').forEach(b=>b.onclick=()=>{selected=b.dataset.open;layout='single';message('');render();box.scrollIntoView({behavior:'smooth',block:'start'})});
 if(!row){box.replaceChildren();delete box.dataset.row;return}
 if(layout==='grid'){grid(rows);return}
 const draft=el('feedback')&&box.dataset.row===row.id?el('feedback').value:'';selected=box.dataset.row=row.id;const i=rows.indexOf(row),file='/file?id='+row.id+'&rev='+row.rev,returned=['Rejected','Needs revision'].includes(row.status);
 const approvals=[...new Set(row.history.filter(h=>h.rev===row.rev&&h.verdict==='Approved').map(h=>h.actor))];
 box.innerHTML='<div class="nav"><button id="prev">Previous design</button><span>Design '+(i+1)+' of '+rows.length+' · <button class="link" id="togrid">Show 9 per page</button></span><button id="next">Next design</button></div><h2>'+esc(row.name)+'</h2><p class="spec big'+(spec(row)?'':' unset')+'">'+esc(spec(row)||'Product details not set')+'</p><p>'+esc([project(row),row.collection].filter(Boolean).join(' · '))+' · Revision '+row.rev+' · <b>'+esc(row.status)+'</b></p>'+(row.mime==='application/pdf'?'<iframe title="Sketch PDF" src="'+file+'"></iframe>':'<img alt="Uploaded design" src="'+file+'">')+'<p><a target="_blank" href="'+file+'">Open original</a></p>'+detailsForm(row)+decision(row,approvals,returned)+'<h3>Brief and criteria</h3><blockquote>'+esc(row.brief||'No brief supplied.')+'</blockquote><p><b>Approved by on this revision</b> · '+esc(approvals.join(', ')||'No approvals yet')+'</p>'+(state.role!=='overview'?'<p><button id="revision">Upload revision</button></p>':'')+'<h3>Feedback history</h3><ul>'+row.history.map(h=>'<li><b>'+esc(h.verdict)+'</b> · R'+h.rev+' · '+esc(h.actor)+' · '+esc(new Date(h.at).toLocaleString())+(h.feedback?'<br>'+esc(h.feedback):'')+'</li>').join('')+'</ul><details><summary>Original files by revision</summary>'+row.revisions.map(r=>'<p><a href="/file?id='+row.id+'&rev='+r.rev+'">R'+r.rev+' · '+esc(r.name)+'</a> · '+esc(r.actor)+'</p>').join('')+'</details>';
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
onkeydown=e=>{if(e.altKey||e.ctrlKey||e.metaKey||/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)||el('app').hidden||!el('uploadbox').hidden)return;const b=el({ArrowLeft:'prev',ArrowRight:'next'}[e.key]||'-');if(b&&!b.disabled)b.click()};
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
el('add').onclick=()=>start(null);el('cancel').onclick=()=>el('uploadbox').hidden=true;el('refresh').onclick=()=>refresh();el('collection').onchange=el('search').oninput=()=>{page=0;render()};
el('createaccounts').onclick=async()=>{el('createaccounts').disabled=true;try{const list=await api('/first-setup',{});
 el('accountrows').innerHTML=list.map(a=>'<tr><td>'+esc(a.email)+'</td><td>'+esc(a.role)+'</td><td>'+esc(a.password)+'</td></tr>').join('');
 el('createaccounts').hidden=true;el('accounts').hidden=false;message('Accounts created. Save these passwords now.');
 el('copyaccounts').onclick=async()=>{try{await navigator.clipboard.writeText(list.map(a=>a.email+'\t'+a.password).join('\n'));message('Copied. Paste them somewhere safe.')}catch(e){message('Could not copy. Select the table and copy it.')}}}
 catch(e){message(e.message);el('createaccounts').disabled=false}};
el('setupdone').onclick=()=>location.reload();
(async()=>{try{const state=await api('/setup-state');if((state.links||[]).length){el('links').hidden=false;el('links').textContent='To open this on another device on the office Wi-Fi: '+state.links[0]+' If that does not open, use today’s number: '+state.links[1]}if(state.needed){el('login').hidden=true;el('firstsetup').hidden=false;return}}catch(e){message(e.message);return}refresh(true)})();
