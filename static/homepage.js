/* Reference-led homepage, using the authenticated catalogue and saved preferences. */
let homeSelection=null;
function homeLink(href,text,cls=''){const a=el('a',text,cls);a.href=href;return a}
function homeModels(){return [...new Set(data.rows.map(r=>r.model_id).filter(Boolean))].map(modelSummary)}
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
 const lower = min.valueAsNumber;
 const upper = max.valueAsNumber;
 const active = Boolean(min.value || max.value);
 const invalid = !min.validity.valid || !max.validity.valid || lower > upper;
 const error = $('home-' + key + '-error');
 error.textContent = lower > upper ? 'Minimum must be at or below maximum.' : 'Enter a non-negative number.';
 error.hidden = !invalid;
 for (const input of [min, max]) input.setAttribute('aria-invalid', String(invalid));
 return {active, invalid, matches: value => !active || (Number.isFinite(value) &&
  (Number.isNaN(lower) || value >= lower) && (Number.isNaN(upper) || value <= upper))};
}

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
   (!query || JSON.stringify([model.name, model.builder, model.records.map(r => [r.address, r.fields_search])]).toLowerCase().includes(query)) &&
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
 if(!models.some(m=>m.id===homeSelection))homeSelection=models[0]?.id||null;
 for(const m of models){const row=el('button',undefined,'home-model'+(m.id===homeSelection?' is-selected':''));row.type='button';row.setAttribute('aria-pressed',String(m.id===homeSelection));const copy=el('div',undefined,'home-model-copy');copy.append(el('h3',m.name),el('p',m.builder),el('small',[m.model.area?m.model.area+' sq ft':'Area unknown',m.model.beds?m.model.beds+' beds':'Beds unknown',m.model.baths?m.model.baths+' baths':'Baths unknown'].join('  ·  ')));if (sortDetails.has(m.id)) copy.append(el('small',sortDetails.get(m.id),'home-sort-detail'));const score=el('div',undefined,'home-score');score.append(el('small','Family priority'),el('strong',String(modelScore(m.id))),el('small',modelIsFavorite(m.id)?'♥ Saved':'Not saved'));row.append(thumb(m.model),copy,score);row.onclick=()=>{homeSelection=m.id;renderHome();$('home').classList.add('show-inspector');$('home-inspector').focus();const url=new URL(location);url.searchParams.set('model',m.id);history.replaceState({},'',url)};list.append(row)}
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
 score.append(el('small', 'Family priority'), el('strong', String(modelScore(m.id))), el('small', modelIsFavorite(m.id) ? 'Saved by family' : 'Not saved'));
 title.append(identity, score);
 panel.append(back, title);

 const overview = el('div', undefined, 'home-overview');
 const facts = el('div', undefined, 'home-facts');
 facts.append(el('h3', 'Key facts'));
 for (const [label, value] of [
  ['Floor area', m.model.area ? m.model.area + ' sq ft' : null],
  ['Bedrooms', m.model.beds],
  ['Bathrooms', m.model.baths],
  ['Garage', m.model.garage],
  ['Stories', homeField(m.model, 'storeys')]
 ]) {
  const fact = el('div');
  fact.append(el('span', label), el('strong', val(value)));
  facts.append(fact);
 }
 overview.append(thumb(m.model), facts);
 panel.append(overview, el('h3', 'Evidence at a glance'));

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
 preferences.append(el('summary', 'Family favorites, votes & comments'), preferenceEditor(m.id));
 panel.append(preferences);
 const records = el('details', undefined, 'home-disclosure');
 records.append(el('summary', 'Evidence · sources and observations'));
 for (const record of m.records) {
  records.append(button(record.category + ' · ' + (record.address || m.name) + ' · ' + cad(record.price), () => detail(record), 'home-record'));
 }
 panel.append(records);
}
function initHome(){
 if(!data){setTimeout(initHome,100);return}
 for(const b of data.builders)$('home-builder').append(option(b.builder_id,b.builder));
 homeSelection=new URLSearchParams(location.search).get('model');
 const query = new URLSearchParams(location.search);
 $('home-search').value = query.get('q') || '';
 $('home-builder').value = query.get('builder') || '';
 addHomeFilterOptions(homeModels());
 $('home-filters').addEventListener('input', renderHome);
 $('home-filters').addEventListener('reset', () => requestAnimationFrame(renderHome));
 $('home-filters').addEventListener('submit', event => event.preventDefault());
 $('home-search').addEventListener('input', renderHome);
 $('home-search-form').onsubmit=e=>{e.preventDefault();renderHome()};renderHome();
}
setHomeFilterVisibility(!matchMedia('(max-width: 760px)').matches);
$('home-sort').addEventListener('change', renderHome);
$('home-filter-toggle').addEventListener('click', () => setHomeFilterVisibility($('home-filter-panel').hidden));
initHome();
