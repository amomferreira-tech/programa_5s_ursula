/* Theme preferences follow ORBE's light / dark / COP scheme.
 * A separate storage key keeps this standalone application independent. */
(() => {
  const root=document.documentElement;
  const themes=['light','dark','cop'];
  let selected='light';
  try { const saved=localStorage.getItem('programa5s-theme');if(themes.includes(saved))selected=saved; } catch(_) {}
  root.dataset.theme=selected;
  function apply(value){
    if(!themes.includes(value))return;
    root.dataset.theme=value;
    try{localStorage.setItem('programa5s-theme',value)}catch(_){}
    document.querySelectorAll('[data-theme-select]').forEach(el=>el.value=value);
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content',value==='light'?'#ee4d2d':value==='dark'?'#0d1522':'#0b0b0b');
  }
  function setMenu(open){
    root.classList.toggle('menu-open',open);
    document.querySelectorAll('.menu-toggle').forEach(el=>el.setAttribute('aria-expanded',String(open)));
  }
  document.addEventListener('change',event=>{if(event.target.matches('[data-theme-select]'))apply(event.target.value)});
  document.addEventListener('click',event=>{
    if(event.target.closest('[data-menu-toggle]')){setMenu(!root.classList.contains('menu-open'));return}
    if(event.target.closest('[data-nav],[data-logout]'))setMenu(false);
  });
  document.addEventListener('keydown',e=>{if(e.key==='Escape')setMenu(false)});
  document.addEventListener('DOMContentLoaded',()=>apply(root.dataset.theme));
})();
