// Shared between the PDF.js client and the one-case verification command.
const Resume = (() => {
  const patterns = [
    [/api\b|restful|graphql|엔드포인트/i, /동기화|정합성|트랜잭션|transaction/i, /장애|복구|모니터링|incident/i],
    [/sql|쿼리/i, /지표|kpi|지연율|전환율/i, /시각화|대시보드|tableau|power bi/i],
    [/ocr|문서 처리|문서 추출/i, /모델 평가|정확도|f1.score|precision|recall/i, /\brag\b|검색|retrieval/i]
  ];
  const sensitive = /@|https?:\/\/|www\.|(?:\d[ .()+-]*){9}|주민등록|생년월일|연락처|전화번호|이메일|자택|거주지|상세주소|성명|이름\s*[:：]|[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]/i;
  function inspect(pages, role) {
    const found = [[], [], []], seen = new Set(), rows = [];
    pages.forEach((content, index) => {
      const page = index + 1;
      // Continue only a grammatically unfinished line on the same page.
      // A blank, private line, heading or bullet is a hard boundary.
      const parts = content.split(/\r?\n/).map(raw=>raw.normalize('NFKC').replace(/\s+/g,' ').trim());
      const continuation = /(?:으로|에서|에게|까지|하며|하고|도록|하던|위해|는데|에도|통해|을|를|과|와|로|뒤|및|[,，])$/;
      const newItem = /^(?:[-*•▪●▶■◆·‣]|\d+[.)]\s|.{1,14}[:：])/;
      for (let i=0; i<parts.length; i++){
        let line=parts[i];
        if(!line || sensitive.test(line))continue;
        while(continuation.test(line) && line.length<180 && parts[i+1] &&
              !newItem.test(parts[i+1]) && !sensitive.test(parts[i+1])){
          line+=' '+parts[++i];
        }
        const matches = patterns[role].map(re => re.test(line));
        matches.forEach((hit, j) => {
          if (hit && !found[j].includes(page)) found[j].push(page);
        });
        if (!matches.some(Boolean) && !/개발|설계|도입|구축|운영|분석|프로젝트|개선|자동화|설정|절감|협업|배포|구현|유지보수|designed|built|implemented|developed|improved/i.test(line)) continue;
        if (line.length < 8 || seen.has(line)) continue;
        seen.add(line);
        rows.push({page, text: line, priority:Number(matches.some(Boolean))});
      }
    });
    rows.sort((a,b) => b.priority-a.priority);
    return {found, rows:rows.slice(0,12).map(({page,text})=>({page,text}))};
  }
  function validate(rows) {
    if (rows.length < 1 || rows.length > 3) return '전송할 경험을 1 ~ 3개 선택하세요.';
    if (rows.some(x=>x.text.length < 8 || x.text.length > 180 || sensitive.test(x.text)))
      return '각 문장을 8 ~ 180자로 정리하고 연락처, 주소, 링크 등 개인정보를 지워 주세요.';
    if (new Set(rows.map(x=>x.text)).size !== rows.length) return '중복된 문장을 제외해 주세요.';
    return '';
  }
  function lines(items) {
    let text = '';
    for (const item of items) {
      if (typeof item.str !== 'string') continue;
      text += item.str + (item.hasEOL ? '\n' : ' ');
    }
    return text;
  }
  return {inspect, validate, lines};
})();
if (typeof module !== 'undefined') module.exports = Resume;
