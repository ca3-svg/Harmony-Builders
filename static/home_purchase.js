"use strict";
(() => {
  const csrf = document.querySelector('meta[name="csrf"]')?.content || "";
  const $ = id => document.getElementById(id);
  const node = (tag, text, cls) => {
    const el = document.createElement(tag);
    if (text !== undefined && text !== null) el.textContent = String(text);
    if (cls) el.className = cls;
    if (tag.toLowerCase() === "button" && window.decorateHarmonyAction) window.decorateHarmonyAction(el, text);
    return el;
  };
  function photoCandidates(property){if(Array.isArray(property?.photos)&&property.photos.length)return property.photos.filter(photo=>photo&&typeof photo.url==="string"&&photo.url);return property?.photo_url?[{url:property.photo_url,alt:property.photo_alt||"Property photo"}]:[]}
  function setPhotoFallback(image,candidates,onExhausted=()=>{}){const photos=(Array.isArray(candidates)?candidates:[]).filter(photo=>photo&&typeof photo.url==="string"&&photo.url);let index=-1;image.onerror=()=>loadNext();function loadNext(){index++;if(index>=photos.length){image.onerror=null;onExhausted();return}image.alt=photos[index].alt||"Property photo";image.src=photos[index].url}if(!photos.length){onExhausted();return}loadNext()}
  window.munzilSetPhotoFallback=setPhotoFallback;
  const money = cents => cents == null ? "Price not provided" : new Intl.NumberFormat("en-CA", {style:"currency",currency:"CAD",maximumFractionDigits:0}).format(cents/100);
  const api = async (url, options = {}) => {
    const headers = new Headers(options.headers || {});
    if (options.method && options.method !== "GET") headers.set("X-CSRF-Token", csrf);
    if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
    const response = await fetch(url, {...options, headers});
    let result = {};
    try { result = await response.json(); } catch (_) {}
    if (!response.ok) { const error = new Error(result.error || `Request failed (${response.status})`); error.payload = result; error.status = response.status; throw error; }
    return result;
  };
  const lotContextFields=[
    ["permanent_greenspace","Permanent greenspace",[["unknown","Not assessed"],["adjacent","Beside mapped greenspace"],["nearby","Near mapped greenspace"],["not_nearby","No nearby mapped greenspace"]]],
    ["development_edge","Development edge",[["unknown","Not assessed"],["current_field_edge","Field edge today"],["not_edge","Not on the edge"]]],
    ["west_mountain_view","West / mountain view",[["unknown","Not assessed"],["candidate","Potential"],["verified","Observed and confirmed"],["blocked","Obstructed"]],true],
    ["lake_view","Lake view",[["unknown","Not assessed"],["candidate","Potential"],["verified","Observed and confirmed"],["blocked","Obstructed"]],true],
    ["surrounding_homes","Homes around this lot",[["unknown","Not assessed"],["open","Open surroundings observed"],["some_sides","Homes on some sides"],["surrounded","Homes on most sides"]]],
    ["west_facing","Lot faces west",[["unknown","Not assessed"],["candidate","Possible west-facing orientation"],["yes","Yes · west-facing observed"],["no","No · other orientation"]]]
  ];
  const lotContextDisplay={unknown:"Not assessed",adjacent:"Beside mapped greenspace",nearby:"Near mapped greenspace",not_nearby:"No nearby mapped greenspace",current_field_edge:"Field edge today · may change",not_edge:"Not on the development edge",candidate:"Potential; verify on site",verified:"Observed and confirmed",blocked:"View is obstructed",open:"Open surroundings observed",some_sides:"Homes on some sides",surrounded:"Homes on most sides",yes:"Yes · west-facing observed",no:"No · not west-facing"};
  function lotContextSummary(parent,property,context){
    parent.replaceChildren();
    const assessment=context?.assessments||{};
    for(const [key,label] of lotContextFields){const value=assessment[key]||{},line=node("p",`${label}: ${lotContextDisplay[value.status||"unknown"]||"Not assessed"}${value.scenario?` · ${value.scenario.replaceAll("_"," ")}`:""}`,"property-outdoor-row");if(value.note)line.append(document.createTextNode(` · ${value.note}`));if(value.source_url){const source=node("a","Source");source.href=value.source_url;source.target="_blank";source.rel="noopener noreferrer";line.append(document.createTextNode(" · "),source)}parent.append(line)}
    parent.append(node("p",`Family rating: ${assessment.family_rating?`${assessment.family_rating} / 5`:"Not rated"}${context?.updated_by_name?` · updated by ${context.updated_by_name}`:""}`,"property-outdoor-rating"));
    if(context?.updated_at)parent.append(node("small",`Updated ${context.updated_at}`,"muted"));
  }
  function lotContextEditor(propertyId,lotFeatureId,stored,onSaved){
    const disclosure=node("details",undefined,"property-lot-context-editor"),summary=node("summary","Edit outdoor setting");disclosure.append(summary);
    const form=node("form",undefined,"lot-context-form"),fields={};form.dataset.contextUpdatedAt=stored?.updated_at||"";
    for(const [key,label,options,hasScenario] of lotContextFields){const field=node("fieldset"),legend=node("legend",label),select=node("select",undefined,"form-select"),row=stored?.assessments?.[key]||{};field.append(legend);for(const [value,text] of options)select.append(new Option(text,value));select.value=row.status||"unknown";select.name=key;const note=node("input",undefined,"form-control");note.type="text";note.maxLength=1000;note.placeholder="Observation note or source URL";note.setAttribute("aria-label",`${label}: note or source URL`);note.value=row.source_url||row.note||"";field.append(select,note);let scenario=null;if(hasScenario){scenario=node("select",undefined,"form-select");scenario.setAttribute("aria-label",`${label} viewing height`);for(const [value,text] of [["","Height not assessed"],["two_storey","2 storey"],["three_storey","3 storey"],["loft","Loft"]])scenario.append(new Option(text,value));scenario.value=row.scenario||"";field.append(scenario)}fields[key]={select,note,scenario};form.append(field)}
    const ratingLabel=node("label","Family rating"),rating=node("select",undefined,"form-select");rating.append(new Option("Not rated",""));for(let n=1;n<=5;n++)rating.append(new Option(`${n} / 5`,String(n)));rating.value=stored?.assessments?.family_rating?String(stored.assessments.family_rating):"";ratingLabel.append(rating);form.append(ratingLabel);
    const familyNote=node("textarea",undefined,"form-control");familyNote.maxLength=1000;familyNote.placeholder="What matters about this lot’s outdoor setting?";familyNote.setAttribute("aria-label","Family note about this lot’s outdoor setting");familyNote.value=stored?.assessments?.family_note||"";form.append(familyNote);
    const actions=node("div",undefined,"lot-context-actions"),save=node("button","Save lot setting","btn btn-primary"),message=node("span",undefined,"muted");save.type="submit";message.setAttribute("role","status");message.setAttribute("aria-live","polite");actions.append(save,message);form.append(actions);
    form.onsubmit=async event=>{event.preventDefault();save.disabled=true;message.textContent="Saving…";const payload={expected_updated_at:form.dataset.contextUpdatedAt||""};for(const [key,field] of Object.entries(fields)){const raw=field.note.value.trim(),isUrl=/^https?:\/\//i.test(raw);payload[key]={status:field.select.value,source_url:isUrl?raw:"",note:isUrl?"":raw,...(field.scenario?{scenario:field.scenario.value}:{})}}payload.family_rating=rating.value?Number(rating.value):null;payload.family_note=familyNote.value.trim();try{const result=await api(`/api/lots/${encodeURIComponent(lotFeatureId)}/context`,{method:"PUT",body:JSON.stringify(payload)});form.dataset.contextUpdatedAt=result.context.updated_at;message.textContent=`Saved · ${result.context.updated_by_name}`;onSaved(result.context)}catch(error){message.textContent=error.message}finally{save.disabled=false}};
    disclosure.append(form);return disclosure;
  }
  const detailAnchor = property => {
    const a = node("a", "Open full review", "btn btn-outline-secondary");
    a.href = `/homes/${encodeURIComponent(property.id)}`;
    return a;
  };
  function evidencePanel(entityType,entityId,items,onSaved){
    const panel=node("details",undefined,"evidence-details");panel.append(node("summary",`Evidence and source notes (${items?.length||0})`));
    for(const item of items||[]){const row=node("article",undefined,"build-project-card");row.append(node("h3",item.title||"Research evidence"),node("p",`${item.evidence_status} · ${item.source_label||"Source not labeled"}${item.observed_at?` · observed ${item.observed_at}`:""} · added by ${item.created_by_name}`,"muted"));if(item.note)row.append(node("p",item.note));if(item.source_url){const a=node("a","Open source");a.href=item.source_url;a.target="_blank";a.rel="noopener noreferrer";row.append(a)}panel.append(row)}
    const form=node("form",undefined,"cost-entry-form"),title=node("input",undefined,"form-control");title.required=true;title.maxLength=160;title.placeholder="Evidence title or claim";title.setAttribute("aria-label","Evidence title");const label=node("input",undefined,"form-control");label.maxLength=160;label.placeholder="Source name";label.setAttribute("aria-label","Evidence source name");const url=node("input",undefined,"form-control");url.type="url";url.placeholder="Source URL (optional)";url.setAttribute("aria-label","Evidence source URL");const observed=node("input",undefined,"form-control");observed.type="date";observed.setAttribute("aria-label","Source observation date");const status=node("select",undefined,"form-select");for(const v of ["unknown","confirmed","estimated","conflict"]){const o=node("option",v);o.value=v;status.append(o)}status.setAttribute("aria-label","Evidence confidence");const note=node("textarea",undefined,"form-control");note.maxLength=3000;note.placeholder="What this source supports, limits, or conflicts with";note.setAttribute("aria-label","Evidence note");const save=node("button","Add evidence","btn btn-outline-secondary");save.type="submit";const feedback=node("span",undefined,"muted");form.append(title,label,url,observed,status,note,save,feedback);form.onsubmit=async e=>{e.preventDefault();save.disabled=true;try{await api("/api/home-purchase-evidence",{method:"POST",body:JSON.stringify({entity_type:entityType,entity_id:entityId,title:title.value,source_label:label.value,source_url:url.value,observed_at:observed.value||null,evidence_status:status.value,note:note.value})});onSaved()}catch(error){feedback.textContent=error.message}finally{save.disabled=false}};panel.append(form);return panel
  }
  const listingTitle = p => p.address_line || (p.listings?.[0]?.mls_number ? `MLS ${p.listings[0].mls_number}` : "Home without a confirmed address");
  const listingSourceTarget = campaign => {
    if (!campaign) return null;
    const houseSigmaSources=[campaign.housesigma_archive?.provenance?.source_url,campaign.history_source_url,latestSnapshot(campaign)?.source_url,campaign.listing_url];
    for(const candidate of houseSigmaSources){
      try{const source=new URL(candidate);if(source.protocol==="https:"&&(source.hostname==="housesigma.com"||source.hostname.endsWith(".housesigma.com")))return {href:source.href,label:"Open on HouseSigma",direct:true}}
      catch(_){}
    }
    if (campaign.listing_url) {
      try {
        const source = new URL(campaign.listing_url);
        if (source.protocol === "https:" && (source.hostname === "realtor.ca" || source.hostname.endsWith(".realtor.ca"))) {
          return {href: source.href, label: "Open on REALTOR.ca", direct: true};
        }
      } catch (_) {}
    }
    return null;
  };
  const stages = [["inbox","Inbox"],["researching","Researching"],["shortlisted","Shortlisted"],["viewing","Viewing"],["due_diligence","Due diligence"],["offer","Offer"],["purchased","Purchased"],["declined","Declined"],["archived","Archived"]];
  let propertyTableSort={key:"address",direction:"asc"},propertyCardSort="newest",propertyFilters={},propertyModalOpener=null,activePropertyModalId=null,ignorePropertyModalPopstate=false,propertySearchTimer=null,propertyRenderRevision=0;
  let propertyCardSize=(()=>{try{return localStorage.getItem("munzil-property-card-size")==="comfortable"?"comfortable":"compact"}catch(_){return"compact"}})();
  const propertyIconPaths={
    pin:"M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0Z M12 10a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Z",
    bed:"M3 18v-8m0 5h18v5m-18-5V8h6a4 4 0 0 1 4 4v1m-4-1h12a3 3 0 0 1 3 3v2",
    bath:"M4 12V6a3 3 0 0 1 6 0v2m-6 4h16v3a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5v-3Zm3 8v2m10-2v2",
    area:"M4 4h16v16H4zM8 8h8v8H8zM4 9h2m-2 6h2m12-6h2m-2 6h2M9 4v2m6-2v2m-6 12v2m6-2v2",
    layers:"m12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5m-18 5 9 5 9-5",
    garage:"M3 10 12 4l9 6v10H3V10Zm5 10v-7h8v7m-8-4h8",
    loft:"M3 11 12 4l9 7M5 10v10h14V10M9 20v-5h6v5M8 10h8",
    lot:"M4 6h16M6 6v12m12-12v12M4 18h16M9 10h6",
    showhome:"m3 10 9-7 9 7v10H3V10Zm6 10v-6h6v6m2-10V3m-2 2h4",
    heart:"M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1.1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8Z",
    comment:"M21 11.5a8.4 8.4 0 0 1-9 8.5 9.5 9.5 0 0 1-4-.9L3 21l1.8-4.6A8.1 8.1 0 0 1 3 11.5 8.4 8.4 0 0 1 12 3a8.4 8.4 0 0 1 9 8.5Z M8 11h8 M8 15h5",
    filter:"M3 5h18l-7 8v5l-4 3v-8L3 5Z",
    sort:"M4 7h12m-12 5h8m-8 5h4m9-9v12m-3-3 3 3 3-3",
    shield:"M12 3 20 6v5c0 5-3.4 8.5-8 10-4.6-1.5-8-5-8-10V6l8-3Zm-3 9 2 2 4-4",
    image:"M4 5h16v14H4z M8 14l2.5-3 2 2 2-3L20 17H4z M9 9h.01",
    upload:"M12 16V4m-4 4 4-4 4 4M4 14v5h16v-5",
    trash:"M4 7h16m-10 4v6m4-6v6M5 7l1 14h12l1-14M9 7V4h6v3",
    link:"M10 13a5 5 0 0 0 7.1 0l2-2a5 5 0 0 0-7.1-7.1l-1.1 1.1m3.1 6a5 5 0 0 0-7.1 0l-2 2a5 5 0 0 0 7.1 7.1l1.1-1.1",
    star:"m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.9L12 3Z",
    dollar:"M12 2v20m5-16c0-2-2-3-5-3S7 4 7 6s2 3 5 4 5 2 5 4-2 4-5 4-5-1-5-3"
  };
  function propertyIcon(name){const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg");svg.classList.add("property-line-icon");svg.setAttribute("viewBox","0 0 24 24");svg.setAttribute("fill","none");svg.setAttribute("stroke","currentColor");svg.setAttribute("stroke-width","1.7");svg.setAttribute("stroke-linecap","round");svg.setAttribute("stroke-linejoin","round");svg.setAttribute("aria-hidden","true");const path=document.createElementNS(ns,"path");path.setAttribute("d",propertyIconPaths[name]||propertyIconPaths.area);svg.append(path);return svg}
  function propertyFact(icon,label,value){const item=node("div",undefined,"property-fact-item");item.append(propertyIcon(icon),node("span",label,"property-fact-label"),node("strong",value,"property-fact-value"));return item}
  function latestSnapshot(campaign){if(campaign?.exa_import)return campaign.exa_import;try{return JSON.parse(campaign?.source_snapshot_json||"{}").exa_import||{}}catch(_){return {}}}
  function displayFields(campaign){return campaign?.display_fields||{...(latestSnapshot(campaign).fields||{}),...(campaign?.manual_overrides||{})}}
  function displayPriceCents(campaign){if(campaign&&Object.prototype.hasOwnProperty.call(campaign,"display_price_cents"))return campaign.display_price_cents;const fields=displayFields(campaign);return campaign?.market_status==="sold"?fields.sold_price_cents:campaign?.asking_price_cents}
  function displayPriceLabel(campaign){if(campaign?.display_price_label)return campaign.display_price_label;if(campaign?.market_status==="sold")return "Sold price";if(["withdrawn","expired"].includes(campaign?.market_status))return "Last asking price";if(["listed","pending"].includes(campaign?.market_status))return "Asking price";return "Price on record"}
  function createPhotoViewer(){
    const dialog=node("dialog",undefined,"munzil-photo-lightbox"),shell=node("div",undefined,"munzil-photo-lightbox-shell"),header=node("header",undefined,"munzil-photo-lightbox-header"),title=node("h2","Listing photos"),close=node("button","×","munzil-photo-lightbox-close"),stage=node("div",undefined,"munzil-photo-lightbox-stage"),image=node("img"),counter=node("span",undefined,"munzil-photo-lightbox-count"),previous=node("button","‹","munzil-photo-lightbox-arrow"),next=node("button","›","munzil-photo-lightbox-arrow"),status=node("p",undefined,"munzil-photo-lightbox-status"),footer=node("footer",undefined,"munzil-photo-lightbox-footer"),source=node("a","Open original listing","munzil-photo-lightbox-source"),thumbs=node("div",undefined,"munzil-photo-lightbox-thumbnails");
    let photos=[],selected=0,returnFocus=null,failedPhotos=new Set();
    dialog.setAttribute("aria-labelledby","munzil-photo-lightbox-title");title.id="munzil-photo-lightbox-title";close.type=previous.type=next.type="button";close.setAttribute("aria-label","Close photo viewer");previous.setAttribute("aria-label","Previous photo");next.setAttribute("aria-label","Next photo");image.alt="";image.decoding="async";image.referrerPolicy="strict-origin";stage.setAttribute("aria-live","off");status.setAttribute("role","status");status.setAttribute("aria-live","polite");thumbs.setAttribute("role","group");thumbs.setAttribute("aria-label","Choose a photo");source.target="_blank";source.rel="noopener noreferrer";source.hidden=true;
    header.append(title,close);stage.append(image,previous,counter,next,status);footer.append(thumbs);shell.append(header,stage,footer);dialog.append(shell);document.body.append(dialog);
    function show(index){if(!photos.length)return;selected=(index+photos.length)%photos.length;const photo=photos[selected],sourceUrl=photo.sourceUrl||dialog.dataset.sourceUrl||"";image.hidden=true;status.textContent="Loading photo…";image.alt=photo.alt||`${title.textContent}, photo ${selected+1}`;image.onload=()=>{image.hidden=false;status.textContent=""};image.onerror=()=>{failedPhotos.add(selected);const thumb=thumbs.querySelectorAll("button")[selected];if(thumb)thumb.hidden=true;image.hidden=true;if(failedPhotos.size<photos.length){status.textContent="Photo unavailable; trying the next saved photo…";for(let step=1;step<photos.length;step++){const nextIndex=(selected+step)%photos.length;if(!failedPhotos.has(nextIndex)){show(nextIndex);return}}}status.textContent="No saved photos could be loaded. Open the original listing to view them."};counter.textContent=`${selected+1} / ${photos.length}`;previous.hidden=next.hidden=photos.length<2;if(sourceUrl){source.href=sourceUrl;footer.append(source)}else{source.removeAttribute("href");source.remove()}thumbs.querySelectorAll("button").forEach((button,i)=>{button.setAttribute("aria-current",String(i===selected));if(i===selected)button.scrollIntoView({block:"nearest",inline:"nearest"})});image.src=photo.url;for(const i of [(selected+1)%photos.length,(selected+photos.length-1)%photos.length])if(i!==selected){const preload=new Image();preload.src=photos[i].url}}
    close.addEventListener("click",()=>dialog.close());previous.addEventListener("click",()=>show(selected-1));next.addEventListener("click",()=>show(selected+1));
    dialog.addEventListener("keydown",event=>{if(event.key==="ArrowRight"){event.preventDefault();show(selected+1)}else if(event.key==="ArrowLeft"){event.preventDefault();show(selected-1)}});
    dialog.addEventListener("click",event=>{if(event.target===dialog)dialog.close()});dialog.addEventListener("close",()=>{if(returnFocus?.isConnected)returnFocus.focus()});
    let pointerStart=null;stage.addEventListener("pointerdown",event=>{if(event.pointerType==="touch")pointerStart={x:event.clientX,y:event.clientY}});stage.addEventListener("pointerup",event=>{if(!pointerStart)return;const dx=event.clientX-pointerStart.x,dy=event.clientY-pointerStart.y;pointerStart=null;if(Math.abs(dx)>48&&Math.abs(dx)>Math.abs(dy))show(selected+(dx<0?1:-1))});
    window.MunzilPhotoViewer={open(items,options={}){photos=(Array.isArray(items)?items:[]).filter(photo=>photo&&typeof photo.url==="string"&&photo.url).map(photo=>({url:photo.url,alt:photo.alt||"",sourceUrl:photo.source_url||""}));if(!photos.length)return false;returnFocus=options.opener?.isConnected?options.opener:document.activeElement;title.textContent=options.title||"Listing photos";dialog.dataset.sourceUrl=options.sourceUrl||"";thumbs.replaceChildren();failedPhotos=new Set();photos.forEach((photo,index)=>{const button=node("button",undefined,"munzil-photo-lightbox-thumb"),thumb=node("img");button.type="button";button.setAttribute("aria-label",`Show photo ${index+1} of ${photos.length}${photo.alt?`: ${photo.alt}`:""}`);thumb.src=photo.url;thumb.alt="";thumb.loading="lazy";thumb.referrerPolicy="strict-origin";thumb.onerror=()=>{button.hidden=true};button.append(thumb);button.addEventListener("click",()=>show(index));thumbs.append(button)});selected=Math.max(0,Math.min(Number(options.initialIndex)||0,photos.length-1));show(selected);dialog.showModal();close.focus();return true},close(){if(dialog.open)dialog.close()}};
  }
  createPhotoViewer();
  function propertyPhotoGallery(property,campaign,propertyTitle="Property",propertyId,onSaved=()=>{}){
    const imported=latestSnapshot(campaign),photos=photoCandidates(property);if(!photos.length&&Array.isArray(imported.photos))photos.push(...imported.photos.filter(photo=>photo&&typeof photo.url==="string"&&photo.url));
    const gallery=node("section",undefined,"property-photo-gallery");gallery.setAttribute("aria-label","Property photos");
    const uploadInput=node("input");uploadInput.type="file";uploadInput.accept="image/jpeg,image/png,image/webp";uploadInput.multiple=true;uploadInput.hidden=true;uploadInput.setAttribute("aria-label","Choose up to five JPEG, PNG or WebP property photos");
    uploadInput.addEventListener("change",async()=>{if(!uploadInput.files?.length)return;if(uploadInput.files.length>5){modalUploadStatus.textContent="Choose up to five photos at a time.";uploadInput.value="";return}const data=new FormData();data.set("entity_type","home_property");data.set("entity_id",propertyId);for(const file of uploadInput.files)data.append("files",file);modalUploadStatus.textContent="Uploading photos…";try{await api("/api/comments",{method:"POST",body:data});modalUploadStatus.textContent="Photos added";await onSaved()}catch(error){modalUploadStatus.textContent=error.message}});
    const addDialog=node("dialog",undefined,"property-photo-add-dialog"),addShell=node("div",undefined,"property-photo-add-shell"),addHeader=node("header",undefined,"property-photo-add-header"),addHeading=node("h2","Add property photos"),closeAdd=node("button","×","property-photo-add-close"),devicePanel=node("section",undefined,"property-photo-add-panel"),urlPanel=node("form",undefined,"property-photo-add-panel property-photo-url-form"),urlInput=node("input",undefined,"form-control"),urlButton=node("button","Find photos","btn btn-primary"),urlStatus=node("span",undefined,"property-photo-action-status"),choosePhotos=node("button","Choose photos","btn btn-primary"),modalUploadStatus=node("span",undefined,"property-photo-action-status");
    addDialog.setAttribute("aria-labelledby",`property-photo-add-title-${propertyId}`);addHeading.id=`property-photo-add-title-${propertyId}`;closeAdd.type="button";closeAdd.title="Close dialog";closeAdd.setAttribute("aria-label","Close photo dialog");closeAdd.addEventListener("click",()=>addDialog.close());addHeader.append(addHeading,closeAdd);
    choosePhotos.type="button";choosePhotos.prepend(propertyIcon("upload"));choosePhotos.addEventListener("click",()=>uploadInput.click());modalUploadStatus.setAttribute("role","status");modalUploadStatus.setAttribute("aria-live","polite");devicePanel.append(node("h3","From your device"),node("p","Choose up to five photos to add to this property."),choosePhotos,uploadInput,modalUploadStatus);
    const urlLabel=node("label","Public listing page URL");urlInput.type="url";urlInput.required=true;urlInput.maxLength=2048;urlInput.placeholder="https://www.realtor.ca/real-estate/…";urlInput.setAttribute("aria-label","Public listing page URL to search for property photos");urlLabel.append(urlInput);urlButton.type="submit";urlStatus.setAttribute("role","status");urlStatus.setAttribute("aria-live","polite");urlPanel.append(node("h3","From a listing page"),node("p","Paste a public listing link and retrieve its available house photos."),urlLabel,urlButton,urlStatus);
    addShell.append(addHeader,devicePanel,urlPanel);addDialog.append(addShell);addDialog.addEventListener("click",event=>{if(event.target===addDialog)addDialog.close()});addDialog.addEventListener("close",()=>{if(addPhotos.isConnected)addPhotos.focus()});
    function openPhotoAdd(){addDialog.showModal();choosePhotos.focus()}
    const addPhotos=node("button","Add photos","property-photo-browse property-photo-add-action"),setDefault=node("button",undefined,"property-photo-browse property-photo-set-default");
    for(const button of [addPhotos,setDefault])button.type="button";
    addPhotos.prepend(propertyIcon("upload"));addPhotos.title="Add photos from your device or a listing page";addPhotos.setAttribute("aria-label",addPhotos.title);addPhotos.addEventListener("click",openPhotoAdd);
    urlPanel.addEventListener("submit",async event=>{event.preventDefault();const source=urlInput.value.trim();let parsed;try{parsed=new URL(source)}catch(_){urlStatus.textContent="Enter a valid listing page URL.";return}if(parsed.protocol!=="https:"||parsed.username||parsed.password){urlStatus.textContent="Use a public HTTPS listing page.";return}urlButton.disabled=true;urlStatus.textContent="Searching the listing page for house photos with Exa…";try{const result=await api(`/api/home-properties/${encodeURIComponent(propertyId)}/photos/scrape`,{method:"POST",body:JSON.stringify({url:source})});urlStatus.textContent=`Found ${result.found} photos · added ${result.added}${result.duplicates?` · ${result.duplicates} already saved`:""}`;await onSaved()}catch(error){urlStatus.textContent=error.message}finally{urlButton.disabled=false}});
    const exterior=/\b(exterior|outside|front elevation|facade|façade|front view)\b/i;photos.sort((a,b)=>Number(Boolean(b.is_default))-Number(Boolean(a.is_default))||Number(exterior.test(b.alt||""))-Number(exterior.test(a.alt||"")));
    const toolbar=node("div",undefined,"property-photo-actions");toolbar.append(addPhotos,setDefault);
    const defaultStatus=node("span",undefined,"property-photo-action-status");defaultStatus.setAttribute("role","status");defaultStatus.setAttribute("aria-live","polite");
    if(!photos.length){setDefault.hidden=true;const empty=node("div",undefined,"property-photo-empty");empty.append(propertyIcon("area"),node("strong","No property photos yet"),node("span","Add photos from a device or public listing page."));if(campaign?.listing_url){const source=node("a","Open original listing");source.href=campaign.listing_url;source.target="_blank";source.rel="noopener noreferrer";empty.append(source)}gallery.append(empty,toolbar,addDialog);return gallery}
    let selected=Math.max(0,photos.findIndex(photo=>photo.is_default));const failedPhotos=new Set(),stage=node("div",undefined,"property-photo-stage"),openPhoto=node("button",undefined,"property-photo-open"),image=node("img"),counter=node("span",undefined,"property-photo-count"),prev=node("button","‹","property-photo-arrow"),next=node("button","›","property-photo-arrow");
    prev.type=next.type="button";openPhoto.type="button";openPhoto.setAttribute("aria-label",`View photo ${selected+1} of ${photos.length}`);prev.setAttribute("aria-label","Previous listing photo");next.setAttribute("aria-label","Next listing photo");image.loading="eager";image.decoding="async";image.referrerPolicy="strict-origin";openPhoto.append(image);stage.append(openPhoto,prev,counter,next);
    const thumbs=node("div",undefined,"property-photo-thumbnails");thumbs.setAttribute("aria-label","Choose a listing photo");
    const buttons=photos.map((photo,index)=>{const button=node("button",undefined,"property-photo-thumb"),thumb=node("img");button.type="button";button.setAttribute("aria-label",`${photo.is_default?"Default photo · ":""}Show listing photo ${index+1}${photo.alt?`: ${photo.alt}`:""}`);thumb.src=photo.url;thumb.alt="";thumb.loading="lazy";thumb.referrerPolicy="strict-origin";thumb.onerror=()=>{button.hidden=true};button.append(thumb);if(photo.is_default)button.append(node("span","Default","property-photo-default-tag"));button.addEventListener("click",()=>show(index));thumbs.append(button);return button});
    const removeUrlPhoto=node("button",undefined,"property-photo-browse property-photo-remove-url");removeUrlPhoto.type="button";removeUrlPhoto.hidden=true;removeUrlPhoto.title="Remove this added photo";removeUrlPhoto.setAttribute("aria-label",removeUrlPhoto.title);removeUrlPhoto.append(propertyIcon("trash"));removeUrlPhoto.addEventListener("click",async()=>{const photo=photos[selected];if(!photo?.photo_id||!window.confirm("Remove this photo from the property?"))return;removeUrlPhoto.disabled=true;defaultStatus.textContent="Removing photo…";try{await api(`/api/home-properties/${encodeURIComponent(propertyId)}/photos/${encodeURIComponent(photo.photo_id)}`,{method:"DELETE"});await onSaved()}catch(error){defaultStatus.textContent=error.message;removeUrlPhoto.disabled=false}});
    function updateDefaultAction(){const photo=photos[selected],isDefault=Boolean(photo?.is_default);setDefault.replaceChildren(propertyIcon("star"),document.createTextNode(isDefault?"Default photo":"Set as default"));setDefault.disabled=isDefault;setDefault.title=isDefault?"This is the photo shown on property cards and map previews":"Use the selected photo on property cards and map previews";setDefault.setAttribute("aria-label",setDefault.title);setDefault.setAttribute("aria-pressed",String(isDefault))}
    setDefault.addEventListener("click",async()=>{const photo=photos[selected];if(!photo||!propertyId)return;setDefault.disabled=true;defaultStatus.textContent="Saving default photo…";try{const result=await api(`/api/home-properties/${encodeURIComponent(propertyId)}/default-photo`,{method:"PUT",body:JSON.stringify({url:photo.url})});photos.forEach(item=>item.is_default=item.url===photo.url);property.default_photo_url=photo.url;defaultStatus.textContent="Default photo saved";updateDefaultAction();buttons.forEach((button,index)=>{button.setAttribute("aria-label",`${photos[index].is_default?"Default photo · ":""}Show listing photo ${index+1}${photos[index].alt?`: ${photos[index].alt}`:""}`)});if(result.property){property.photo_url=result.property.photo_url;property.photos=result.property.photos}onSaved()}catch(error){defaultStatus.textContent=error.message;setDefault.disabled=false}});
    function show(index){selected=(index+photos.length)%photos.length;const photo=photos[selected];image.hidden=false;stage.classList.remove("photo-unavailable");image.alt=photo.alt||`Listing photo ${selected+1}`;openPhoto.setAttribute("aria-label",`View photo ${selected+1} of ${photos.length}${photo.alt?`: ${photo.alt}`:""}`);image.onerror=()=>{failedPhotos.add(selected);buttons[selected].hidden=true;image.hidden=true;if(failedPhotos.size<photos.length){for(let step=1;step<photos.length;step++){const nextIndex=(selected+step)%photos.length;if(!failedPhotos.has(nextIndex)){show(nextIndex);return}}}stage.classList.add("photo-unavailable")};image.onload=()=>{image.hidden=false;stage.classList.remove("photo-unavailable")};counter.textContent=`${selected+1} / ${photos.length}`;buttons.forEach((button,i)=>{button.setAttribute("aria-pressed",String(i===selected));if(i===selected)button.scrollIntoView({block:"nearest",inline:"nearest"})});image.src=photo.url;updateDefaultAction();removeUrlPhoto.hidden=!photo.user_added;removeUrlPhoto.disabled=false}
    openPhoto.addEventListener("click",()=>window.MunzilPhotoViewer?.open(photos,{title:`${propertyTitle} photos`,sourceUrl:campaign?.listing_url,initialIndex:selected,opener:openPhoto}));prev.addEventListener("click",()=>show(selected-1));next.addEventListener("click",()=>show(selected+1));
    if(photos.length<2){prev.hidden=true;next.hidden=true;thumbs.hidden=true}const browse=node("button",`View photos · ${photos.length}`,"property-photo-browse");browse.type="button";browse.append(propertyIcon("image"));browse.addEventListener("click",()=>openPhoto.click());toolbar.replaceChildren(addPhotos,browse,setDefault,removeUrlPhoto);const controls=node("div",undefined,"property-photo-controls");controls.append(defaultStatus);gallery.append(stage,thumbs,toolbar,controls,addDialog);show(selected);return gallery;
  }
  function editPropertyDialog(property,campaign,onSaved){
    const dialog=node("dialog",undefined,"property-edit-dialog"),form=node("form",undefined,"property-edit-form"),heading=node("div",undefined,"property-edit-heading"),address=node("fieldset",undefined,"property-edit-group"),facts=node("fieldset",undefined,"property-edit-group"),actions=node("div",undefined,"property-edit-actions"),status=node("span",undefined,"muted");
    heading.append(node("p","PROPERTY RECORD","eyebrow"),node("h2","Edit property details"),node("p","Your edits stay separate from the original listing extraction.","muted"));
    address.append(node("legend","Address and notes"));const addressControls={};
    for(const [key,label,type,max] of [["address_line","Street address","text",300],["unit","Unit","text",80],["city","City","text",120],["region","Province / state","text",80],["postal_code","Postal code","text",24],["parcel_identifier","Parcel identifier","text",120],["notes","Family notes","textarea",2000]]){
      const wrap=node("label",undefined,"property-edit-field");wrap.append(node("span",label));const input=node(type==="textarea"?"textarea":"input",undefined,"form-control");if(type!=="textarea")input.type="text";input.maxLength=max;input.value=property[key]||"";input.name=key;wrap.append(input);addressControls[key]=input;address.append(wrap)
    }
    facts.append(node("legend","Listing facts"));const fields=displayFields(campaign),factControls={};
    const factDefinitions=[["property_type","Property type","text"],["bedrooms","Bedrooms","number"],["bathrooms","Bathrooms","number"],["floor_area_sqft","Interior area (sq ft)","number"],["lot_area_sqft","Lot area (sq ft)","number"],["stories","Stories","number"],["loft","Loft","boolean"],["garage_spaces","Garage spaces","number"],["garage_type","Garage type","text"],["year_built","Year built","number"],["property_tax_annual","Annual property tax","number"],["condo_fee_monthly","Monthly condo fee","number"],["description","Description","textarea"],["features","Features (separate with semicolons)","textarea"]];
    for(const [key,label,type] of factDefinitions){const wrap=node("label",undefined,"property-edit-field");wrap.append(node("span",label));const input=node(type==="textarea"?"textarea":type==="boolean"?"select":"input",undefined,"form-control");if(type==="boolean"){input.append(new Option("Unknown",""),new Option("Yes","true"),new Option("No","false"));input.value=fields[key]===true||fields[key]==="true"?"true":fields[key]===false||fields[key]==="false"?"false":""}else{if(type!=="textarea")input.type=type==="number"?"number":"text";if(type==="number"){input.min="0";input.step=key==="year_built"||["bedrooms","floor_area_sqft","lot_area_sqft","stories","garage_spaces"].includes(key)?"1":"0.1"}input.value=key==="features"?(Array.isArray(fields[key])?fields[key].join("; "):""):(fields[key]??"")}input.name=key;wrap.append(input);factControls[key]=input;facts.append(wrap)}
    const save=node("button","Save changes","btn btn-primary"),cancel=node("button","Cancel","btn btn-outline-secondary");save.type="submit";cancel.type="button";cancel.addEventListener("click",()=>dialog.close());actions.append(save,cancel,status);form.append(heading,address,facts,actions);dialog.append(form);document.body.append(dialog);
    form.addEventListener("submit",async event=>{event.preventDefault();save.disabled=true;status.textContent="Saving…";const body={};for(const [key,input] of Object.entries(addressControls))body[key]=input.value.trim();const manual_overrides={};for(const [key,input] of Object.entries(factControls)){let value=input.value.trim();if(key==="loft")value=value===""?null:value==="true";if(input.type==="number"&&value!=="")value=Number(value);if(key==="features"&&value)value=value.split(";").map(item=>item.trim()).filter(Boolean);const original=key==="features"?(Array.isArray(fields[key])?fields[key].join("; "):""):String(fields[key]??"");if(String(key==="features"&&Array.isArray(value)?value.join("; "):value??"")!==original)manual_overrides[key]=key==="loft"?value:value||null}body.manual_overrides=manual_overrides;try{await api(`/api/home-properties/${encodeURIComponent(property.id)}`,{method:"PUT",body:JSON.stringify(body)});dialog.close();dialog.remove();onSaved()}catch(error){status.textContent=error.message;save.disabled=false}});
    dialog.addEventListener("close",()=>dialog.remove());dialog.showModal();return dialog
  }
  function propertyDuplicatePanel(duplicateCheck){
    const panel=node("section",undefined,"property-duplicate-check"),matches=duplicateCheck?.matches||[];
    if(duplicateCheck?.status==="possible_match"){
      panel.classList.add("has-match");panel.append(propertyIcon("shield"),node("div",undefined,"property-duplicate-copy"));const copy=panel.lastChild;copy.append(node("strong","Possible match in your saved properties"),node("span","Compare the address or MLS before creating another property."));for(const match of matches){const a=node("a",[match.address_line,match.unit,match.city].filter(Boolean).join(" · ")||"Open matching property");a.href=`/homes/${encodeURIComponent(match.property_id)}`;copy.append(a,node("small",`Matched by ${match.methods.join(" and ")}`))}
    }else if(duplicateCheck?.status==="no_match"){
      panel.append(propertyIcon("shield"),node("div",undefined,"property-duplicate-copy"));panel.lastChild.append(node("strong","No exact match in saved Munzil properties"),node("span","Checked available MLS number, listing link, and normalized address."));
    }else{
      panel.classList.add("is-incomplete");panel.append(propertyIcon("shield"),node("div",undefined,"property-duplicate-copy"));panel.lastChild.append(node("strong","Duplicate check incomplete"),node("span","Add an address, MLS number, or listing link to check against your saved properties."));
    }return panel
  }

  function exaListingDetailsPanel(propertyId,campaign,onRefresh=()=>renderHomePropertyDetail(propertyId)){
    if(!campaign?.listing_url)return null;
    const imported=latestSnapshot(campaign);
    const isHouseSigma=imported?.source==="HouseSigma";
    const panel=node("details",undefined,"evidence-details exa-listing-details");
    panel.append(node("summary",`${isHouseSigma?"HouseSigma source details":"Listing source details"}${imported?.retrieved_at?` · retrieved ${new Date(imported.retrieved_at).toLocaleDateString()}`:""}`));
    const header=node("div",undefined,"exa-listing-heading");header.append(node("h2","Details retrieved from the listing page"));
    if(isHouseSigma)header.firstChild.textContent="Captured HouseSigma listing data";
    const update=isHouseSigma?null:node("button",imported?"Refresh details with Exa":"Retrieve details with Exa","btn btn-outline-secondary");if(update)update.type="button";
    const retryNotice=new URLSearchParams(location.search).get("exaImport")==="failed";
    const capture=campaign?.housesigma_archive?.capture||{};
    const sourceDate=campaign?.housesigma_archive?.provenance?.captured_at||imported?.retrieved_at;
    const coverage=campaign?.housesigma_archive?.provenance?.export_coverage_status;
    const feedback=node("p",isHouseSigma?`Captured from HouseSigma ${sourceDate?new Date(sourceDate).toLocaleString():""}. ${coverage?`The source export is marked ${coverage}. `:""}Source-reported details have not been independently verified.`:imported?.retrieved_at?`Retrieved by Exa ${new Date(imported.retrieved_at).toLocaleString()}. Review the original page before relying on its facts.`:retryNotice?"The automatic Exa import did not finish. Retry below to fetch the listing fields.":"This link has not been read by Exa yet.","muted");feedback.setAttribute("role","status");
    if(update)update.onclick=async()=>{update.disabled=true;feedback.textContent="Exa is reading the listing page and extracting its fields…";try{await api(`/api/home-properties/${encodeURIComponent(propertyId)}/exa-import`,{method:"POST",body:"{}"});onRefresh()}catch(error){feedback.textContent=`Exa could not retrieve this page: ${error.message}. You can retry after checking the link or app Exa configuration.`;update.disabled=false}};
    if(update)header.append(update);panel.append(header,feedback);
    if(imported){
      const fields=imported.fields||{};const factLabels=[["property_type","Property type"],["bedrooms","Bedrooms"],["bathrooms","Bathrooms"],["floor_area_sqft","Floor area (sq ft)"],["lot_area_sqft","Lot area (sq ft)"],["stories","Stories"],["garage_spaces","Garage spaces"],["garage_type","Garage"],["year_built","Year built"],["property_tax_annual","Annual property tax"],["condo_fee_monthly","Monthly condo fee"],["listing_date","Listing date"],["parcel_identifier","Parcel identifier"]];
      const facts=factLabels.filter(([key])=>fields[key]!==undefined&&fields[key]!==null&&fields[key]!=="");
      if(facts.length){const grid=node("dl",undefined,"exa-listing-facts");for(const [key,label]of facts){grid.append(node("dt",label),node("dd",fields[key]))}panel.append(grid)}
      if(imported.title)panel.append(node("p",imported.title,"exa-listing-source-title"));
      if(fields.description)panel.append(window.MunzilDescriptions?.render(fields.description,"exa-listing-description")||node("p",fields.description,"exa-listing-description"));
      const sourceFacts=fields.source_facts&&typeof fields.source_facts==="object"?Object.entries(fields.source_facts):[];
      if(sourceFacts.length){const more=node("details",undefined,"property-source-facts");more.append(node("summary",`Additional captured facts (${sourceFacts.length})`));const grid=node("dl",undefined,"exa-listing-facts");for(const [label,value]of sourceFacts){grid.append(node("dt",label),node("dd",String(value)))}more.append(grid);panel.append(more)}
      const history=Array.isArray(fields.listing_history)?fields.listing_history:[];
      if(history.length){const section=node("details",undefined,"property-source-history");section.append(node("summary",`HouseSigma price and status history (${history.length})`));const list=node("ol",undefined,"property-history-list");for(const item of history){const date=item.end_date||item.start_date||"Date not shown",price=item.price_cents!=null?money(item.price_cents):"Price not shown",identity=item.mls_number?` · MLS ${item.mls_number}`:"";list.append(node("li",`${date} · ${item.raw_event||"Listing event"} · ${price}${identity}`))}section.append(list);panel.append(section)}
      const rawText=capture.raw_source?.visiblePageText;
      if(isHouseSigma&&rawText){const raw=node("details",undefined,"property-original-capture");raw.append(node("summary","Original captured page text"));const pre=node("pre",rawText);pre.className="property-captured-text";raw.append(pre);panel.append(raw)}
      if(Array.isArray(fields.features)&&fields.features.length){const features=node("ul",undefined,"exa-listing-features");for(const item of fields.features)features.append(node("li",item));panel.append(features)}
      if(Array.isArray(imported.conflicts)&&imported.conflicts.length){const conflicts=node("details",undefined,"exa-listing-conflicts");conflicts.append(node("summary",`Values that differ from saved details (${imported.conflicts.length})`));for(const item of imported.conflicts)conflicts.append(node("p",`${item.field}: saved ${item.saved}; listing page says ${item.listing_page}. The saved value was kept.`));panel.append(conflicts)}
      const source=node("a","Open original listing page","external-listing-link");source.href=campaign.listing_url;source.target="_blank";source.rel="noopener noreferrer";panel.append(source);
    }
    return panel;
  }

  async function renderUnlocatedMapProperty(propertyId){
    const aside=$("property-map-inspector");if(!aside)return;
    try{const {property}=await api(`/api/home-properties/${encodeURIComponent(propertyId)}`),campaign=property.listings?.[0],details=property.map_location||{},toggle=aside.querySelector(".property-map-sheet-toggle");aside.replaceChildren();if(toggle){aside.append(toggle);aside.classList.add("is-expanded");toggle.setAttribute("aria-expanded","true")}aside.append(node("p","PROPERTY LOCATION","eyebrow"),node("h3",listingTitle(property)));const mapPhotos=photoCandidates(property);if(mapPhotos.length){const image=node("img");image.loading="lazy";image.className="property-map-inspector-photo";aside.append(image);setPhotoFallback(image,mapPhotos,()=>image.remove())}aside.append(node("p",`${property.city||""}${property.region?`, ${property.region}`:""}`.trim(),"muted"),node("p",details.state==="ambiguous"?"Location needs confirmation · several Harmony lots match.":"Location unresolved · no exact Harmony lot match. No map pin was guessed.","property-map-status-summary"),node("p",`Listing status: ${statusDisplay(campaign)} · Review stage: ${property.review?.stage||property.stage||"inbox"}`));if(displayPriceCents(campaign)!=null)aside.append(node("p",`${displayPriceLabel(campaign)}: ${money(displayPriceCents(campaign))}${property.price_per_sqft_cad?` · $${property.price_per_sqft_cad.toLocaleString("en-CA")} / sq ft`:""}`));if(campaign?.mls_number)aside.append(node("p",`MLS ${campaign.mls_system} · ${campaign.mls_number}`));const locate=node("button","Locate this property on the Harmony map","btn btn-outline-secondary");locate.type="button";locate.addEventListener("click",()=>{window.munzilLocationTargetProperty=property.id;aside.append(node("p","Select the correct parcel on the map, review its address, then confirm the parcel location.","property-map-status-summary"));document.querySelector("#property-map [data-map-viewport]")?.focus()});aside.append(locate);if(campaign?.listing_url){const source=node("a","Open original listing");source.href=campaign.listing_url;source.target="_blank";source.rel="noopener noreferrer";aside.append(source)}const open=node("a","Open property","btn btn-outline-secondary");open.href=`/homes/${encodeURIComponent(property.id)}`;aside.append(open);history.pushState({property:property.id},"",`/homes-for-sale?property=${encodeURIComponent(property.id)}`)}catch(error){aside.replaceChildren(node("p",error.message,"error-message"))}
  }

  function normalizedListingStatus(campaign){const raw=String(campaign?.status_info?.status||campaign?.market_status||"unknown").toLowerCase();return raw==="withdrawn"||raw==="expired"?"delisted":raw}
  function statusTitle(status){const value=String(status||"unknown");return value.charAt(0).toUpperCase()+value.slice(1)}
  function statusEffectiveDate(campaign){const value=campaign?.status_info?.effective_date;if(!/^\d{4}-\d{2}-\d{2}$/.test(String(value||"")))return "";return new Intl.DateTimeFormat("en-CA",{year:"numeric",month:"short",day:"numeric",timeZone:"UTC"}).format(new Date(`${value}T00:00:00Z`))}
  function statusDisplay(campaign){const status=normalizedListingStatus(campaign),date=statusEffectiveDate(campaign);return `${statusTitle(status)}${date?` · ${date}`:status==="sold"||status==="delisted"?" · date unknown":""}`}
  function listingObservationActivity(listing,observation){let payload={};try{payload=JSON.parse(observation.payload_json||"{}")}catch(_){}const normalized=value=>{const raw=String(value||"unknown").toLowerCase();return raw==="withdrawn"||raw==="expired"?"delisted":raw};const changes=[];const oldStatus=payload.previous_status;const newStatus=observation.market_status;if(Object.prototype.hasOwnProperty.call(payload,"previous_status")){if(normalized(oldStatus)!==normalized(newStatus))changes.push(`Status: ${statusTitle(normalized(oldStatus))} → ${statusTitle(normalized(newStatus))}`)}else if(observation.event_kind==="manual_update"&&newStatus)changes.push(`Status set to ${statusTitle(normalized(newStatus))}`);const oldPrice=payload.previous_price_cents;const newPrice=observation.price_cents;if(Object.prototype.hasOwnProperty.call(payload,"previous_price_cents")){if(oldPrice!==newPrice)changes.push(`Price: ${money(oldPrice)} → ${money(newPrice)}`)}else if(observation.event_kind==="manual_update"&&newPrice!=null)changes.push(`Price set to ${money(newPrice)}`);const label=changes.length?changes.join(" · "):observation.event_kind==="manual_update"?"Listing details updated":`${statusTitle(normalized(newStatus))}${newPrice!=null?` · ${money(newPrice)}`:""} recorded`;return {date:observation.observed_at,label,detail:listing.mls_number?`MLS ${listing.mls_system||""} ${listing.mls_number}`.trim():"Listing record",actor:payload.changed_by_name||listing.updated_by_name||"Research update",note:payload.note||"",source_url:observation.source_url||listing.listing_url||"",effective_date:payload.effective_date||""}}
  function propertyStatusLabel(property){return normalizedListingStatus(property.listings?.[0])}
  function propertyStageLabel(property){return property.review?.stage||property.stage||"inbox"}
  function propertyShowhomeBadge(){return node("span","SHOW HOME","showhome-badge")}
  function propertyFilterActiveCount(filters=propertyFilters){return Object.entries(filters).filter(([key,value])=>key==="favorites_only"?Boolean(value):String(value??"")!=="").length}
  function propertyRangeMatches(value,min,max){const hasMin=String(min??"")!=="",hasMax=String(max??"")!=="";if(!hasMin&&!hasMax)return true;if(value===null||value===undefined||value===""||!Number.isFinite(Number(value)))return false;const number=Number(value);return(!hasMin||number>=Number(min))&&(!hasMax||number<=Number(max))}
  function propertyMatchesFilters(property,filters=propertyFilters){const campaign=property.listings?.[0],fields=displayFields(campaign),price=displayPriceCents(campaign)==null?null:displayPriceCents(campaign)/100;
    if(filters.status&&(filters.status==="historical"?!["sold","delisted"].includes(propertyStatusLabel(property)):propertyStatusLabel(property)!==filters.status))return false;if(filters.stage&&propertyStageLabel(property)!==filters.stage)return false;if(filters.favorites_only&&!property.is_favorite)return false;if(filters.showhome==="showhome"&&!property.is_showhome)return false;if(filters.showhome==="other"&&property.is_showhome)return false;
    if(filters.property_type&&!String(fields.property_type||"").toLowerCase().includes(filters.property_type.toLowerCase()))return false;
    return propertyRangeMatches(price,filters.price_min,filters.price_max)&&propertyRangeMatches(property.price_per_sqft_cad,filters.ppsf_min,filters.ppsf_max)&&propertyRangeMatches(fields.bedrooms,filters.bedrooms_min,"")&&propertyRangeMatches(fields.bathrooms,filters.bathrooms_min,"")&&propertyRangeMatches(fields.floor_area_sqft,filters.area_min,filters.area_max)&&propertyRangeMatches(fields.lot_area_sqft,filters.lot_min,filters.lot_max)&&propertyRangeMatches(fields.stories,filters.stories_min,filters.stories_max)&&propertyRangeMatches(fields.garage_spaces,filters.garage_min,"")&&propertyRangeMatches(fields.year_built,filters.year_min,filters.year_max)
  }
  function sortCardProperties(properties){const ordered=[...properties],direction=propertyCardSort==="price-desc"||propertyCardSort==="area-desc"?-1:1;const value=p=>{const campaign=p.listings?.[0],fields=displayFields(campaign);if(propertyCardSort==="price-asc"||propertyCardSort==="price-desc")return displayPriceCents(campaign);if(propertyCardSort==="area-desc")return fields.floor_area_sqft==null?null:Number(fields.floor_area_sqft);return Date.parse(p.created_at||campaign?.created_at||campaign?.housesigma_archive?.provenance?.captured_at||latestSnapshot(campaign)?.retrieved_at||"")||null};
    return ordered.sort((a,b)=>{const left=value(a),right=value(b);if(left==null)return right==null?listingTitle(a).localeCompare(listingTitle(b),"en-CA"):1;if(right==null)return -1;if(propertyCardSort==="newest")return (right-left)||listingTitle(a).localeCompare(listingTitle(b),"en-CA");return ((left-right)*direction)||listingTitle(a).localeCompare(listingTitle(b),"en-CA")})
  }
  function resetCardFilters(){propertyFilters={};$("property-filter-form")?.reset();renderHomes()}
  function readCardFilters(form){const values={};for(const element of form.elements){if(!element.name)continue;if(element.name==="favorites_only")values[element.name]=element.checked;else values[element.name]=element.value.trim()}return values}
  function fillCardFilters(form,values){form.reset();for(const element of form.elements){if(!element.name)continue;if(element.name==="favorites_only")element.checked=Boolean(values[element.name]);else if(values[element.name]!=null)element.value=values[element.name]}}
  function propertyTableValue(property,key){
    const campaign=property.listings?.[0],fields=displayFields(campaign);
    const values={address:listingTitle(property),price:displayPriceCents(campaign),ppsf:property.price_per_sqft_cad,bedrooms:fields.bedrooms,bathrooms:fields.bathrooms,area:fields.floor_area_sqft,status:propertyStatusLabel(property),stage:propertyStageLabel(property)};
    return values[key]??null;
  }
  function renderPropertyTable(properties){
    const body=$("home-property-table-body");if(!body)return;body.replaceChildren();
    const direction=propertyTableSort.direction==="asc"?1:-1;
    const ordered=[...properties].sort((a,b)=>{
      const left=propertyTableValue(a,propertyTableSort.key),right=propertyTableValue(b,propertyTableSort.key);
      if(left==null)return right==null?0:1;if(right==null)return -1;
      if(typeof left==="number"&&typeof right==="number")return (left-right)*direction;
      return String(left).localeCompare(String(right),"en-CA",{numeric:true,sensitivity:"base"})*direction;
    });
    for(const property of ordered){
      const campaign=property.listings?.[0],fields=displayFields(campaign),row=node("tr");
      row.dataset.propertyListItem="";row.dataset.propertyId=property.id;row.dataset.marketStatus=propertyStatusLabel(property);row.dataset.reviewStage=propertyStageLabel(property);
      const addressCell=node("th",undefined,"property-table-address");addressCell.scope="row";
      const open=node("button",listingTitle(property),"property-table-open");open.type="button";open.setAttribute("aria-label",`Open ${listingTitle(property)} property review`);open.addEventListener("click",()=>openHomePropertyModal(property.id,open));addressCell.append(open);row.append(addressCell);
      const values=[displayPriceCents(campaign)!=null?money(displayPriceCents(campaign)):"—",property.price_per_sqft_cad!=null?`${money(property.price_per_sqft_cad*100)} / sq ft`:"—",fields.bedrooms??"—",fields.bathrooms??"—",fields.floor_area_sqft!=null?`${Number(fields.floor_area_sqft).toLocaleString("en-CA")} sq ft`:"—",propertyStatusLabel(property),propertyStageLabel(property)];
      values.forEach((value,index)=>{const cell=node("td",value,index===0?"property-table-price":"");if(index===5){cell.replaceChildren(node("span",value,`property-state-badge status-${String(value).toLowerCase().replaceAll(" ","-")}`))}if(index===6){cell.replaceChildren(node("span",String(value).replaceAll("_"," "),"property-stage-badge"))}row.append(cell)});
      if(property.is_showhome)addressCell.append(propertyShowhomeBadge());
      body.append(row);
    }
    document.querySelectorAll("[data-property-sort]").forEach(button=>{const th=button.closest("th"),active=button.dataset.propertySort===propertyTableSort.key;if(th)th.setAttribute("aria-sort",active?(propertyTableSort.direction==="asc"?"ascending":"descending"):"none")});
  }
  function openHomePropertyModal(id,opener=document.activeElement,{pushHistory=true}={}){
    const dialog=$("home-property-modal"),content=$("home-property-modal-content");if(!dialog||!content)return;
    propertyModalOpener=opener;activePropertyModalId=id;
    const property=(window.__munzilProperties||[]).find(item=>item.id===id);$("home-property-modal-title").textContent=property?listingTitle(property):"Property review";
    if(!dialog.open)dialog.showModal();
    if(pushHistory)history.pushState({homePropertyModal:id},"",`${document.body.dataset.initialView==="favorites"?"/favorites":"/homes-for-sale"}?property=${encodeURIComponent(id)}`);
    renderHomePropertyDetail(id,content);$("home-property-modal-close")?.focus();
  }
  function closeHomePropertyModal({fromPopstate=false}={}){
    const dialog=$("home-property-modal");if(!dialog?.open)return;
    const id=activePropertyModalId;dialog.close();activePropertyModalId=null;
    if(!fromPopstate&&history.state?.homePropertyModal===id){ignorePropertyModalPopstate=true;history.back()}
    else if(!fromPopstate&&new URLSearchParams(location.search).has("property"))history.replaceState({},"",document.body.dataset.initialView==="favorites"?"/favorites":"/homes-for-sale");
    if(propertyModalOpener?.isConnected)propertyModalOpener.focus();propertyModalOpener=null;
  }

  async function renderHomes() {
    const list = $("home-property-list");
    if (!list) return;
    const revision=++propertyRenderRevision;
    list.replaceChildren(node("p", "Loading saved properties…", "muted"));
    const params = new URLSearchParams();
    const favoritesOnly=document.body.dataset.initialView==="favorites";
    const q = (["homes-for-sale","favorites"].includes(document.body.dataset.initialView)?($("global-search")?.value||""):"").trim();
    if (q) params.set("q", q);
    if (favoritesOnly) params.set("favorites", "1");
    try {
      const response = await api(`/api/home-properties?${params}`);
      if(revision!==propertyRenderRevision)return;
      const properties=response.properties||[],totalProperties=Number(response.total_count??properties.length);
      window.__munzilProperties=properties;
      const visibleProperties=sortCardProperties(properties.filter(property=>propertyMatchesFilters(property)));
      const resultsNote=$("property-card-result-count");if(resultsNote)resultsNote.textContent=q?`${properties.length} search result${properties.length===1?"":"s"} · ${totalProperties} saved`:favoritesOnly?`Showing ${visibleProperties.length} saved propert${visibleProperties.length===1?"y":"ies"}`:`Showing ${visibleProperties.length} of ${properties.length} properties`;
      const activeBadge=$("property-filter-badge");if(activeBadge){const activeCount=propertyFilterActiveCount();activeBadge.textContent=activeCount?String(activeCount):"";activeBadge.hidden=!activeCount}
      const mapChoices=$("property-map-selection-list");
      if(mapChoices){mapChoices.replaceChildren();const unresolved=node("section",undefined,"unlocated-properties");unresolved.id="unlocated-properties";unresolved.append(node("h3","Unlocated properties"));let unlocatedCount=0;for(const property of properties){const choice=node("button",undefined,"property-result");choice.type="button";choice.dataset.propertyListItem="";choice.dataset.propertyId=property.id;choice.dataset.marketStatus=propertyStatusLabel(property);choice.dataset.reviewStage=property.review?.stage||property.stage||"inbox";const campaign=property.listings?.[0];const title=node("strong",listingTitle(property));const status=node("span",`${statusDisplay(campaign)} · ${property.review?.stage||property.stage||"inbox"}`,"muted");const mapPhotos=photoCandidates(property);if(mapPhotos.length){const photo=node("img");photo.alt="";photo.loading="lazy";photo.className="property-map-list-photo";choice.append(photo);setPhotoFallback(photo,mapPhotos,()=>photo.remove())}choice.append(title,status);const marker=document.querySelector(`#property-map [data-property-marker][data-property-id="${CSS.escape(property.id)}"]`);choice.addEventListener("click",()=>{if(marker){marker.dispatchEvent(new MouseEvent("click",{bubbles:true}))}else renderUnlocatedMapProperty(property.id)});if(marker)mapChoices.append(choice);else{unlocatedCount++;const item=node("button",undefined,"property-result");item.type="button";item.dataset.propertyId=property.id;item.dataset.marketStatus=choice.dataset.marketStatus;item.dataset.reviewStage=choice.dataset.reviewStage;item.append(title.cloneNode(true),node("span",`${property.map_location?.state==="ambiguous"?"Location ambiguous":"Location unresolved"} · ${statusDisplay(campaign)} · ${property.review?.stage||property.stage||"inbox"}`,"muted"));item.addEventListener("click",()=>renderUnlocatedMapProperty(property.id));unresolved.append(item)}}if(!unlocatedCount)unresolved.append(node("p","Every saved property has a unique exact parcel match.","muted"));mapChoices.append(unresolved);window.applyPropertyMapFilters?.()}
      list.replaceChildren();
      if (!properties.length) {
        if(q&&totalProperties){const empty=node("div",undefined,"empty-state property-filter-empty"),clear=node("button","Clear search","btn btn-outline-secondary");empty.append(node("strong",`No properties match “${q}”.`),node("span","Try an address, city, MLS number, builder, model, feature, status, or a note."));clear.type="button";clear.addEventListener("click",()=>{const input=$("global-search");if(input)input.value="";$("global-search-results").hidden=true;renderHomes()});empty.append(clear);list.append(empty)}
        else list.append(node("div", favoritesOnly?"No saved properties yet. Use the heart on any property to add it here.":"No properties saved yet. Add an address or listing link to start a private property review.", "empty-state"));
        renderPropertyTable([]);return;
      }
      if(!visibleProperties.length){const empty=node("div",undefined,"empty-state property-filter-empty");empty.append(node("strong","No properties match these filters."),node("span","Adjust or clear filters to see more homes."));const clear=node("button","Clear filters","btn btn-outline-secondary");clear.type="button";clear.addEventListener("click",()=>resetCardFilters());empty.append(clear);list.append(empty);renderPropertyTable([]);return}
      for (const p of visibleProperties) {
        const campaign=p.listings?.[0],fields=displayFields(campaign),card=node("article",undefined,"property-result property-card");
        card.dataset.propertyId=p.id;card.dataset.propertyListItem="";card.dataset.marketStatus=propertyStatusLabel(p);card.dataset.reviewStage=propertyStageLabel(p);
        const open=node("button",undefined,"property-card-open");open.type="button";open.setAttribute("aria-label",`Open ${listingTitle(p)} property review`);
        const photo=node("span",undefined,"property-card-photo");
        const cardPhotos=photoCandidates(p);if(cardPhotos.length){const image=node("img");image.loading="lazy";image.decoding="async";image.referrerPolicy="strict-origin";photo.append(image);setPhotoFallback(image,cardPhotos,()=>{photo.replaceChildren(propertyIcon("area"),node("span","No photos available"));photo.classList.add("is-empty")})}
        else{photo.append(propertyIcon("area"),node("span","No photo available"));photo.classList.add("is-empty")}
        const body=node("span",undefined,"property-card-body"),identity=node("span",undefined,"property-card-identity");identity.append(node("strong",listingTitle(p)),node("span",[p.city,p.region].filter(Boolean).join(", ")||"Location not provided","muted"));
        const priceLine=node("span",undefined,"property-card-price-line");priceLine.append(node("strong",money(displayPriceCents(campaign))));
        if(p.price_per_sqft_cad!=null){const ppsf=node("span",`${money(p.price_per_sqft_cad*100)} / sq ft`);ppsf.title=`Calculated from ${money(displayPriceCents(campaign))} and ${Number(fields.floor_area_sqft||0).toLocaleString("en-CA")} sq ft interior area`;priceLine.append(ppsf)}
        const facts=node("span",undefined,"property-card-facts");
        for(const [icon,label,value] of [["layers","stories",fields.stories],["bed","bedrooms",fields.bedrooms],["bath","bathrooms",fields.bathrooms],["area","sq ft",fields.floor_area_sqft]])if(value!==undefined&&value!==null&&value!==""){const shown=label==="sq ft"?`${Number(value).toLocaleString("en-CA")} sq ft`:String(value);const fact=node("span",undefined,"property-card-fact");fact.dataset.metric=label;fact.dataset.shortLabel=({stories:"stories",bedrooms:"bd",bathrooms:"ba"})[label]||"";fact.title=`${label}: ${shown}`;fact.setAttribute("aria-label",`${label}: ${shown}`);fact.append(propertyIcon(icon),node("span",shown));facts.append(fact)}if(fields.loft===true){const fact=node("span",undefined,"property-card-fact property-card-loft");fact.dataset.metric="loft";fact.title="Loft: Yes";fact.setAttribute("aria-label","Loft: Yes");fact.append(propertyIcon("loft"),node("span","Loft Yes"));facts.append(fact)}
        const badges=node("span",undefined,"property-card-badges"),statusBadge=node("span",statusDisplay(campaign),`property-state-badge status-${propertyStatusLabel(p).replaceAll(" ","-")}`);if(campaign?.status_info?.date_source)statusBadge.title=`Effective date from ${campaign.status_info.date_source}`;badges.append(statusBadge,node("span",propertyStageLabel(p).replaceAll("_"," "),"property-stage-badge"));if(p.is_showhome)badges.append(propertyShowhomeBadge());
        if(campaign?.mls_number)badges.append(node("span",`MLS ${campaign.mls_number}`,"property-mls-badge"));
        body.append(identity,priceLine,facts,badges);open.append(photo,body);open.addEventListener("click",()=>openHomePropertyModal(p.id,open));
        const favorite=node("button",undefined,"property-card-favorite");favorite.type="button";favorite.setAttribute("aria-label",p.is_favorite?`Remove ${listingTitle(p)} from favorites`:`Save ${listingTitle(p)} as a favorite`);favorite.setAttribute("aria-pressed",String(Boolean(p.is_favorite)));favorite.title=favorite.getAttribute("aria-label");favorite.append(propertyIcon("heart"));if(p.is_favorite)favorite.classList.add("is-favorite");favorite.addEventListener("click",async()=>{favorite.disabled=true;try{await api(`/api/home-properties/${encodeURIComponent(p.id)}/favorite`,{method:"PUT",body:JSON.stringify({favorite:!p.is_favorite})});await renderHomes();window.refreshMunzilFavoritesBadge?.()}catch(error){favorite.disabled=false;favorite.title=error.message}});
        card.append(open,favorite);list.append(card);
      }
      renderPropertyTable(visibleProperties);
      window.applyPropertyMapFilters?.();
    } catch (error) { if(revision===propertyRenderRevision)list.replaceChildren(node("p", error.message, "error-message")); }
  }

  async function renderHomeInspector(id) {
    const inspector = $("home-property-inspector");
    if (!inspector) return;
    try {
      const {property:p} = await api(`/api/home-properties/${encodeURIComponent(id)}`);
      inspector.replaceChildren();
      inspector.append(node("p", "PROPERTY REVIEW", "eyebrow"), node("h2", listingTitle(p)));
      const sub = [p.unit,p.city,p.region,p.postal_code].filter(Boolean).join(" · ");
      if (sub) inspector.append(node("p", sub, "muted"));
      const stage = node("select", undefined, "form-select property-stage-select");
      stage.setAttribute("aria-label", "Property review stage");
      for (const [value,label] of stages) { const option=node("option",label);option.value=value;stage.append(option); }
      stage.value = p.review?.stage || "inbox";
      stage.addEventListener("change", async () => {
        stage.disabled = true;
        try { await api(`/api/home-properties/${encodeURIComponent(id)}/stage`, {method:"PUT", body:JSON.stringify({stage:stage.value})}); }
        catch (error) { stage.value=p.review?.stage || "inbox";inspector.append(node("p",error.message,"error-message")); }
        finally { stage.disabled=false; }
      });
      inspector.append(stage);
      const campaign = p.listings?.[0];
      const facts=node("dl",undefined,"property-facts");
      const addFact=(label,value)=>{const row=node("div");row.append(node("dt",label),node("dd",value));facts.append(row);};
      addFact(displayPriceLabel(campaign),campaign?money(displayPriceCents(campaign)):"Not provided");
      addFact("MLS",campaign?.mls_number ? `${campaign.mls_system} · ${campaign.mls_number}` : "Not provided");
      addFact("Market status",statusDisplay(campaign));
      inspector.append(facts);
      if (campaign?.listing_url) {const a=node("a","Open original listing","external-listing-link");a.href=campaign.listing_url;a.target="_blank";a.rel="noopener noreferrer";inspector.append(a);}
      const counts=node("p",`${p.comments?.length || 0} comments · ${p.contacts?.length || 0} linked contacts · ${p.evidence?.length || 0} evidence items`,"muted");
      inspector.append(counts,detailAnchor(p));
    } catch (error) { inspector.replaceChildren(node("p",error.message,"error-message")); }
  }

  async function renderHomePropertyDetail(id, targetRoot=null) {
    const root=targetRoot||$("home-property-detail-content");
    if (!root) return;
    const refresh=()=>renderHomePropertyDetail(id,root);
    root.replaceChildren(node("p","Loading property review…","muted"));
    try {
      const {property:p}=await api(`/api/home-properties/${encodeURIComponent(id)}`);
      root.replaceChildren();root.className="property-detail-page";
      const back=node("a","← Back to properties","back-link");back.href=document.body.dataset.initialView==="favorites"?"/favorites":"/homes-for-sale";
      const heading=node("div",undefined,"property-detail-heading");
      const identity=node("div",undefined,"property-heading-copy");
      const title=node("h1",listingTitle(p));
      const subtitle=node("p",[p.unit,p.city,p.region,p.postal_code].filter(Boolean).join(" · ") || "Address not yet confirmed","muted");identity.append(node("p","PROPERTY REVIEW","eyebrow"),title,subtitle);if(p.is_showhome)identity.append(propertyShowhomeBadge());
      const deleteProperty=node("button","Delete property review","btn btn-outline-danger");deleteProperty.type="button";
      deleteProperty.onclick=async()=>{if(!window.confirm("Delete this property review and all of its listings, comments, evidence, ratings, offers, costs, and due diligence records? This cannot be undone."))return;deleteProperty.disabled=true;try{await api(`/api/home-properties/${encodeURIComponent(id)}`,{method:"DELETE"});location.href="/homes-for-sale"}catch(error){window.alert(error.message);deleteProperty.disabled=false}};
      const campaign=p.listings?.[0],fields=displayFields(campaign),headingActions=node("div",undefined,"property-heading-actions");
      const statusSummary=node("p",statusDisplay(campaign),"property-detail-status-summary");identity.append(statusSummary);
      const editProperty=node("button","Edit property","btn btn-outline-secondary");editProperty.type="button";editProperty.addEventListener("click",()=>editPropertyDialog(p,campaign,()=>refresh()));
      editProperty.setAttribute("aria-label","Edit property");
      const commentLink=node("a",`Comments (${p.comments?.length||0})`,`btn btn-outline-secondary property-comments-jump`);commentLink.prepend(propertyIcon("comment"));commentLink.setAttribute("aria-label",`Comments, ${p.comments?.length||0}`);commentLink.href="#property-comments";commentLink.addEventListener("click",event=>{event.preventDefault();const comments=root.querySelector("#property-comments");comments?.scrollIntoView({behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth",block:"start"});comments?.querySelector("textarea,button")?.focus({preventScroll:true})});
      const stage=node("select",undefined,"form-select");stage.setAttribute("aria-label","Property review stage");
      for (const [value,label] of stages){const option=node("option",label);option.value=value;stage.append(option)}
      stage.value=p.review?.stage||"inbox";
      stage.onchange=async()=>{try{await api(`/api/home-properties/${encodeURIComponent(id)}/stage`,{method:"PUT",body:JSON.stringify({stage:stage.value})});}catch(e){stage.value=p.review?.stage||"inbox";window.alert(e.message)}};
      stage.classList.add("property-stage-select");stage.setAttribute("aria-label","Property review stage");
      const favorite=node("button",undefined,"property-favorite-toggle btn btn-outline-secondary");favorite.type="button";favorite.setAttribute("aria-pressed",String(Boolean(p.is_favorite)));favorite.setAttribute("aria-label",p.is_favorite?"Remove from favorites":"Add to favorites");favorite.title=p.is_favorite?"Remove from favorites":"Add to favorites";favorite.append(propertyIcon("heart"));if(p.is_favorite)favorite.classList.add("is-favorite");
      favorite.addEventListener("click",async()=>{favorite.disabled=true;try{await api(`/api/home-properties/${encodeURIComponent(id)}/favorite`,{method:"PUT",body:JSON.stringify({favorite:!p.is_favorite})});refresh();window.refreshMunzilFavoritesBadge?.()}catch(error){favorite.disabled=false;favorite.setAttribute("aria-label","Could not update favorite");window.alert(error.message)}});
      const showhomeToggle=node("button",p.is_showhome?"Remove show-home status":"Mark as show home","btn btn-outline-secondary property-showhome-toggle");showhomeToggle.type="button";showhomeToggle.setAttribute("aria-pressed",String(Boolean(p.is_showhome)));showhomeToggle.setAttribute("aria-label",p.is_showhome?"Remove show-home status":"Mark property as a show home");showhomeToggle.title=showhomeToggle.getAttribute("aria-label");showhomeToggle.append(propertyIcon("showhome"));showhomeToggle.onclick=async()=>{showhomeToggle.disabled=true;try{await api(`/api/home-properties/${encodeURIComponent(id)}`,{method:"PUT",body:JSON.stringify({is_showhome:!p.is_showhome})});await refresh()}catch(error){showhomeToggle.disabled=false;window.alert(error.message)}};if(p.is_showhome)showhomeToggle.classList.add("is-active");
      const moreActions=node("details",undefined,"property-more-actions");const moreSummary=node("summary","More actions");moreSummary.setAttribute("aria-label","More actions");moreActions.append(moreSummary,deleteProperty);
      headingActions.append(favorite,showhomeToggle,stage,editProperty,commentLink,moreActions);heading.append(identity,headingActions);
      const photoGallery=propertyPhotoGallery(p,campaign,listingTitle(p),id,refresh);
    const valueCard=node("aside",undefined,"property-value-card");valueCard.append(node("span",displayPriceLabel(campaign),"property-value-label"),node("strong",campaign?money(displayPriceCents(campaign)):"Price not provided","property-asking-price"));
      const statusChip=node("span",campaign?.market_status&&campaign.market_status!=="unknown"?`● ${statusDisplay(campaign)} · source reported`:"● Listing status unknown","property-status-chip");if(campaign?.status_info?.date_source)statusChip.title=`Effective date from ${campaign.status_info.date_source}`;valueCard.append(statusChip);
      const areaValue=fields.floor_area_sqft==null?null:Number(fields.floor_area_sqft);
      const metrics=node("div",undefined,"property-value-metrics");
      const areaMetric=node("div",undefined,"property-value-metric");areaMetric.append(node("span","Interior area","property-value-metric-label"),node("strong",areaValue==null?"Unavailable":`${areaValue.toLocaleString("en-CA",{maximumFractionDigits:2})} sq ft`));metrics.append(areaMetric);
      const ppsfMetric=node("div",undefined,"property-value-metric");ppsfMetric.append(node("span","Price per sq ft","property-value-metric-label"),node("strong",p.price_per_sqft_cad!=null?new Intl.NumberFormat("en-CA",{style:"currency",currency:"CAD",maximumFractionDigits:0}).format(p.price_per_sqft_cad)+" / sq ft":"Unavailable"));metrics.append(ppsfMetric);
      valueCard.append(metrics);
      if(p.price_per_sqft_cad!=null&&areaValue!=null)valueCard.append(node("p",`Calculated from ${displayPriceLabel(campaign).toLowerCase()} ${money(displayPriceCents(campaign))} ÷ ${areaValue.toLocaleString("en-CA",{maximumFractionDigits:2})} sq ft`,"property-value-calculation"));
      else valueCard.append(node("p","Price per sq ft needs a current CAD price and interior area.","property-value-calculation"));
      const mls=node("p",campaign?.mls_number?`MLS ${campaign.mls_system} · ${campaign.mls_number}`:"MLS number not provided","property-mls-line");valueCard.append(mls);
      const realtorTarget=listingSourceTarget(campaign);
      if(realtorTarget){const listingSourceLink=node("a",realtorTarget.label,"external-listing-link property-listing-source-link");listingSourceLink.href=realtorTarget.href;listingSourceLink.target="_blank";listingSourceLink.rel="noopener noreferrer";valueCard.append(listingSourceLink)}
      const compareLink=node("a","Compare property","property-quick-link");compareLink.href=`/compare?property=${encodeURIComponent(id)}`;valueCard.append(compareLink);
      if(campaign?.listing_url){const sourceHistoryLink=node("a","View source history","property-quick-link");sourceHistoryLink.href="#property-source-history";sourceHistoryLink.addEventListener("click",event=>{event.preventDefault();const historyDetails=root.querySelector(".property-source-history"),sourceDetails=root.querySelector(".exa-listing-details");if(historyDetails){if(sourceDetails)sourceDetails.open=true;historyDetails.open=true;historyDetails.scrollIntoView({behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth",block:"start"})}else if(sourceDetails){sourceDetails.open=true;sourceDetails.scrollIntoView({behavior:"smooth",block:"start"})}});valueCard.append(sourceHistoryLink)}
      if(campaign?.listing_url&&!realtorTarget?.direct){const listingLink=node("a","Open original listing","external-listing-link");listingLink.href=campaign.listing_url;listingLink.target="_blank";listingLink.rel="noopener noreferrer";valueCard.append(listingLink)}
      valueCard.append(propertyDuplicatePanel(p.duplicate_check));
      const photoColumn=node("div",undefined,"property-photo-column");photoColumn.append(photoGallery);
      const factsStrip=node("section",undefined,"property-facts-strip");factsStrip.setAttribute("aria-label","Key property facts");
      const factItems=[["bed","Bedrooms",fields.bedrooms], ["bath","Bathrooms",fields.bathrooms], ["layers","Stories",fields.stories], ["loft","Loft",fields.loft===true?"Yes":fields.loft===false?"No":null], ["garage","Garage",fields.garage_spaces!=null?`${fields.garage_spaces} ${fields.garage_type||"spaces"}`:fields.garage_type], ["lot","Lot size",fields.lot_area_sqft!=null?Number(fields.lot_area_sqft).toLocaleString("en-CA",{maximumFractionDigits:2})+" sq ft":null]];
      for(const [icon,label,value]of factItems)if(value!==undefined&&value!==null&&value!=="")factsStrip.append(propertyFact(icon,label,String(value)));
      const hero=node("div",undefined,"property-hero-grid");hero.append(photoColumn,valueCard);
      const descriptionCard=node("section",undefined,"property-details-card panel property-overview-card");descriptionCard.id="property-overview-section";
      descriptionCard.append(node("p","AT A GLANCE","eyebrow"),node("h2","Property overview"));
      const descriptionText=String(fields.description||"");const descriptionBlocks=window.MunzilDescriptions?.parse(descriptionText)||[];
      if(descriptionBlocks.length){const firstBlock=descriptionBlocks[0],longLead=firstBlock.type==="paragraph"&&firstBlock.text.length>340;let leadBlocks=[firstBlock];if(longLead)leadBlocks=[{type:"paragraph",text:firstBlock.text.slice(0,337).replace(/\s+\S*$/,"\u2026")}];descriptionCard.append(window.MunzilDescriptions.renderBlocks(leadBlocks,"property-details-description property-description-lead"));const remaining=longLead?descriptionBlocks:descriptionBlocks.slice(1);if(remaining.length){const fullDescription=node("details",undefined,"property-full-description");fullDescription.append(node("summary","Read full listing description"),window.MunzilDescriptions.renderBlocks(remaining,"property-details-description"));descriptionCard.append(fullDescription)}}
      else descriptionCard.append(node("p","The original listing has not provided a description yet.","muted"));
      if(Array.isArray(fields.features)&&fields.features.length){const featureChips=node("div",undefined,"property-detail-feature-chips property-overview-chips");for(const feature of fields.features.slice(0,6))featureChips.append(node("span",feature));descriptionCard.append(featureChips)}
      const secondaryFacts=[ ["Property type",fields.property_type], ["Style",fields.style], ["Year built",fields.year_built], [`Annual property tax${fields.property_tax_year?` (${fields.property_tax_year})`:""}`,fields.property_tax_annual!=null?money(Number(fields.property_tax_annual)*100):null], ["Monthly maintenance",fields.condo_fee_monthly!=null?money(Number(fields.condo_fee_monthly)*100):null], ["Lot dimensions",fields.lot_size_text], ["Frontage",fields.frontage], ["Basement",fields.basement], ["Total parking spaces",fields.parking_spaces_total], ["Listing brokerage",fields.listing_brokerage], ["Data source",fields.data_source], ["Days on market",fields.days_on_market], ["Property days on market",fields.property_days_on_market], ["Listing date",fields.listing_date], ["Source updated",fields.source_updated_at], ["Market demand",fields.market_demand] ].filter(([,value])=>value!==undefined&&value!==null&&value!=="");
      const detailsCard=node("section",undefined,"property-details-card panel property-record-details");detailsCard.id="property-details-section";detailsCard.append(node("p","PROPERTY FACTS","eyebrow"),node("h2","Details"));
      const visibleFacts=secondaryFacts.slice(0,4),moreFacts=secondaryFacts.slice(4);
      if(visibleFacts.length){const dl=node("dl",undefined,"property-details-facts");for(const [label,value] of visibleFacts)dl.append(node("dt",label),node("dd",String(value)));detailsCard.append(dl)}
      if(moreFacts.length){const extra=node("details",undefined,"property-more-facts");extra.append(node("summary",`Show ${moreFacts.length} more recorded detail${moreFacts.length===1?"":"s"}`));const dl=node("dl",undefined,"property-details-facts");for(const [label,value] of moreFacts)dl.append(node("dt",label),node("dd",String(value)));extra.append(dl);detailsCard.append(extra)}
      if(Array.isArray(fields.features)&&fields.features.length>6){const featureDetails=node("details",undefined,"property-feature-details");featureDetails.append(node("summary",`More features (${fields.features.length-6})`));const chips=node("div",undefined,"property-detail-feature-chips");for(const feature of fields.features.slice(6))chips.append(node("span",feature));featureDetails.append(chips);detailsCard.append(featureDetails)}
      const researchCard=node("aside",undefined,"property-research-status panel");researchCard.append(node("div",undefined,"property-research-heading"));researchCard.firstChild.append(node("h2","Research status"),node("span",`${p.core_coverage?.percent||0}% coverage`,"property-coverage-pill"));
      const progress=node("progress");progress.max=100;progress.value=p.core_coverage?.percent||0;progress.setAttribute("aria-label",`${p.core_coverage?.percent||0}% core record coverage`);researchCard.append(progress,node("p",`${p.core_coverage?.complete||0} of ${p.core_coverage?.total||6} core fields are present. Coverage is not the same as source verification.`,"muted"));
      const evidenceCounts=[ ["confirmed","Confirmed"], ["estimated","Estimated"], ["unknown","Unknown"], ["conflict","Needs review"] ].map(([status,label])=>[status,label,(p.evidence||[]).filter(item=>item.evidence_status===status).length]).filter(([,label,count])=>label!=="Needs review"||count>0);
      const statusList=node("div",undefined,"property-evidence-status-list");for(const [status,label,count] of evidenceCounts){const row=node("div",undefined,`property-evidence-status status-${status}`);row.append(node("span",label),node("strong",`${count} item${count===1?"":"s"}`));statusList.append(row)}
      if(!(p.evidence||[]).length)statusList.append(node("p","No source notes have been reviewed yet.","muted"));researchCard.append(statusList);
      const evidenceEditor=evidencePanel("home_property",id,p.evidence,()=>refresh());evidenceEditor.classList.add("property-evidence-editor");researchCard.append(evidenceEditor);
      researchCard.id="property-research-section";
      const mapSection=node("section",undefined,"property-location-card panel");mapSection.id="property-location-section";mapSection.append(node("h2","Location & lot"));
      const mapDisclosure=node("div",undefined,"property-map-disclosure");
      const locationNeedsConfirmation=p.map_location?.state==="ambiguous"||!p.map_location?.lot_feature_id;
      const mapHeader=node("div",undefined,"property-map-header");
      const mapDisclosureText=node("p",locationNeedsConfirmation?"Lot link needs confirmation · select the correct parcel on the map.":"Lot linked · inspect nearby parcels and availability.","muted property-map-summary");
      const mapToggle=node("button","Collapse map","btn btn-outline-secondary property-map-toggle");mapToggle.type="button";mapToggle.setAttribute("aria-expanded","true");mapHeader.append(mapDisclosureText,mapToggle);mapDisclosure.append(mapHeader);
      const map=node("div",undefined,"lot-map-panel property-detail-map");mapDisclosure.append(map);mapSection.append(mapDisclosure);
      mapSection.classList.add("is-map-expanded");
      const outdoor=node("details",undefined,"property-outdoor-summary");
      const assessedOutdoorFields=context=>lotContextFields.filter(([key])=>context?.assessments?.[key]?.status&&context.assessments[key].status!=="unknown").length;
      const outdoorSummaryTitle=node("summary",`Outdoor setting · ${assessedOutdoorFields(p.lot_context)}/${lotContextFields.length} assessed`);outdoor.append(outdoorSummaryTitle);
      const outdoorSummary=node("div",undefined,"property-outdoor-summary-values");
      if(p.map_location?.lot_feature_id&&p.map_location?.state!=="ambiguous"){
        if(p.lot_context)lotContextSummary(outdoorSummary,p,p.lot_context);else outdoorSummary.append(node("p","No outdoor setting has been assessed for this linked lot yet.","muted"));
        outdoor.append(outdoorSummary);
        const editContext=lotContextEditor(id,p.map_location.lot_feature_id,p.lot_context,saved=>{p.lot_context=saved;outdoorSummaryTitle.textContent=`Outdoor setting · ${assessedOutdoorFields(saved)}/${lotContextFields.length} assessed`;lotContextSummary(outdoorSummary,p,saved);window.dispatchEvent(new CustomEvent("munzil:lot-context-updated",{detail:{lot_feature_id:p.map_location.lot_feature_id,context:saved}}))});
        outdoor.append(editContext);
      }else{outdoorSummaryTitle.textContent="Outdoor setting · waiting for a confirmed lot link";outdoor.append(node("p",p.map_location?.state==="ambiguous"?"This address matches multiple lots. Confirm the correct parcel before using lot-specific setting data.":"No confirmed lot link. Outdoor setting will appear here after the correct parcel is linked.","muted"))}
      mapSection.append(outdoor);
      mapToggle.addEventListener("click",()=>{const expanded=mapSection.classList.toggle("is-map-expanded");mapToggle.setAttribute("aria-expanded",String(expanded));mapToggle.textContent=expanded?"Collapse map":"Expand map"});
      let mapMounted=false;const mountPropertyMap=async()=>{if(mapMounted||!window.MunzilLotMap)return;mapMounted=true;try{const list=await api("/api/home-properties");window.__munzilProperties=list.properties||[];window.MunzilLotMap.mount(map,p.address_line||"",p.id)}catch(_){window.MunzilLotMap.mount(map,p.address_line||"",p.id)}};
      mountPropertyMap();
      const exaPanel=exaListingDetailsPanel(id,campaign,refresh);
      if(exaPanel){exaPanel.id="property-source-history"}
      const decision=node("section",undefined,"journey-panel mb-3");
      decision.append(node("h2","Munzil decision"));
      const average=node("p",p.vote_average==null?"No Munzil rating yet — each signed-in person can save one rating.":`Munzil rating ${p.vote_average.toFixed(1)} / 5 · ${p.votes.length} vote${p.votes.length===1?"":"s"}`,"muted");decision.append(average);
      const ratingEditor=node("details",undefined,"property-rating-editor");ratingEditor.append(node("summary",p.votes?.length?"Update your rating":"Rate this home"));
      const voteForm=node("form",undefined,"cost-entry-form");
      const vote=node("select",undefined,"form-select");vote.setAttribute("aria-label","Your property rating");for(let i=1;i<=5;i++){const o=node("option",`${i} / 5`);o.value=i;vote.append(o)}
      const rationale=node("input",undefined,"form-control");rationale.placeholder="Why does this home fit?";rationale.maxLength=1500;rationale.setAttribute("aria-label","Rating rationale");
      const voteButton=node("button","Save my rating","btn btn-outline-secondary");voteButton.type="submit";const voteStatus=node("span",undefined,"muted");voteForm.append(vote,rationale,voteButton,voteStatus);
      voteForm.onsubmit=async e=>{e.preventDefault();voteButton.disabled=true;try{await api(`/api/home-properties/${encodeURIComponent(id)}/vote`,{method:"PUT",body:JSON.stringify({score:Number(vote.value),rationale:rationale.value})});refresh()}catch(err){voteStatus.textContent=err.message}finally{voteButton.disabled=false}};
      ratingEditor.append(voteForm);decision.append(ratingEditor);
      for(const item of p.votes||[]){decision.append(node("p",`${item.voter_name}: ${item.score}/5${item.rationale?` · ${item.rationale}`:""}`,"muted"))}
      const checklist=node("details",undefined,"evidence-details");checklist.append(node("summary",`Due diligence checklist (${(p.checklist||[]).filter(x=>x.status==="complete"||x.status==="not_applicable").length}/${(p.checklist||[]).length} resolved`));
      for(const item of p.checklist||[]){const row=node("div",undefined,"checklist-row");const label=node("label",item.label);const select=node("select",undefined,"form-select");select.setAttribute("aria-label",`${item.label} status`);for(const [v,l] of [["pending","Not started"],["in_progress","In progress"],["complete","Complete"],["not_applicable","Not applicable"]]){const o=node("option",l);o.value=v;select.append(o)}select.value=item.status;const note=node("input",undefined,"form-control");note.maxLength=1500;note.value=item.note||"";note.placeholder="Finding or follow-up note";note.setAttribute("aria-label",`${item.label} note`);const source=node("input",undefined,"form-control");source.type="url";source.value=item.source_url||"";source.placeholder="Evidence URL (optional)";source.setAttribute("aria-label",`${item.label} evidence URL`);const save=node("button","Save checklist item","btn btn-outline-secondary");save.type="button";const status=node("span",undefined,"muted");save.onclick=async()=>{save.disabled=true;try{await api(`/api/home-properties/${encodeURIComponent(id)}/checklist/${encodeURIComponent(item.checklist_key)}`,{method:"PUT",body:JSON.stringify({status:select.value,note:note.value,source_url:source.value})});status.textContent="Saved"}catch(err){status.textContent=err.message}finally{save.disabled=false}};row.append(label,select,note,source,save,status);checklist.append(row)}
      const catalogue=await api("/api/catalogue"),modelNames=new Map(catalogue.models.map(m=>[m.model_id,m.name]));
      const modelSection=node("details",undefined,"evidence-details");modelSection.append(node("summary",`Possible model matches (${(p.model_links||[]).length})`));
      for(const match of p.model_links||[]){const row=node("p",`${modelNames.get(match.model_id)||"Model unavailable"} · ${match.status}${match.note?` · ${match.note}`:""}`);if(match.source_url){const a=node("a","Source");a.href=match.source_url;a.target="_blank";a.rel="noopener noreferrer";row.append(document.createTextNode(" · "),a)}modelSection.append(row)}
      const modelForm=node("form",undefined,"cost-entry-form"),modelSelect=node("select",undefined,"form-select");modelSelect.required=true;modelSelect.setAttribute("aria-label","Related model");modelSelect.append(node("option","Select possible model"));
      const builders=new Map(catalogue.builders.map(b=>[b.builder_id,b.builder]));for(const m of catalogue.models){const o=node("option",`${m.name} · ${builders.get(m.builder_id)||"Builder unknown"}`);o.value=m.model_id;modelSelect.append(o)}
      const modelNote=node("input",undefined,"form-control");modelNote.maxLength=1000;modelNote.placeholder="Why this match is uncertain or confirmed";modelNote.setAttribute("aria-label","Model match note");
      const modelStatus=node("select",undefined,"form-select");for(const [v,l] of [["suggested","Suggested · unverified"],["confirmed","Confirmed with evidence"]]){const o=node("option",l);o.value=v;modelStatus.append(o)}
      const modelSource=node("input",undefined,"form-control");modelSource.type="url";modelSource.placeholder="Evidence URL (required to confirm)";modelSource.setAttribute("aria-label","Model match evidence URL");
      const matchButton=node("button","Add model match","btn btn-outline-secondary");matchButton.type="submit";const matchStatus=node("span",undefined,"muted");modelForm.append(modelSelect,modelNote,modelStatus,modelSource,matchButton,matchStatus);modelForm.onsubmit=async e=>{e.preventDefault();matchButton.disabled=true;try{await api(`/api/home-properties/${encodeURIComponent(id)}/model-links`,{method:"POST",body:JSON.stringify({model_id:modelSelect.value,status:modelStatus.value,note:modelNote.value,source_url:modelSource.value})});refresh()}catch(err){matchStatus.textContent=err.message}finally{matchButton.disabled=false}};modelSection.append(modelForm);
      const costPanel=node("details",undefined,"evidence-details property-cost-panel");costPanel.append(node("summary","Purchase costs"));costPanel.append(node("p",`Known subtotal ${money(p.known_subtotal_cents)} · estimates ${money(p.estimated_subtotal_cents)} · ${p.unresolved_cost_count} unresolved. This is not an all-in total until unknown costs are resolved.`,"muted"));
      const costList=node("ul",undefined,"property-fact-list");for(const c of p.costs||[]){const row=node("li",`${c.label}: ${c.status==="unknown"?"Unknown":money(c.amount_cents)} · ${c.status} · ${c.basis}`);if(c.source_url){const a=node("a","Source");a.href=c.source_url;a.target="_blank";a.rel="noopener noreferrer";row.append(document.createTextNode(" · "),a)}costList.append(row)}costPanel.append(costList);
      const costForm=node("form",undefined,"cost-entry-form");const costLabel=node("input",undefined,"form-control");costLabel.required=true;costLabel.maxLength=200;costLabel.placeholder="Cost item, e.g. inspection";costLabel.setAttribute("aria-label","Purchase cost label");const costAmount=node("input",undefined,"form-control");costAmount.type="number";costAmount.min="0";costAmount.step="0.01";costAmount.placeholder="CAD amount";costAmount.setAttribute("aria-label","Cost amount in CAD");const costBasis=node("select",undefined,"form-select");for(const v of ["asking","quoted","sold","estimated","user_entered"]){const o=node("option",v.replaceAll("_"," "));o.value=v;costBasis.append(o)}const costState=node("select",undefined,"form-select");for(const v of ["known","estimated","unknown"]){const o=node("option",v);o.value=v;costState.append(o)}const costSource=node("input",undefined,"form-control");costSource.type="url";costSource.placeholder="Source URL (optional)";costSource.setAttribute("aria-label","Cost source URL");const costButton=node("button","Add cost item","btn btn-outline-secondary");costButton.type="submit";const costStatus=node("span",undefined,"muted");costForm.append(costLabel,costAmount,costBasis,costState,costSource,costButton,costStatus);costForm.onsubmit=async e=>{e.preventDefault();costButton.disabled=true;try{await api(`/api/home-properties/${encodeURIComponent(id)}/costs`,{method:"POST",body:JSON.stringify({category:"Purchase costs",label:costLabel.value,amount:costAmount.value||null,basis:costBasis.value,status:costState.value,source_url:costSource.value})});refresh()}catch(err){costStatus.textContent=err.message}finally{costButton.disabled=false}};costPanel.append(costForm);
      const campaigns=node("details",undefined,"evidence-details");campaigns.append(node("summary",`Listing history (${(p.listings||[]).length})`));for(const listing of p.listings||[]){const card=node("div",undefined,"build-project-card");card.append(node("p",`${listing.mls_system||"Listing"} ${listing.mls_number||""} · ${statusDisplay(listing)} · ${displayPriceLabel(listing)}: ${money(displayPriceCents(listing))}`));if(listing.listing_url){const a=node("a","Open source listing");a.href=listing.listing_url;a.target="_blank";a.rel="noopener noreferrer";card.append(a)}for(const observation of listing.observations||[]){let payload={};try{payload=JSON.parse(observation.payload_json||"{}")}catch(_){};card.append(node("p",`${observation.observed_at} · ${observation.event_kind} · ${statusTitle(observation.market_status==="withdrawn"||observation.market_status==="expired"?"delisted":observation.market_status)} · ${money(observation.price_cents)}${payload.previous_status?` (previously ${statusTitle(payload.previous_status)})`:""}${payload.effective_date?` · effective ${payload.effective_date}`:""}`,"muted"))}const edit=node("form",undefined,"cost-entry-form");const editStatus=node("select",undefined,"form-select");for(const v of ["unknown","listed","pending","sold","withdrawn","expired"]){const o=node("option",v==="withdrawn"||v==="expired"?`Delisted · ${v}`:statusTitle(v));o.value=v;editStatus.append(o)}editStatus.value=listing.market_status;editStatus.setAttribute("aria-label",`Market status for MLS ${listing.mls_number||"campaign"}`);const statusField=node("label","Sale status","form-label");statusField.append(editStatus);const editPrice=node("input",undefined,"form-control");editPrice.type="number";editPrice.min="0";editPrice.step="0.01";const listingFields=displayFields(listing);editPrice.value=(listing.market_status==="sold"?listingFields.sold_price_cents:listing.asking_price_cents)==null?"":(listing.market_status==="sold"?listingFields.sold_price_cents:listing.asking_price_cents)/100;editPrice.setAttribute("aria-label",`${listing.market_status==="sold"?"Sold price":"Asking price"} for MLS ${listing.mls_number||"campaign"}`);const priceField=node("label",listing.market_status==="sold"?"Sold price (CAD)":"Asking price (CAD)","form-label");priceField.append(editPrice);editStatus.addEventListener("change",()=>{const sold=editStatus.value==="sold";priceField.firstChild.nodeValue=sold?"Sold price (CAD)":"Asking price (CAD)";editPrice.setAttribute("aria-label",`${sold?"Sold price":"Asking price"} for MLS ${listing.mls_number||"campaign"}`);editPrice.value=(sold?listingFields.sold_price_cents:listing.asking_price_cents)==null?"":(sold?listingFields.sold_price_cents:listing.asking_price_cents)/100});const editUrl=node("input",undefined,"form-control");editUrl.type="url";editUrl.value=listing.listing_url||"";editUrl.setAttribute("aria-label",`Source listing URL for MLS ${listing.mls_number||"campaign"}`);const sourceField=node("label","Source URL","form-label");sourceField.append(editUrl);const editDate=node("input",undefined,"form-control");editDate.type="date";editDate.setAttribute("aria-label",`Sold or delisted effective date for MLS ${listing.mls_number||"campaign"} (optional)`);const dateLabel=node("label","Effective date (optional)","muted");dateLabel.append(editDate);const editNote=node("input",undefined,"form-control");editNote.maxLength=500;editNote.placeholder="Update note or source context (optional)";editNote.setAttribute("aria-label",`Update note for MLS ${listing.mls_number||"campaign"}`);const noteField=node("label","Change note (optional)","form-label");noteField.append(editNote);const editButton=node("button","Record manual update","btn btn-outline-secondary");editButton.type="submit";const editMessage=node("span",undefined,"muted");edit.onsubmit=async e=>{e.preventDefault();editButton.disabled=true;try{await api(`/api/listings/${encodeURIComponent(listing.id)}`,{method:"PUT",body:JSON.stringify({market_status:editStatus.value,asking_price:editPrice.value||null,listing_url:editUrl.value,effective_date:editDate.value||null,note:editNote.value.trim()||"Manual source review"})});refresh()}catch(err){editMessage.textContent=err.message}finally{editButton.disabled=false}};edit.append(statusField,priceField,sourceField,dateLabel,noteField,editButton,editMessage);card.append(edit);const remove=node("button",`Delete ${listing.mls_number?`MLS ${listing.mls_number}`:"this listing"}`,"btn btn-outline-danger");remove.type="button";remove.onclick=async()=>{if(!window.confirm(`Delete this listing${listing.mls_number?` (MLS ${listing.mls_number})`:""}? The property review and its other listings will remain.`))return;remove.disabled=true;try{await api(`/api/listings/${encodeURIComponent(listing.id)}`,{method:"DELETE"});refresh()}catch(error){editMessage.textContent=error.message;remove.disabled=false}};card.append(remove);campaigns.append(card)}
      const listingForm=node("form",undefined,"cost-entry-form");const mlsSystem=node("input",undefined,"form-control");mlsSystem.placeholder="MLS system";mlsSystem.setAttribute("aria-label","MLS system");const mlsNumber=node("input",undefined,"form-control");mlsNumber.placeholder="MLS number";mlsNumber.setAttribute("aria-label","MLS number");const listingUrl=node("input",undefined,"form-control");listingUrl.type="url";listingUrl.placeholder="Original listing URL";listingUrl.setAttribute("aria-label","Original listing URL");const listingPrice=node("input",undefined,"form-control");listingPrice.type="number";listingPrice.min="0";listingPrice.step="0.01";listingPrice.placeholder="Asking price CAD";listingPrice.setAttribute("aria-label","Asking price in CAD");const newStatus=node("select",undefined,"form-select");newStatus.setAttribute("aria-label","Source-reported market status");for(const v of ["unknown","listed","pending","sold","withdrawn","expired"]){const o=node("option",v==="unknown"?"Not verified":v==="withdrawn"||v==="expired"?`Delisted · ${v}`:statusTitle(v));o.value=v;newStatus.append(o)}const listingButton=node("button","Add listing campaign","btn btn-outline-secondary");listingButton.type="submit";const listingStatus=node("span",undefined,"muted");listingForm.append(mlsSystem,mlsNumber,listingUrl,listingPrice,newStatus,listingButton,listingStatus);listingForm.onsubmit=async e=>{e.preventDefault();listingButton.disabled=true;listingStatus.textContent=listingUrl.value?"Retrieving listing details with Exa before adding…":"Saving listing…";try{const saved=await api(`/api/home-properties/${encodeURIComponent(id)}/listings`,{method:"POST",body:JSON.stringify({mls_system:mlsSystem.value,mls_number:mlsNumber.value,listing_url:listingUrl.value,asking_price:listingPrice.value||null,market_status:newStatus.value})});if(listingUrl.value&&saved.exa_import?.status!=="complete"){listingStatus.textContent=`Listing not added because Exa could not retrieve its details: ${saved.exa_import?.message||"Retry from the details panel."}`;listingButton.disabled=false;return}refresh()}catch(err){listingStatus.textContent=`Listing not added because Exa could not retrieve its details: ${err.message}`}finally{listingButton.disabled=false}};campaigns.append(listingForm);
      const offers=node("details",undefined,"evidence-details");offers.append(node("summary",`Offers (${(p.offers||[]).length})`));for(const offer of p.offers||[]){
        const row=node("div",undefined,"checklist-row");
        let conditions=[];try{conditions=JSON.parse(offer.conditions_json||"[]")}catch(_){}
        row.append(node("p",`${money(offer.amount_cents)} · ${offer.status} · ${offer.history?.length||0} recorded status events`));
        if(offer.response_due_at)row.append(node("p",`Response due ${offer.response_due_at}`,"muted"));
        if(conditions.length)row.append(node("p",`Conditions: ${conditions.join(" · ")}`,"muted"));
        const editDetails=node("details",undefined,"evidence-details");editDetails.append(node("summary","Edit offer details"));
        const editForm=node("form",undefined,"cost-entry-form");
        const editAmount=node("input",undefined,"form-control");editAmount.type="number";editAmount.min="0";editAmount.step="0.01";editAmount.value=offer.amount_cents==null?"":offer.amount_cents/100;editAmount.setAttribute("aria-label","Edit offer amount");
        const editDue=node("input",undefined,"form-control");editDue.type="date";editDue.value=offer.response_due_at||"";editDue.setAttribute("aria-label","Edit offer response deadline");
        const editConditions=node("input",undefined,"form-control");editConditions.value=conditions.join("; ");editConditions.maxLength=2000;editConditions.setAttribute("aria-label","Edit offer conditions");
        const editNotes=node("textarea",undefined,"form-control");editNotes.value=offer.notes||"";editNotes.maxLength=2000;editNotes.setAttribute("aria-label","Edit offer notes");
        const saveDetails=node("button","Save offer details","btn btn-outline-secondary");saveDetails.type="submit";const editStatus=node("span",undefined,"muted");
        editForm.append(editAmount,editDue,editConditions,editNotes,saveDetails,editStatus);editForm.onsubmit=async e=>{e.preventDefault();saveDetails.disabled=true;try{await api(`/api/offers/${encodeURIComponent(offer.id)}`,{method:"PUT",body:JSON.stringify({status:offer.status,amount:editAmount.value||null,response_due_at:editDue.value||null,conditions:editConditions.value.split(";").map(x=>x.trim()).filter(Boolean),notes:editNotes.value})});refresh()}catch(err){editStatus.textContent=err.message}finally{saveDetails.disabled=false}};editDetails.append(editForm);
        const allowed={draft:["submitted","withdrawn"],submitted:["countered","accepted","declined","withdrawn","expired"],countered:["submitted","accepted","declined","withdrawn","expired"],accepted:["closed","withdrawn"]};const options=[offer.status,...(allowed[offer.status]||[])];const next=node("select",undefined,"form-select");next.setAttribute("aria-label",`Offer status for ${money(offer.amount_cents)}`);for(const v of options){const o=node("option",v);o.value=v;next.append(o)}next.value=offer.status;
        const update=node("button","Update offer status","btn btn-outline-secondary");update.type="button";const history=node("details",undefined,"evidence-details");history.append(node("summary",`Status history (${offer.history?.length||0})`));for(const h of offer.history||[])history.append(node("p",`${h.from_status||"Created"} → ${h.to_status} · ${h.changed_by_name} · ${h.changed_at}${h.note?` · ${h.note}`:""}`));
        update.onclick=async()=>{update.disabled=true;try{await api(`/api/offers/${encodeURIComponent(offer.id)}`,{method:"PUT",body:JSON.stringify({status:next.value})});refresh()}catch(err){row.append(node("p",err.message,"error-message"))}finally{update.disabled=false}};
        row.append(editDetails,next,update,history);offers.append(row)
      }
      const offerForm=node("form",undefined,"cost-entry-form");const offerAmount=node("input",undefined,"form-control");offerAmount.type="number";offerAmount.min="0";offerAmount.step="0.01";offerAmount.placeholder="Offer amount CAD";offerAmount.setAttribute("aria-label","Offer amount in CAD");const offerDue=node("input",undefined,"form-control");offerDue.type="date";offerDue.setAttribute("aria-label","Offer response deadline");const offerConditions=node("input",undefined,"form-control");offerConditions.placeholder="Conditions, separated by semicolons";offerConditions.maxLength=2000;offerConditions.setAttribute("aria-label","Offer conditions");const offerButton=node("button","Record draft offer","btn btn-outline-secondary");offerButton.type="submit";const offerStatus=node("span",undefined,"muted");offerForm.append(offerAmount,offerDue,offerConditions,offerButton,offerStatus);offerForm.onsubmit=async e=>{e.preventDefault();offerButton.disabled=true;try{await api(`/api/home-properties/${encodeURIComponent(id)}/offers`,{method:"POST",body:JSON.stringify({status:"draft",amount:offerAmount.value||null,campaign_id:campaign?.id||null,response_due_at:offerDue.value||null,conditions:offerConditions.value.split(";").map(x=>x.trim()).filter(Boolean)})});refresh()}catch(err){offerStatus.textContent=err.message}finally{offerButton.disabled=false}};offers.append(offerForm);
      decision.id="property-decision-section";
      checklist.id="property-due-diligence";modelSection.id="property-model-matches";costPanel.id="property-costs";campaigns.id="property-listing-history";offers.id="property-offers";
      const activitySection=node("section",undefined,"property-activity-section panel");activitySection.id="property-activity-section";
      const activityHeading=node("div",undefined,"property-activity-heading");activityHeading.append(node("div",undefined,"property-activity-title"));activityHeading.lastChild.append(node("p","YOUR RESEARCH","eyebrow"),node("h2","Activity & listing history"));
      const addNote=node("button","Add note","btn btn-outline-secondary property-add-note");addNote.type="button";addNote.addEventListener("click",()=>{const comments=root.querySelector("#property-comments");comments?.scrollIntoView({behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth",block:"start"});comments?.querySelector("textarea")?.focus({preventScroll:true})});activityHeading.append(addNote);activitySection.append(activityHeading);
      const timeline=node("ol",undefined,"property-activity-timeline");
      const events=[];for(const listing of p.listings||[]){const observations=listing.observations||[];if(observations.length){for(const observation of observations)events.push(listingObservationActivity(listing,observation))}else events.push({date:listing.updated_at||listing.created_at,label:`${statusDisplay(listing)}${displayPriceCents(listing)!=null?` · ${displayPriceLabel(listing)}: ${money(displayPriceCents(listing))}`:""}`,detail:listing.mls_number?`MLS ${listing.mls_system||""} ${listing.mls_number}`.trim():"Listing record",actor:listing.updated_by_name||"Listing source"})}
      for(const comment of p.comments||[])events.push({date:comment.created_at,label:"Family note",detail:comment.body||comment.comment||"Comment added"});
      events.sort((a,b)=>String(b.date||"").localeCompare(String(a.date||"")));
      if(events.length){for(const event of events.slice(0,8)){const item=node("li",undefined,"property-activity-event");item.append(node("strong",event.label),node("span",event.detail,"muted"));if(event.actor)item.append(node("span",`By ${event.actor}`,"muted"));if(event.note)item.append(node("span",event.note,"property-activity-note"));if(event.effective_date)item.append(node("span",`Effective ${event.effective_date}`,"muted"));if(event.source_url){const source=node("a","Source");source.href=event.source_url;source.target="_blank";source.rel="noopener noreferrer";item.append(source)}item.append(node("time",event.date?dashboardDate(event.date):"Date unavailable","muted"));timeline.append(item)}}else timeline.append(node("li","No activity recorded yet. Listing history and notes will appear here as research progresses.","muted"));activitySection.append(timeline);
      if(exaPanel)activitySection.append(exaPanel);
      const researchTools=node("div",undefined,"property-research-tools");researchTools.append(checklist,modelSection,costPanel,offers);activitySection.append(researchTools,campaigns);
      const householdNotes=node("section",undefined,"property-household-notes panel");householdNotes.id="property-notes-section";householdNotes.append(node("p","HOUSEHOLD NOTES","eyebrow"),node("h2","Contacts & comments"));
      const householdGrid=node("div",undefined,"property-household-grid");
      if(typeof window.contactEntityPanel==="function")householdGrid.append(window.contactEntityPanel("home_property",id));
      if(typeof window.commentPanel==="function"){const comments=window.commentPanel("home_property",id);comments.id="property-comments";householdGrid.append(comments)}householdNotes.append(householdGrid);
      const layout=node("div",undefined,"property-content-layout"),mainColumn=node("div",undefined,"property-main-column"),sideColumn=node("aside",undefined,"property-side-column");
      mainColumn.append(descriptionCard,mapSection,detailsCard,activitySection,householdNotes);
      const nextStep=node("section",undefined,"property-next-step panel");nextStep.append(node("p","FOLLOW-UP","eyebrow"),node("h2","Next step"),node("p","Review due diligence items and confirm key details with reliable sources.","muted"));const checklistLink=node("a","Open due diligence checklist","btn btn-outline-secondary");checklistLink.href="#property-due-diligence";checklistLink.addEventListener("click",()=>{checklist.open=true});nextStep.append(checklistLink);
      sideColumn.append(researchCard,decision,nextStep);layout.append(mainColumn,sideColumn);
      const sectionNav=node("nav",undefined,"property-section-nav");sectionNav.setAttribute("aria-label","Property page sections");for(const [label,target] of [["Overview","property-overview-section"],["Location","property-location-section"],["Details","property-details-section"],["Research","property-research-section"],["Activity","property-activity-section"],["Contacts & comments","property-notes-section"]]){const link=node("a",label);link.href=`#${target}`;sectionNav.append(link)}
      sectionNav.addEventListener("click",event=>{const link=event.target.closest("a[href^='#']");if(!link)return;const target=root.querySelector(link.getAttribute("href"));if(!target)return;event.preventDefault();target.scrollIntoView({behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth",block:"start"});target.tabIndex=-1;target.focus({preventScroll:true})});
      root.append(back,heading,sectionNav,hero,factsStrip,layout);
    } catch(error){root.replaceChildren(node("p",error.message,"error-message"));}
  }

  let listingAlertsRenderVersion=0;
  async function renderListingAlerts(){
    const root=$("listing-alert-content");if(!root)return;const renderVersion=++listingAlertsRenderVersion;
    try{
      const [ruleData,eventData,discovery,candidateData]=await Promise.all([api("/api/listing-watch-rules"),api("/api/listing-notifications"),api("/api/listing-discovery/status"),api("/api/listing-candidates")]);if(renderVersion!==listingAlertsRenderVersion)return;root.replaceChildren();
      const candidateCount=candidateData.candidates.length,statusButton=$("property-import-status"),countBadge=$("property-import-count");
      if(statusButton){statusButton.dataset.state=candidateCount?"available":"empty";const label=candidateCount?`New Properties, ${candidateCount} new result${candidateCount===1?"":"s"}. Open import inbox.`:"New Properties. No new results. Open inbox to search or manage imports.";statusButton.setAttribute("aria-label",label);statusButton.title=label;if(countBadge){countBadge.hidden=!candidateCount;countBadge.textContent=String(candidateCount)}}
      const discoveryPanel=node("section",undefined,"property-import-discovery");
      discoveryPanel.append(node("h3","Harmony listing discovery"));
      const mode=node("p",discovery.reason||"Exa searches the public web for Harmony listings and retrieves page details when a link is added.","muted");discoveryPanel.append(mode);
      if(discovery.last_success_at)discoveryPanel.append(node("p",`Last successful check: ${new Date(discovery.last_success_at).toLocaleString()}. Search results are candidate links, not confirmed active listings.`,"muted"));
      if(discovery.last_error)discoveryPanel.append(node("p",`Last check issue: ${discovery.last_error}`,"error-message"));
      const run=node("button","Find new listings","btn btn-primary");run.type="button";run.disabled=!discovery.configured;run.title=discovery.configured?"Search the web for Harmony listings with Exa":"Configure the app's Exa API key to search and retrieve listing details";
      const runStatus=node("span",undefined,"muted");runStatus.setAttribute("role","status");run.onclick=async()=>{run.disabled=true;runStatus.textContent="Searching the web with Exa…";try{const result=await api("/api/listing-discovery/run",{method:"POST",body:"{}"});runStatus.textContent=`Check complete: ${result.new_count} new link${result.new_count===1?"":"s"}. Add a link to retrieve its listing details.`;await renderListingAlerts()}catch(error){runStatus.textContent=error.message;run.disabled=!discovery.configured}};
      const runActions=node("div",undefined,"property-import-discovery-actions");runActions.append(run,runStatus);discoveryPanel.append(runActions);
      if(candidateCount){root.append(node("h3",`New property results (${candidateCount})`));for(const candidate of candidateData.candidates){const card=node("article",undefined,"build-project-card property-import-candidate");card.append(node("h4",candidate.source_domain),node("p",`Found ${new Date(candidate.first_found_at).toLocaleString()} · listing details not verified yet`,"muted"));const source=node("a","View source listing");source.href=candidate.source_url;source.target="_blank";source.rel="noopener noreferrer";card.append(source);const actions=node("div",undefined,"form-actions");const add=node("button","Retrieve details and review","btn btn-primary");add.type="button";add.onclick=async()=>{add.disabled=true;add.textContent="Retrieving listing details…";try{const result=await api(`/api/listing-candidates/${encodeURIComponent(candidate.id)}/import`,{method:"POST",body:"{}"});let failed=result.exa_import?.status!=="complete";if(failed&&!result.exa_import?.message){add.textContent="Saving retrieved details…";try{await api(`/api/home-properties/${encodeURIComponent(result.property.id)}/exa-import`,{method:"POST",body:"{}"});failed=false}catch(_){failed=true}}location.href=`/homes/${encodeURIComponent(result.property.id)}${failed?"?exaImport=failed":""}`}catch(error){add.disabled=false;add.textContent="Retrieve details and review";card.append(node("p",error.message,"error-message"));const check=error.payload?.duplicate_check;if(error.status===409&&check?.matches?.length){const warning=node("section",undefined,"property-duplicate-check has-match");warning.append(node("strong","Possible existing property — not added"));warning.append(node("p","Compare the saved property before continuing. The candidate remains in your inbox."));for(const match of check.matches){const link=node("a",[match.address_line,match.unit,match.city,match.region].filter(Boolean).join(" · ")||"Open matching property");link.href=`/homes/${encodeURIComponent(match.property_id)}`;warning.append(link,node("small",`Matched by ${match.methods.join(" and ")}`));const attach=node("button","Attach listing to this property","btn btn-outline-secondary");attach.type="button";attach.onclick=async()=>{attach.disabled=true;attach.textContent="Attaching listing…";try{const result=await api(`/api/listing-candidates/${encodeURIComponent(candidate.id)}/import`,{method:"POST",body:JSON.stringify({attach_to_property_id:match.property_id})});location.href=`/homes/${encodeURIComponent(result.property.id)}`}catch(attachError){attach.disabled=false;attach.textContent="Attach listing to this property";warning.append(node("p",attachError.message,"error-message"))}};warning.append(attach)}const hardMatch=check.matches.some(match=>match.methods.some(method=>method==="MLS number"||method==="listing link"));if(hardMatch){warning.append(node("p","The MLS or listing link matches exactly. This candidate cannot be added as a second record; open the saved property to review its listing history."))}else{const separate=node("button","Add as a separate property","btn btn-outline-secondary");separate.type="button";separate.title="Use only after confirming this is a different home";separate.onclick=async()=>{separate.disabled=true;separate.textContent="Adding separate property…";try{const result=await api(`/api/listing-candidates/${encodeURIComponent(candidate.id)}/import`,{method:"POST",body:JSON.stringify({allow_possible_duplicate:true})});location.href=`/homes/${encodeURIComponent(result.property.id)}`}catch(retryError){separate.disabled=false;separate.textContent="Add as a separate property";warning.append(node("p",retryError.message,"error-message"))}};warning.append(separate)};card.append(warning)} }};const dismiss=node("button","Dismiss","btn btn-outline-secondary");dismiss.type="button";dismiss.onclick=async()=>{dismiss.disabled=true;try{await api(`/api/listing-candidates/${encodeURIComponent(candidate.id)}`,{method:"PUT",body:JSON.stringify({action:"dismiss"})});await renderListingAlerts()}catch(error){dismiss.disabled=false;card.append(node("p",error.message,"error-message"))}};actions.append(add,dismiss);card.append(actions);root.append(card)}}else root.append(node("p","No new property results to review. Run a search or add a listing link to retrieve details.","muted property-import-empty"));
      root.append(discoveryPanel);
      const rules=node("p",ruleData.rules.length?`${ruleData.rules.length} saved alert${ruleData.rules.length===1?"":"s"}. Alerts are created when a matching listing is added manually.`:"No saved alerts yet.","muted");root.append(rules);
      for(const rule of ruleData.rules){const row=node("div",undefined,"checklist-row");row.append(node("p",`${rule.name} · ${rule.filters.city||"Any city"} · ${rule.filters.keyword||"Any keyword"} · ${rule.active?"Active":"Paused"}`));const toggle=node("button",rule.active?"Pause alert":"Resume alert","btn btn-outline-secondary");toggle.type="button";toggle.onclick=async()=>{toggle.disabled=true;try{await api(`/api/listing-watch-rules/${encodeURIComponent(rule.id)}`,{method:"PUT",body:JSON.stringify({active:!rule.active})});renderListingAlerts()}catch(err){toggle.disabled=false;row.append(node("p",err.message,"error-message"))}};row.append(toggle);root.append(row)}
      for(const event of eventData.notifications){const row=node("article",undefined,"build-project-card");const title=event.address_line||`MLS ${event.mls_number||"listing"}`;row.append(node("h3",title),node("p",[event.city,event.mls_system,event.mls_number,event.event_kind].filter(Boolean).join(" · "),"muted"));
        const open=node("a","Open property review","btn btn-outline-secondary");open.href=`/homes/${encodeURIComponent(event.property_id)}`;row.append(open);
        for(const [action,label] of [["read","Mark read"],["dismiss","Dismiss"]]){const button=node("button",label,"btn btn-outline-secondary");button.type="button";button.addEventListener("click",async()=>{button.disabled=true;try{await api(`/api/listing-notifications/${encodeURIComponent(event.id)}`,{method:"PUT",body:JSON.stringify({action})});renderListingAlerts()}catch(e){button.disabled=false;row.append(node("p",e.message,"error-message"))}});row.append(button)}
        root.append(row)
      }
    }catch(error){root.replaceChildren(node("p",error.message,"error-message"))}
  }

  async function renderBuildNew() {
    const select=$("build-model-select"),projectsRoot=$("build-project-list");
    if(!select||!projectsRoot)return;
    try {
      const [catalogue,projectData]=await Promise.all([api("/api/catalogue"),api("/api/build-projects")]);
      select.replaceChildren();
      const empty=node("option","Choose a model");empty.value="";select.append(empty);
      const builders=new Map(catalogue.builders.map(b=>[b.builder_id,b.builder]));
      for(const model of catalogue.models){const option=node("option",`${model.name} · ${builders.get(model.builder_id)||"Builder unknown"}`);option.value=model.model_id;select.append(option)}
      projectsRoot.replaceChildren();
      if(!projectData.projects.length){projectsRoot.append(node("p","No build projects yet. Starting a project will save the Munzils’ choices separately from the shared model record.","muted"));return;}
      for(const project of projectData.projects){
        const card=node("article",undefined,"build-project-card");
        const model=catalogue.models.find(m=>m.model_id===project.model_id);
        card.append(node("h3",project.name),node("p",`${model?.name||"Model unavailable"} · ${builders.get(project.builder_id)||"Builder unknown"}`,"muted"),node("span",project.stage,"status-chip"),node("p",`${project.configuration_count} saved configurations`,"muted"));
        const modelLink=node("a","Open model","btn btn-outline-secondary");modelLink.href=`/models/${encodeURIComponent(project.model_id)}`;card.append(modelLink);
        const configLink=node("a","Configure options","btn btn-outline-secondary");configLink.href=`/configure?record=${encodeURIComponent(`model:${project.model_id}`)}&project=${encodeURIComponent(project.id)}`;card.append(configLink);
        const projectLink=node("a","Project details","btn btn-primary");projectLink.href=`/builds/${encodeURIComponent(project.id)}`;card.append(projectLink);
        projectsRoot.append(card);
      }
    } catch(error){projectsRoot.replaceChildren(node("p",error.message,"error-message"));}
  }

  async function renderBuildProjectDetail(id) {
    const root=$("build-project-detail-content");if(!root)return;
    root.replaceChildren(node("p","Loading build project…","muted"));
    try{
      const [projectData,catalogue]=await Promise.all([api(`/api/build-projects/${encodeURIComponent(id)}`),api("/api/catalogue")]);
      const p=projectData.project,model=catalogue.models.find(x=>x.model_id===p.model_id),builder=catalogue.builders.find(x=>x.builder_id===p.builder_id);
      root.replaceChildren();
      const back=node("a","← Back to build projects","back-link");back.href="/build-new";
      const heading=node("div",undefined,"property-detail-heading");heading.append(node("p","BUILD PROJECT","eyebrow"),node("h1",p.name),node("p",`${model?.name||"Model unavailable"} · ${builder?.builder||"Builder unknown"}`,"muted"));
      const stage=node("select",undefined,"form-select property-stage-select");stage.setAttribute("aria-label","Build project stage");
      const projectStages=[["researching","Researching"],["quoting","Getting quotes"],["design","Design"],["contract","Contract"],["construction","Construction"],["possession","Possession"],["complete","Complete"],["paused","Paused"],["declined","Declined"]];
      for(const [value,label]of projectStages){const o=node("option",label);o.value=value;stage.append(o)}stage.value=p.stage;
      stage.onchange=async()=>{try{await api(`/api/build-projects/${encodeURIComponent(id)}`,{method:"PUT",body:JSON.stringify({stage:stage.value})})}catch(e){window.alert(e.message)}};
      const start=node("a","Create a configuration","btn btn-primary");start.href=`/configure?record=${encodeURIComponent(`model:${p.model_id}`)}&project=${encodeURIComponent(p.id)}`;
      const summary=node("section",undefined,"journey-panel property-summary");summary.append(node("h2","Build summary"),stage,node("p",`${p.configurations.length} saved configurations`));
      const total=node("p",`Known costs ${money(p.known_subtotal_cents)} · estimates ${money(p.estimated_subtotal_cents)} · ${p.unresolved_cost_count} unresolved`,"muted");summary.append(total,start);
      const configs=node("section",undefined,"journey-panel mb-3");configs.append(node("h2","Configurations"));
      if(!p.configurations.length)configs.append(node("p","No Munzil configurations saved yet. Start one from this model; additional configurations can be added for different option choices.","muted"));
      for(const cfg of p.configurations){const line=node("article",undefined,"build-project-card");line.append(node("h3",cfg.name),node("p",`Known estimate ${money(cfg.summary?.known_cents)} · ${cfg.summary?.issues?.length||0} unresolved checks`,"muted"));configs.append(line)}
      const costPanel=node("section",undefined,"journey-panel mb-3");costPanel.append(node("h2","Known and unresolved costs"));
      if(!p.costs.length)costPanel.append(node("p","No project costs recorded. A subtotal is not an all-in total until unknown items are resolved.","muted"));
      const costList=node("ul","","property-fact-list");for(const cost of p.costs){const item=node("li",`${cost.label}: ${cost.status==="unknown"?"Unknown":money(cost.amount_cents)} · ${cost.status} · ${cost.basis}`);if(cost.source_url){const a=node("a","Source");a.href=cost.source_url;a.target="_blank";a.rel="noopener noreferrer";item.append(document.createTextNode(" · "),a)}if(cost.note)item.append(node("p",cost.note,"muted"));costList.append(item)}costPanel.append(costList);
      const costForm=node("form",undefined,"cost-entry-form");costForm.append(node("h3","Add a cost item"));
      const label=node("input",undefined,"form-control");label.required=true;label.maxLength=200;label.placeholder="e.g. Lot premium";label.setAttribute("aria-label","Cost item label");
      const amount=node("input",undefined,"form-control");amount.type="number";amount.min="0";amount.step="0.01";amount.placeholder="CAD amount";amount.setAttribute("aria-label","Amount in CAD");
      const basis=node("select",undefined,"form-select");for(const v of ["quoted","estimated","user_entered","asking","sold"]){const o=node("option",v.replaceAll("_"," "));o.value=v;basis.append(o)}
      const costStatus=node("select",undefined,"form-select");for(const v of ["known","estimated","unknown"]){const o=node("option",v);o.value=v;costStatus.append(o)}
      const source=node("input",undefined,"form-control");source.type="url";source.placeholder="Quote or source URL";source.setAttribute("aria-label","Cost or quote source URL");
      const scope=node("textarea",undefined,"form-control");scope.maxLength=2000;scope.placeholder="Quote scope, inclusions, exclusions, and provider";scope.setAttribute("aria-label","Quote scope and inclusions");
      const submit=node("button","Add cost","btn btn-outline-secondary");submit.type="submit";const status=node("span",undefined,"muted");costForm.append(label,amount,basis,costStatus,source,scope,submit,status);
      costForm.onsubmit=async e=>{e.preventDefault();submit.disabled=true;try{await api(`/api/build-projects/${encodeURIComponent(id)}/costs`,{method:"POST",body:JSON.stringify({category:"Build costs",label:label.value,amount:amount.value||null,basis:basis.value,status:costStatus.value,source_url:source.value,note:scope.value})});renderBuildProjectDetail(id)}catch(err){status.textContent=err.message}finally{submit.disabled=false}};
      costPanel.append(costForm);
      root.append(back,heading,summary,evidencePanel("build_project",id,p.evidence,()=>renderBuildProjectDetail(id)),configs,costPanel);
      if(typeof window.contactEntityPanel==="function")root.append(window.contactEntityPanel("build_project",id));
      if(typeof window.commentPanel==="function"){const comments=window.commentPanel("build_project",id);comments.id="comments-build_project-"+id.replace(/[^a-zA-Z0-9_-]/g,"-");root.append(comments)}
    }catch(error){root.replaceChildren(node("p",error.message,"error-message"))}
  }

  function bindHomes() {
    window.confirmPropertyMapLocation=(propertyId,lotFeatureId)=>api(`/api/home-properties/${encodeURIComponent(propertyId)}/map-location`,{method:"PUT",body:JSON.stringify({lot_feature_id:lotFeatureId,confirm:true})});
    window.refreshPropertyMapList=()=>renderHomes();
    const modeButtons={map:$("properties-map-view"),cards:$("properties-cards-view"),table:$("properties-table-view")},mapPanel=$("property-map-mode-panel"),cardsPanel=$("property-list-mode-panel"),tablePanel=$("property-table-mode-panel");
    function setPropertyCardSize(size){propertyCardSize=size==="comfortable"?"comfortable":"compact";const list=$("home-property-list");if(list)list.dataset.cardSize=propertyCardSize;document.querySelectorAll("[data-property-card-size]").forEach(button=>button.setAttribute("aria-pressed",String(button.dataset.propertyCardSize===propertyCardSize)));try{localStorage.setItem("munzil-property-card-size",propertyCardSize)}catch(_){}}
    const cardSort=$("property-card-sort");if(cardSort){cardSort.value=propertyCardSort;cardSort.addEventListener("change",()=>{propertyCardSort=cardSort.value;renderHomes()})}
    const filterDialog=$("property-filter-dialog"),filterForm=$("property-filter-form");$("property-open-filters")?.addEventListener("click",()=>{if(filterForm)fillCardFilters(filterForm,propertyFilters);filterDialog?.showModal()});$("property-filter-close")?.addEventListener("click",()=>filterDialog?.close());filterForm?.addEventListener("submit",event=>{event.preventDefault();propertyFilters=readCardFilters(filterForm);filterDialog.close();syncMapFiltersFromCards();renderHomes()});$("property-filter-reset")?.addEventListener("click",()=>{propertyFilters={};filterForm?.reset();syncMapFiltersFromCards();renderHomes()});
    function syncMapFiltersFromCards(){const status=$("property-market-status-filter"),stage=$("property-review-stage-filter");if(status)status.value=propertyFilters.status||"";if(stage)stage.value=propertyFilters.stage||"";window.applyPropertyMapFilters?.()}
    function setPropertyMode(mode){const selected=["map","cards","table"].includes(mode)?mode:"cards";if(selected==="map")syncMapFiltersFromCards();else if(selected==="cards"){const status=$("property-market-status-filter"),stage=$("property-review-stage-filter");if(status)propertyFilters.status=status.value;if(stage)propertyFilters.stage=stage.value}mapPanel.hidden=selected!=="map";cardsPanel.hidden=selected!=="cards";tablePanel.hidden=selected!=="table";for(const [key,button]of Object.entries(modeButtons)){button?.setAttribute("aria-pressed",String(key===selected));button?.classList.toggle("is-active",key===selected)}if(selected==="map"){const canvas=$("property-map-canvas");if(!canvas.dataset.mapLoaded||canvas.dataset.mapLoaded==="false")window.MunzilLotMap?.mount(canvas,window.munzilSelectedPropertyAddress||"")}else if(selected==="cards")renderHomes()}
    window.setPropertyViewMode=setPropertyMode;
    setPropertyCardSize(propertyCardSize);
    window.applyPropertyMapFilters=function(){const status=$("property-market-status-filter")?.value||"",stage=$("property-review-stage-filter")?.value||"";propertyFilters={...propertyFilters,status:status||"",stage:stage||""};let count=0;document.querySelectorAll("#property-map-selection-list [data-property-id]").forEach(item=>{const itemStatus=item.dataset.marketStatus||"unknown",statusMatch=!status||itemStatus===status||(status==="historical"&&["sold","delisted"].includes(itemStatus)),shown=statusMatch&&(!stage||item.dataset.reviewStage===stage);item.hidden=!shown;if(shown)count++});document.querySelectorAll("[data-property-marker]").forEach(marker=>{const item=document.querySelector(`#property-map-selection-list [data-property-list-item][data-property-id="${CSS.escape(marker.dataset.propertyId)}"]`);marker.dataset.filtered=String(Boolean(item?.hidden))});const countNode=$("property-map-result-count");if(countNode)countNode.textContent=`${count} properties shown`;window.dispatchEvent(new CustomEvent("property-map-filter-changed"))}
    $("property-market-status-filter")?.addEventListener("change",applyPropertyMapFilters);$("property-review-stage-filter")?.addEventListener("change",applyPropertyMapFilters);$("property-map-reset-filters")?.addEventListener("click",()=>{$("property-market-status-filter").value="";$("property-review-stage-filter").value="";document.querySelectorAll("#property-map-canvas [data-context-filter]").forEach(control=>control.value="");applyPropertyMapFilters();document.querySelector("#property-map-canvas .lot-context-clear")?.click()});
    window.addEventListener("property-map-ready",()=>{renderHomes();window.applyPropertyMapFilters?.()});
    window.addEventListener("property-map-selected",event=>{const id=event.detail?.propertyId;if(!id)return;window.munzilSelectedPropertyAddress="";mapPanel.querySelectorAll("[data-property-list-item]").forEach(item=>{const selected=item.dataset.propertyId===id;item.classList.toggle("is-selected",selected);item.setAttribute("aria-current",selected?"true":"false")});history.pushState({property:id},"",`${document.body.dataset.initialView==="favorites"?"/favorites":"/homes-for-sale"}?property=${encodeURIComponent(id)}`)});
    for(const [mode,button]of Object.entries(modeButtons))button?.addEventListener("click",()=>setPropertyMode(mode));
    document.querySelectorAll("[data-property-card-size]").forEach(button=>button.addEventListener("click",()=>setPropertyCardSize(button.dataset.propertyCardSize)));
    document.querySelectorAll("[data-property-sort]").forEach(button=>button.addEventListener("click",()=>{const key=button.dataset.propertySort;propertyTableSort={key,direction:propertyTableSort.key===key&&propertyTableSort.direction==="asc"?"desc":"asc"};renderPropertyTable((window.__munzilProperties||[]).filter(property=>propertyMatchesFilters(property)))}));
    const importDialog=$("property-import-dialog"),importStatus=$("property-import-status"),openImportInbox=()=>{if(!importDialog)return;if(typeof importDialog.showModal==="function")importDialog.showModal();else importDialog.setAttribute("open","")};importStatus?.addEventListener("click",openImportInbox);$("property-import-close")?.addEventListener("click",()=>{if(typeof importDialog?.close==="function")importDialog.close();else importDialog?.removeAttribute("open")});importDialog?.addEventListener("click",event=>{if(event.target===importDialog)importDialog.close()});if(location.hash==="#property-import"||location.hash==="#listing-alerts")openImportInbox();
    const propertyModal=$("home-property-modal");$("home-property-modal-close")?.addEventListener("click",()=>closeHomePropertyModal());$("home-property-modal-back")?.addEventListener("click",()=>closeHomePropertyModal());propertyModal?.addEventListener("cancel",event=>{event.preventDefault();closeHomePropertyModal()});propertyModal?.addEventListener("click",event=>{if(event.target===propertyModal)closeHomePropertyModal()});
    const dialog=$("home-property-dialog"),form=$("home-property-form");
    function openHomePropertyDialog(){if(!dialog)return;try{if(typeof dialog.showModal==="function")dialog.showModal();else dialog.setAttribute("open","")}catch(_){dialog.setAttribute("open","")}}
    function closeHomePropertyDialog(){if(!dialog)return;try{if(typeof dialog.close==="function"&&dialog.open)dialog.close();else dialog.removeAttribute("open")}catch(_){dialog.removeAttribute("open")}}
    $("add-home-property")?.addEventListener("click",openHomePropertyDialog);
    $("close-home-dialog")?.addEventListener("click",closeHomePropertyDialog);
    const watchForm=$("listing-watch-form");watchForm?.addEventListener("submit",async event=>{event.preventDefault();const status=$("listing-watch-status"),button=watchForm.querySelector("button");button.disabled=true;const values=Object.fromEntries(new FormData(watchForm).entries());try{await api("/api/listing-watch-rules",{method:"POST",body:JSON.stringify(values)});watchForm.reset();status.textContent="Alert saved. It checks listings you add here; no outside service is monitored.";renderListingAlerts()}catch(error){status.textContent=error.message}finally{button.disabled=false}});
    renderListingAlerts();
    form?.addEventListener("submit",async event=>{
      event.preventDefault();
      const status=$("home-property-save-status"),button=$("save-home-property");
      button.disabled=true;status.textContent=form.elements.listing_url?.value?"Retrieving listing details with Exa before saving…":"Saving…";
      const values=Object.fromEntries(new FormData(form).entries());
      try {const {property,exa_import}=await api("/api/home-properties",{method:"POST",body:JSON.stringify(values)});const failed=Boolean(values.listing_url&&exa_import?.status!=="complete");if(values.listing_url)status.textContent=failed?`Home saved. Exa did not retrieve the page: ${exa_import?.message||"You can retry from the property page."}`:"Home saved with details retrieved by Exa.";closeHomePropertyDialog();form.reset();location.href=`/homes/${encodeURIComponent(property.id)}${failed?"?exaImport=failed":""}`;}
      catch(error){status.textContent=error.message;}
      finally{button.disabled=false;}
    });
    $("start-build-project")?.addEventListener("click",async event=>{
      const button=event.currentTarget,modelId=$("build-model-select").value;
      if(!modelId){$("build-model-select").focus();return}
      button.disabled=true;button.textContent="Starting…";
      try{await api("/api/build-projects",{method:"POST",body:JSON.stringify({model_id:modelId})});await renderBuildNew();}
      catch(error){window.alert(error.message);}
      finally{button.disabled=false;button.textContent="Start a build project";}
    });
    window.addEventListener("popstate",()=>{if(["homes-for-sale","favorites"].includes(document.body.dataset.initialView)){if(ignorePropertyModalPopstate){ignorePropertyModalPopstate=false;return}if(propertyModal?.open){closeHomePropertyModal({fromPopstate:true});return}renderHomes()}});
  }

  function searchResults(panel,results){
    panel.replaceChildren();panel.hidden=false;
    const title=node("h2",results.length?"Search results":"No matches", "global-search-title");panel.append(title);
    if(!results.length){panel.append(node("p","Try an address, model name, MLS number, builder, contact, or a phrase from a comment.","muted"));return;}
    const list=node("div",undefined,"global-search-list");
    for(const result of results){const a=node("a",undefined,"global-search-result");a.href=result.href;a.append(node("span",result.type,"search-result-type"),node("strong",result.label),node("span",result.detail,"muted"));list.append(a)}
    panel.append(list);
  }
  async function runGlobalSearch(query,panel){
    const q=(query||"").trim();
    if(!q){panel.hidden=true;panel.replaceChildren();return;}
    panel.hidden=false;panel.replaceChildren(node("p","Searching saved Harmony research…","muted"));
    try{const result=await api(`/api/search?q=${encodeURIComponent(q)}`);searchResults(panel,result.results||[])}
    catch(error){panel.replaceChildren(node("p",error.message,"error-message"));}
  }
  async function renderPurchaseComparison(){
    const select=$("home-compare-select"),form=$("home-compare-form"),output=$("home-comparison");if(!select||!form||!output)return;
    try{
      const [{properties},catalogue]=await Promise.all([api("/api/home-properties"),api("/api/catalogue")]);const modelNames=new Map(catalogue.models.map(m=>[m.model_id,m.name]));const selected=new Set([...select.selectedOptions].map(o=>o.value));const requestedProperty=new URLSearchParams(location.search).get("property");if(requestedProperty&&!selected.size)selected.add(requestedProperty);select.replaceChildren();
      for(const p of properties){const campaign=p.listings?.[0];const o=node("option",`${listingTitle(p)} · ${campaign?.mls_number?`MLS ${campaign.mls_number} · `:""}${money(displayPriceCents(campaign))}`);o.value=p.id;o.selected=selected.has(p.id);select.append(o)}
      form.onsubmit=async e=>{e.preventDefault();const ids=[...select.selectedOptions].map(o=>o.value);output.replaceChildren();if(ids.length<2||ids.length>4){$("home-compare-status").textContent="Select two to four homes.";return}$("home-compare-status").textContent="Loading selected home details…";const chosen=await Promise.all(ids.map(async id=>(await api(`/api/home-properties/${encodeURIComponent(id)}`)).property));$("home-compare-status").textContent=`Comparing ${chosen.length} resale homes.`;
        const table=node("table",undefined,"table table-bordered align-middle comparison-table");const head=node("tr");head.append(node("th","Resale property fact"));for(const p of chosen)head.append(node("th",listingTitle(p)));table.append(head);
        const facts=[
          ["Location",p=>[p.city,p.region].filter(Boolean).join(", ")||"Unknown"],
          ["MLS",p=>{const c=p.listings?.[0];return c?.mls_number?`${c.mls_system} · ${c.mls_number}`:"Unknown"}],
          ["Price",p=>money(displayPriceCents(p.listings?.[0]))],
          ["Source-reported status",p=>p.listings?.[0]?.market_status||"Unknown"],
          ["Munzil review stage",p=>p.review?.stage||"Inbox"],
          ["Munzil rating",p=>p.review?.priority?`${p.review.priority}/5 (${p.votes?.length||0} votes)`:"No Munzil rating"],
          ["Core research coverage",p=>`${p.core_coverage?.complete||0}/${p.core_coverage?.total||6} fields · ${p.core_coverage?.percent||0}%`],
          ["Known costs",p=>money(p.known_subtotal_cents)],
          ["Estimated costs",p=>money(p.estimated_subtotal_cents)],
          ["Unresolved cost items",p=>String(p.unresolved_cost_count||0)],
          ["Model match",p=>p.model_links?.length?p.model_links.map(m=>`${modelNames.get(m.model_id)||"Model unavailable"} (${m.status})`).join(", "):"Unknown / unmatched"],
          ["Comments and evidence",p=>`${p.comments?.length||0} comments · ${p.evidence?.length||0} evidence items`]
        ];
        for(const [label,value] of facts){const row=node("tr");row.append(node("th",label));for(const p of chosen)row.append(node("td",value(p)));table.append(row)}output.append(table)};
    }catch(error){output.replaceChildren(node("p",error.message,"error-message"))}
  }
  function dashboardDate(value){
    const date=value?new Date(value):null;
    return date&&!Number.isNaN(date.valueOf())?new Intl.DateTimeFormat(undefined,{dateStyle:"medium",timeStyle:"short"}).format(date):"Date unavailable";
  }
  function dashboardMetric(label,value,detail,href){
    const card=node("a",undefined,"munzil-dashboard-metric");card.href=href;
    card.append(node("span",label,"dashboard-metric-label"),node("strong",value,"dashboard-metric-value"),node("span",detail,"dashboard-metric-detail"));
    return card;
  }
  function dashboardAction(title,detail,href,status){
    const link=node("a",undefined,"dashboard-action");link.href=href;
    const body=node("span",undefined,"dashboard-action-copy");body.append(node("strong",title),node("span",detail,"muted"));
    link.append(body,node("span",status,"dashboard-action-status"));return link;
  }
  const dashboardStageNames={inbox:"Inbox",researching:"Researching",shortlisted:"Shortlisted",viewing:"Viewing",due_diligence:"Due diligence",offer:"Offer",purchased:"Purchased",declined:"Declined",archived:"Archived"};
  function dashboardListItem(label,value,href,kind=""){
    const row=node(href?"a":"div",undefined,"dashboard-data-row"+(kind?` ${kind}`:""));if(href)row.href=href;
    row.append(node("span",label),node("strong",String(value)));return row;
  }
  async function renderMunzilDashboard(catalogue){
    const metrics=$("dashboard-metrics"),attention=$("dashboard-attention"),recentRoot=$("dashboard-recent"),pipelineRoot=$("dashboard-pipeline"),qualityRoot=$("dashboard-quality"),updated=$("dashboard-updated");
    if(!metrics||!attention||!recentRoot||!pipelineRoot||!qualityRoot||!catalogue)return;
    metrics.replaceChildren(node("p","Loading your research summary…","dashboard-empty muted"));
    attention.replaceChildren(node("p","Checking for items to review…","muted"));
    recentRoot.replaceChildren(node("p","Loading recent activity…","muted"));pipelineRoot.replaceChildren(node("p","Loading pipeline…","muted"));qualityRoot.replaceChildren(node("p","Checking active listing details…","muted"));
    const results=await Promise.allSettled([api("/api/dashboard/summary"),api("/api/notifications")]);
    const summary=results[0].status==="fulfilled"?results[0].value:null;
    const notifications=results[1].status==="fulfilled"?results[1].value:null;
    const data=summary?.properties||{},source=summary?.discovery?.source||{},quality=summary?.quality||{};
    const activeCount=Number(quality.active_count||0),unread=notifications?.unread_count;
    const candidateCount=Number(summary?.discovery?.unreviewed||0),inbox=Number(data.inbox_actionable||0);
    const modelIds=new Set((catalogue.models||[]).map(model=>model.model_id));
    const savedModels=new Set((catalogue.model_preferences||[]).filter(item=>Boolean(Number(item.favourite))&&modelIds.has(item.model_id)).map(item=>item.model_id)).size;
    const savedProperties=Number(data.favorites||0),saved=savedModels+savedProperties;
    metrics.replaceChildren(
      dashboardMetric("Listed now",summary?String(data.listed||0):"—",summary?"Listings currently marked active by their source":"Property summary unavailable","/homes-for-sale?status=listed"),
      dashboardMetric("Pending",summary?String(data.pending||0):"—","Listings marked pending","/homes-for-sale?status=pending"),
      dashboardMetric("Needs first review",summary?String(inbox):"—",summary?`${data.historical_inbox||0} older sold or delisted records are kept out of the inbox`:"Property review summary unavailable","/homes-for-sale?stage=inbox"),
      dashboardMetric("Active build plans",summary?String(summary.builds?.active||0):"—","Models being planned, quoted, or built","/build-new"),
      dashboardMetric("Saved favorites",summary?String(saved):"—",`${savedModels} saved model${savedModels===1?"":"s"} and ${savedProperties} saved propert${savedProperties===1?"y":"ies"}`,"/favorites"),
      dashboardMetric("Market history",summary?String(data.historical||0):"—","Sold, delisted, or expired records","/homes-for-sale?status=historical")
    );
    attention.replaceChildren();let attentionCount=0;
    if(!summary){attention.append(dashboardAction("Overview data is unavailable","Refresh the page to retry the research summary.","/","Unavailable"));attentionCount++;}
    if(Number(summary?.offers?.due||0)>0){const offer=summary.offers.next_due;attention.append(dashboardAction(`${summary.offers.due} offer response${summary.offers.due===1?"":"s"} overdue`,offer?.address_line?`Response deadline passed for ${offer.address_line}.`:"Review the offer response deadline.",offer?.property_id?`/homes/${encodeURIComponent(offer.property_id)}`:"/homes-for-sale","Overdue"));attentionCount++;}
    else if(Number(summary?.offers?.due_soon||0)>0){const offer=summary.offers.next_due;attention.append(dashboardAction(`${summary.offers.due_soon} offer response due soon`,offer?.response_due_at?`Next response date ${dashboardDate(offer.response_due_at)}${offer.address_line?` · ${offer.address_line}`:""}.`:"An offer response is due within 7 days.",offer?.property_id?`/homes/${encodeURIComponent(offer.property_id)}`:"/homes-for-sale","Due soon"));attentionCount++;}
    if(unread===undefined){attention.append(dashboardAction("Notifications are unavailable","The notification inbox could not be refreshed.","/","Unavailable"));attentionCount++;}
    else if(unread>0){attention.append(dashboardAction(`${unread} unread update${unread===1?"":"s"}`,"Review listing changes, new links, and family comments.","/#workspace-notifications","Unread"));attentionCount++;}
    if(candidateCount>0){attention.append(dashboardAction(`${candidateCount} new listing link${candidateCount===1?"":"s"}`,"Review candidate links before adding them to saved properties.","/homes-for-sale#property-import","Needs review"));attentionCount++;}
    if(inbox>0){attention.append(dashboardAction(`${inbox} property record${inbox===1?"":"s"} need a first review`,`Current or unclassified records; sold and delisted history is excluded.`,"/homes-for-sale?stage=inbox","Needs review"));attentionCount++;}
    if(source.last_error){attention.append(dashboardAction("Listing discovery needs attention",String(source.last_error),"/homes-for-sale#property-import","Source issue"));attentionCount++;}
    else if(source.last_success_at){const age=Date.now()-Date.parse(source.last_success_at);if(Number.isFinite(age)&&age>7*86400000){attention.append(dashboardAction("Listing search may be stale",`Last successful source check ${dashboardDate(source.last_success_at)}.`,"/homes-for-sale#property-import","Check source"));attentionCount++;}}
    if(!attentionCount){const empty=node("div",undefined,"dashboard-clear");empty.append(node("strong","Nothing needs attention right now."),node("span","New listing leads, family updates, and upcoming decisions will appear here.","muted"));attention.append(empty)}
    pipelineRoot.replaceChildren();
    if(!summary)pipelineRoot.append(node("p","Property pipeline unavailable.","muted"));
    else {const pipeline=node("div",undefined,"dashboard-pipeline");for(const stage of Object.keys(dashboardStageNames)){const count=data.pipeline?.[stage]||0;pipeline.append(dashboardListItem(dashboardStageNames[stage],count,`/homes-for-sale?stage=${encodeURIComponent(stage)}`))}pipelineRoot.append(pipeline,node("p",`${data.historical||0} sold or delisted properties retained as market history.`,"dashboard-history-note"))}
    qualityRoot.replaceChildren();
    if(!summary)qualityRoot.append(node("p","Research coverage unavailable.","muted"));
    else if(!activeCount)qualityRoot.append(node("p","No currently listed or pending properties to assess.","muted"));
    else {const checks=[["Missing price",quality.missing_price],["Missing floor area",quality.missing_floor_area],["Missing bedrooms or bathrooms",quality.missing_bedrooms_or_bathrooms],["No photo linked",quality.missing_photo_source],["No confirmed map location",quality.unlocated],["No confirmed model",quality.no_confirmed_model]];const list=node("div",undefined,"dashboard-quality-list");list.append(node("p",`Coverage checks across ${activeCount} listed or pending properties. These counts report saved data and photo links; they do not verify current market status or external image availability.`,"dashboard-quality-intro"));for(const [label,count] of checks)list.append(dashboardListItem(label,`${count||0} / ${activeCount}`,"/homes-for-sale",Number(count)>0?"is-gap":"is-covered"));qualityRoot.append(list)}
    recentRoot.replaceChildren();const activities=summary?.activity||[];
    for(const entry of activities.slice(0,8)){const item=dashboardAction(entry.title,`${entry.detail}${entry.actor?` · ${entry.actor}`:""}`,entry.href,dashboardDate(entry.occurred_at));item.classList.add("dashboard-activity-item");recentRoot.append(item)}
    if(!summary)recentRoot.append(node("p","Recent activity is unavailable.","muted"));else if(!activities.length){const empty=node("div",undefined,"dashboard-clear");empty.append(node("strong","No recent changes yet."),node("span","Property updates, stage changes, offers, and shared comments will appear here.","muted"));recentRoot.append(empty)}
    if(updated)updated.textContent=`Overview refreshed ${new Date().toLocaleTimeString([], {hour:"numeric",minute:"2-digit"})}`;
  }
  function bindGlobalSearch(){
    const homeForm=$("home-search-form"),homeInput=$("home-search"),globalForm=document.querySelector(".workspace-search"),globalInput=$("global-search");
    if(["homes-for-sale","favorites"].includes(document.body.dataset.initialView)){const params=new URLSearchParams(location.search);for(const key of ["stage","status"]){const value=params.get(key);if(value)propertyFilters[key]=value}}
    homeForm?.addEventListener("submit",event=>{event.preventDefault();runGlobalSearch(homeInput.value,$("home-search-results"))});
    globalForm?.addEventListener("submit",event=>{event.preventDefault();if(["homes-for-sale","favorites"].includes(document.body.dataset.initialView)){clearTimeout(propertySearchTimer);$("global-search-results").hidden=true;renderHomes()}else runGlobalSearch(globalInput.value,$("global-search-results"))});
    if(["homes-for-sale","favorites"].includes(document.body.dataset.initialView)){
      const slot=document.querySelector(".properties-search-slot"),results=$("global-search-results");
      if(slot&&globalForm){slot.append(globalForm);if(results)slot.append(results);if(globalInput){globalInput.placeholder="Address or keyword";globalInput.setAttribute("aria-label","Search properties by address, city, MLS, builder, model, features, status or notes");globalInput.addEventListener("input",()=>{clearTimeout(propertySearchTimer);propertyRenderRevision++;if(results){results.hidden=true;results.replaceChildren()}if(!globalInput.value.trim())renderHomes();else propertySearchTimer=setTimeout(()=>renderHomes(),220)})}}
    }
    const query=new URLSearchParams(location.search).get("q");
    if(query&&globalInput){globalInput.value=query;if(["homes-for-sale","favorites"].includes(document.body.dataset.initialView))renderHomes();else runGlobalSearch(query,$("global-search-results"));}
  }

  window.renderPurchaseView = (view,id) => {
    if(view==="homes-for-sale"||view==="favorites"){renderHomes();window.setPropertyViewMode?.("cards");}
    if(view==="home-property-detail")renderHomePropertyDetail(id);
    if(view==="build-new")renderBuildNew();
    if(view==="build-project-detail")renderBuildProjectDetail(id);
    if(view==="compare")renderPurchaseComparison();
  };
  window.renderMunzilDashboard=renderMunzilDashboard;
  bindHomes();
  bindGlobalSearch();
})();
