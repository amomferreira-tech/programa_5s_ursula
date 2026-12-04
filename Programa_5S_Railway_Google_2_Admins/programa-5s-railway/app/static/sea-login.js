/* SeaTalk workspace SSO. Never send identity or tokens in URLs. */
const Sea5S=(()=>{
 const seaEntry=/^\/sea(?:\/v2)?\/?$/.test(location.pathname);
 const native=(seaEntry||/(?:^|\s)SeaTalk(?:\.rc)?\//i.test(navigator.userAgent))&&new URLSearchParams(location.search).get('browser')!=='1';
 let sdkPromise,attempted=false,busy=false,signedOut=false;
 const deadline=(p,ms)=>new Promise((resolve,reject)=>{const t=setTimeout(()=>reject(Error('O SeaTalk demorou para responder. Tente novamente.')),ms);Promise.resolve(p).then(v=>{clearTimeout(t);resolve(v)},e=>{clearTimeout(t);reject(e)})});
 function sdk(){
  if(typeof window.st?.getSSOToken==='function'&&(seaEntry||window.st?.clientInfo?.app==='SeaTalk'))return Promise.resolve(window.st);
  return sdkPromise||(sdkPromise=new Promise((resolve,reject)=>{
   const script=document.createElement('script');script.src='/static/vendor/seatalk-js-sdk-1.5.0.min.js';
   script.onload=()=>{if(typeof window.st?.getSSOToken==='function'&&(seaEntry||window.st?.clientInfo?.app==='SeaTalk'))resolve(window.st);else{sdkPromise=undefined;reject(Error('Abra o aplicativo dentro do SeaTalk.'))}};
   script.onerror=()=>{sdkPromise=undefined;script.remove();reject(Error('Não foi possível carregar o SeaTalk.'))};
   document.head.appendChild(script)
  }));
 }
 async function request(path,options={}){
  const ctl=new AbortController(),timer=setTimeout(()=>ctl.abort(),30000);
  try{const res=await fetch(path,{credentials:'same-origin',cache:'no-store',...options,signal:ctl.signal});const data=await res.json();if(!res.ok)throw Error(typeof data.detail==='string'?data.detail:'Não foi possível entrar. Tente novamente.');return data}finally{clearTimeout(timer)}
 }
 function status(message){const el=document.getElementById('sea-login-status');if(el){el.hidden=false;el.textContent=message}}
 async function login(){
  if(!native||busy)return;
  busy=true;attempted=true;status('Entrando com sua conta do SeaTalk…');const b=document.querySelector('[data-sea-login]');if(b)b.disabled=true;
  try{const bridge=await deadline(sdk(),15000);const challenge=await request('/auth/seatalk/native/challenge');const token=await deadline(bridge.getSSOToken(),20000);
   if(typeof token!=='string'||!token)throw Error('O SeaTalk não forneceu uma autorização válida.');
   const result=await request('/auth/seatalk/native',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({state:challenge.state,token})});
   if(result.redirect!=='/'&&result.redirect!=='/?cadastro=1')throw Error('Retorno inválido.');
   location.replace(seaEntry?'/sea/v2'+(result.redirect.includes('?')?'?cadastro=1':''):result.redirect);
  }catch(e){status(e?.name==='AbortError'?'A entrada demorou para responder. Tente novamente.':e?.message||'O SeaTalk não concluiu a autorização. Confira as permissões do aplicativo ou use Abrir no navegador.')}
  finally{busy=false;if(b)b.disabled=false}
 }
 async function openBrowser(){
  const url=new URL('/?browser=1',location.origin).href;
  if(!native){window.open(url,'_blank','noopener,noreferrer');return}
  try{const bridge=await deadline(sdk(),15000);await deadline(bridge.openInExternalBrowser({url}),15000)}
  catch(_){if(typeof toast==='function')toast('Copie o endereço para o navegador: '+url,true);status('Abra este endereço no Chrome: '+url)}
 }
 function setup(providers){
  if(!native)return;
  const b=document.getElementById('sea-login-block');if(b)b.hidden=!providers.sea;
  const note=document.getElementById('google-login-note');if(note&&!providers.sea)note.textContent='A entrada direta pelo SeaTalk ainda precisa ser configurada. Use Abrir no navegador.';
  if(providers.sea&&!attempted&&!signedOut)login();
  else if(!providers.sea)status('Login SeaTalk indisponível na configuração do servidor. Use Abrir no navegador.');
 }
 document.addEventListener('click',e=>{
  if(e.target.closest('[data-sea-login]')){e.preventDefault();login();return}
  if(e.target.closest('[data-open-browser]')||(native&&e.target.closest('a[href="/auth/google/start"]'))){e.preventDefault();openBrowser()}
 });
 return {native,setup,signOut:()=>{signedOut=true;attempted=true},openBrowser};
})();
