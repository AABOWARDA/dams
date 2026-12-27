/* Shared tab bar for the platform pages. Edit the list here only. */
(function(){
  var T=[
    ["news","news-65723439.html","الأخبار","News"],
    ["lakes","lakes-87848805.html","البحيرات والخزانات","Lakes & reservoirs"],
    ["rivers","review-35972177.html","التغيرات حول الأنهار","River change sites"],
    ["dams","dams-79254610.html","كل السدود","All dams"],
    ["basin","basin-41639027.html","الحوض والسيناريوهات","Basin & scenarios"],
    ["watch","watch-63518402.html","رصد السدود المقترحة","Proposed dams watch"]];
  var me=document.currentScript.getAttribute("data-tab"), ar=(document.documentElement.lang||"").slice(0,2)==="ar";
  var css=document.createElement("style");
  css.textContent=".tabbar{position:sticky;top:0;z-index:2000;background:#070b10;border-bottom:1px solid #26323d;font:600 15px/1.2 system-ui,'Segoe UI',Cairo,Tahoma,sans-serif}"+
   ".tabbar ul{display:flex;gap:2px;margin:0 auto;padding:0 12px;max-width:1360px;list-style:none;overflow-x:auto;scrollbar-width:none}"+
   ".tabbar ul::-webkit-scrollbar{display:none}"+
   ".tabbar a{display:flex;align-items:center;gap:8px;white-space:nowrap;padding:13px 14px 11px;color:#b9c6cf;text-decoration:none;border-bottom:3px solid transparent}"+
   ".tabbar a:hover{color:#fff;background:#111a22}"+
   ".tabbar a[aria-current=page]{color:#fff;border-bottom-color:#4cc3e6}"+
   ".tabbar a:focus-visible{outline:2px solid #4cc3e6;outline-offset:-2px}"+
   ".tabbar .n{font-size:12px;color:#7f8f9b;font-weight:700}";
  document.head.appendChild(css);
  var nav=document.createElement("nav");nav.className="tabbar";nav.setAttribute("aria-label",ar?"أقسام المنصة":"Sections");
  nav.dir=ar?"rtl":"ltr";
  var ul=document.createElement("ul");
  T.forEach(function(t,i){var li=document.createElement("li"),a=document.createElement("a");a.href=t[1];
    a.innerHTML='<span class="n">'+(i+1)+'</span>'+(ar?t[2]:t[3]);if(t[0]===me)a.setAttribute("aria-current","page");li.appendChild(a);ul.appendChild(li)});
  nav.appendChild(ul);document.body.insertBefore(nav,document.body.firstChild);
})();
