"use strict";
const CATEGORIES = {shirts:"חולצות", pants:"מכנסיים", shoes:"נעליים", coats:"מעילים"};
const REPO = "https://github.com/naamabedev2/wardrobely-demo";
const zone = "Asia/Jerusalem";
const parts = new Intl.DateTimeFormat("en-CA",{timeZone:zone,year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date());
const today = ["year","month","day"].map(k=>parts.find(p=>p.type===k).value).join("-");
const prettyDate = date => new Intl.DateTimeFormat("he-IL",{weekday:"long",day:"numeric",month:"long",year:"numeric",timeZone:"UTC"}).format(new Date(date+"T12:00:00Z"));
const el = (tag, cls, txt) => {const e=document.createElement(tag); if(cls)e.className=cls; if(txt!==undefined)e.textContent=txt; return e;};
function link(text,href,cls="",external=false) {
  const a=el("a",cls,text); a.href=href;
  if(external){a.target="_blank";a.rel="noopener noreferrer";}
  return a;
}
function safeImage(path,prefix) {
  if(typeof path !== "string" || !path.startsWith(prefix+"/")) return null;
  const segments=path.split("/");
  if(segments.some(p=>!p || p==="." || p==="..") || !/\.(jpe?g|png|webp)$/i.test(path))return null;
  return segments.map(encodeURIComponent).join("/");
}
function image(path,alt,cls="") {
  const img=el("img",cls);img.src=path;img.alt=alt;img.loading="lazy";
  img.addEventListener("error",()=>{const fallback=el("div",cls+" image-unavailable","התמונה אינה זמינה");fallback.style.display="grid";fallback.style.placeContent="center";img.replaceWith(fallback);});
  return img;
}
function route() {
  const name=location.hash.slice(1);
  const current=["daily","archive","wardrobe"].includes(name)?name:"daily";
  document.querySelectorAll(".page").forEach(p=>{p.hidden=p.id!==current;});
  document.querySelectorAll("nav a").forEach(a=>{a.dataset.tab===current?a.setAttribute("aria-current","page"):a.removeAttribute("aria-current");});
}
window.addEventListener("hashchange",route); route();
document.getElementById("today-label").textContent=prettyDate(today);
const dateInput=document.getElementById("archive-date");dateInput.value=today;dateInput.max=today;
let catalog=[],archive={};
const data = path=>fetch(path,{cache:"no-cache"}).then(r=>{if(!r.ok)throw new Error("HTTP "+r.status);return r.json();});
function notice(title,body) {
  const box=el("div","notice");box.append(el("h2","",title),el("p","",body));return box;
}
function emptyDaily() {
  const banner=el("div","empty-banner"), copy=el("div","copy"), ref=el("div","reference");
  copy.append(el("h2","","הלוקים הראשונים שלך בדרך"),el("p","","כדי ליצור לוקים מהארון שלך, התחילי בהוספת תמונות של הבגדים. הלוקים יוצגו כאן לאחר שיישמרו לתאריך של היום."),link("הוספת פריטים לארון","#wardrobe","primary-button"));
  ref.append(image("profile/full-body.jpg","תמונת גוף מלאה של דמות הייחוס"),el("span","","דמות הייחוס"));
  banner.append(copy,ref);
  const grid=el("div","look-grid");grid.tabIndex=0;grid.setAttribute("aria-label","שלושת הלוקים עדיין ריקים");
  for(let i=1;i<=3;i++){const card=el("article","look-card placeholder"),visual=el("div","look-image"),body=el("div","look-body");
    visual.setAttribute("aria-hidden","true");visual.append(el("span","", "+"));body.append(el("h2","look-title","לוק "+i),el("p","look-description","ממתין ליצירה"));card.append(visual,body);grid.append(card);}
  const wrapper=el("div");wrapper.append(banner,grid,carousel(grid));return wrapper;
}
function carousel(grid) {
  const controls=el("div","carousel-controls"),prev=el("button","","→"),next=el("button","","←"),position=el("span","carousel-position");
  prev.type=next.type="button";prev.setAttribute("aria-label","לוק קודם");next.setAttribute("aria-label","לוק הבא");position.setAttribute("aria-live","polite");
  const cards=[...grid.children];let index=0;
  function sync(){const right=grid.getBoundingClientRect().right;let nearest=0;
    cards.forEach((c,i)=>{if(Math.abs(c.getBoundingClientRect().right-right)<Math.abs(cards[nearest].getBoundingClientRect().right-right))nearest=i;});
    index=nearest;update();}
  function update(){position.textContent=(index+1)+" מתוך "+cards.length;prev.disabled=index===0;next.disabled=index===cards.length-1;}
  function go(i){index=Math.max(0,Math.min(cards.length-1,i));cards[index].scrollIntoView({behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth",block:"nearest",inline:"start"});update();}
  prev.onclick=()=>go(index-1);next.onclick=()=>go(index+1);grid.addEventListener("scroll",sync,{passive:true});
  grid.addEventListener("keydown",e=>{if(e.key==="ArrowLeft"||e.key==="ArrowRight"){e.preventDefault();go(index+(e.key==="ArrowLeft"?1:-1));}});
  controls.append(prev,position,next);update();return controls;
}
function looks(items,date) {
  const wrap=el("div"),grid=el("div","look-grid");grid.tabIndex=0;grid.setAttribute("aria-label","לוקים עבור "+prettyDate(date));
  const prefix="archive/"+date;
  for(const [i,look] of items.entries()){
    const src=safeImage(look.image,prefix);if(!src)continue;
    const card=el("article","look-card"),body=el("div","look-body"),title=look.title||"לוק "+(i+1);
    const a=link("",src,"look-image-link",true);a.setAttribute("aria-label","פתיחת "+title);a.append(image(src,title,"look-image"));
    body.append(el("h2","look-title",title));
    if(look.description)body.append(el("p","look-description",look.description));
    if(Array.isArray(look.items)&&look.items.length){const list=el("ul","item-tags");look.items.forEach(item=>list.append(el("li","",item)));body.append(list);}
    card.append(a,body);grid.append(card);
  }
  if(!grid.children.length)return notice("אין לוקים לתאריך הזה","כאשר יישמרו לוקים לתאריך הנבחר, הם יופיעו כאן.");
  wrap.append(grid,carousel(grid));return wrap;
}
function renderDaily(){
  const items=archive[today];const target=document.getElementById("daily-content");
  target.replaceChildren(Array.isArray(items)&&items.length?looks(items,today):emptyDaily());
}
function renderArchive(){
  const target=document.getElementById("archive-content"),day=dateInput.value;
  if(!day){target.replaceChildren(notice("בחרי תאריך","בחרי תאריך בלוח השנה כדי לראות את הלוקים שנשמרו."));return;}
  const items=archive[day];target.replaceChildren(Array.isArray(items)&&items.length?looks(items,day):notice("אין לוקים לתאריך הזה","לא נשמרו לוקים ליום "+prettyDate(day)+"."));
}
function renderCatalog(){
  const root=document.getElementById("wardrobe-content");root.replaceChildren();
  document.getElementById("item-total").textContent=catalog.length+" פריטים בארון";
  for(const [key,label] of Object.entries(CATEGORIES)){
    const items=catalog.filter(item=>item.category===key),section=el("section","category"),head=el("div","category-heading"),title=el("h2","",label);
    title.append(el("small","",String(items.length)));
    head.append(title,link("+ העלאת פריט",REPO+"/upload/main/wardrobe/"+key,"outline-button",true));section.append(head);
    if(!items.length){section.append(el("div","category-empty","עדיין אין פריטים בקטגוריה הזאת."));}
    else {const grid=el("div","item-grid");for(const item of items){
      const src=safeImage(item.image,"wardrobe/"+key);if(!src)continue;
      const card=el("article","item-card"),body=el("div","look-body"),name=item.name||label;
      const a=link("",src,"",true);a.setAttribute("aria-label","פתיחת תמונת "+name);a.append(image(src,name));body.append(el("h3","look-title",name),el("p","look-description",item.description||"ללא תיאור נוסף"));card.append(a,body);grid.append(card);
    }section.append(grid);}root.append(section);
  }
}
dateInput.addEventListener("change",renderArchive);
data("archive/index.json").then(value=>{
  if(!value||typeof value!=="object"||Array.isArray(value))throw new Error("Invalid archive");
  archive=value;const days=Object.keys(archive).filter(day=>/^\d{4}-\d{2}-\d{2}$/.test(day)&&Array.isArray(archive[day])&&archive[day].length).sort().reverse();
  document.getElementById("archive-date-hint").textContent=days.length?days.length+" ימים בארכיון · אחרון: "+prettyDate(days[0]):"הארכיון עדיין ריק.";
  if(days.length)dateInput.value=days[0];renderDaily();renderArchive();
}).catch(()=>{const show=()=>notice("לא הצלחנו לטעון את הלוקים","רענני את הדף. אם את פותחת קבצים מקומית, הפעילי שרת לפי ההוראות ב־README.");
  document.getElementById("daily-content").replaceChildren(show());document.getElementById("archive-content").replaceChildren(show());dateInput.disabled=true;});
data("wardrobe/catalog.json").then(value=>{
  if(!Array.isArray(value))throw new Error("Invalid catalog");
  catalog=value.filter(item=>item&&CATEGORIES[item.category]&&safeImage(item.image,"wardrobe/"+item.category));renderCatalog();
}).catch(()=>document.getElementById("wardrobe-content").replaceChildren(notice("לא הצלחנו לטעון את הארון","רענני את הדף ובדקי את קובץ הקטלוג.")));
