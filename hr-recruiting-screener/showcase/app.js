const root=document.querySelector('main');
const roles=['백엔드 엔지니어','데이터 분석가 (DA)','AI 엔지니어'];
const pay=['경력 2년 미만 3,500 ~ 4,800만 원 · 2년 이상 5년 미만 4,500 ~ 6,000만 원 · 5년 이상 5,800 ~ 8,500만 원','연차와 관계없이 5,000만 원을 비교 기준으로 사용합니다.','연봉은 개별 협의합니다. 금액 비교를 생략합니다.'];
let cat,epoch=0;
const el=id=>document.getElementById(id);
const esc=t=>String(t).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const choice=(i)=>`<a class="card" href="#apply-${i}-0"><span class="label">0${i+1} / ${['Backend Engineer','Data Analyst','AI Engineer'][i]}</span><div class="row"><strong>${roles[i]}</strong><b>↗</b></div><p>${jobs[i].task}</p></a>`;
function limits(){
 return `<div class="limits" aria-label="실시간 AI 체험 제한">
 <div class="row"><h2>실시간 AI 체험 제한</h2><span class="service" id="availability" role="status">연결 확인 중</span></div>
 <ul><li><b>동일 IP 10분당 1건</b> · 전체 시간당 최대 6건</li>
 <li>동시 처리 1건 · 대기 1건</li><li>결과 조회는 완료 후 15분간 같은 IP에서만 가능</li></ul>
 <p>공용 Wi-Fi에서는 한도를 공유합니다. IPv6는 /64 대역 기준입니다. 접수 후 평가가 실패해도 1건으로 계산됩니다. 완료 전까지 화면을 유지해 주세요.</p>
 <p>본인의 텍스트 PDF만 선택하세요. 최대 5MB · 20쪽이며, 전송할 경험은 1 ~ 3개, 문장당 8 ~ 180자입니다. 스캔본과 암호가 걸린 파일은 지원하지 않습니다.</p>
 <small>기본 연습과 가상 지원자 예시에는 AI 이용 한도가 적용되지 않습니다.</small></div>`;
}
async function checkService(token,update){
 let ok=false;
 try{
  const res=await fetch('/api/live',{credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(8000)});
  ok=res.ok && (await res.json()).ready===true;
 }catch{}
 if(token!==epoch)return;
 const badge=el('availability');
 if(!badge)return;
 badge.textContent=ok?'실시간 AI 이용 가능':'실시간 AI 미운영 · 기본 연습 가능';
 badge.className='service'+(ok?' online':'');
 const button=el('startLive');
 if(button){
  button.disabled=!ok;
  button.hidden=!ok;
  el('liveInfo').hidden=!ok;
  el('offline').hidden=ok;
  if(update)update(ok);
  el('refreshService').hidden=ok;
 }
}
function home(){
 root.innerHTML=`<div class="hero"><img src="kant.jpg" alt="칸트물류에 지원해 볼까요?"><section><span class="label">GLOBAL TRADE / CAREERS</span><h1>내 이력서라면<br>무엇을 물어볼까요?</h1><p>국제 수출입 물류회사 칸트물류에 모의 지원하세요. 직무와 경험을 고르고 면접 질문 3개를 연습해 보세요. 기본 연습은 바로 이용할 수 있습니다.</p><a class="btn" href="#jobs">직무 선택하기 →</a></section></div>
 ${limits()}
 <div class="row bar" id="jobs"><h2>모집 직무 3개</h2><small>실시간 AI 2종 · 실무 3역할 · HR 2역할 · 위원장 1역할</small></div><div class="grid">${roles.map((_,i)=>choice(i)).join('')}</div>
 <article class="bar"><h2>면접 연습 방법</h2><p><b>내 이력서로 직접 지원</b> · PDF 원본은 브라우저에서만 읽습니다. 전송 전에 경력 문장과 쪽수, 직무 항목을 검토하고 개인정보를 지워 주세요. 파일 없이 직무 항목만으로도 연습할 수 있습니다.</p><p><b>가상 지원자 7명 비교</b> · 사전에 작성한 실무·HR 의견과 질문을 살펴보세요. 기본 연습은 선택 항목과 연봉 기준으로 질문을 구성합니다.</p><details><summary>직무별 연봉 기준 보기</summary>${roles.map((t,i)=>`<p><b>${t}</b> · ${pay[i]}</p>`).join('')}<p>모의 연봉은 세전 연간 금액입니다. 기본 연습에서는 입력한 희망 연봉을 비교합니다. 실제 제안이나 업계 평균이 아닙니다.</p></details></article>`;
}
function apply(r,token,selected=[],previous=[]){
 const skills=cat.roles[r][1];
 root.innerHTML=`<a class="back" href="#home">← 전체 직무</a><h1>${roles[r]}</h1><div class="split"><section><span class="label">01 / APPLY</span><h2>내 이력서로 모의 지원</h2>
 <p>PDF 원본과 파일명은 전송하지 않습니다. 기본 연습에는 직무 항목과 경력 연수, 희망 연봉만 사용합니다.</p>
 <form id="direct"><label for="file">텍스트 PDF 선택 · 선택 사항 · 최대 5MB / 20쪽</label><input id="file" type="file" accept="application/pdf,.pdf">${r===0?'<button type="button" class="example" id="example">예제 이력서로 시작하기</button>':''}<p role="status" id="scan">파일이 없으면 아래에서 직접 선택하세요.</p>
 <button type="button" class="example" id="clear" hidden>이력서 내용 지우기</button>
 <fieldset id="skills"><legend>전송할 직무 항목</legend>${skills.map((s,j)=>`<label><input type="checkbox" value="${j}"> ${s}<small id="hit${j}"></small></label>`).join('')}</fieldset>
 <p>키워드 일치는 경력 검증을 뜻하지 않습니다. 실제로 설명할 수 있는 항목만 선택하세요.</p>
 <div class="basic"><h3>기본 연습</h3>
 <label for="years">관련 경력 (만 연수 · 신입은 0)</label><input id="years" type="number" min="0" max="60" step="1" value="0">
 ${r===2?'':`<label for="salary">희망 연봉 (만 원 · 비워두면 협의)</label><input id="salary" type="number" min="1" max="99999" step="1" placeholder="예시 5500">`}
 <p id="budget"></p><p>경력 문장은 보내지 않습니다. 선택 항목과 연봉 기준으로 질문을 구성합니다.</p>
 <button type="button" id="startPractice" class="btn">기본 면접 질문 연습하기 →</button></div>
 ${limits()}
 <p id="offline" hidden>지금은 실시간 AI 검토를 이용할 수 없습니다. 접수된 요청은 없으며, 기다릴 필요 없이 위에서 기본 면접 질문을 연습할 수 있습니다.</p>
 <div id="evidence" hidden><h3>AI가 검토할 경험을 선택하세요</h3>
 <p>기본 연습에서는 선택할 필요가 없습니다. 이름, 회사명, 연락처는 지워 주세요. 선택한 문장과 원래 쪽수가 함께 전달됩니다.</p>
 <div id="selectionCount" role="status"></div><div id="passages"></div>
 <label class="consent"><input type="checkbox" id="consent"> 선택한 경험과 쪽수를 Claude Code와 Codex에 전송하는 데 동의합니다.</label></div>
 <p id="liveInfo" hidden>실시간 검토를 시작하면 선택한 내용과 직무는 체험 서버를 거쳐 Claude Code와 Codex로 전달됩니다. 기본 연습용 연차와 연봉은 보내지 않습니다. 실제 채용 판정에는 쓰이지 않습니다.</p><p id="warning" role="alert"></p><button class="btn" id="startLive" type="button" disabled hidden>AI 교차 검토 시작 →</button> <button class="example" type="button" id="refreshService" hidden>서비스 상태 확인</button></form></section>
 <aside><span class="label">02 / JOB DESCRIPTION</span><h2>담당 업무와 모의 연봉</h2><p>${pay[r]}</p><small>세전 연간 기준 · 상한 초과 시 협의 사항으로 표시</small>${jd(jobs[r])}</aside></div>
 <h2 class="bar">가상 지원자로 체험하기</h2><p>Gemini가 미리 작성한 실무·HR 의견과 질문입니다. 위에 입력한 내용은 전송되지 않습니다.</p><div class="grid" id="samples"></div>`;
 const checks=[...root.querySelectorAll('#skills input[type=checkbox]')];
 checks.forEach(x=>{x.checked=selected.includes(+x.value)});
 const years=el('years'),salary=el('salary');
 years.oninput=()=>{el('budget').textContent=r===0&&years.value&&years.validity.valid?'경력별 모의 상한 '+(years.value<2?'4,800':years.value<5?'6,000':'8,500')+'만 원':''};
 el('startPractice').onclick=()=>{
  if(el('file').disabled || !el('direct').reportValidity())return;
  practice(r,{role:r,years:+years.value,salary:salary?.value?+salary.value:null,skills:checks.filter(x=>x.checked).map(x=>+x.value)},token);
 };
 let rows=[],ready=false,restoreSelection=false;
 function updateSelection(changed){
  const boxes=rows.map((_,i)=>el('select'+i));
  if(changed?.checked && boxes.filter(box=>box.checked).length>3)changed.checked=false;
  const count=boxes.filter(box=>box.checked).length;
  boxes.forEach((box,i)=>{
   box.disabled=count>=3&&!box.checked;
   el('line'+i).disabled=box.disabled;
  });
  el('selectionCount').textContent=count+' / 3개 선택'+(count===3?' · 다른 경험을 고르려면 하나를 해제하세요.':' · 최대 3개');
  el('consent').checked=false;
  el('consent').disabled=count===0;
  el('warning').textContent='';
 }
 function displayRows(){
  el('passages').innerHTML='';
  el('evidence').hidden=!ready||!rows.length;
  el('consent').checked=false;
  el('warning').textContent='';
  if(!ready||!rows.length)return;
  el('passages').innerHTML=rows.map(({page,text},i)=>`
    <div class="excerpt"><label><input type="checkbox" id="select${i}" aria-describedby="selectionCount"> ${page}쪽 · 경험 ${i+1}</label>
    <textarea id="line${i}" aria-label="경험 ${i+1} 편집" autocomplete="off" spellcheck="false">${esc(text)}</textarea>
    <small id="length${i}"></small></div>`).join('');
  for(const [i] of rows.entries()){
   const box=el('select'+i),line=el('line'+i);
   box.checked=restoreSelection&&i<3;
   box.onchange=()=>updateSelection(box);
   function countText(){
    const n=line.value.trim().length;
    el('length'+i).textContent=n+' / 180자'+(n>180||n<8?' · 8 ~ 180자로 편집해 주세요.':'');
   }
   line.oninput=()=>{countText();updateSelection()};
   countText();
  }
  updateSelection();
 }
 function evidence(next,restore=false){
  rows=next;
  restoreSelection=restore;
  displayRows();
  el('clear').hidden=!rows.length;
 }
 function refresh(){
  el('refreshService').hidden=true;
  return checkService(token,ok=>{
   ready=ok;
   displayRows();
  });
 }
 el('refreshService').onclick=refresh;
 if(previous.length)evidence(previous,true);
 refresh();
 el('clear').onclick=()=>{
  evidence([]);
  checks.forEach((x,i)=>{x.checked=false;el('hit'+i).textContent=''});
  el('scan').textContent='이력서 내용을 지웠습니다.';
 };
 el('file').onchange=e=>scanPDF(e.target.files[0]);
 if(el('example'))el('example').onclick=()=>scanPDF(null,true);
 async function scanPDF(file,example=false){
  evidence([]);
  const scan=el('scan'),submit=el('startPractice');
  checks.forEach((x,i)=>{x.checked=false;el('hit'+i).textContent=''});
  if(!file&&!example){scan.textContent='직무 항목을 직접 선택하세요.';return}
  const input=el('file'),exampleBtn=el('example');if(exampleBtn)exampleBtn.disabled=true;input.disabled=submit.disabled=true;checks.forEach(x=>x.disabled=true);
  scan.textContent='브라우저에서 PDF를 읽고 있습니다…';
  let task;
  try{
   if(example)file=await (await fetch('/example.pdf')).blob();
   if(file.size>5*1024*1024)throw Error();
   const pdf=await import('/pdf.min.mjs');
   pdf.GlobalWorkerOptions.workerSrc='/pdf.worker.min.mjs';
   task=pdf.getDocument({data:new Uint8Array(await file.arrayBuffer()),isEvalSupported:false,useWasm:false,disableFontFace:true});
   const doc=await task.promise;if(doc.numPages>20)throw Error();
   const pages=[];
   for(let i=1;i<=doc.numPages;i++){
    if(epoch!==token)return;
    pages.push(Resume.lines((await (await doc.getPage(i)).getTextContent()).items));
   }
   if(epoch!==token)return;
   const review=Resume.inspect(pages,r);
   review.found.forEach((hit,j)=>{if(hit.length){checks[j].checked=true;el('hit'+j).textContent=' · '+hit.join(', ')+'쪽'}});
   evidence(review.rows);
   el('clear').hidden=false;
   const count=review.found.filter(hit=>hit.length).length;
   scan.textContent=count?'직무 항목 '+count+'개를 찾았습니다. 아래 항목을 확인하면 바로 기본 연습을 시작할 수 있습니다.':'일치하는 직무 항목이 없습니다. 아래에서 직접 선택해 주세요.';
  }catch{scan.textContent='PDF를 읽지 못했습니다. 크기·암호·쪽수를 확인하거나 직접 선택하세요.'}
  finally{if(exampleBtn)exampleBtn.disabled=false;input.value='';input.disabled=submit.disabled=false;checks.forEach(x=>x.disabled=false);task?.destroy()}
 };
 el('direct').onsubmit=e=>{e.preventDefault();el('startPractice').click()};
 el('startLive').onclick=e=>{
  e.preventDefault();
  if(!ready || el("startLive").disabled || el("file").disabled)return;
  const skills=checks.filter(x=>x.checked).map(x=>+x.value);
  if(token!==epoch)return;
  const data={role:r,skills};
  if(rows.length){
   const excerpts=rows.flatMap(({page},i)=>el('select'+i).checked?[{page,text:el('line'+i).value.trim()}]:[]);
   const problem=Resume.validate(excerpts);
   if(problem){el('warning').textContent=problem;return}
   if(!el('consent').checked){el('warning').textContent='전송할 문장을 확인한 후 동의해 주세요.';return}
   Object.assign(data,{excerpts,consent:true});
  }else if(!skills.length){el('warning').textContent='직무 항목을 하나 이상 선택하세요.';return}
  run(r,data,token)
 };
 cat.samples.forEach(([name,role,y,s,items,desc],i)=>{
  if(role!==r)return;
  const b=document.createElement('button');b.className='card';b.innerHTML=`<strong>${name} · ${y}년 ↗</strong><p>${desc}</p><small>${s?s+'만 원':'연봉 협의'}</small>`;
  b.onclick=()=>practice(r,{sample:i},token);el('samples').append(b)
 })
}
const models={codex:'Codex',claude_code:'Claude Code'};
const teams={tech:'실무',hr:'HR',supervisor:'위원장'};
const seatLabels={implementation:'구현',fit:'직무 적합성',reliability:'장애 대응',terms:'처우',collaboration:'협업',chair:'면접 질문'};
const roster=[['tech','codex','implementation'],['tech','claude_code','fit'],['tech','codex','reliability'],
 ['hr','codex','terms'],['hr','claude_code','collaboration'],['supervisor','claude_code','chair']];
const phases={opinion:'독립 검토 중',response:'의견 대조 중',reconcile:'조건 조정 중',interview_questions:'질문 작성 중'};

function panelView(panel=[],final=false){
 const slots=roster.map(([team,model,seat])=>{
  const state=panel.find(x=>x.team===team && x.model===model && x.seat===seat);
  const steps=state?.steps||[];
  const last=steps[steps.length-1];
  const done={opinion:'독립 검토 완료',response:'교차 검토 완료',reconcile:'조건 조정 완료',interview_questions:'질문 작성 완료'};
  const description=state?.active?phases[state.active]:done[last];
  return `<li class="${state?.active?'working':last?'ready':''}">
    <small>${teams[team]} · ${seatLabels[seat]}</small><b>${models[model]}</b>
    <span>${description||'대기'}</span></li>`;
 });
 return `<div class="panel ${final?'finished':''}"><ul>${slots.join('')}</ul></div>`;
}
function completed(out,data){
 const nonempty=x=>typeof x==='string'&&x.trim().length>0;
 if(out?.source!=='cli'||!Array.isArray(out.panel)||out.panel.length!==6||
    !Array.isArray(out.notes)||out.notes.length!==5||!Array.isArray(out.checks)||
    !Array.isArray(out.questions)||out.questions.length!==3||!out.questions.every(nonempty)||
    !Number.isInteger(out.rounds)||out.rounds<0||out.rounds>2||
    !Array.isArray(out.stages)||!out.stages.includes('compose_card'))return false;
 if(data.excerpts && !out.questions[0].includes(data.excerpts[0].text))return false;
 return roster.every(([team,model,seat])=>{
  const same=x=>x?.model===model&&x.team===team&&x.seat===seat;
  const node=out.panel.find(same);
  if(!node||node.active||!Array.isArray(node.steps))return false;
  const steps=node.steps;
  if(team==='supervisor')return steps.at(-1)==='interview_questions'&&
     steps.length<=out.rounds+1&&steps.slice(0,-1).every(x=>x==='reconcile');
  return nonempty(out.notes.find(same)?.reason)&&steps[0]==='opinion'&&
     steps.length===out.rounds+2&&steps.slice(1).every(x=>x==='response');
 });
}

async function requestJob(payload){
 const res=await fetch('/api/live',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(10000)});
 if(!res.ok)throw Error(String(res.status));
 return res.json();
}
async function checkProgress(ticket,token){
 // The only automatic network retries are lookups for an existing ticket.
 for(let attempt=0;token===epoch;attempt++){
  try{return await requestJob({ticket})}
  catch(error){
   if(token!==epoch)return;
   if(attempt>=2||!(['502','503','504'].includes(error.message)||
      ['TimeoutError','TypeError','AbortError'].includes(error.name)))throw error;
   el('activity').textContent='연결이 잠시 끊겼습니다. 같은 접수번호로 진행 상황을 다시 확인합니다.';
   await new Promise(resolve=>setTimeout(resolve,3000*(attempt+1)));
  }
 }
}
async function run(r,data,token,ticket=null){
 if(token!==epoch)return;
 const sample=cat.samples[data.sample];

 const stages={start:'서류 준비',main_supervisor:'검토 준비',document_screening:'실무·HR 교차 평가',peer_review:'의견 대조',check_consensus:'합의 확인',reconcile:'재검토',supervisor_decide:'면접 질문 작성',generate_interview_questions:'결과 정리'};
 root.innerHTML=`<article><span class="label">LIVE REVIEW</span><h1>${roles[r]} · 교차 검토</h1>
 <p id="activity" role="status">접수 중입니다.</p><div id="participants">${panelView()}</div>
 <small>실무와 HR이 각자 검토한 뒤 의견을 대조합니다. 조건 조정은 최대 두 번 진행하며 위원장이 질문을 작성합니다. 완료될 때까지 이 화면을 유지해 주세요.</small></article>`;
 root.focus({preventScroll:true});window.scrollTo(0,0);
 try{
  if(!ticket){
   const probe=await fetch('/api/live',{credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(10000)});
   if(token!==epoch)return;
   if(!probe.ok || (await probe.json()).ready!==true)throw Error('unavailable');
  }
  if(token!==epoch)return;
  if(!ticket)ticket=(await requestJob(data)).ticket;
  if(!/^[a-f0-9]{64}$/.test(ticket))throw Error('invalid');
  let out;
  for(let i=0;i<480 && token===epoch;i++){
   const job=await checkProgress(ticket,token);
   if(token!==epoch)return;
   if(job.state==='done'){out=job.result;break}
   if(job.state==='failed')throw Error('failed');
   el('participants').innerHTML=panelView(job.panel);
   el('activity').textContent=(job.state==='queued'?'대기 중':stages[job.stage]||'평가 중')+' · 이 화면에서 기다려 주세요.';
   await new Promise(resolve=>setTimeout(resolve,3000));
  }
  if(token!==epoch)return;
  if(!out)throw Error('timeout');
  if(!completed(out,data))throw Error('invalid');
  const items=sample?sample[4]:data.skills;
  root.innerHTML=`<a class="back" href="#home">← 전체 직무</a><h1>${roles[r]} · ${sample?sample[0]:'내 모의 지원'}</h1>
  <p>Claude Code와 Codex의 교차 검토 결과입니다. 두 AI가 각각 세 가지 역할을 맡았습니다. 실제 채용 판정에는 사용되지 않습니다.</p>
  ${panelView(out.panel,true)}
  ${data.excerpts?`<details class="inputs"><summary>내가 보낸 경험 ${data.excerpts.length}개</summary>${data.excerpts.map(x=>`<p>${Number(x.page)}쪽 · ${esc(x.text)}</p>`).join('')}</details>`:''}
  <div class="split"><section><span class="label">REVIEW</span><h2>면접 전에 확인할 내용</h2>
  <p>${items.map(j=>cat.roles[r][1][j]).join(' · ')||'선택한 직무 항목 없음'}</p>
  <p>${out.checks.length?esc(out.checks.join(' · ')):'추가 협의 조건이 없습니다.'}</p>
  ${out.notes.map((x,i)=>`<div class="fact"><span class="tag">${x.team==='tech'?'실무':'HR'} · ${esc(seatLabels[x.seat])} · ${esc(models[x.model])}</span><p>${esc(x.reason)}</p></div>`).join('')}</section>
  <aside><span class="tag chair">위원장 · Claude Code</span><h2>연습할 면접 질문 3개</h2>${out.questions.map((x,i)=>`<div class="fact"><b>0${i+1}</b><p>${esc(x)}</p></div>`).join('')}
  <details><summary>LangGraph 실행 기록 · 조건 조정 ${Number(out.rounds)}회</summary><p class="trace">${out.stages.map(esc).join(' → ')}</p></details>
  <button class="btn" id="again">다시 체험하기</button></aside></div>`;
  el('again').onclick=render;
 }catch(error){
  if(token!==epoch)return;
  const retry=/^[a-f0-9]{64}$/.test(ticket) && !['404','failed','invalid'].includes(error.message);
  const messages={
   '429':retry?'조회 요청이 많습니다. 잠시 뒤 진행 상태를 확인해 주세요.':'동일 IP 10분당 1건, 전체 시간당 6건 또는 대기 한도에 도달했습니다. 잠시 후 다시 시도해 주세요.',
   unavailable:'실시간 심사 서버가 준비되지 않아 이력서 문장을 전송하지 않았습니다.',
   '400':'전송할 경력 문장과 직무 항목을 다시 확인해 주세요.',
   '404':'조회 기간이 지났거나 접속 환경이 변경됐습니다.',
   '503':'평가 서버에 일시적으로 연결할 수 없습니다.',
   failed:'두 AI의 검토를 끝내지 못했습니다. 완성된 평가 결과가 없어 이번 심사를 종료했습니다.',
   invalid:'평가 결과를 확인할 수 없습니다.'
  };
  const detail=retry?'같은 접수번호로 조회합니다. 새 심사는 시작되지 않습니다.':
   '직무로 돌아가서 참고 공고와 면접 연습 문항을 볼 수 있습니다. 자동으로 다시 제출하지 않습니다.';
  root.innerHTML=`<article role="alert"><h2>${retry?'진행 상태를 확인하지 못했습니다':'심사 결과를 표시할 수 없습니다'}</h2><p>${messages[error.message]||'평가 서버의 응답을 받지 못했습니다.'}</p><p>${detail}</p><button class="btn" id="retry">${retry?'진행 상태 다시 확인':'직무로 돌아가기'}</button> <a href="#home">처음으로</a></article>`;
  el('retry').onclick=()=>{
   if(token!==epoch)return;
   if(retry)return run(r,data,token,ticket);
   apply(r,++epoch,data.skills,data.excerpts);

   root.focus({preventScroll:true});
   if(sample)el('samples').scrollIntoView();else window.scrollTo(0,0);
  }
 }
}
function render(){
 const token=++epoch;
 const route=location.hash.match(/^#apply-([012])-\d$/);
 if(route)apply(+route[1],token);else {home();checkService(token)}
 root.focus({preventScroll:true});if(location.hash==='#jobs')el('jobs').scrollIntoView();else window.scrollTo(0,0);
}
fetch('/catalog.json').then(r=>r.json()).then(data=>{cat=data;addEventListener('hashchange',render);render()}).catch(()=>root.textContent='직무 목록을 불러오지 못했습니다. 새로고침해 주세요.');

