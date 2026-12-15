const jobs=[
 {
  task:'선사 API 연동과 해상 화물 추적 서비스를 운영합니다. 장애 원인을 추적하고 재발 방지 기준을 세운 경험을 봅니다.',
  prompt:'같은 예약이나 선적 요청이 중복으로 들어온 사례를 소개해 주세요. 본인이 선택한 처리 방식과 재발 여부를 어떻게 확인했나요?',
  hint:'중복 발생 조건 → 본인이 설계한 방어 로직 → 장애 전후 중복 건수',
  pay:'커머스온의 글로벌 물류 Java 백엔드 공고는 연 4,000 ~ 5,000만 원을 제시했습니다. 아래 체험은 기존 심사 엔진의 경력별 모의 예산을 사용합니다.',
  links:[['트레드링스 · 해상 물류 백엔드','https://www.wanted.co.kr/wd/399577'],['커머스온 · 연봉 공고','https://www.jobkorea.co.kr/Recruit/GI_Read/49361374']]
 },
 {
  task:'운송 이력에서 비효율 노선을 찾고, 비용과 서비스 품질을 함께 비교해 운영팀에 개선안을 제시합니다.',
  prompt:'운송 지연이나 작업 병목을 찾은 사례를 들려주세요. SQL로 어떤 데이터를 묶었고, 지표를 보고 현장 팀이 무엇을 바꿨나요?',
  hint:'분석 대상과 기간 → 지표의 분모와 제외 조건 → 현장 조치와 비용 변화',
  pay:'바삭의 물류·데이터 관리 공고는 연 3,200 ~ 5,000만 원입니다. 관리 업무가 포함된 인접 직무로, 이 체험에서는 연 5,000만 원을 협의 기준으로 가정했습니다.',
  links:[['쿠팡로지스틱스서비스 · 운송 분석','https://www.coupang.jobs/en/jobs/8428590/%EC%BF%A0%ED%8C%A1%EB%A1%9C%EC%A7%80%EC%8A%A4%ED%8B%B1%EC%8A%A4%EC%84%9C%EB%B9%84%EC%8A%A4-%EB%B0%80%ED%81%AC%EB%9F%B0-%EC%9A%B4%EC%86%A1-%EA%B4%80%EB%A6%AC-%EB%B0%8F-%EB%8D%B0%EC%9D%B4%ED%84%B0-%EB%B6%84%EC%84%9D-%EB%8B%B4%EB%8B%B9%EC%9E%90-%EB%AA%A8%EC%A7%91/'],['바삭 · 물류 데이터 관리','https://www.jobkorea.co.kr/Recruit/GI_Read/50232856']]
 },
 {
  task:'운송 서류의 수기 입력을 줄이고, 추출 신뢰도가 낮으면 원문과 함께 검토자에게 전달합니다.',
  prompt:'문서 AI가 잘못 읽거나 답한 사례를 설명해 주세요. 어떤 평가 자료로 검증했고, 언제 사람에게 처리를 넘기도록 했나요?',
  hint:'오류 유형 → 서식별 평가와 실패 비용 → 검토 전환 기준 및 결과',
  pay:'국내 물류 문서 AI 직무의 비교 가능한 연봉을 확인하지 못해 면접 후 협의로 설정했습니다. Cargomatic의 미국 원격직 공고는 연 15만 ~ 21만 달러로 국내 기준에서 제외했습니다.',
  links:[['포트로직스 · 운송 서류 자동화','https://www.wanted.co.kr/wd/395871'],['Cargomatic · 미국 AI 직무','https://job-boards.greenhouse.io/cargomatic/jobs/5207803008']]
 }
];
function jd(job){
 return `<div class="note"><h3>담당 업무와 검토 기준</h3><p>${job.task}</p></div>
 <details><summary>연봉 조건과 참고 공고</summary><p>${job.pay}</p><p>2026.12.14 기준 참고 자료입니다. 마감 공고가 포함되며 업계 평균을 뜻하지 않습니다.</p>
 ${job.links.map(([name,url])=>`<a class="back" href="${url}" target="_blank" rel="noopener noreferrer">${name} ↗</a>`).join('　')}</details>
 <details><summary>지원서 문항 연습하기</summary><p>${job.prompt}</p><div class="note">${job.hint}</div>
 <label for="practice">개인정보 없이 답변 연습 · 500자</label><textarea id="practice" maxlength="500" autocomplete="off" spellcheck="false" placeholder="내가 직접 한 일과 확인한 결과를 적어 보세요."></textarea>
 <small>연습 답변은 서버에 전송하거나 평가에 사용하지 않습니다. 화면을 이동하면 지워집니다.</small></details>`;
}
