/* Reference-led homepage, using the authenticated catalogue and saved preferences. */
let homeSelection=null;
const originalChangeView=changeView;
changeView=function(view){originalChangeView(view);document.body.classList.toggle('home-active',view==='explore');$('home').hidden=view!=='explore';if(view==='explore')renderHome()};
function homeLink(href,text,cls=''){const a=el('a',text,cls);a.href=href;return a}
function homeModels(){return [...new Set(data.rows.map(r=>r.model_id).filter(Boolean))].map(modelSummary)}
function renderHome(){
 if(!data)return;
 const query=$('home-search').value.trim().toLowerCase(),builder=$('home-builder').value,beds=$('home-beds').value,max=Number($('home-price').value),area=Number($('home-area').value);
 const category=new URLSearchParams(location.search).get('category');
 let models=homeModels().filter(m=>(!category||m.records.some(r=>r.category===category))&&(!query||JSON.stringify([m.name,m.builder,m.records.map(r=>[r.address,r.fields_search])]).toLowerCase().includes(query))&&(!builder||m.builderId===builder)&&(!beds||Number(m.model.beds)>=Number(beds))&&(!max||(m.model.price!=null&&m.model.price<=max))&&(!area||(m.model.area!=null&&m.model.area>=area)));
 models.sort($('home-sort').value==='name'?(a,b)=>a.name.localeCompare(b.name):(a,b)=>modelScore(b.id)-modelScore(a.id)||Number(Boolean(b.model.photo))-Number(Boolean(a.model.photo))||a.name.localeCompare(b.name));
 $('home-count').textContent=models.length+' models found';const list=$('home-models');list.replaceChildren();
 if(!models.some(m=>m.id===homeSelection))homeSelection=models[0]?.id||null;
 for(const m of models){const row=el('button',undefined,'home-model'+(m.id===homeSelection?' is-selected':''));row.type='button';row.setAttribute('aria-pressed',String(m.id===homeSelection));const copy=el('div',undefined,'home-model-copy');copy.append(el('h3',m.name),el('p',m.builder),el('small',[m.model.area?m.model.area+' sq ft':'Area unknown',m.model.beds?m.model.beds+' beds':'Beds unknown',m.model.baths?m.model.baths+' baths':'Baths unknown'].join('  ·  ')));const score=el('div',undefined,'home-score');score.append(el('small','Family priority'),el('strong',String(modelScore(m.id))),el('small',modelIsFavorite(m.id)?'♥ Saved':'Not saved'));row.append(thumb(m.model),copy,score);row.onclick=()=>{homeSelection=m.id;renderHome();$('home').classList.add('show-inspector');$('home-inspector').focus();const url=new URL(location);url.searchParams.set('model',m.id);history.replaceState({},'',url)};list.append(row)}
 if(!models.length)list.append(el('p','No models match. Try clearing a filter.','home-empty'));
 renderHomeInspector(models.find(m=>m.id===homeSelection));
}
function renderHomeInspector(m){const p=$('home-inspector');p.replaceChildren();if(!m){p.append(el('h2','No model selected'));return}
 const back=button('← Back to models',()=>{$('home').classList.remove('show-inspector')},'home-back');const title=el('div',undefined,'home-inspector-title'),copy=el('div');copy.append(el('h2',m.name),el('p',m.builder));title.append(copy);p.append(back,title);
 const overview=el('div',undefined,'home-overview'),facts=el('div',undefined,'home-facts');facts.append(el('h3','Key facts'));for(const [k,v] of [['Floor area',m.model.area?m.model.area+' sq ft':null],['Bedrooms',m.model.beds],['Bathrooms',m.model.baths],['Garage',m.model.garage]])facts.append(el('div',k+': '+val(v)));overview.append(thumb(m.model),facts);p.append(overview,el('h3','Evidence at a glance'));
 const evidence=el('div',undefined,'home-evidence');for(const [label,meta,tone] of [['Model information',m.records.length+' linked records','confirmed'],['Purchase quotes',m.records.filter(r=>r.category==='Quote').length+' historical observations','estimated'],['Actual addresses',new Set(m.records.map(r=>r.property_id).filter(Boolean)).size+' linked addresses','unknown']]){const line=el('div');line.append(statusBadge(label,tone),el('span',meta));evidence.append(line)}p.append(evidence,el('p','Model information does not confirm inclusions at a specific address. Published prices may be stale.','home-caveat'));
 const actions=el('div',undefined,'home-actions');actions.append(homeLink('/models/'+encodeURIComponent(m.id),'▤ Open full evidence','btn btn-outline-secondary'));actions.append(button(selected.has(m.model.id)?'✓ Added to compare':'⚖ Add to compare',()=>{toggle(m.model,!selected.has(m.model.id));renderHome()},'btn btn-primary'));p.append(actions);
 const preferences=el('details',undefined,'home-disclosure');preferences.append(el('summary','♡ Family favorites, votes & comments'),preferenceEditor(m.id));p.append(preferences);const records=el('details',undefined,'home-disclosure');records.append(el('summary','▱ Evidence · sources and observations'));for(const r of m.records)records.append(button(r.category+' · '+(r.address||m.name)+' · '+cad(r.price),()=>detail(r),'home-record'));p.append(records);
}
function initHome(){
 if(!data){setTimeout(initHome,100);return}
 for(const b of data.builders)$('home-builder').append(option(b.builder_id,b.builder));
 homeSelection=new URLSearchParams(location.search).get('model');
 for(const id of ['home-search','home-builder','home-beds','home-price','home-area','home-sort'])$(id).addEventListener('input',renderHome);
 $('home-reset').onclick=()=>{for(const id of ['home-search','home-builder','home-beds','home-price','home-area'])$(id).value='';renderHome()};
 $('home-search-form').onsubmit=e=>{e.preventDefault();renderHome()};renderHome();
}
initHome();
