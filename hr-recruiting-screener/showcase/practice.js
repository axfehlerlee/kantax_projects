// Existing public LangGraph practice route. No excerpt, filename or model call.
async function practice(r,data,token){
 if(token!==epoch)return;
 const sample=cat.samples[data.sample];
 root.innerHTML='<article role="status">직무 항목 대조 중 · 연봉 확인 → 실무 및 HR 검토 → 질문 구성</article>';window.scrollTo(0,0);
 try{
  const res=await fetch('/api/screen',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data),credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(35000)});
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
  <details><summary>LangGraph 실행 기록 · 조건 조정 ${out.rounds}회</summary><p class="trace">${out.stages.map(esc).join(' → ')}</p><small>연습 실행 번호 ${esc(out.run.slice(0,8))}</small></details>
  <button class="btn" id="again">다시 체험하기</button></aside></div>`;
  el('again').onclick=render;
 }catch{if(token!==epoch)return;root.innerHTML='<article>심사 결과를 받지 못했습니다. 잠시 후 다시 시도해 주세요.<p></p><button class="btn" id="retry">다시 실행</button> <a href="#home">처음으로</a></article>';el('retry').onclick=()=>practice(r,data,token)}
}

