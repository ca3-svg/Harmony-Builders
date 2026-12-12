"use strict";
(()=>{
  const menu=document.getElementById("workspace-notifications");
  if(!menu)return;
  const badge=document.getElementById("workspace-notifications-count");
  const list=document.getElementById("workspace-notifications-list");
  const caption=document.getElementById("workspace-notifications-caption");
  const readAll=document.getElementById("workspace-notifications-read-all");
  const csrf=document.querySelector('meta[name="csrf"]')?.content||"";
  const esc=value=>String(value??"");
  const date=value=>{const parsed=new Date(value);return Number.isNaN(parsed.valueOf())?"Date unavailable":new Intl.DateTimeFormat(undefined,{dateStyle:"medium",timeStyle:"short"}).format(parsed)};
  let busy=false;
  async function request(path,options={}){const response=await fetch(path,{...options,headers:{"X-CSRF-Token":csrf,...(options.headers||{})}});const result=await response.json();if(!response.ok)throw new Error(result.error||"Could not update notifications");return result}
  function showEmpty(message){const empty=document.createElement("p");empty.className="workspace-notifications-empty";empty.textContent=message;list.replaceChildren(empty)}
  function render(payload){badge.textContent=payload.unread_count>99?"99+":String(payload.unread_count);badge.hidden=payload.unread_count===0;menu.querySelector("summary").setAttribute("aria-label",payload.unread_count?`Notifications, ${payload.unread_count} unread`:"Notifications");caption.textContent=payload.unread_count?`${payload.unread_count} unread update${payload.unread_count===1?"":"s"}`:"Your shared research inbox";readAll.disabled=payload.unread_count===0;
    if(!payload.notifications.length){showEmpty("You’re all caught up. New listing finds, property changes, and family comments will appear here.");return}
    list.replaceChildren();for(const item of payload.notifications){const link=document.createElement("a");link.className="workspace-notification"+(item.read?"":" unread");link.href=item.href;link.dataset.type=item.type;link.dataset.id=item.id;const title=document.createElement("span");title.className="workspace-notification-title";title.textContent=item.title;const detail=document.createElement("span");detail.className="workspace-notification-detail";detail.textContent=item.detail||"Open the related research";const time=document.createElement("span");time.className="workspace-notification-time";time.textContent=date(item.created_at);link.append(title,detail,time);link.addEventListener("click",async event=>{if(!item.read){event.preventDefault();try{await request(`/api/notifications/${encodeURIComponent(item.type)}/${encodeURIComponent(item.id)}`,{method:"PUT"})}catch(_){}location.href=item.href}});list.append(link)}
  }
  async function refresh(){if(busy)return;busy=true;try{render(await request("/api/notifications"))}catch(_){showEmpty("Updates are temporarily unavailable. Try again shortly.")}finally{busy=false}}
  readAll.addEventListener("click",async()=>{readAll.disabled=true;try{await request("/api/notifications/read-all",{method:"POST"});await refresh()}catch(_){readAll.disabled=false}});
  menu.addEventListener("toggle",()=>{if(menu.open)refresh()});
  function openFromHash(){if(location.hash==="#workspace-notifications"){menu.open=true;menu.querySelector("summary")?.focus()}}
  window.addEventListener("hashchange",openFromHash);
  openFromHash();
  refresh();window.setInterval(()=>{if(!document.hidden)refresh()},45000);
})();
