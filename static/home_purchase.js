"use strict";
(() => {
  const csrf = document.querySelector('meta[name="csrf"]')?.content || "";
  const $ = id => document.getElementById(id);
  const node = (tag, text, cls) => {
    const el = document.createElement(tag);
    if (text !== undefined && text !== null) el.textContent = String(text);
    if (cls) el.className = cls;
    return el;
  };
  const money = cents => cents == null ? "Price not provided" : new Intl.NumberFormat("en-CA", {style:"currency",currency:"CAD",maximumFractionDigits:0}).format(cents/100);
  const api = async (url, options = {}) => {
    const headers = new Headers(options.headers || {});
    if (options.method && options.method !== "GET") headers.set("X-CSRF-Token", csrf);
    if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
    const response = await fetch(url, {...options, headers});
    let result = {};
    try { result = await response.json(); } catch (_) {}
    if (!response.ok) throw new Error(result.error || `Request failed (${response.status})`);
    return result;
  };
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
  const stages = [["inbox","Inbox"],["researching","Researching"],["shortlisted","Shortlisted"],["viewing","Viewing"],["due_diligence","Due diligence"],["offer","Offer"],["purchased","Purchased"],["declined","Declined"],["archived","Archived"]];

  function exaListingDetailsPanel(propertyId,campaign){
    if(!campaign?.listing_url)return null;
    let snapshot={};try{snapshot=JSON.parse(campaign.source_snapshot_json||"{}")}catch(_){}
    const imported=snapshot?.exa_import;
    const panel=node("section",undefined,"journey-panel exa-listing-details");
    const header=node("div",undefined,"exa-listing-heading");header.append(node("h2","Details retrieved from the listing page"));
    const update=node("button",imported?"Refresh details with Exa":"Retrieve details with Exa","btn btn-outline-secondary");update.type="button";
    const retryNotice=new URLSearchParams(location.search).get("exaImport")==="failed";
    const feedback=node("p",imported?.retrieved_at?`Retrieved by Exa ${new Date(imported.retrieved_at).toLocaleString()}. Review the original page before relying on its facts.`:retryNotice?"The automatic Exa import did not finish. Retry below to fetch the listing fields.":"This link has not been read by Exa yet.","muted");feedback.setAttribute("role","status");
    update.onclick=async()=>{update.disabled=true;feedback.textContent="Exa is reading the listing page and extracting its fields…";try{await api(`/api/home-properties/${encodeURIComponent(propertyId)}/exa-import`,{method:"POST",body:"{}"});renderHomePropertyDetail(propertyId)}catch(error){feedback.textContent=`Exa could not retrieve this page: ${error.message}. You can retry after checking the link or app Exa configuration.`;update.disabled=false}};
    header.append(update);panel.append(header,feedback);
    if(imported){
      const fields=imported.fields||{};const factLabels=[["property_type","Property type"],["bedrooms","Bedrooms"],["bathrooms","Bathrooms"],["floor_area_sqft","Floor area (sq ft)"],["lot_area_sqft","Lot area (sq ft)"],["stories","Stories"],["garage_spaces","Garage spaces"],["garage_type","Garage"],["year_built","Year built"],["property_tax_annual","Annual property tax"],["condo_fee_monthly","Monthly condo fee"],["listing_date","Listing date"],["parcel_identifier","Parcel identifier"]];
      const facts=factLabels.filter(([key])=>fields[key]!==undefined&&fields[key]!==null&&fields[key]!=="");
      if(facts.length){const grid=node("dl",undefined,"exa-listing-facts");for(const [key,label]of facts){grid.append(node("dt",label),node("dd",fields[key]))}panel.append(grid)}
      if(imported.title)panel.append(node("p",imported.title,"exa-listing-source-title"));
      if(fields.description)panel.append(node("p",fields.description,"exa-listing-description"));
      if(Array.isArray(fields.features)&&fields.features.length){const features=node("ul",undefined,"exa-listing-features");for(const item of fields.features)features.append(node("li",item));panel.append(features)}
      if(Array.isArray(imported.photos)&&imported.photos.length){const gallery=node("div",undefined,"exa-listing-gallery");gallery.setAttribute("aria-label","Photos extracted from the original listing");for(const [index,photo]of imported.photos.entries()){if(!photo?.url)continue;const link=node("a",undefined,"exa-listing-photo");link.href=photo.url;link.target="_blank";link.rel="noopener noreferrer";const image=node("img");image.src=photo.url;image.alt=photo.alt||`Listing photo ${index+1}`;image.loading="lazy";link.append(image);gallery.append(link)}if(gallery.childElementCount)panel.append(gallery)}
      if(Array.isArray(imported.conflicts)&&imported.conflicts.length){const conflicts=node("details",undefined,"exa-listing-conflicts");conflicts.append(node("summary",`Values that differ from saved details (${imported.conflicts.length})`));for(const item of imported.conflicts)conflicts.append(node("p",`${item.field}: saved ${item.saved}; listing page says ${item.listing_page}. The saved value was kept.`));panel.append(conflicts)}
      const source=node("a","Open original listing page","external-listing-link");source.href=campaign.listing_url;source.target="_blank";source.rel="noopener noreferrer";panel.append(source);
    }
    return panel;
  }

  async function renderHomes() {
    const list = $("home-property-list");
    if (!list) return;
    list.replaceChildren(node("p", "Loading saved homes…", "muted"));
    const params = new URLSearchParams();
    const q = $("home-property-search")?.value.trim();
    if (q) params.set("q", q);
    try {
      const {properties} = await api(`/api/home-properties?${params}`);
      list.replaceChildren();
      if (!properties.length) {
        list.append(node("div", "No homes saved yet. Add an address or listing link to start a private property review.", "empty-state"));
        const inspector = $("home-property-inspector");
        if (inspector) inspector.replaceChildren(node("p", "PROPERTY REVIEW", "eyebrow"), node("h2", "Start with a property"), node("p", "Use the single Add a home action to save a listing. You can add an MLS number without sharing a photo.", "muted"));
        return;
      }
      let selected = new URLSearchParams(location.search).get("property");
      for (const p of properties) {
        const campaign = p.listings?.[0];
        const card = node("button", undefined, "property-result");
        card.type = "button";
        card.setAttribute("aria-label", `Open ${listingTitle(p)} property review`);
        const main = node("span", undefined, "property-result-main");
        main.append(node("strong", listingTitle(p)), node("span", [p.city,p.region].filter(Boolean).join(", ") || "Location not provided", "muted"));
        const chips = node("span", undefined, "property-result-meta");
        chips.append(node("span", p.stage || "inbox", "status-chip"));
        if (campaign?.mls_number) chips.append(node("span", `MLS ${campaign.mls_number}`, "meta-chip"));
        if (campaign?.asking_price_cents != null) chips.append(node("span", money(campaign.asking_price_cents), "meta-chip"));
        card.append(main,chips);
        card.addEventListener("click", () => {
          selected = p.id;
          if (matchMedia("(max-width: 760px)").matches) location.href = `/homes/${encodeURIComponent(p.id)}`;
          else {
            history.pushState({property:p.id}, "", `/homes-for-sale?property=${encodeURIComponent(p.id)}`);
            renderHomeInspector(p.id);
            list.querySelectorAll(".property-result").forEach(button => button.classList.toggle("is-selected", button === card));
          }
        });
        if (selected === p.id) card.classList.add("is-selected");
        list.append(card);
      }
      if (selected && properties.some(p => p.id === selected)) renderHomeInspector(selected);
      else if (!selected && !matchMedia("(max-width: 760px)").matches) renderHomeInspector(properties[0].id);
    } catch (error) { list.replaceChildren(node("p", error.message, "error-message")); }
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
      addFact("Asking price",campaign?money(campaign.asking_price_cents):"Not provided");
      addFact("MLS",campaign?.mls_number ? `${campaign.mls_system} · ${campaign.mls_number}` : "Not provided");
      addFact("Market status",campaign?.market_status || "Unknown");
      inspector.append(facts);
      if (campaign?.listing_url) {const a=node("a","Open original listing","external-listing-link");a.href=campaign.listing_url;a.target="_blank";a.rel="noopener noreferrer";inspector.append(a);}
      const counts=node("p",`${p.comments?.length || 0} comments · ${p.contacts?.length || 0} linked contacts · ${p.evidence?.length || 0} evidence items`,"muted");
      inspector.append(counts,detailAnchor(p));
    } catch (error) { inspector.replaceChildren(node("p",error.message,"error-message")); }
  }

  async function renderHomePropertyDetail(id) {
    const root=$("home-property-detail-content");
    if (!root) return;
    root.replaceChildren(node("p","Loading property review…","muted"));
    try {
      const {property:p}=await api(`/api/home-properties/${encodeURIComponent(id)}`);
      root.replaceChildren();
      const back=node("a","← Back to homes for sale","back-link");back.href="/homes-for-sale";
      const heading=node("div",undefined,"property-detail-heading");
      const title=node("h1",listingTitle(p));
      const subtitle=node("p",[p.unit,p.city,p.region,p.postal_code].filter(Boolean).join(" · ") || "Address not yet confirmed","muted");
      const deleteProperty=node("button","Delete property review","btn btn-outline-danger");deleteProperty.type="button";
      deleteProperty.onclick=async()=>{if(!window.confirm("Delete this property review and all of its listings, comments, evidence, ratings, offers, costs, and due diligence records? This cannot be undone."))return;deleteProperty.disabled=true;try{await api(`/api/home-properties/${encodeURIComponent(id)}`,{method:"DELETE"});location.href="/homes-for-sale"}catch(error){window.alert(error.message);deleteProperty.disabled=false}};
      heading.append(title,subtitle,deleteProperty);
      const stage=node("select",undefined,"form-select");stage.setAttribute("aria-label","Property review stage");
      for (const [value,label] of stages){const option=node("option",label);option.value=value;stage.append(option)}
      stage.value=p.review?.stage||"inbox";
      stage.onchange=async()=>{try{await api(`/api/home-properties/${encodeURIComponent(id)}/stage`,{method:"PUT",body:JSON.stringify({stage:stage.value})});}catch(e){stage.value=p.review?.stage||"inbox";window.alert(e.message)}};
      const summary=node("section",undefined,"journey-panel property-summary");summary.append(node("h2","At a glance"),stage);
      const list=node("ul",undefined,"property-fact-list");
      const campaign=p.listings?.[0];
      for (const line of [campaign?.mls_number?`MLS ${campaign.mls_system} · ${campaign.mls_number}`:"MLS number not provided",campaign?money(campaign.asking_price_cents):"Asking price not provided",campaign?`Listing status: ${campaign.market_status}`:"No listing campaign yet"]){list.append(node("li",line));}
      summary.append(list);
      if(campaign?.listing_url){const link=node("a","View realtor’s original listing","external-listing-link");link.href=campaign.listing_url;link.target="_blank";link.rel="noopener noreferrer";summary.append(link)}
      const sources=node("details",undefined,"evidence-details");sources.append(node("summary",`Evidence and source history (${p.evidence?.length||0})`));
      for(const item of p.evidence||[]){const row=node("p",`${item.title||item.source_label||"Evidence"} · ${item.evidence_status}`);if(item.source_url){const a=node("a",item.source_url);a.href=item.source_url;a.target="_blank";a.rel="noopener noreferrer";row.append(document.createTextNode(" — "),a)}sources.append(row)}
      if(!p.evidence?.length)sources.append(node("p","No evidence has been attached yet. Add it when a source has been reviewed.","muted"));
      root.append(back,heading,summary);
      const exaPanel=exaListingDetailsPanel(id,campaign);if(exaPanel)root.append(exaPanel);
      const decision=node("section",undefined,"journey-panel mb-3");
      decision.append(node("h2","Munzil decision"));
      const average=node("p",p.vote_average==null?"No Munzil rating yet — each signed-in person can save one rating.":`Munzil rating ${p.vote_average.toFixed(1)} / 5 · ${p.votes.length} vote${p.votes.length===1?"":"s"}`,"muted");decision.append(average);
      decision.append(node("p",`Core research coverage ${p.core_coverage?.complete||0}/${p.core_coverage?.total||6} fields (${p.core_coverage?.percent||0}%). Coverage is separate from and does not change the Munzil rating.`,"muted"));
      const voteForm=node("form",undefined,"cost-entry-form");
      const vote=node("select",undefined,"form-select");vote.setAttribute("aria-label","Your property rating");for(let i=1;i<=5;i++){const o=node("option",`${i} / 5`);o.value=i;vote.append(o)}
      const rationale=node("input",undefined,"form-control");rationale.placeholder="Why does this home fit?";rationale.maxLength=1500;rationale.setAttribute("aria-label","Rating rationale");
      const voteButton=node("button","Save my rating","btn btn-outline-secondary");voteButton.type="submit";const voteStatus=node("span",undefined,"muted");voteForm.append(vote,rationale,voteButton,voteStatus);
      voteForm.onsubmit=async e=>{e.preventDefault();voteButton.disabled=true;try{await api(`/api/home-properties/${encodeURIComponent(id)}/vote`,{method:"PUT",body:JSON.stringify({score:Number(vote.value),rationale:rationale.value})});renderHomePropertyDetail(id)}catch(err){voteStatus.textContent=err.message}finally{voteButton.disabled=false}};
      decision.append(voteForm);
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
      const matchButton=node("button","Add model match","btn btn-outline-secondary");matchButton.type="submit";const matchStatus=node("span",undefined,"muted");modelForm.append(modelSelect,modelNote,modelStatus,modelSource,matchButton,matchStatus);modelForm.onsubmit=async e=>{e.preventDefault();matchButton.disabled=true;try{await api(`/api/home-properties/${encodeURIComponent(id)}/model-links`,{method:"POST",body:JSON.stringify({model_id:modelSelect.value,status:modelStatus.value,note:modelNote.value,source_url:modelSource.value})});renderHomePropertyDetail(id)}catch(err){matchStatus.textContent=err.message}finally{matchButton.disabled=false}};modelSection.append(modelForm);
      const costPanel=node("section",undefined,"journey-panel mb-3");costPanel.append(node("h2","Purchase costs"));costPanel.append(node("p",`Known subtotal ${money(p.known_subtotal_cents)} · estimates ${money(p.estimated_subtotal_cents)} · ${p.unresolved_cost_count} unresolved. This is not an all-in total until unknown costs are resolved.`,"muted"));
      const costList=node("ul",undefined,"property-fact-list");for(const c of p.costs||[]){const row=node("li",`${c.label}: ${c.status==="unknown"?"Unknown":money(c.amount_cents)} · ${c.status} · ${c.basis}`);if(c.source_url){const a=node("a","Source");a.href=c.source_url;a.target="_blank";a.rel="noopener noreferrer";row.append(document.createTextNode(" · "),a)}costList.append(row)}costPanel.append(costList);
      const costForm=node("form",undefined,"cost-entry-form");const costLabel=node("input",undefined,"form-control");costLabel.required=true;costLabel.maxLength=200;costLabel.placeholder="Cost item, e.g. inspection";costLabel.setAttribute("aria-label","Purchase cost label");const costAmount=node("input",undefined,"form-control");costAmount.type="number";costAmount.min="0";costAmount.step="0.01";costAmount.placeholder="CAD amount";costAmount.setAttribute("aria-label","Cost amount in CAD");const costBasis=node("select",undefined,"form-select");for(const v of ["asking","quoted","sold","estimated","user_entered"]){const o=node("option",v.replaceAll("_"," "));o.value=v;costBasis.append(o)}const costState=node("select",undefined,"form-select");for(const v of ["known","estimated","unknown"]){const o=node("option",v);o.value=v;costState.append(o)}const costSource=node("input",undefined,"form-control");costSource.type="url";costSource.placeholder="Source URL (optional)";costSource.setAttribute("aria-label","Cost source URL");const costButton=node("button","Add cost item","btn btn-outline-secondary");costButton.type="submit";const costStatus=node("span",undefined,"muted");costForm.append(costLabel,costAmount,costBasis,costState,costSource,costButton,costStatus);costForm.onsubmit=async e=>{e.preventDefault();costButton.disabled=true;try{await api(`/api/home-properties/${encodeURIComponent(id)}/costs`,{method:"POST",body:JSON.stringify({category:"Purchase costs",label:costLabel.value,amount:costAmount.value||null,basis:costBasis.value,status:costState.value,source_url:costSource.value})});renderHomePropertyDetail(id)}catch(err){costStatus.textContent=err.message}finally{costButton.disabled=false}};costPanel.append(costForm);
      const campaigns=node("details",undefined,"evidence-details");campaigns.append(node("summary",`Listing history (${(p.listings||[]).length})`));for(const listing of p.listings||[]){const card=node("div",undefined,"build-project-card");card.append(node("p",`${listing.mls_system||"Listing"} ${listing.mls_number||""} · ${listing.market_status} · ${money(listing.asking_price_cents)}`));if(listing.listing_url){const a=node("a","Open source listing");a.href=listing.listing_url;a.target="_blank";a.rel="noopener noreferrer";card.append(a)}for(const observation of listing.observations||[]){let payload={};try{payload=JSON.parse(observation.payload_json||"{}")}catch(_){};card.append(node("p",`${observation.observed_at} · ${observation.event_kind} · ${observation.market_status} · ${money(observation.price_cents)}${payload.previous_status?` (previously ${payload.previous_status})`:""}`,"muted"))}const edit=node("form",undefined,"cost-entry-form");const editStatus=node("select",undefined,"form-select");for(const v of ["unknown","listed","pending","sold","withdrawn","expired"]){const o=node("option",v);o.value=v;editStatus.append(o)}editStatus.value=listing.market_status;editStatus.setAttribute("aria-label",`Market status for MLS ${listing.mls_number||"campaign"}`);const editPrice=node("input",undefined,"form-control");editPrice.type="number";editPrice.min="0";editPrice.step="0.01";editPrice.value=listing.asking_price_cents==null?"":listing.asking_price_cents/100;editPrice.setAttribute("aria-label",`Asking price for MLS ${listing.mls_number||"campaign"}`);const editUrl=node("input",undefined,"form-control");editUrl.type="url";editUrl.value=listing.listing_url||"";editUrl.setAttribute("aria-label",`Source listing URL for MLS ${listing.mls_number||"campaign"}`);const editButton=node("button","Record manual update","btn btn-outline-secondary");editButton.type="submit";const editMessage=node("span",undefined,"muted");edit.onsubmit=async e=>{e.preventDefault();editButton.disabled=true;try{await api(`/api/listings/${encodeURIComponent(listing.id)}`,{method:"PUT",body:JSON.stringify({market_status:editStatus.value,asking_price:editPrice.value||null,listing_url:editUrl.value,note:"Manual source review"})});renderHomePropertyDetail(id)}catch(err){editMessage.textContent=err.message}finally{editButton.disabled=false}};edit.append(editStatus,editPrice,editUrl,editButton,editMessage);card.append(edit);const remove=node("button",`Delete ${listing.mls_number?`MLS ${listing.mls_number}`:"this listing"}`,"btn btn-outline-danger");remove.type="button";remove.onclick=async()=>{if(!window.confirm(`Delete this listing${listing.mls_number?` (MLS ${listing.mls_number})`:""}? The property review and its other listings will remain.`))return;remove.disabled=true;try{await api(`/api/listings/${encodeURIComponent(listing.id)}`,{method:"DELETE"});renderHomePropertyDetail(id)}catch(error){editMessage.textContent=error.message;remove.disabled=false}};card.append(remove);campaigns.append(card)}
      const listingForm=node("form",undefined,"cost-entry-form");const mlsSystem=node("input",undefined,"form-control");mlsSystem.placeholder="MLS system";mlsSystem.setAttribute("aria-label","MLS system");const mlsNumber=node("input",undefined,"form-control");mlsNumber.placeholder="MLS number";mlsNumber.setAttribute("aria-label","MLS number");const listingUrl=node("input",undefined,"form-control");listingUrl.type="url";listingUrl.placeholder="Original listing URL";listingUrl.setAttribute("aria-label","Original listing URL");const listingPrice=node("input",undefined,"form-control");listingPrice.type="number";listingPrice.min="0";listingPrice.step="0.01";listingPrice.placeholder="Asking price CAD";listingPrice.setAttribute("aria-label","Asking price in CAD");const newStatus=node("select",undefined,"form-select");newStatus.setAttribute("aria-label","Source-reported market status");for(const v of ["unknown","listed","pending","sold","withdrawn","expired"]){const o=node("option",v==="unknown"?"Not verified":v);o.value=v;newStatus.append(o)}const listingButton=node("button","Add listing campaign","btn btn-outline-secondary");listingButton.type="submit";const listingStatus=node("span",undefined,"muted");listingForm.append(mlsSystem,mlsNumber,listingUrl,listingPrice,newStatus,listingButton,listingStatus);listingForm.onsubmit=async e=>{e.preventDefault();listingButton.disabled=true;listingStatus.textContent=listingUrl.value?"Retrieving listing details with Exa before adding…":"Saving listing…";try{const saved=await api(`/api/home-properties/${encodeURIComponent(id)}/listings`,{method:"POST",body:JSON.stringify({mls_system:mlsSystem.value,mls_number:mlsNumber.value,listing_url:listingUrl.value,asking_price:listingPrice.value||null,market_status:newStatus.value})});if(listingUrl.value&&saved.exa_import?.status!=="complete"){listingStatus.textContent=`Listing not added because Exa could not retrieve its details: ${saved.exa_import?.message||"Retry from the details panel."}`;listingButton.disabled=false;return}renderHomePropertyDetail(id)}catch(err){listingStatus.textContent=`Listing not added because Exa could not retrieve its details: ${err.message}`}finally{listingButton.disabled=false}};campaigns.append(listingForm);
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
        editForm.append(editAmount,editDue,editConditions,editNotes,saveDetails,editStatus);editForm.onsubmit=async e=>{e.preventDefault();saveDetails.disabled=true;try{await api(`/api/offers/${encodeURIComponent(offer.id)}`,{method:"PUT",body:JSON.stringify({status:offer.status,amount:editAmount.value||null,response_due_at:editDue.value||null,conditions:editConditions.value.split(";").map(x=>x.trim()).filter(Boolean),notes:editNotes.value})});renderHomePropertyDetail(id)}catch(err){editStatus.textContent=err.message}finally{saveDetails.disabled=false}};editDetails.append(editForm);
        const allowed={draft:["submitted","withdrawn"],submitted:["countered","accepted","declined","withdrawn","expired"],countered:["submitted","accepted","declined","withdrawn","expired"],accepted:["closed","withdrawn"]};const options=[offer.status,...(allowed[offer.status]||[])];const next=node("select",undefined,"form-select");next.setAttribute("aria-label",`Offer status for ${money(offer.amount_cents)}`);for(const v of options){const o=node("option",v);o.value=v;next.append(o)}next.value=offer.status;
        const update=node("button","Update offer status","btn btn-outline-secondary");update.type="button";const history=node("details",undefined,"evidence-details");history.append(node("summary",`Status history (${offer.history?.length||0})`));for(const h of offer.history||[])history.append(node("p",`${h.from_status||"Created"} → ${h.to_status} · ${h.changed_by_name} · ${h.changed_at}${h.note?` · ${h.note}`:""}`));
        update.onclick=async()=>{update.disabled=true;try{await api(`/api/offers/${encodeURIComponent(offer.id)}`,{method:"PUT",body:JSON.stringify({status:next.value})});renderHomePropertyDetail(id)}catch(err){row.append(node("p",err.message,"error-message"))}finally{update.disabled=false}};
        row.append(editDetails,next,update,history);offers.append(row)
      }
      const offerForm=node("form",undefined,"cost-entry-form");const offerAmount=node("input",undefined,"form-control");offerAmount.type="number";offerAmount.min="0";offerAmount.step="0.01";offerAmount.placeholder="Offer amount CAD";offerAmount.setAttribute("aria-label","Offer amount in CAD");const offerDue=node("input",undefined,"form-control");offerDue.type="date";offerDue.setAttribute("aria-label","Offer response deadline");const offerConditions=node("input",undefined,"form-control");offerConditions.placeholder="Conditions, separated by semicolons";offerConditions.maxLength=2000;offerConditions.setAttribute("aria-label","Offer conditions");const offerButton=node("button","Record draft offer","btn btn-outline-secondary");offerButton.type="submit";const offerStatus=node("span",undefined,"muted");offerForm.append(offerAmount,offerDue,offerConditions,offerButton,offerStatus);offerForm.onsubmit=async e=>{e.preventDefault();offerButton.disabled=true;try{await api(`/api/home-properties/${encodeURIComponent(id)}/offers`,{method:"POST",body:JSON.stringify({status:"draft",amount:offerAmount.value||null,campaign_id:campaign?.id||null,response_due_at:offerDue.value||null,conditions:offerConditions.value.split(";").map(x=>x.trim()).filter(Boolean)})});renderHomePropertyDetail(id)}catch(err){offerStatus.textContent=err.message}finally{offerButton.disabled=false}};offers.append(offerForm);
      root.append(evidencePanel("home_property",id,p.evidence,()=>renderHomePropertyDetail(id)),decision,checklist,modelSection,costPanel,campaigns,offers);
      if(typeof window.contactEntityPanel==="function")root.append(window.contactEntityPanel("home_property",id));
      if(typeof window.commentPanel==="function")root.append(window.commentPanel("home_property",id));
    } catch(error){root.replaceChildren(node("p",error.message,"error-message"));}
  }

  async function renderListingAlerts(){
    const root=$("listing-alert-content");if(!root)return;
    try{
      const [ruleData,eventData,discovery,candidateData]=await Promise.all([api("/api/listing-watch-rules"),api("/api/listing-notifications"),api("/api/listing-discovery/status"),api("/api/listing-candidates")]);root.replaceChildren();
      const alertSummary=$("listing-alerts")?.querySelector("summary .muted");if(alertSummary)alertSummary.textContent=discovery.configured?`${candidateData.candidates.length} new link${candidateData.candidates.length===1?"":"s"} · Exa web search` :"Manual links · add a public URL to retrieve its details with Exa";
      const discoveryPanel=node("section",undefined,"build-project-card");
      discoveryPanel.append(node("h3","Harmony listing discovery"));
      const mode=node("p",discovery.reason||"Exa searches the public web for Harmony listings and retrieves page details when a link is added.","muted");discoveryPanel.append(mode);
      if(discovery.last_success_at)discoveryPanel.append(node("p",`Last successful check: ${new Date(discovery.last_success_at).toLocaleString()}. Search results are candidate links, not confirmed active listings.`,"muted"));
      if(discovery.last_error)discoveryPanel.append(node("p",`Last check issue: ${discovery.last_error}`,"error-message"));
      const run=node("button","Find new listings","btn btn-primary");run.type="button";run.disabled=!discovery.configured;run.title=discovery.configured?"Search the web for Harmony listings with Exa":"Configure the app's Exa API key to search and retrieve listing details";
      const runStatus=node("span",undefined,"muted");runStatus.setAttribute("role","status");run.onclick=async()=>{run.disabled=true;runStatus.textContent="Searching the web with Exa…";try{const result=await api("/api/listing-discovery/run",{method:"POST",body:"{}"});runStatus.textContent=`Check complete: ${result.new_count} new link${result.new_count===1?"":"s"}. Add a link to retrieve its listing details.`;await renderListingAlerts()}catch(error){runStatus.textContent=error.message;run.disabled=!discovery.configured}};
      discoveryPanel.append(run,runStatus);root.append(discoveryPanel);
      if(candidateData.candidates.length){root.append(node("h3",`Newly found links (${candidateData.candidates.length})`));for(const candidate of candidateData.candidates){const card=node("article",undefined,"build-project-card");card.append(node("h4",candidate.source_domain),node("p",`First found ${new Date(candidate.first_found_at).toLocaleString()} · not a confirmed listing date`,"muted"));const source=node("a","Open original listing source");source.href=candidate.source_url;source.target="_blank";source.rel="noopener noreferrer";card.append(source);const actions=node("div",undefined,"form-actions");const add=node("button","Retrieve details, then add","btn btn-primary");add.type="button";add.onclick=async()=>{add.disabled=true;add.textContent="Retrieving listing details…";try{const result=await api(`/api/listing-candidates/${encodeURIComponent(candidate.id)}/import`,{method:"POST",body:"{}"});let failed=result.exa_import?.status!=="complete";if(failed&&!result.exa_import?.message){add.textContent="Saving retrieved details…";try{await api(`/api/home-properties/${encodeURIComponent(result.property.id)}/exa-import`,{method:"POST",body:"{}"});failed=false}catch(_){failed=true}}location.href=`/homes/${encodeURIComponent(result.property.id)}${failed?"?exaImport=failed":""}`}catch(error){add.disabled=false;add.textContent="Retrieve details, then add";card.append(node("p",error.message,"error-message"))}};const dismiss=node("button","Dismiss","btn btn-outline-secondary");dismiss.type="button";dismiss.onclick=async()=>{dismiss.disabled=true;try{await api(`/api/listing-candidates/${encodeURIComponent(candidate.id)}`,{method:"PUT",body:JSON.stringify({action:"dismiss"})});await renderListingAlerts()}catch(error){dismiss.disabled=false;card.append(node("p",error.message,"error-message"))}};actions.append(add,dismiss);card.append(actions);root.append(card)}}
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
      if(typeof window.commentPanel==="function")root.append(window.commentPanel("build_project",id));
    }catch(error){root.replaceChildren(node("p",error.message,"error-message"))}
  }

  function bindHomes() {
    const dialog=$("home-property-dialog"),form=$("home-property-form");
    $("add-home-property")?.addEventListener("click",()=>dialog?.showModal());
    $("close-home-dialog")?.addEventListener("click",()=>dialog?.close());
    $("home-property-search")?.addEventListener("input",renderHomes);
    const watchForm=$("listing-watch-form");watchForm?.addEventListener("submit",async event=>{event.preventDefault();const status=$("listing-watch-status"),button=watchForm.querySelector("button");button.disabled=true;const values=Object.fromEntries(new FormData(watchForm).entries());try{await api("/api/listing-watch-rules",{method:"POST",body:JSON.stringify(values)});watchForm.reset();status.textContent="Alert saved. It checks listings you add here; no outside service is monitored.";renderListingAlerts()}catch(error){status.textContent=error.message}finally{button.disabled=false}});
    renderListingAlerts();
    form?.addEventListener("submit",async event=>{
      event.preventDefault();
      const status=$("home-property-save-status"),button=$("save-home-property");
      button.disabled=true;status.textContent=form.elements.listing_url?.value?"Retrieving listing details with Exa before saving…":"Saving…";
      const values=Object.fromEntries(new FormData(form).entries());
      try {const {property,exa_import}=await api("/api/home-properties",{method:"POST",body:JSON.stringify(values)});const failed=Boolean(values.listing_url&&exa_import?.status!=="complete");if(values.listing_url)status.textContent=failed?`Home saved. Exa did not retrieve the page: ${exa_import?.message||"You can retry from the property page."}`:"Home saved with details retrieved by Exa.";dialog.close();form.reset();location.href=`/homes/${encodeURIComponent(property.id)}${failed?"?exaImport=failed":""}`;}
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
    window.addEventListener("popstate",()=>{if(document.body.dataset.initialView==="homes-for-sale")renderHomes()});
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
      const [{properties},catalogue]=await Promise.all([api("/api/home-properties"),api("/api/catalogue")]);const modelNames=new Map(catalogue.models.map(m=>[m.model_id,m.name]));const selected=new Set([...select.selectedOptions].map(o=>o.value));select.replaceChildren();
      for(const p of properties){const campaign=p.listings?.[0];const o=node("option",`${listingTitle(p)} · ${campaign?.mls_number?`MLS ${campaign.mls_number} · `:""}${money(campaign?.asking_price_cents)}`);o.value=p.id;o.selected=selected.has(p.id);select.append(o)}
      form.onsubmit=async e=>{e.preventDefault();const ids=[...select.selectedOptions].map(o=>o.value);output.replaceChildren();if(ids.length<2||ids.length>4){$("home-compare-status").textContent="Select two to four homes.";return}$("home-compare-status").textContent="Loading selected home details…";const chosen=await Promise.all(ids.map(async id=>(await api(`/api/home-properties/${encodeURIComponent(id)}`)).property));$("home-compare-status").textContent=`Comparing ${chosen.length} resale homes.`;
        const table=node("table",undefined,"table table-bordered align-middle comparison-table");const head=node("tr");head.append(node("th","Resale property fact"));for(const p of chosen)head.append(node("th",listingTitle(p)));table.append(head);
        const facts=[
          ["Location",p=>[p.city,p.region].filter(Boolean).join(", ")||"Unknown"],
          ["MLS",p=>{const c=p.listings?.[0];return c?.mls_number?`${c.mls_system} · ${c.mls_number}`:"Unknown"}],
          ["Asking price",p=>money(p.listings?.[0]?.asking_price_cents)],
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
  async function renderMunzilDashboard(catalogue){
    const metrics=$("dashboard-metrics"),attention=$("dashboard-attention"),recentRoot=$("dashboard-recent"),updated=$("dashboard-updated");
    if(!metrics||!attention||!recentRoot||!catalogue)return;
    metrics.replaceChildren(node("p","Loading your research summary…","dashboard-empty muted"));
    attention.replaceChildren(node("p","Checking for items to review…","muted"));
    recentRoot.replaceChildren(node("p","Loading recent changes…","muted"));
    const results=await Promise.allSettled([
      api("/api/home-properties"),api("/api/build-projects"),api("/api/listing-candidates"),api("/api/listing-notifications")
    ]);
    const properties=results[0].status==="fulfilled"?results[0].value.properties:null;
    const projects=results[1].status==="fulfilled"?results[1].value.projects:null;
    const candidates=results[2].status==="fulfilled"?results[2].value:null;
    const notifications=results[3].status==="fulfilled"?results[3].value.notifications:null;
    const candidateRun=candidates?.last_run, candidateRunAt=candidateRun?.completed_at||candidateRun?.started_at;
    const candidateDetail=candidates===null?"Candidate status unavailable":candidateRun?.status==="succeeded"&&candidateRunAt?`Unverified leads · checked ${dashboardDate(candidateRunAt)}`:candidateRun?.status==="failed"&&candidateRunAt?`Unverified leads · check failed ${dashboardDate(candidateRunAt)}`:candidateRun?.status==="running"?"Unverified leads · source check in progress":"Unverified leads · check each source";
    const catalogueModelIds=new Set((catalogue.models||[]).map(model=>model.model_id));
    const savedModels=new Set((catalogue.model_preferences||[]).filter(item=>Boolean(Number(item.favourite))&&catalogueModelIds.has(item.model_id)).map(item=>item.model_id)).size;
    const activeProperties=properties?.filter(item=>!(["purchased","declined","archived"].includes(item.stage)))||[];
    const activeProjects=projects?.filter(item=>!(["complete","paused","declined"].includes(item.stage)))||[];
    metrics.replaceChildren(
      dashboardMetric("Saved models",String(savedModels),"Favorited by the Munzils","/favorites"),
      dashboardMetric("Homes under review",properties===null?"Unavailable":String(activeProperties.length),properties===null?"Property reviews could not load":"Open reviews across all stages","/homes-for-sale"),
      dashboardMetric("Unreviewed listing links",candidates===null?"Unavailable":String(candidates.total_count??candidates.candidates?.length??0),candidateDetail,"/homes-for-sale"),
      dashboardMetric("Active build projects",projects===null?"Unavailable":String(activeProjects.length),"Projects not complete, paused, or declined","/build-new")
    );
    attention.replaceChildren();
    let attentionCount=0;
    if(candidates===null){attention.append(dashboardAction("Listing-link status unavailable","Open Homes for sale to retry the candidate list.","/homes-for-sale","Unavailable"));attentionCount++;}
    else if((candidates.total_count??candidates.candidates?.length??0)>0){
      const n=candidates.total_count??candidates.candidates.length,run=candidates.last_run,stamp=run?.completed_at||run?.started_at;
      const check=run?.status==="succeeded"&&stamp?`Last source check ${dashboardDate(stamp)}. These links are not confirmed active listings.`:run?.status==="failed"&&stamp?`The last source check failed ${dashboardDate(stamp)}. These links are not confirmed active listings.`:run?.status==="running"?"A source check is in progress. These links are not confirmed active listings.":"No completed source check is recorded. Candidate links still require verification.";
      attention.append(dashboardAction(`${n} unreviewed listing link${n===1?"":"s"}`,check,"/homes-for-sale","Needs review"));attentionCount++;
    }else if(candidateRun?.status==="failed"&&candidateRunAt){
      attention.append(dashboardAction("Listing source check failed",`Last attempt ${dashboardDate(candidateRunAt)}. Any candidate links still need source verification.`,"/homes-for-sale","Check status"));attentionCount++;
    }else if(candidateRun?.status==="running"){
      attention.append(dashboardAction("Listing source check in progress","Results will appear here as unverified candidate links.","/homes-for-sale","In progress"));attentionCount++;
    }else if(candidateRun?.status==="succeeded"&&candidateRunAt){
      attention.append(dashboardAction("No unreviewed listing links",`Last source check ${dashboardDate(candidateRunAt)}. Search links are leads, not confirmed active listings.`,"/homes-for-sale","Checked"));attentionCount++;
    }
    if(properties===null){attention.append(dashboardAction("Property-review status unavailable","Open Homes for sale to retry the review list.","/homes-for-sale","Unavailable"));attentionCount++;}
    else {
      const inbox=properties.filter(item=>(item.stage||"inbox")==="inbox").length;
      if(inbox){attention.append(dashboardAction(`${inbox} home${inbox===1?"":"s"} in the inbox`,"New property reviews waiting for a first look.","/homes-for-sale","Needs review"));attentionCount++;}
    }
    if(notifications===null){attention.append(dashboardAction("Property updates unavailable","Open Homes for sale to retry notifications.","/homes-for-sale","Unavailable"));attentionCount++;}
    else {
      const unread=notifications.filter(item=>!item.read_at).length;
      if(unread){attention.append(dashboardAction(`${unread} unread property update${unread===1?"":"s"}`,"Review listing or property changes saved by the Munzils.","/homes-for-sale","Unread"));attentionCount++;}
    }
    if(!attentionCount){
      const empty=node("div",undefined,"dashboard-clear");empty.append(node("strong","Nothing needs review right now."),node("span","New candidate links and inbox homes will appear here when they need your attention.","muted"));
      const browse=node("a","Browse homes for sale","btn btn-outline-secondary");browse.href="/homes-for-sale";empty.append(browse);attention.append(empty);
    }
    const modelNames=new Map((catalogue.models||[]).map(model=>[model.model_id,model]));
    const entries=[];
    for(const property of properties||[])entries.push({date:property.updated_at,title:listingTitle(property),detail:`Home review · ${(property.stage||"inbox").replaceAll("_"," ")}${property.city?` · ${property.city}`:""}`,href:`/homes/${encodeURIComponent(property.id)}`});
    for(const project of projects||[]){const model=modelNames.get(project.model_id);entries.push({date:project.updated_at,title:project.name||model?.name||"Build project",detail:`Build project · ${(project.stage||"researching").replaceAll("_"," ")}`,href:`/builds/${encodeURIComponent(project.id)}`});}
    const newestPreference=new Map();
    for(const preference of catalogue.model_preferences||[]){const previous=newestPreference.get(preference.model_id);if(!previous||String(preference.updated_at||"")>String(previous.updated_at||""))newestPreference.set(preference.model_id,preference);}
    for(const [modelId,preference] of newestPreference){const model=modelNames.get(modelId);if(model)entries.push({date:preference.updated_at,title:model.name,detail:`Model · ${preference.favourite?"saved to favorites":`${preference.priority||0}/5 priority`}`,href:`/models/${encodeURIComponent(modelId)}`});}
    entries.sort((left,right)=>(Date.parse(right.date)||0)-(Date.parse(left.date)||0));
    recentRoot.replaceChildren();
    for(const entry of entries.slice(0,4))recentRoot.append(dashboardAction(entry.title,entry.detail,entry.href,dashboardDate(entry.date)));
    if(!entries.length){const empty=node("div",undefined,"dashboard-clear");empty.append(node("strong","No saved changes yet."),node("span","Start a build plan or review a home for sale. Your latest saved work will appear here.","muted"));recentRoot.append(empty);}
    if(updated)updated.textContent=`Overview refreshed ${new Date().toLocaleTimeString([], {hour:"numeric",minute:"2-digit"})}`;
  }
  function bindGlobalSearch(){
    const homeForm=$("home-search-form"),homeInput=$("home-search"),globalForm=document.querySelector(".workspace-search"),globalInput=$("global-search");
    homeForm?.addEventListener("submit",event=>{event.preventDefault();runGlobalSearch(homeInput.value,$("home-search-results"))});
    globalForm?.addEventListener("submit",event=>{event.preventDefault();runGlobalSearch(globalInput.value,$("global-search-results"))});
    const query=new URLSearchParams(location.search).get("q");
    if(query&&globalInput){globalInput.value=query;runGlobalSearch(query,$("global-search-results"));}
  }

  window.renderPurchaseView = (view,id) => {
    if(view==="homes-for-sale")renderHomes();
    if(view==="home-property-detail")renderHomePropertyDetail(id);
    if(view==="build-new")renderBuildNew();
    if(view==="build-project-detail")renderBuildProjectDetail(id);
    if(view==="compare")renderPurchaseComparison();
  };
  window.renderMunzilDashboard=renderMunzilDashboard;
  bindHomes();
  bindGlobalSearch();
})();
