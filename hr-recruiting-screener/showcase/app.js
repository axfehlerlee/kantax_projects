const roles = [
  ['Backend Engineer','백엔드 엔지니어','선적 예약과 통관 상태를 연결하는 API를 만듭니다.','선사에서 같은 선적 이벤트를 두 번 보내도 해외 창고 재고가 한 번만 바뀌도록 설계해 보세요.','API 설계 · 동시성 제어 · 장애 복구'],
  ['Data Analyst','데이터 분석가 (DA)','항로별 지연 원인을 찾아 도착 예정일의 정확도를 높입니다.','부산에서 로테르담까지 운송이 늦어졌다면 선적 대기, 해상 운송, 수입 통관 중 어디서 시간이 늘었는지 찾아보세요.','SQL · 지표 정의 · 데이터 품질'],
  ['AI Engineer','AI 엔지니어','무역 서류에서 품목과 수량을 추출하고 불일치를 찾습니다.','상업송장과 포장명세서의 수량이 다를 때 담당자가 원문을 대조할 수 있도록 근거와 함께 표시해 보세요.','문서 AI · 모델 평가 · 검토 자동화']
];
const scenarios = [
  cases,
  [{name:'윤지표',years:3,salary:5200,cap:5000,facts:[['SQL로 선적 시각과 실제 도착 시각을 연결해 항로별 지연율을 집계했다.',1],['지연율을 낮춘 효과는 산출 기준이 적혀 있지 않다.',null]],
    insight:'항로별 집계 경험은 확인됩니다. 결항 건이 분모에서 빠졌는지에 따라 지연율이 달라지므로 면접에서 지표 정의를 확인합니다.',
    questions:['지연율을 계산할 때 결항과 아직 도착하지 않은 화물을 어떻게 처리했나요?','출발항과 도착항의 시간대 차이를 SQL에서 어떻게 보정했나요?','운송량이 적은 항로에서 지연율이 급등하면 무엇부터 확인하겠습니까?']},
   {name:'한분석',years:2,salary:4700,cap:5000,facts:[['통관 접수부터 반출까지 걸린 시간을 국가별로 시각화했다.',1]],insight:'통관 시간을 구간별로 나눈 경험이 보입니다. 현장에서 이 지표를 어떻게 활용했는지 확인합니다.',questions:['반출 시각이 비어 있는 건은 어떻게 표시했나요?','평균과 중앙값 중 어떤 값을 보고했나요?','담당자가 대시보드를 보고 바꾼 업무가 있었나요?']}],
  [{name:'서모델',years:4,facts:[['상업송장 품목과 수량을 OCR로 추출하고 원문 위치를 표시했다.',1],['새로운 서식에서의 추출 정확도는 확인되지 않았다.',null]],insight:'원문을 대조하는 기능은 확인됩니다. 처음 보는 송장 서식에서도 동작하는지 평가 설계를 확인합니다.',questions:['학습용과 평가용 송장에 같은 서식이 섞이지 않도록 어떻게 나눴나요?','품목명과 수량의 추출 오류를 각각 어떻게 측정했나요?','어떤 경우에 자동 처리를 멈추고 담당자에게 넘기겠습니까?']},
   {name:'최검색',years:3,facts:[['운송 지침 검색 서비스에서 답변에 근거 문단을 연결했다.',2]],insight:'근거 문단을 연결한 경험이 있습니다. 개정 전 지침이 검색되는 상황에서 답변을 어떻게 제한하는지 확인합니다.',questions:['지침의 시행일을 검색 조건에 어떻게 반영했나요?','근거가 부족할 때 답변을 보류하는 기준은 무엇인가요?','검색 오류와 생성 오류를 어떻게 구분했나요?']}]
];
const notes=['실무팀은 예약 API 구현 경험을 긍정적으로 봤습니다. HR이 희망 연봉과 예산의 차이를 짚자 실무팀도 면접 일정 확정 전에 협의 가능 여부를 묻기로 했습니다.','배차와 재고 동기화 경험이 공고와 맞아 다섯 의견이 처음부터 일치했습니다. 면접에서는 직접 내린 설계 결정을 확인합니다.','분산 결제 시스템을 단독 설계했다는 진술을 원문에서 확인하지 못했습니다. 두 차례 조정 후에도 의견이 갈렸고 면접관 공유가 보류됐습니다.'];
const labels={approve:'추천',conditional:'조건부',reject:'미추천'};
const names={codex:'Codex',claude_code:'Claude Code',gemini:'Gemini'};
const root=document.querySelector('main');
const link=(url,text)=>'<a class="btn" href="#'+url+'">'+text+' <span>→</span></a>';
function render(){
 const [,stage,r,n]=location.hash.match(/^#(apply|review|interview)-([012])-([012])$/)||[];
 const role=roles[r], list=scenarios[r], c=list?.[n];
 if(!c){
 root.innerHTML=`<div class="hero"><img src="kant.jpg" alt="칸트물류에 지원해 볼까요? 국제 항공기와 컨테이너선"><section><span class="label">GLOBAL TRADE / CAREERS</span><h1>바다와 하늘을 잇는<br>물류 기술팀에 합류하세요</h1><p>칸트물류는 해상·항공 운송부터 수출입 통관, 해외 창고까지 연결합니다. 가상 이력서로 지원하고 채용팀이 어떤 질문을 남기는지 확인해 보세요.</p>${link('jobs','모집 직무 살펴보기')}</section></div>
 <div class="row bar" id="jobs"><h2>모집 직무 3개</h2><small>이력서 업로드 없이 체험</small></div><div class="grid">${roles.map(([en,title,desc],i)=>`<a class="card" href="#apply-${i}-0"><span class="label">0${i+1} / ${en}</span><div class="row"><strong>${title}</strong><b>↗</b></div><p>${desc}</p></a>`).join('')}</div>`;
 }else{
 const route=(s)=>s+'-'+r+'-'+n;
 const shared=r==='0'?c.shared:true;
 const mode=r==='0'?'심사 엔진 · 합성 데이터 실행 기록':'기획 시나리오 · 수동 작성 예시';
 const evidence=c.facts.map(([s,page])=>`<div class="fact"><span class="tag ${page?'':'warn'}">${page?'이력서 '+page+'쪽 · 원문 대조':'근거 미확인'}</span><p>${s}</p></div>`).join('');
 const votes=c.votes?.map(([group,who,a,b])=>`<div class="vote"><b><small>${group==='tech_review'?'실무':'HR'}</small>${names[who]}</b><span>${labels[a]}</span><span>→</span><span>${labels[b]}</span></div>`).join('');
 const summary=c.insight||notes[n];
 root.innerHTML=`<a class="back" href="#home">← 전체 직무</a><div class="row"><h1>${role[1]}</h1></div><p>${mode}</p>
 <div class="step">${['모의 지원','채용팀 검토','면접 준비'].map((s,i)=>['apply','review','interview'][i]===stage?`<strong>0${i+1} ${s}</strong>`:s).join('　/　')}</div>
 ${stage==='apply'?`<article><span class="label">TEAM MISSION</span><h2>${role[2]}</h2><p>${role[3]}</p><span class="tag">${role[4]}</span>${jd(jobs[r])}</article>
 <h2 class="bar">가상 지원자를 선택하세요</h2><div class="grid">${list.map((v,i)=>`<a class="card ${i==n?'active':''}" aria-current="${i==n}" href="#apply-${r}-${i}"><div class="row"><strong>${v.name} · ${v.years}년</strong><b>${i==n?'✓ 선택됨':'선택'}</b></div><p>${v.facts[0][0]}</p></a>`).join('')}</div><div class="bar">${link(route('review'),c.name+' 이력서로 모의 지원')}</div>`:
 stage==='review'?`<div class="split"><article><span class="label">01 / DOCUMENTS</span><h2>${c.name} · 경력 ${c.years}년</h2>${evidence}
 ${c.salary?`<div class="note">희망 연봉 ${c.salary.toLocaleString('ko')}만 원<p>모의 연봉 기준 ${c.cap.toLocaleString('ko')}만 원 · ${c.salary>c.cap?'협의 필요':'범위 내'}</p></div>`:'<div class="note">연봉 · 면접 후 협의</div>'}
 <a class="back" href="#${route('apply')}">← 다른 이력서 선택</a></article>
 <aside><span class="label">02 / CROSS REVIEW</span><h2>${votes?'AI 교차 검토 · 실무 3석과 HR 2석':'채용팀 검토 예시'}</h2>
 ${votes?`<p>첫 의견 → 조정 후 의견 · 조정 ${c.rounds}회</p>${votes}`:''}<div class="note"><b>${shared?'면접 질문 공유 승인 예시':'HR 검토 대기'}</b><p>${summary}</p></div>
 ${shared?link(route('interview'),'면접 질문 3개 보기'):link('apply-0-0','다른 사례 체험')}</aside></div>`:
 shared?`<article><span class="label">INTERVIEW / ${c.name}</span><h2>면접에서 무엇을 물어볼까요?</h2><p>${summary}</p>${c.questions.map((q,i)=>`<details ${i?'':'open'}><summary>질문 0${i+1}</summary><p>${q}</p></details>`).join('')}<div class="row bar"><a class="back" href="#${route('review')}">← 검토 근거</a>${link('home','다른 직무 보기')}</div></article>`:link(route('review'),'HR 검토 대기 · 근거 보기')}`;
 }
 root.focus({preventScroll:true});if(location.hash==='#jobs') document.getElementById('jobs').scrollIntoView(); else window.scrollTo(0,0);
}
addEventListener('hashchange',render);
render();
