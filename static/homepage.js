/* Reference-led homepage, using the authenticated catalogue and saved preferences. */
let homeSelection=null;
function homeLink(href,text,cls=''){const a=el('a',text,cls);a.href=href;return a}
function homeModels(){return [...new Set(data.rows.map(r=>r.model_id).filter(Boolean))].map(modelSummary)}
const homeIconPaths = {
 heart: '<path d="M20.8 8.7c0 5.4-8.8 11.3-8.8 11.3S3.2 14.1 3.2 8.7A4.7 4.7 0 0 1 12 6.2a4.7 4.7 0 0 1 8.8 2.5Z"/>',
 area: '<path d="M4 8V4h4M16 4h4v4M20 16v4h-4M8 20H4v-4M8 8h8v8H8z"/>',
 bed: '<path d="M3 19v-9m0 5h18v4M3 12h5a4 4 0 0 1 4 4m-9-1V8h7a4 4 0 0 1 4 4v3m0 0v-3h4a4 4 0 0 1 4 4v2"/>',
 bath: '<path d="M4 12V7a3 3 0 0 1 6 0m-6 0h3M3 12h18v2a5 5 0 0 1-5 5H8a5 5 0 0 1-5-5v-2Zm4 7v2m10-2v2"/>',
 garage: '<path d="M3 11 12 5l9 6v9H3v-9Zm3 9v-6h12v6m-10-3h.01m6 0h.01M8 11h8"/>',
 stories: '<path d="m4 8 8-4 8 4-8 4-8-4Zm0 4 8 4 8-4M4 16l8 4 8-4"/>',
 arrow: '<path d="M4 12h15m-6-6 6 6-6 6"/>',
 check: '<path d="m5 12 4 4L19 6"/>',
 more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>'
};
function homeIcon(name, cls='') {
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
 svg.setAttribute('class','home-icon'+(cls?' '+cls:''));
 svg.setAttribute('viewBox','0 0 24 24'); svg.setAttribute('aria-hidden','true');
 svg.setAttribute('fill','none'); svg.setAttribute('stroke','currentColor');
 svg.setAttribute('stroke-width','1.8'); svg.setAttribute('stroke-linecap','round'); svg.setAttribute('stroke-linejoin','round');
 svg.innerHTML=homeIconPaths[name]||'';
 return svg;
}
function homeModelChips(m) {
 const chips=[];
 const beds=homeField(m.model,'beds'), baths=homeField(m.model,'baths'), area=homeField(m.model,'area');
 if (Number.isFinite(beds)&&beds>=3&&Number.isFinite(baths)&&baths>=2) chips.push('3+ beds · 2+ baths');
 if (Number.isFinite(area)&&area>=3000) chips.push('Large floor plan');
 for(const [key,label] of [
  ['bonus_room','Bonus room'],['main_floor_bedroom','Main-floor bedroom'],['office','Office / den'],
  ['deck','Deck'],['balcony','Balcony'],['side_entry','Separate entry'],['suite_possible','Suite option'],
  ['pantry','Walk-in pantry'],['walkout_available','Walkout option']
 ]) if(homeField(m.model,key)===true&&!chips.includes(label)) {
  const status=m.model.field_meta?.[key]?.status;
  const qualified=status==='optional'?'Optional: ':status==='reported'||status==='best_guess'?'Reported: ':status==='builder_standard_unverified'?'Verify: ':'';
  chips.push(qualified+label);
 }
 return chips.slice(0,3);
}
async function toggleHomeFavorite(modelId) {
 const reviewer=data.current_user||reviewers[0];
 const current=modelPrefs(modelId).find(p=>p.reviewer===reviewer)||{};
 try {
  const result=await api('/api/model-preferences',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
   model_id:modelId,reviewer,favourite:!current.favourite,priority:Number(current.priority)||0,comment:current.comment||''
  })});
  data.model_preferences=(data.model_preferences||[]).filter(p=>p.model_id!==modelId).concat(result.preferences);
  renderHome();
  if($('favorites-list')&&!$('favorites').hidden) renderFavorites();
 } catch(error) { err('Could not update Munzil favorite: '+error.message); }
}
const homePropertyFields = ['home_type', 'garage_type', 'garage_spaces', 'storeys'];
const homeFeatureFields = ['office', 'bonus_room', 'main_floor_bedroom', 'main_floor_laundry',
 'upper_laundry', 'side_entry', 'suite_possible', 'basement_finished', 'pantry', 'fireplace'];

function homeField(record, key) {
 const status = record.field_meta?.[key]?.status;
 if (['unknown', 'conflict', 'model_reference_only'].includes(status)) return null;
 return record.field_values?.[key] ?? null;
}

function sortHomeModels(models, choice, category, priceRange) {
 const byName = (a, b) => a.name.localeCompare(b.name) || a.id.localeCompare(b.id);
 const note = $('home-sort-note');
 note.hidden = true;
 if (choice === 'name') {
  models.sort(byName);
  return new Map();
 }
 if (choice === 'builder') {
  models.sort((a, b) => a.builder.localeCompare(b.builder) || byName(a, b));
  return new Map();
 }
 if (choice === 'priority') {
  models.sort((a, b) => modelScore(b.id) - modelScore(a.id) ||
   Number(Boolean(b.model.photo)) - Number(Boolean(a.model.photo)) || byName(a, b));
  return new Map();
 }

 const separator = choice.lastIndexOf('-');
 const field = choice.slice(0, separator);
 const direction = choice.endsWith('-desc') ? -1 : 1;
 const isPrice = field === 'price' || field === 'unit-price';
 const sortValues = new Map(models.map(model => {
  if (!isPrice) return [model.id, homeField(model.model, field)];
  const values = [];
  for (const record of model.records) {
   if (category && record.category !== category) continue;
   const price = homeField(record, 'price');
   if (!Number.isFinite(price) || !priceRange.matches(price)) continue;
   const area = homeField(record, 'area');
   if (field === 'price') values.push(price);
   else if (Number.isFinite(area) && area > 0) values.push(price / area);
  }
  return [model.id, values.length ? Math.min(...values) : null];
 }));
 models.sort((a, b) => {
  const left = sortValues.get(a.id);
  const right = sortValues.get(b.id);
  const leftKnown = Number.isFinite(left);
  const rightKnown = Number.isFinite(right);
  if (leftKnown !== rightKnown) return leftKnown ? -1 : 1;
  return (leftKnown ? direction * (left - right) : 0) || byName(a, b);
 });
 note.hidden = false;
 note.textContent = isPrice
  ? 'Uses each model’s lowest matching catalogue observation. Prices may be historical. Missing values sort last.'
  : 'Missing values sort last.';

 const formatters = {
  price: value => 'Observed price: ' + cad(value),
  'unit-price': value => 'Observed price per sq ft: ' + cad(value),
  garage_spaces: value => value + ' garage ' + (value === 1 ? 'space' : 'spaces')
 };
 const format = formatters[field];
 if (!format) return new Map();
 return new Map([...sortValues].map(([id, value]) => [
  id, Number.isFinite(value) ? format(value) : field === 'garage_spaces' ? 'Garage spaces unknown' : 'Observed price unavailable'
 ]));
}

function addHomeFilterOptions(models) {
 const addOptions = (fields, container, section, isFeature) => {
  for (const key of fields) {
   const field = data.fields.find(field => field.key === key);
   if (!field) continue;
   const values = [...new Set(models.map(model => homeField(model.model, key))
    .filter(value => isFeature ? value === true : typeof value === 'number' || Boolean(value)))];
   if (!values.length) continue;
   const label = el('label', undefined, isFeature ? 'home-check' : 'home-filter-label');
   if (isFeature) {
    const input = el('input');
    input.type = 'checkbox';
    input.dataset.feature = key;
    label.append(input, document.createTextNode(field.label));
    container.append(label);
   } else {
    const select = el('select');
    select.id = 'home-property-' + key;
    select.dataset.property = key;
    select.append(option('', 'Any'));
    for (const value of values.sort((a, b) => String(a).localeCompare(String(b), undefined, {numeric:true}))) {
     select.append(option(String(value), val(value)));
    }
    label.htmlFor = select.id;
    label.textContent = field.label;
    container.append(label, select);
   }
  }
  section.hidden = !container.childElementCount;
 };
 addOptions(homePropertyFields, $('home-property-options'), $('home-property-filters'), false);
 addOptions(homeFeatureFields, $('home-feature-options'), $('home-feature-filters'), true);
}

function readHomeRange(key) {
 const min = $('home-' + key + '-min');
 const max = $('home-' + key + '-max');
 const lower = min.value.trim()===''?NaN:Number(min.value);
 const upper = max.value.trim()===''?NaN:Number(max.value);
 const active = Boolean(min.value || max.value);
 const invalid = !min.validity.valid || !max.validity.valid || lower > upper;
 const error = $('home-' + key + '-error');
 error.textContent = lower > upper ? 'Minimum must be at or below maximum.' : 'Enter a non-negative number.';
 error.hidden = !invalid;
 for (const input of [min, max]) input.setAttribute('aria-invalid', String(invalid));
 return {active, invalid, matches: value => !active || (Number.isFinite(value) &&
  (Number.isNaN(lower) || value >= lower) && (Number.isNaN(upper) || value <= upper))};
}

function homeRangeBounds(key){const step=key==='price'?25000:100,values=[];for(const model of homeModels()){if(key==='price'){for(const record of model.records){const value=homeField(record,'price');if(Number.isFinite(value)&&value>0)values.push(value)}}else{const value=homeField(model.model,'area');if(Number.isFinite(value)&&value>0)values.push(value)}}for(const side of ['min','max']){const exact=$('home-'+key+'-'+side),value=Number(exact?.value);if(exact?.value!==''&&Number.isFinite(value)&&value>=0)values.push(value)}const floor=key==='price'?1500000:4000,maximum=Math.ceil((Math.max(...values,0,floor)+step)/step)*step;return{minimum:0,maximum,step}}
function homeRangeFormat(key,value){return key==='price'?cad(value):`${Math.round(value).toLocaleString('en-CA')} sq ft`}
function syncHomeRange(key,preferredSide=''){const bounds=homeRangeBounds(key),min=$('home-'+key+'-min'),max=$('home-'+key+'-max'),minSlider=$('home-'+key+'-min-slider'),maxSlider=$('home-'+key+'-max-slider');if(!min||!max||!minSlider||!maxSlider)return;let lower=min.value===''?bounds.minimum:Number(min.value),upper=max.value===''?bounds.maximum:Number(max.value);if(lower>upper){if(preferredSide==='min')upper=bounds.maximum;else lower=bounds.minimum}lower=Math.max(bounds.minimum,Math.min(lower,bounds.maximum));upper=Math.max(lower,Math.min(upper,bounds.maximum));minSlider.min=String(bounds.minimum);minSlider.max=String(bounds.maximum);minSlider.step=String(bounds.step);maxSlider.min=String(bounds.minimum);maxSlider.max=String(bounds.maximum);maxSlider.step=String(bounds.step);minSlider.value=String(lower);maxSlider.value=String(upper);min.value=lower<=bounds.minimum?'':String(lower);max.value=upper>=bounds.maximum?'':String(upper);$('home-'+key+'-min-label').textContent=min.value?homeRangeFormat(key,lower):'Any minimum';$('home-'+key+'-max-label').textContent=max.value?homeRangeFormat(key,upper):'Any maximum';for(const button of document.querySelectorAll(`[data-home-range-preset="${key}"]`)){const preset=button.dataset.rangeValue,active=preset==='under-800'?!min.value&&Number(max.value)===800000:preset==='800-1100'?Number(min.value)===800000&&Number(max.value)===1100000:preset==='over-1100'?Number(min.value)===1100000&&!max.value:preset==='under-2000'?!min.value&&Number(max.value)===2000:preset==='2000-2500'?Number(min.value)===2000&&Number(max.value)===2500:preset==='over-2500'?Number(min.value)===2500&&!max.value:false;button.setAttribute('aria-pressed',String(active))}}

function homeRoomMatches(value, choice) {
 if (!choice) return true;
 if (!Number.isFinite(value)) return false;
 const minimum = Number.parseInt(choice, 10);
 if (choice.endsWith('+')) return value >= minimum;
 if (choice.includes('–')) return value >= minimum && value <= Number(choice.split('–')[1]);
 return value === minimum;
}

function setHomeFilterVisibility(visible) {
 const panel = $('home-filter-panel');
 panel.hidden = !visible;
 panel.parentElement.classList.toggle('filters-hidden', !visible);
 const toggle = $('home-filter-toggle');
 toggle.textContent = visible ? 'Hide filters' : 'Show filters';
 toggle.setAttribute('aria-expanded', String(visible));
}

function renderHome(){
 if(!data)return;
 const query = $('home-search').value.trim().toLowerCase();
 const builder = $('home-builder').value;
 const controls = $('home-filters');
 const beds = controls.elements.beds.value;
 const baths = controls.elements.baths.value;
 const favorites = $('home-favorites').checked;
 const price = readHomeRange('price');
 const area = readHomeRange('area');
 const properties = [...controls.querySelectorAll('[data-property]')].filter(select => select.value);
 const features = [...controls.querySelectorAll('[data-feature]:checked')];
 const count = [builder, beds, baths, favorites, price.active || price.invalid, area.active || area.invalid]
  .filter(Boolean).length + properties.length + features.length;
 $('home-filter-active').textContent = count + (count === 1 ? ' filter active' : ' filters active');
 $('home-filter-active').hidden = !count;
 const category = new URLSearchParams(location.search).get('category');
 let models = price.invalid || area.invalid ? [] : homeModels().filter(model => {
  const records = category ? model.records.filter(record => record.category === category) : model.records;
  return records.length && (!builder || model.builderId === builder) &&
   (!query || JSON.stringify([model.name, model.builder, model.records.map(r => [r.address, r.fields_search]),modelCommentSearchText(model)]).toLowerCase().includes(query)) &&
   records.some(record => price.matches(homeField(record, 'price'))) &&
   area.matches(homeField(model.model, 'area')) &&
   homeRoomMatches(homeField(model.model, 'beds'), beds) &&
   homeRoomMatches(homeField(model.model, 'baths'), baths) &&
   (!favorites || modelIsFavorite(model.id)) &&
   properties.every(select => String(homeField(model.model, select.dataset.property)) === select.value) &&
   features.every(input => homeField(model.model, input.dataset.feature) === true);
 });
 const sortDetails = sortHomeModels(models, $('home-sort').value, category, price);
 $('home-count').textContent=models.length+' models found';const list=$('home-models');list.replaceChildren();
 const contactMatches=query?(data.contacts||[]).filter(contact=>JSON.stringify([contact.name,contact.organization,contact.role,contact.notes,(data.comments||[]).filter(comment=>comment.entity_type==="contact"&&comment.entity_id===contact.id).map(comment=>comment.body)]).toLowerCase().includes(query)):[];
 if(contactMatches.length){const contacts=el('section',undefined,'home-contact-results');contacts.append(el('h3','Matching contacts'));for(const contact of contactMatches){const open=button(contact.name+' · '+[contact.role,contact.organization].filter(Boolean).join(' · '),()=>openContactModal(contact.id),'btn btn-outline-secondary');contacts.append(open)}list.append(contacts)}
 if(!models.some(m=>m.id===homeSelection))homeSelection=models[0]?.id||null;
 for(const m of models){
  const row=el('article',undefined,'home-model'+(m.id===homeSelection?' is-selected':''));
  const choose=button('',()=>{
   homeSelection=m.id;renderHome();$('home').classList.add('show-inspector');$('home-inspector').focus();
   const url=new URL(location);url.searchParams.set('model',m.id);history.replaceState({},'',url);
  },'home-model-select');
  choose.setAttribute('aria-pressed',String(m.id===homeSelection));
  choose.setAttribute('aria-label','Select '+m.name+', '+m.builder);
  const picture=thumb(m.model); picture.classList.add('home-model-thumb');
  const copy=el('div',undefined,'home-model-copy');
  const title=el('div',undefined,'home-model-heading');
  title.append(el('h3',m.name));
  if(m.id===homeSelection){const selected=el('span',undefined,'home-selected-badge');selected.append(homeIcon('check'),document.createTextNode('Selected'));title.append(selected)}
  copy.append(title,el('p',m.builder));
  const facts=el('div',undefined,'home-model-facts');
  const area=homeField(m.model,'area'),beds=homeField(m.model,'beds'),baths=homeField(m.model,'baths');
  for(const [icon,text] of [
   ['area',Number.isFinite(area)?Number(area).toLocaleString()+' sq ft':null],
   ['bed',Number.isFinite(beds)?beds+' bd':null],['bath',Number.isFinite(baths)?baths+' ba':null]
  ]) if(text){const fact=el('span',undefined,'home-model-fact');fact.append(homeIcon(icon),document.createTextNode(text));facts.append(fact)}
  copy.append(facts);
  const description=modelDescriptionData(m);
  const chips=el('div',undefined,'home-model-chips');
  const cardHighlights=description.highlights.slice(0,3);
  for(const label of cardHighlights) chips.append(el('span',label,'home-model-chip'));
  if(chips.childElementCount)copy.append(chips);
  copy.append(el('p',description.summary,'home-model-description'));
  const sourceRow=el('div',undefined,'home-model-sources');
  sourceRow.append(el('span','Sources','muted'));
  for(const source of description.sources)sourceRow.append(link(source.url,source.title||'Source'));
  if(sortDetails.has(m.id))copy.append(el('small',sortDetails.get(m.id),'home-sort-detail'));
  choose.append(picture,copy);
  const rail=el('div',undefined,'home-model-rail');
  const favorite=modelPrefs(m.id).some(p=>p.reviewer===(data.current_user||reviewers[0])&&p.favourite);
  const favoriteButton=button('',()=>toggleHomeFavorite(m.id),'home-favorite');
  favoriteButton.append(homeIcon('heart'));
  favoriteButton.setAttribute('aria-pressed',String(favorite));
  favoriteButton.setAttribute('aria-label',favorite?'Remove '+m.name+' from '+(data.current_user||reviewers[0])+"'s Munzil favorites":'Add '+m.name+' to '+(data.current_user||reviewers[0])+"'s Munzil favorites");
  favoriteButton.title=(favorite?'Saved in':'Save to')+' '+(data.current_user||reviewers[0])+"'s Munzil favorites";
  if(favorite)favoriteButton.classList.add('is-favorite');
  const score=el('div',undefined,'home-score');
  score.append(el('small','Munzil priority'),el('strong',String(modelScore(m.id))),el('small',modelIsFavorite(m.id)?'Saved by the Munzils':'Not saved'));
  rail.append(favoriteButton,score);row.append(choose,rail);
  if(description.sources.length)row.append(sourceRow);
  list.append(row);
 }
 if(!models.length)list.append(el('p',price.invalid || area.invalid ? 'Check the highlighted filter ranges.' : 'No models match. Try clearing a filter.','home-empty'));
 renderHomeInspector(models.find(m=>m.id===homeSelection));
}
function homeEvidenceCounts(model) {
 const counts = {confirmed: 0, estimated: 0, unknown: 0};
 const confirmed = new Set(['confirmed', 'verified', 'verified_quote', 'primary_source_verified']);
 const estimated = new Set(['advertised', 'advertised_included', 'reported', 'quoted_or_reported', 'optional', 'model_reference', 'model_reference_only', 'builder_standard_unverified', 'best_guess', 'observed']);
 for (const record of model.records) {
  for (const [key, meta] of Object.entries(record.field_meta || {})) {
   const facts = meta.facts || [];
   if (facts.length) {
    for (const fact of facts) {
     if (confirmed.has(fact.status)) counts.confirmed++;
     else if (estimated.has(fact.status)) counts.estimated++;
     else counts.unknown++;
    }
   } else if (meta.status && meta.status !== 'unknown') {
    if (confirmed.has(meta.status)) counts.confirmed++;
    else if (estimated.has(meta.status)) counts.estimated++;
    else counts.unknown++;
   }
  }
 }
 return counts;
}

function renderHomeInspector(m) {
 const panel = $('home-inspector');
 panel.replaceChildren();
 if (!m) {
  panel.append(el('h2', 'No model selected'));
  return;
 }
 const back = button('← Back to models', () => {
  $('home').classList.remove('show-inspector');
  document.querySelector('.home-model.is-selected')?.focus();
 }, 'home-back');
 const title = el('div', undefined, 'home-inspector-title');
 const identity = el('div');
 identity.append(el('h2', m.name), el('p', m.builder));
 const score = el('div', undefined, 'home-inspector-score');
 score.append(el('small', 'Munzil priority'), el('strong', String(modelScore(m.id))), el('small', modelIsFavorite(m.id) ? 'Saved by the Munzils' : 'Not saved'));
 const inspectorActions=el('div',undefined,'home-inspector-actions');
 const favorite=modelPrefs(m.id).some(p=>p.reviewer===(data.current_user||reviewers[0])&&p.favourite);
 const favoriteButton=button('',()=>toggleHomeFavorite(m.id),'home-favorite home-inspector-favorite');
 favoriteButton.append(homeIcon('heart'));
 favoriteButton.setAttribute('aria-pressed',String(favorite));
 favoriteButton.setAttribute('aria-label',favorite?'Remove '+m.name+' from '+(data.current_user||reviewers[0])+"'s Munzil favorites":'Add '+m.name+' to '+(data.current_user||reviewers[0])+"'s Munzil favorites");
 favoriteButton.title=(favorite?'Saved in':'Save to')+' '+(data.current_user||reviewers[0])+"'s Munzil favorites";
 if(favorite)favoriteButton.classList.add('is-favorite');
 inspectorActions.append(favoriteButton);
 const more=el('details',undefined,'home-photo-menu');
 const moreSummary=el('summary');moreSummary.append(homeIcon('more'));moreSummary.setAttribute('aria-label','More model actions');moreSummary.title='More model actions';
 const moreLinks=el('div',undefined,'home-photo-menu-links');
 moreLinks.append(homeLink('/models/'+encodeURIComponent(m.id),'Open model page','home-photo-menu-link'));
 const jump=button('Munzil votes and priority notes',()=>{preferences.open=true;preferences.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',block:'center'});preferences.querySelector('summary')?.focus()},'home-photo-menu-link');
 moreLinks.append(jump);more.append(moreSummary,moreLinks);inspectorActions.append(more);
 title.append(identity,score);
 panel.append(back, title);

 const overview = el('div', undefined, 'home-overview');
 const photo=el('div',undefined,'home-photo-wrap');photo.append(thumb(m.model));
 photo.append(inspectorActions);
 const facts = el('div', undefined, 'home-facts');
 facts.append(el('h3', 'Key facts'));
 for (const [icon, label, value] of [
  ['area','Floor area', homeField(m.model, 'area') ? Number(homeField(m.model, 'area')).toLocaleString() + ' sq ft' : null],
  ['bed','Bedrooms', homeField(m.model, 'beds')],
  ['bath','Bathrooms', homeField(m.model, 'baths')],
  ['garage','Garage', homeField(m.model, 'garage_type')||m.model.garage],
  ['stories','Stories', homeField(m.model, 'storeys')]
 ]) {
  const fact = el('div');
  fact.append(homeIcon(icon),el('span', label), el('strong', val(value)));
  facts.append(fact);
 }
 overview.append(photo, facts);
 panel.append(overview);
 appendModelDescription(panel, m);
 panel.append(el('h3', 'Evidence at a glance'));

 const counts = homeEvidenceCounts(m);
 const evidence = el('div', undefined, 'home-evidence');
 const rows = [
  ['Confirmed', counts.confirmed, 'Verified in primary or official sources', 'confirmed'],
  ['Estimated', counts.estimated, 'Reported or comparable-source information', 'estimated'],
  ['Unknown', counts.unknown, 'Conflicts or details still needing verification', 'unknown']
 ];
 for (const [label, count, description, tone] of rows) {
  const line = el('div');
  line.append(statusBadge(label + ' · ' + count + ' items', tone), el('span', description));
  evidence.append(line);
 }
 panel.append(evidence, el('p', 'Model specifications describe the plan; they do not confirm what is included at a particular address. Published prices may be historical.', 'home-caveat'));

 const actions = el('div', undefined, 'home-actions');
 actions.append(homeLink('/models/' + encodeURIComponent(m.id), 'Open full evidence', 'btn btn-outline-secondary'));
 actions.append(button(selected.has(m.model.id) ? '✓ Added to compare' : '⚖ Add to compare', () => {
  toggle(m.model, !selected.has(m.model.id));
  renderHome();
 }, 'btn btn-primary'));
 panel.append(actions);

 const preferences = el('details', undefined, 'home-disclosure');
 preferences.append(el('summary', 'Munzil favorites, votes & priority notes'), preferenceEditor(m.id));
 panel.append(preferences);
 const records = el('details', undefined, 'home-disclosure');
 records.append(el('summary', 'Evidence · sources and observations'));
 for (const record of m.records) {
  records.append(button(record.category + ' · ' + (record.address || m.name) + ' · ' + cad(record.price), () => detail(record), 'home-record'));
 }
 panel.append(records);
 panel.append(commentPanel('model',m.id));
}
function initHome(){
 if(!data){setTimeout(initHome,100);return}
 for(const b of data.builders)$('home-builder').append(option(b.builder_id,b.builder));
 homeSelection=new URLSearchParams(location.search).get('model');
 const query = new URLSearchParams(location.search);
 $('home-search').value = query.get('q') || '';
 $('home-builder').value = query.get('builder') || '';
 addHomeFilterOptions(homeModels());
 for(const key of ['price','area'])syncHomeRange(key);
 $('home-filters').addEventListener('input', event=>{const key=event.target.id?.match(/^home-(price|area)-(min|max)(?:-slider)?$/)?.[1];if(key){const side=event.target.id.endsWith('-min-slider')||event.target.id.endsWith('-min')?'min':'max';if(event.target.type==='range')$('home-'+key+'-'+side).value=event.target.value;syncHomeRange(key,side)}renderHome()});
 $('home-filters').querySelectorAll('[data-home-range-preset]').forEach(button=>button.addEventListener('click',()=>{const key=button.dataset.homeRangePreset,preset=button.dataset.rangeValue,ranges={"under-800":["",800000],"800-1100":[800000,1100000],"over-1100":[1100000,""],"under-2000":["",2000],"2000-2500":[2000,2500],"over-2500":[2500,""]},range=ranges[preset];if(!range)return;$('home-'+key+'-min').value=range[0];$('home-'+key+'-max').value=range[1];syncHomeRange(key);renderHome()}));
 $('home-filters').addEventListener('reset', () => requestAnimationFrame(renderHome));
 $('home-filters').addEventListener('submit', event => event.preventDefault());
 $('home-search').addEventListener('input', renderHome);
 $('home-search-form').onsubmit=e=>{e.preventDefault();renderHome()};renderHome();
}
setHomeFilterVisibility(!matchMedia('(max-width: 760px)').matches);
$('home-sort').addEventListener('change', renderHome);
$('home-filter-toggle').addEventListener('click', () => setHomeFilterVisibility($('home-filter-panel').hidden));
initHome();
