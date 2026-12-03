/* Presentation-only fixtures. No database writes, network requests or real identities. */
const Demo5S=(()=>{
 const statuses=['Plano de ação pendente','Em andamento','Atrasada','Concluída no prazo','Concluída com atraso'];
 const iso=d=>new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,10);
 const dateAdd=(d,n)=>{const v=new Date(d);v.setDate(v.getDate()+n);return v};
 const monthAdd=(p,n)=>{const [y,m]=p.split('-').map(Number);return iso(new Date(y,m-1+n,1)).slice(0,7)};
 const round=n=>Math.round(n*100)/100;
 const avg=a=>a.length?round(a.reduce((s,x)=>s+x.final_score,0)/a.length):null;
 const official=a=>['oficial','cruzada'].includes(a.audit_type);
 const config=[['Inbound','Inbound',['T1','T2','T3']],['Outbound','Outbound',['T1','T2','T3']],...['Esteira A','Esteira B','Esteira C','Termoplástica','Ilha de Tinta'].map(a=>[a,'Processamento',['T1','T2','T3','T5']]),['First Mile','Inbound',['T4']]];
 function generate(meta){
  const now=new Date(today()+'T12:00:00');const currentDate=iso(now),period=currentDate.slice(0,7);
  let seed=Date.now()>>>0;const random=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296};
  const teams=[],users=[],audits=[],actions=[],registrations=[];
  let id=0;
  for(const [name,macro,shifts] of config)for(const shift of shifts){
   const i=++id,team_id=100000+i,leader_id=200000+i,prefeito_id=300000+i;
   const leader_name='Líder Demo '+String(i).padStart(2,'0'),prefeito_name='Prefeito Demo '+String(i).padStart(2,'0');
   teams.push({id:team_id,name,macro_area:macro,shift,leader_name,prefeito_id,prefeito_name,active:true});
   users.push({id:leader_id,name:leader_name,email:'lider'+i+'@demo.invalid',role:'lider',macro_area:macro,team_id,active:true},{id:prefeito_id,name:prefeito_name,email:'prefeito'+i+'@demo.invalid',role:'prefeito',macro_area:macro,team_id,active:true});
  }
  for(let i=0;i<teams.length;i++){
   const t=teams[i],info=meta.areas[t.macro_area],repeated=info.key===2?3:2;
   // Two past monthly audits, then two recent audits plus today's.
   const dates=[new Date(now.getFullYear(),now.getMonth()-2,12,12),new Date(now.getFullYear(),now.getMonth()-1,12,12),dateAdd(now,-14),dateAdd(now,-7),now];
   for(let w=0;w<dates.length;w++){
    const d=dates[w],audit_date=iso(d),audit_id=400001+audits.length;
    const fail=new Set();
    if(i%3===0&&(w===2||w===4))fail.add(repeated);
    if((i+w)%5===0)fail.add(1+(i+w*3)%10);
    if(i%9===0&&w===4)fail.add(info.key);
    const answers=info.questions.map((text,j)=>{
     const number=j+1,bad=fail.has(number);
     return {number,text,status:bad?'Não OK':'OK',score:bad?1:random()<(w===0?.48:w===1?.35:.16)?3:4,note:bad?'SIMULAÇÃO — desvio identificado no critério '+number: 'SIMULAÇÃO — condição verificada.',evidence:null};
    });
    const raw_score=answers.reduce((s,a)=>s+a.score,0),key_ok=answers[info.key-1].status==='OK';
    const audit={id:audit_id,audit_date,program_week:isoWeek(audit_date),audit_type:w===0?'diagnostico':'cruzada',macro_area:t.macro_area,team_id:t.id,team:t.name,shift:t.shift,auditor:'Auditor Demo '+(1+(i+w)%6),raw_score,converted_score:raw_score*2.5,final_score:key_ok?raw_score*2.5:0,key_question:info.key,key_ok,zeroed:!key_ok,sync_status:'Demonstração',sync_error:null,answers};
    audits.push(audit);
    for(const ans of answers.filter(a=>a.status==='Não OK')){
     // Recent findings show pending/ongoing; older ones showcase actual completion and recurrence.
     let kind=w===4?(i%2===0?0:1):w===3?(i%2===0?2:3):w===2?3:(i%2===0?4:3);
     const due=kind===0?null:iso(kind===1?dateAdd(now,7):dateAdd(d,3));
     let completed=kind===3?iso(dateAdd(d,2)):kind===4?iso(dateAdd(d,5)):null;
     if(completed&&completed>currentDate){kind=1;completed=null}
     const dueDate=kind===1?iso(dateAdd(now,7)):due;
     const status=completed?'Concluída':kind===0?'Pendente':'Em andamento';
     const display_status=completed?(completed<=dueDate?statuses[3]:statuses[4]):!dueDate?statuses[0]:dueDate<currentDate?statuses[2]:statuses[1];
     actions.push({id:500001+actions.length,audit_id,number:ans.number,team_id:t.id,team:t.name,shift:t.shift,macro_area:t.macro_area,registered_at:audit_date,deviation:'SIMULAÇÃO — não conformidade no critério '+ans.number,senso:meta.sensos[(i+ans.number)%meta.sensos.length],critical:ans.number===info.key,corrective:kind===0?'':'Reorganizar o posto, corrigir o desvio e validar o padrão com a equipe.',prevention:kind===0?'':'Reforçar orientação no início do turno e verificar o padrão diariamente.',owner:t.leader_name,due_date:dueDate,status,display_status,completed_at:completed,completion_evidence:null,criterion:ans.text,sync_status:'Demonstração',sync_error:null});
    }
   }
  }
  for(const a of actions){
   a.history=audits.filter(x=>x.team_id===a.team_id).map(x=>({audit_id:x.id,date:x.audit_date,week:x.program_week,status:x.answers[a.number-1].status})).sort((x,y)=>x.date.localeCompare(y.date)||x.audit_id-y.audit_id);
   const failures=a.history.filter(x=>x.status==='Não OK');
   a.occurrences=failures.length;
   a.prior_occurrences=failures.filter(x=>x.date<a.registered_at||(x.date===a.registered_at&&x.audit_id<a.audit_id)).length;
   a.recurrent=a.prior_occurrences>0;
   const followups=a.completed_at?a.history.filter(x=>x.date>a.completed_at):[];
   a.after_close_failures=followups.filter(x=>x.status==='Não OK').length;
   a.effectiveness=!a.completed_at?'Em tratativa':a.after_close_failures?'Não eficaz':followups.length?'Sem novo desvio':'Aguardando nova auditoria';
  }
  audits.sort((a,b)=>b.audit_date.localeCompare(a.audit_date)||b.id-a.id);
  actions.sort((a,b)=>Number(a.status==='Concluída')-Number(b.status==='Concluída')||(a.due_date||'0000').localeCompare(b.due_date||'0000')||a.id-b.id);
  const valid=audits.filter(official);
  const dashboard={audits:audits.length,official:valid.length,average:avg(valid),zeroed:valid.filter(a=>a.zeroed).length,pending_actions:actions.filter(a=>a.status!=='Concluída').length,critical_pending:actions.filter(a=>a.critical&&a.status!=='Concluída').length,action_counts:Object.fromEntries(statuses.map(s=>[s,actions.filter(a=>a.display_status===s).length])),sheets_configured:false,sheets_pending:0};
  for(const [i,role] of ['lider','prefeito','supervisor'].entries()){const t=teams[i];registrations.push({id:600001+i,email:'solicitacao'+(i+1)+'@demo.invalid',name:'Solicitação Demo '+(i+1),area:t.name,macro_area:t.macro_area,shift:t.shift,manager:t.leader_name,requested_role:role,status:'pendente'})}
  function ranking(p){
   const rows=[];
   for(const t of teams){
    const own=valid.filter(a=>a.team_id===t.id),present=own.filter(a=>a.audit_date.startsWith(p+'-'));
    if(!present.length)continue;
    const previous_average=avg(own.filter(a=>a.audit_date.startsWith(monthAdd(p,-1)+'-'))),average=avg(present);
    const plans=actions.filter(a=>a.team_id===t.id),due=plans.filter(a=>a.due_date?.startsWith(p+'-'));
    const critical_pending=plans.some(a=>a.critical&&a.status!=='Concluída');
    const months=[p,monthAdd(p,-1),monthAdd(p,-2)].map(m=>avg(own.filter(a=>a.audit_date.startsWith(m+'-'))));
    rows.push({team_id:t.id,team:t.name,shift:t.shift,macro_area:t.macro_area,period:p,average,previous_average,evolution:previous_average===null?null:round(average-previous_average),zeroed:present.filter(a=>a.zeroed).length,audits:present.length,on_time:due.length?round(100*due.filter(a=>a.completed_at&&a.completed_at<=a.due_date).length/due.length):null,critical_pending,eligible_monthly:average>=80,eligible_quarterly:Number(p.slice(5))%3===0&&p<period&&months.every(x=>x!==null)&&months.reduce((s,x)=>s+x,0)/3>=90&&!critical_pending});
   }
   rows.sort((a,b)=>b.average-a.average||a.zeroed-b.zeroed||(b.on_time??-1)-(a.on_time??-1)||a.team.localeCompare(b.team));rows.forEach((r,i)=>r.position=i+1);return rows;
  }
  return {meta,teams,users,audits,actions,dashboard,registrations,ranking,period};
 }
 function read(data,url){
  const [path,query='']=url.split('?');
  const keys={'/api/meta':'meta','/api/teams':'teams','/api/users':'users','/api/audits':'audits','/api/actions':'actions','/api/dashboard':'dashboard','/api/registrations':'registrations'};
  if(keys[path])return data[keys[path]];
  if(path==='/api/ranking')return data.ranking(new URLSearchParams(query).get('period')||data.period);
  if(path.startsWith('/api/audits/')){const id=Number(path.split('/').pop()),a=data.audits.find(x=>x.id===id);if(!a)throw Error('Auditoria fictícia não encontrada.');return {...a,actions:data.actions.filter(x=>x.audit_id===id)}}
  throw Error('Recurso indisponível no modo demonstração.');
 }
 return {generate,read};
})();
