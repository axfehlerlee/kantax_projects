const root=document.querySelector('main');
const roles=['백엔드 엔지니어','데이터 분석가 (DA)','AI 엔지니어'];
const pay=['경력 2년 미만 3,500 ~ 4,800만 원 · 2년 이상 5년 미만 4,500 ~ 6,000만 원 · 5년 이상 5,800 ~ 8,500만 원','연차와 관계없이 5,000만 원을 비교 기준으로 사용합니다.','연봉은 개별 협의합니다. 금액 비교를 생략합니다.'];
const patterns=[[/\bapi\b|restful|graphql|엔드포인트/i,/동기화|정합성|트랜잭션|transaction/i,/장애|복구|모니터링|incident/i],[/sql|쿼리/i,/지표|kpi|지연율|전환율/i,/시각화|대시보드|tableau|power bi/i],[/ocr|문서 처리|문서 추출/i,/모델 평가|정확도|f1.score|precision|recall/i,/\brag\b|검색|retrieval/i]];
let cat,epoch=0;
const el=id=>document.getElementById(id);
const esc=t=>String(t).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const choice=(i)=>`<a class="card" href="#apply-${i}-0"><span class="label">0${i+1} / ${['Backend Engineer','Data Analyst','AI Engineer'][i]}</span><div class="row"><strong>${roles[i]}</strong><b>↗</b></div><p>${jobs[i].task}</p></a>`;
function home(){
 root.innerHTML=`<div class="hero"><img src="kant.jpg" alt="칸트물류에 지원해 볼까요?"><section><span class="label">GLOBAL TRADE / CAREERS</span><h1>내 이력서라면<br>무엇을 물어볼까요?</h1><p>국제 수출입 물류회사 칸트물류에 모의 지원하세요. PDF에서 찾은 직무 항목을 직접 확인하고, 연봉 협의 사항과 면접 질문 3개를 받아보세요.</p><a class="btn" href="#jobs">직무 선택하기 →</a></section></div>
 <div class="row bar" id="jobs"><h2>모집 직무 3개</h2><small>로그인 없이 체험</small></div><div class="grid">${roles.map((_,i)=>choice(i)).join('')}</div>
 <article class="bar"><h2>두 가지 방법으로 체험하세요</h2><p><b>내 이력서로 직접 지원</b> · 브라우저가 PDF에서 직무 키워드를 찾습니다. 선택한 항목, 경력 연수와 희망 연봉만 서버로 보내 규칙 기반으로 검토합니다. 파일 없이 직접 선택해도 됩니다.</p><p><b>가상 지원자 7명 비교</b> · Gemini가 미리 작성한 실무·HR 메모와 질문을 확인하세요. 두 방식 모두 지원할 때마다 서버에서 LangGraph를 실행합니다.</p><details><summary>직무별 연봉 기준 보기</summary>${roles.map((t,i)=>`<p><b>${t}</b> · ${pay[i]}</p>`).join('')}<p>모의 연봉은 세전 연간 금액입니다. 희망액이 상한을 넘으면 협의 질문을 추가합니다. 실제 제안이나 업계 평균이 아닙니다.</p></details></article>`;
}
function apply(r,token){
 const skills=cat.roles[r][1];
 root.innerHTML=`<a class="back" href="#home">← 전체 직무</a><h1>${roles[r]}</h1><div class="split"><section><span class="label">01 / APPLY</span><h2>내 이력서로 모의 지원</h2>
 <p>PDF는 이 기기에서만 읽습니다. 원본, 이름, 연락처, 파일명, 문장은 전송하지 않습니다. 실제 입사지원서가 접수되지 않습니다.</p>
 <form id="direct"><label for="file">텍스트 PDF 선택 · 선택 사항 · 최대 5MB / 20쪽</label><input id="file" type="file" accept="application/pdf,.pdf">${r===0?'<button type="button" class="example" id="example">예제 PDF로 항목 찾기</button>':''}<p role="status" id="scan">파일이 없으면 아래에서 직접 선택하세요.</p>
 <fieldset><legend>전송할 직무 항목</legend>${skills.map((s,j)=>`<label><input type="checkbox" value="${j}"> ${s}<small id="hit${j}"></small></label>`).join('')}</fieldset>
 <p>키워드 일치는 경력 검증을 뜻하지 않습니다. 실제로 설명할 수 있는 항목만 선택하세요.</p>
 <label for="years">관련 경력 (만 연수 · 신입은 0)</label><input id="years" type="number" required min="0" max="60" step="1" placeholder="예시 3">
 ${r===2?'':`<label for="salary">희망 연봉 (만 원 · 비워두면 협의)</label><input id="salary" type="number" min="1" max="99999" step="1" placeholder="예시 5500">`}
 <p id="budget"></p><button class="btn" type="submit">선택한 정보로 심사 체험 →</button></form></section>
 <aside><span class="label">02 / JOB DESCRIPTION</span><h2>담당 업무와 모의 연봉</h2><p>${pay[r]}</p><small>세전 연간 기준 · 상한 초과 시 협의 사항으로 표시</small>${jd(jobs[r])}</aside></div>
 <h2 class="bar">가상 지원자로 체험하기</h2><p>Gemini 합성 사례 · 개인 입력값은 사용하지 않습니다.</p><div class="grid" id="samples"></div>`;
 const checks=[...root.querySelectorAll('input[type=checkbox]')];
 const years=el('years'),salary=el('salary');
 years.oninput=()=>{el('budget').textContent=r===0&&years.value&&years.validity.valid?'경력별 모의 상한 '+(years.value<2?'4,800':years.value<5?'6,000':'8,500')+'만 원':''};
 el('file').onchange=e=>scanPDF(e.target.files[0]);
 if(el('example'))el('example').onclick=()=>scanPDF(null,true);
 async function scanPDF(file,example=false){
  const scan=el('scan'),submit=el('direct').querySelector('button');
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
   const hits=[[],[],[]];
   for(let i=1;i<=doc.numPages;i++){
    if(epoch!==token)return;
    const text=(await (await doc.getPage(i)).getTextContent()).items.map(x=>x.str).join(' ');
    patterns[r].forEach((re,j)=>{if(re.test(text))hits[j].push(i)});
   }
   if(epoch!==token)return;
   hits.forEach((pages,j)=>{if(pages.length){checks[j].checked=true;el('hit'+j).textContent=' · '+pages.join(', ')+'쪽'}});
   scan.textContent=hits.flat().length?'감지한 항목을 확인하고 수정하세요.':'일치하는 텍스트가 없습니다. 스캔본은 직접 선택하세요.';
  }catch{scan.textContent='PDF를 읽지 못했습니다. 크기·암호·쪽수를 확인하거나 직접 선택하세요.'}
  finally{if(exampleBtn)exampleBtn.disabled=false;input.value='';input.disabled=submit.disabled=false;checks.forEach(x=>x.disabled=false);task?.destroy()}
 };
 el('direct').onsubmit=e=>{e.preventDefault();run(r,{role:r,years:+years.value,salary:salary?.value?+salary.value:null,skills:checks.filter(x=>x.checked).map(x=>+x.value)},token)};
 cat.samples.forEach(([name,role,y,s,items,desc],i)=>{
  if(role!==r)return;
  const b=document.createElement('button');b.className='card';b.innerHTML=`<strong>${name} · ${y}년 ↗</strong><p>${desc}</p><small>${s?s+'만 원':'연봉 협의'}</small>`;
  b.onclick=()=>run(r,{sample:i},token);el('samples').append(b)
 })
}
async function run(r,data,token){
 if(token!==epoch)return;
 const sample=cat.samples[data.sample];
 root.innerHTML='<article role="status">직무 항목 대조 중 · 연봉 확인 → 실무 및 HR 검토 → 질문 구성</article>';window.scrollTo(0,0);
 try{
  const res=await fetch('/api/screen',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data),credentials:'omit',cache:'no-store',signal:AbortSignal.timeout(35000)});
  if(!res.ok)throw Error();
  const out=await res.json();if(token!==epoch)return;
  const items=sample?sample[4]:data.skills;
  root.innerHTML=`<a class="back" href="#home">← 전체 직무</a><h1>${roles[r]} · ${sample?sample[0]:'내 모의 지원'}</h1>
  <p>${sample?'Gemini 3.8 Flash가 미리 작성한 합성 사례의 메모와 질문을 검수해 사용했습니다.':'선택 항목을 이용한 규칙 기반 체험입니다. 개인 자료를 AI에 보내지 않습니다.'}</p>
  <div class="split"><section><span class="label">REVIEW</span><h2>면접 전에 확인할 내용</h2>
  <p>${items.map(j=>cat.roles[r][1][j]).join(' · ')||'선택한 직무 항목 없음'}</p>
  <div class="note"><b>연봉 · ${esc(out.salaryStatus)}</b><p>${out.cap?'모의 기준 상한 '+out.cap.toLocaleString('ko')+'만 원':'AI 엔지니어는 개별 협의'}</p></div>
  <p>${out.checks.length?esc(out.checks.join(' · ')):'추가 협의 조건이 없습니다.'}</p>
  ${out.notes.map((x,i)=>`<div class="fact"><span class="tag">${['실무 ①','실무 ②','실무 ③','HR · 처우','HR · 기여'][i]}</span><p>${esc(x)}</p></div>`).join('')}</section>
  <aside><span class="label">INTERVIEW</span><h2>연습할 면접 질문 3개</h2>${out.questions.map((x,i)=>`<div class="fact"><b>0${i+1}</b><p>${esc(x)}</p></div>`).join('')}
  <details><summary>LangGraph 실행 기록 · 조건 조정 ${out.rounds}회</summary><p class="trace">${out.stages.map(esc).join(' → ')}</p><small>실행 번호 ${esc(out.run.slice(0,8))}</small></details>
  <button class="btn" id="again">다시 체험하기</button></aside></div>`;
  el('again').onclick=render;
 }catch{if(token!==epoch)return;root.innerHTML='<article>심사 결과를 받지 못했습니다. 잠시 후 다시 시도해 주세요.<p></p><button class="btn" id="retry">다시 실행</button> <a href="#home">처음으로</a></article>';el('retry').onclick=()=>run(r,data,token)}
}
function render(){
 const token=++epoch;
 const route=location.hash.match(/^#apply-([012])-\d$/);
 if(route)apply(+route[1],token);else home();
 root.focus({preventScroll:true});if(location.hash==='#jobs')el('jobs').scrollIntoView();else window.scrollTo(0,0);
}
fetch('/catalog.json').then(r=>r.json()).then(data=>{cat=data;addEventListener('hashchange',render);render()}).catch(()=>root.textContent='직무 목록을 불러오지 못했습니다. 새로고침해 주세요.');

