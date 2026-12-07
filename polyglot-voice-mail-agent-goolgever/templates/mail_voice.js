(() => {
  const pageStage = document.querySelector("main").dataset.mailStage;
  const stage = pageStage === "done" && document.querySelector("[data-resume-calendar]") ? "sent" : pageStage;
  const mic = document.getElementById("mail-mic");
  const status = document.getElementById("mail-voice-status");
  const storageKey = "mail-next-voice-turn";
  function takeNextTurn() {
    try {
      const raw = sessionStorage.getItem(storageKey);
      sessionStorage.removeItem(storageKey);
      if (!raw) return false;
      const saved = JSON.parse(raw);
      const age = Date.now() - saved.at;
      return (saved.stage === stage || (saved.stage === "recipient" && stage === "clarify") || (saved.stage === "sent" && stage === "duplicate_mail") || (saved.stage === "done" && stage === "duplicate_calendar")) && age >= 0 && age < 45000;
    } catch { return false; }
  }
  const resume = takeNextTurn();
  if (!mic || !status) return;

  const voiceUrl = document.querySelector("main").dataset.voiceUrl;
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const supported = voiceUrl ? navigator.mediaDevices?.getUserMedia && window.MediaRecorder : Recognition;
  if (!supported || !window.isSecureContext) {
    status.textContent = "마이크를 사용하려면 HTTPS 주소를 Chrome이나 Safari에서 열어 주세요.";
    return;
  }
  let localKoreanAvailable = false;
  if (!voiceUrl && typeof Recognition.available === "function") {
    Promise.resolve().then(() => Recognition.available({langs: ["ko-KR"], processLocally: true}))
      .then(state => {
        localKoreanAvailable = state === "available";
        if (stage !== "dashboard" || !["downloadable", "downloading"].includes(state) || typeof Recognition.install !== "function") return;
        const install = document.createElement("button");
        install.type = "button";
        install.className = "quiet";
        install.textContent = "한국어 음성 인식 설치";
        status.after(install);
        install.addEventListener("click", async () => {
          install.disabled = true;
          status.textContent = "한국어 음성 인식 설치 중…";
          try {
            localKoreanAvailable = await Recognition.install({langs: ["ko-KR"], processLocally: true});
          } catch { localKoreanAvailable = false; }
          status.textContent = localKoreanAvailable ? "설치했어요. 마이크를 눌러 말해 주세요." : "설치를 마치지 못했어요. Chrome의 언어 설정을 확인해 주세요.";
          install.hidden = localKoreanAvailable;
          install.disabled = false;
        });
      })
      .catch(() => {});
  }
  const micLabel = mic.getAttribute("aria-label");
  const tips = {
    duplicate_mail: "그래도 보내줘 또는 취소라고 말해 주세요.",
    duplicate_calendar: "그래도 저장해줘 또는 취소라고 말해 주세요.",
    clarify: "메일로 작성하려면 네, 취소하려면 아니요라고 말해 주세요.",
    dashboard: "받는 사람부터 말해 주세요.",
    recipient: "“두 번째” 또는 회사 이름을 말해 주세요.",
    purpose: "약속 시간 또는 추가 선적 물품이라고 말해 주세요.",
    history: "평가 직전 또는 이전 초안으로 돌아가 달라고 말해 주세요.",
    draft: "보내려면 ‘보내 줘’라고 말해 주세요.",
    calendar: "날짜, 시각, 소요 시간 중 하나만 말해도 돼요.",
    sent: "일정을 추가하려면 ‘응’ 또는 ‘그래’, 마치려면 ‘아니’라고 말해 주세요."
  };
  let active;
  let finishListening;
  let prompt;
  let following = resume;
  const feedback = window.voiceFeedback;
  const reset = () => {
    feedback.close();
    active = null;
    finishListening = null;
    mic.setAttribute("aria-pressed", "false");
    mic.setAttribute("aria-label", micLabel);
    mic.title = micLabel;
  };
  const stop = () => {
    if (prompt) {
      clearTimeout(prompt.timer);
      prompt = null;
      window.speechSynthesis.cancel();
    }
    const session = active;
    reset();
    if (session) { try { session.abort(); } catch {} }
  };
  function cancelListening() {
    following = false;
    stop();
    status.textContent = "듣기를 껐어요.";
  }
  function submit(button) {
    if (!button || button.disabled) return false;
    button.form.requestSubmit(button);
    return true;
  }
  const compact = value => value.normalize("NFKC").toLowerCase().replace(/[\s.,!?。]+/gu, "");
  const purposeWords = words => words.replace("추가선정물품", "추가선적물품");
  function matchContact(words) {
    const options = [...document.querySelectorAll("[data-contact]")];
    if (/말고|취소|말아|지마|아니|않/u.test(words)) return null;
    const cleaned = words.replace(/^(?:그럼|그러면|음|저기)/u,"")
      .replace(/(?:사람|분|후보|연락처)(?:이요|이야|입니다|으로|로)?(?:골라줘|선택해줘|부탁해요?|할게요?|해주세요)?$/u,"")
      .replace(/(?:분|사람)?(?:으로|로)(?:골라줘|할게요?|하자|부탁해요?|해주세요)$/u,"")
      .replace(/(?:걸로|걸루)(?:해줘|할게요?)?$/u,"");
    const mailChoice = cleaned.replace(/(?:에게|한테|께)?(?:이메일|메일|전자우편|편지)(?:을|를)?(?:(?:보내|써|작성해|준비해|부탁해)(?:줘요?|주세요|주실래요?|요)?)?$/u, "");
    const choice = mailChoice.replace(/(?:에게|한테|께|으로|로)?(?:보내줘요?|보내주세요|선택해줘요?|선택해주세요|해줘)$/u, "");
    const ordinal = choice.match(/^(?:(\d+|일|이|삼|사|오)(?:번째|번)|((?:다섯|첫|한|두|세|네)번째|첫째|둘째|셋째|넷째|다섯째))(.*)$/u);
    if (ordinal) {
      const ordinals = {첫번째:1, 한번째:1, 첫째:1, 두번째:2, 둘째:2, 세번째:3, 셋째:3, 네번째:4, 넷째:4, 다섯번째:5, 다섯째:5};
      const number = ordinal[1]
        ? (/^\d+$/u.test(ordinal[1]) ? Number(ordinal[1]) : "일이삼사오".indexOf(ordinal[1]) + 1)
        : ordinals[ordinal[2]];
      const option = options[number - 1];
      if (!option) return null;
      const name = ordinal[3].replace(/(?:이요|이야|예요|요|번으로|으로|로)$/u, "").replace(/(?:상|씨|님|さん|様)$/u, "");
      if (!name) return option;
      const names = JSON.parse(option.dataset.names).flatMap(alias => [alias, ...alias.split(/\s+/u)]);
      return names.some(alias => compact(alias) === name) ? option : null;
    }
    const reference = choice.replace(/(?:(?:쪽|소속)(?:이요|으로|으로해줘)?|이요|입니다|으로해줘|로해줘|요)$/u, "");
    const matches = options.filter(option => {
      const company = compact(option.dataset.company);
      const aliases = JSON.parse(option.dataset.aliases || "[]");
      const names = JSON.parse(option.dataset.names).filter(Boolean);
      const bare = reference.replace(/(?:에게|한테|께)$/u,"").replace(/(?:상|씨|님)$/u,"");
      return [company, option.dataset.email, ...aliases, ...names].some(alias => reference === compact(alias)) ||
        names.some(name => [name,...name.split(/\s+/u)].some(part => part && bare === compact(part)));
    });
    return matches.length === 1 ? matches[0] : null;
  }
  // 현재 초안에 대한 명시적 발송 지시
  const sendRequest = /^(?:(?:그래|응|네|좋아|그럼|이제|바로|지금|그대로|이대로|그내용으로|이내용으로|확인했어|확인했습니다))*(?:(?:이|작성한|작성된)?(?:이메일|메일|초안)(?:을|를)?)?(?:지금|바로|그대로|이대로)?(?:보내(?:줘요?|주실래요?|주십시오|주세요|세요|자|라)?|(?:전송|발송)(?:해(?:줘요?|주세요|주실래요?|주십시오|라)?|하자|부탁(?:해요?|드립니다|드려요)))$/u;
  let awaitingRecipient = false;
  function confirmation(words) {
    if (/^(?:네|넵|예|응|그래|좋아|좋습니다|맞아|맞습니다|그렇게|그걸로|부탁해|진행해)(?:요|요네|해줘|해주세요|할게|부탁해)?$/u.test(words)) return "yes";
    if (/^(?:아니|아니요|아니오|아뇨|괜찮아|됐어|취소|그만)(?:요|해줘)?$/u.test(words)) return "no";
    return null;
  }
  function calendarChoice(words) {
    const yes = confirmation(words) === "yes" || /^(그래|그래줘|응|네|예|좋아|추가해줘|(?:(?:내|구글)?(?:일정표?|달력|캘린더|스케줄)(?:에|에도)?)(?:잡아|넣어|추가해|등록해|기록해|올려|저장해)(?:줘요?|주세요|주실래요?)?)$/u.test(words);
    const no = confirmation(words) === "no" || /^(아니|아니요|아니오|괜찮아|됐어|다음에|나중에|메일만|건너뛰어|넣지마|추가하지마)$/u.test(words);
    if (!yes && !no) return null;
    return document.querySelector(`button[value="calendar_${yes ? "yes" : "no"}"]`);
  }
  const saveSchedule = /^(?:응|네|그래|좋아)?(?:이대로|그대로|지금|바로)?(?:(?:이|새)?(?:일정|약속|스케줄|달력|캘린더|일정표)(?:을|를|에|에도)?)?(?:저장|등록|추가|기록)(?:해(?:줘요?|주세요|주실래요?|주십시오)?|하자|부탁해요?|부탁드립니다)$/u;
  function parseSchedule(transcript) {
    const words = compact(transcript.replace(/[,，]/gu,"|"));
    const zone = document.querySelector('[name=zone]').value;
    if (!zone) return null;
    const parts = new Intl.DateTimeFormat("en-CA", {timeZone:zone,year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date());
    const today = Object.fromEntries(parts.map(p => [p.type,p.value]));
    const pad = number => String(Number(number)).padStart(2,"0");
    const output = {};
    let rest = words.replace(/^(?:날짜는|시간은|시작은|소요시간은|미팅은|일정은)/u,"")
      .replace(/(?:으로해줘|로해줘|으로부탁해|으로|예요|이에요|이요|요)$/u,"");
    const relative = rest.match(/^(오늘|내일|모레)/u);
    const monthDay = rest.match(/^(?:(이번|다음)달)?(\d{1,2})일/u);
    const date = rest.match(/^(?:(\d{4})년)?(\d{1,2})월(\d{1,2})일/u);
    if (relative) {
      const day = new Date(Date.UTC(+today.year,+today.month-1,+today.day+{오늘:0,내일:1,모레:2}[relative[1]]));
      output.date=day.toISOString().slice(0,10);
      rest=rest.slice(relative[0].length);
    } else if (date) {
      const iso=(date[1] || today.year)+"-"+pad(date[2])+"-"+pad(date[3]);
      const day=new Date(iso+"T00:00:00Z");
      if (date[1]==="0000" || !Number.isFinite(+day) || !day.toISOString().startsWith(iso)) return null;
      output.date=iso;
      rest=rest.slice(date[0].length);
    }
    if (!output.date && monthDay) {
      const first=new Date(Date.UTC(+today.year,+today.month-1+(monthDay[1]==="다음" ? 1 : 0),1));
      const d=Number(monthDay[2]); first.setUTCDate(d);
      if (d<1 || first.getUTCDate()!==d) return null;
      output.date=first.toISOString().slice(0,10);
      rest=rest.slice(monthDay[0].length);
    }
    rest=rest.replace(/^에/u,"").replace(/^\|/u,"");
    const hours=["한","두","세","네","다섯","여섯","일곱","여덟","아홉","열","열한","열두"];
    const time=rest.match(/^(오전|오후|아침|저녁|낮)?(\d{1,2}|열두|열한|다섯|여섯|일곱|여덟|아홉|한|두|세|네|열)시(?!간)/u);
    if (time) {
      const h=/^\d+$/u.test(time[2]) ? Number(time[2]) : hours.indexOf(time[2])+1;
      if (h>23 || (time[1] && (h<1 || h>12)) || (!time[1] && h>=1 && h<=12)) return null;
      const hour=time[1] ? h%12+(/오후|저녁|낮/u.test(time[1]) ? 12 : 0) : h;
      rest=rest.slice(time[0].length);
      let minute=0;
      const split=rest.match(/^(\d{1,2})분(?=$|부터|에|소요|\||\d+분|한시간)/u);
      if (rest.startsWith("반")) { minute=30; rest=rest.slice(1); }
      else if (split) { minute=Number(split[1]); rest=rest.slice(split[0].length); }
      if (minute>59) return null;
      output.time=pad(hour)+":"+pad(minute);
    }
    rest=rest.replace(/^(?:부터|에)/u,"").replace(/^\|/u,"").replace(/^(?:동안|소요시간(?:은)?)/u,"");
    if (rest) {
      const length=rest.match(/^(?:(한|두|세|\d+)시간)?(?:(반)|(\d+)분)?(?:동안|간|정도|짜리)?$/u);
      if (!length || !(length[1] || length[2] || length[3])) return null;
      const h={한:1,두:2,세:3}[length[1]] || Number(length[1] || 0);
      const total=h*60+(length[2] ? 30 : Number(length[3] || 0));
      if (total<1 || total>1440) return null;
      output.duration=String(total);
    }
    return Object.keys(output).length ? output : null;
  }
  function act(transcript) {
    const words = compact(transcript);
    if (["draft", "history", "dashboard"].includes(stage) && /(?:초안|체크포인트|평가|보완|롤백|복원|되돌)/u.test(words)) {
      if (/(?:이력|기록)(?:을|를)?(?:보여|열어|조회|보기)/u.test(words)) {
        location.assign("/mail/checkpoints");
        return true;
      }
      if (stage !== "dashboard" && /돌아|되돌|복원|롤백|직전/u.test(words)) {
        const form = document.getElementById("checkpoint-command-form");
        if (!form) { status.textContent = "발송 전 초안에서 복원할 저장 지점을 선택해 주세요."; return true; }
        form.querySelector('[name=text]').value = transcript;
        form.requestSubmit();
        return true;
      }
    }
    if (stage.startsWith("duplicate_")) {
      if (/^(?:취소|아니요?|돌아가|다시확인)(?:해줘|주세요)?$/u.test(words))
        return submit(document.querySelector('button[value=duplicate_cancel]'));
      const explicit = stage === "duplicate_mail" ? /^(?:그래도|중복이어도)(?:메일)?(?:보내줘|보내주세요|발송해줘)$/u : /^(?:그래도|중복이어도)(?:일정)?(?:저장해줘|저장해주세요|추가해줘)$/u;
      if (explicit.test(words)) return submit(document.querySelector('button[value=duplicate_continue]'));
      return false;
    }
    if (/^(?:작성|메일작성|초안)?(?:취소|취소해줘|그만|그만할래)$/u.test(words))
      return submit(document.querySelector('button[value=cancel_draft],button[value=calendar_no]'));
    if (/^(?:수신자|받는사람)(?:를|을)?(?:다시선택|다시골라|바꿔|변경)(?:해줘|줘|주세요)?$/u.test(words))
      return submit(document.querySelector('button[value=change_recipient]'));
    if (stage === "draft" && /^(?:수정저장|변경저장|수정한내용저장)(?:해줘|해주세요)?$/u.test(words))
      return submit(document.querySelector('button[value=update]'));
    if (stage === "draft") {
      const edit = transcript.match(/^(?:메일\s*)?(제목|본문)(?:을|를|은|는)?\s+(.+?)(?:[으]?로)?\s*(?:바꿔\s*줘|변경해\s*줘|수정해\s*줘)[.!?]?$/u);
      if (edit) {
        const input = document.querySelector(edit[1] === "제목" ? '[name=subject]' : '[name=body]');
        input.value = edit[2].trim();
        return submit(document.querySelector('button[value=update]'));
      }
    }
    if ((stage === "purpose" || stage === "calendar") && /^(?:서울|도쿄)(?:기준|시간|시간으로|기준으로)?(?:해줘|바꿔줘)?$/u.test(words)) {
      document.querySelector('[name=zone]').value = words.startsWith("서울") ? "Asia/Seoul" : "Asia/Tokyo";
      promptThenListen((words.startsWith("서울") ? "서울" : "도쿄") + " 기준이에요. 날짜나 시각을 말해 주세요.");
      return true;
    }
    if (stage === "purpose") {
      const cargo = transcript.match(/^(?:추가\s*선적\s*)?(?:물품|품목|화물)(?:은|는)?\s+(.+?)(?:[.!?]|으로해줘|로해줘)?$/u);
      if (cargo) {
        document.querySelector('[name=cargo]').value = cargo[1].trim();
        document.querySelector("details").open = true;
        promptThenListen("품목을 입력했어요. 추가 선적 물품이라고 말하면 초안을 만들어요.");
        return true;
      }
    }
    if (stage === "dashboard") {
      if (/^(?:주소록|연락처)(?:을|를)?(?:보여줘요?|열어줘요?|보기|목록|에서선택)?$/u.test(words))
        return submit(document.querySelector('button[value=choose_recipient]'));
      if (sendRequest.test(words)) {
        awaitingRecipient = true;
        const question = "누구에게 쓸까요?";
        status.textContent = question;
        promptThenListen(question);
        return true;
      }
      if (awaitingRecipient && /^(?:취소|그만|아니요?)$/u.test(words)) {
        awaitingRecipient = false;
        status.textContent = "메일 작성을 취소했어요.";
        return true;
      }
      const command = awaitingRecipient && !/(?:메일|미팅|선적)/u.test(words)
        ? transcript.replace(/[.,!?。]+$/u, "") + " 선적 미팅 메일을 작성해 줘"
        : transcript;
      awaitingRecipient = false;
      document.getElementById("mail-command").value = command;
      document.getElementById("mail-start").requestSubmit();
      return true;
    }
    if (stage === "clarify") {
      const answer = confirmation(words);
      if (!answer) return false;
      return submit(document.querySelector(answer === "yes" ? 'button[value=confirm_request]' : 'button[value=dismiss_request]'));
    }
    if (stage === "purpose" || stage === "calendar") {
      if (stage === "calendar" && saveSchedule.test(words)) {
        const button = document.querySelector('button[value=calendar_save],button[value=connect_calendar]');
        if (button && button.form.reportValidity()) return submit(button);
        status.textContent = button ? "저장할 날짜와 시각을 확인해 주세요." : "저장하려면 Google 캘린더 연결 설정이 필요해요.";
        return true;
      }
      if (stage === "calendar" && !document.querySelector('[name=zone]').value) {
        status.textContent = "시각의 기준에서 서울 또는 도쿄를 선택해 주세요.";
        return true;
      }
      const fields = parseSchedule(transcript);
      if (!fields && stage === "calendar") return false;
      if (fields) {
        if (stage === "purpose") document.querySelector("details").open = true;
        for (const [name, value] of Object.entries(fields)) document.querySelector(`[name="${name}"]`).value = value;
        const day = document.querySelector('[name=date]').value;
        const clock = document.querySelector('[name=time]').value;
        const length = document.querySelector('[name=duration]').value;
        promptThenListen(!day ? "미팅 날짜는 언제인가요?" : !clock ? "몇 시에 시작할까요?" :
          day + " " + clock + ", " + length + "분이에요. 바꾸거나 저장해 달라고 말해 주세요.");
        return true;
      }
    }
    if (stage === "recipient") {
      const chosen = matchContact(words);
      if (chosen) return submit(chosen);
      status.textContent = "한 명으로 확인되지 않았어요. 회사 이름이나 후보 번호로 골라 주세요.";
      return true;
    }
    if (stage === "purpose") {
      if (/말고|취소|지마|지말|않|안해/u.test(words)) return false;
      const keywords = [
        ["time", /(?:약속시간|미팅시간|회의시간|일정조율|시간조율|약속잡|날짜|스케줄|시간(이요|요)?$|가능한시간|시간.{0,5}(잡|맞|정|조율)|일정.{0,5}(잡|맞|정|조율)|언제.{0,8}(만나|괜찮|가능))/u],
        ["cargo", /(?:추가.{0,6}(물품|상품|선적|품목|화물|짐)|선적품목|추가화물|(?:품목|물품|짐|추가물량)(이요|요)?$|더보낼(?:물건|품목)|(?:물건|물량|물품|상품|화물|짐|품목).{0,8}(추가|더실|더싣|더보내|더넣)|(?:더실|더싣|더넣).{0,6}(물건|물품|짐|품목)|더실을)/u]
      ];
      const matched = keywords.filter(([, pattern]) => pattern.test(purposeWords(words)));
      if (matched.length === 1) return submit(document.querySelector(`button[name=purpose][value="${matched[0][0]}"]`));
    }
    if (stage === "draft" && /^(?:용건|주제|목적)(?:을|를)?(?:다시)?(?:선택|바꿔|변경|고르)(?:해줘요?|해주세요|줘요?|주세요)?$/u.test(words))
      return submit(document.querySelector('button[value=change_purpose]'));
    if (stage === "draft" && sendRequest.test(words)) {
      const send = document.getElementById("send-mail") || document.getElementById("connect-mail");
      if (!send) {
        status.textContent = "메일을 보내려면 Google 연결 설정이 필요해요.";
        return true;
      }
      return submit(send);
    }
    if (stage === "sent") {
      return submit(calendarChoice(words));
    }
    return false;
  }
  function listen() {
    if (prompt) stop();
    if (active) {
      status.textContent = "말한 내용을 확인하고 있어요.";
      finishListening();
      return;
    }
    if (document.visibilityState !== "visible") return;
    if (voiceUrl) {
      const session = commandRecorder({
        endpoint: voiceUrl, csrf: document.querySelector('input[name=csrf]').value,
        onReady() {
          following = true;
          feedback.show("listening", tips[stage], {finish:finishListening,cancel:cancelListening});
          mic.setAttribute("aria-label", "말하기 마치기");
          mic.title = "말하기 마치기";
          status.textContent = "듣고 있어요. " + tips[stage] + " 말한 뒤 잠시 멈추거나 마이크를 눌러 주세요.";
        },
        onUpload() { feedback.show("processing", "", {cancel:cancelListening}); status.textContent = "OpenAI에서 한국어를 받아쓰고 있어요…"; },
        onText(transcript) {
          if (active !== session) return;
          reset();
          if (document.visibilityState !== "visible") return;
          if (!act(transcript)) status.textContent = "‘" + transcript + "’ · " + tips[stage];
        },
        onError(message, details) {
          if (active !== session) return;
          following = false;
          reset();
          status.textContent = message;
          feedback.error(message, {retry:listen, code:details?.code});
        }
      });
      active = session;
      finishListening = session.finish;
      mic.setAttribute("aria-pressed", "true");
      status.textContent = "마이크를 여는 중이에요…";
      feedback.show("opening", "", {cancel:cancelListening});
      session.start();
      return;
    }
    const session = new Recognition();
    active = session;
    session.lang = "ko-KR";
    if (localKoreanAvailable && "processLocally" in session) session.processLocally = true;
    if (stage === "sent" && session.processLocally && "phrases" in session && window.SpeechRecognitionPhrase) {
      session.phrases = ["응", "네", "그래", "아니", "아니요"].map(word => new SpeechRecognitionPhrase(word, 5));
    }
    let candidateTimer;
    let previousWords = null;
    let heardCandidate = "";
    let unconfirmedWrite = false;
    let finishRequested = false;
    finishListening = () => {
      if (active !== session) return;
      finishRequested = true;
      feedback.show("processing", "", {cancel:cancelListening});
      try { session.stop(); } catch { cancelListening(); }
    };
    session.interimResults = true;
    session.continuous = false;
    session.onresult = event => {
      if (active !== session) return;
      const results = Array.from(event.results);
      const transcript = results.map(result => result[0].transcript.trim()).join(" ").trim();
      const words = compact(transcript);
      const isFinal = results.length > 0 && results.every(result => result.isFinal);
      if (!isFinal && words === previousWords) return;
      clearTimeout(candidateTimer);
      previousWords = words;
      heardCandidate = "";
      unconfirmedWrite = false;
      finishRequested = false;
      if (!words) return;
      if (!isFinal) {
        const dashboardRequest = stage === "dashboard" && (awaitingRecipient || sendRequest.test(words) ||
          (/(?:메일|e-?mail)/u.test(words) && /(?:줘요?|주세요|작성해|보내|써|열어|띄워)$/u.test(words)));
        const matchesOption = stage === "recipient"
          ? matchContact(words)
          : stage === "purpose" && [...document.querySelectorAll("button[name=purpose]")]
            .some(button => purposeWords(words) === compact(button.textContent));
        // 초안 발송은 중간 발화 ‘보내’와 구분되는 완결된 요청만 처리
        const completeSend = stage === "draft" && sendRequest.test(words)
          && /(?:줘요?|주세요|세요|발송해)$/u.test(words);
        const save = stage === "calendar" && saveSchedule.test(words);
        const calendarInput = stage === "calendar" && parseSchedule(transcript);
        unconfirmedWrite = completeSend || save;
        if (dashboardRequest || calendarInput || matchesOption || unconfirmedWrite || (stage === "sent" && calendarChoice(words))) {
          if (!unconfirmedWrite) heardCandidate = transcript;
          candidateTimer = setTimeout(finishListening, 1200);
        }
        return;
      }
      reset();
      try { session.stop(); } catch {}
      if (document.visibilityState !== "visible") return;
      if (!act(transcript)) status.textContent = "‘" + transcript + "’ · " + tips[stage];
    };
    session.onerror = event => {
      if (active !== session) return;
      following = false;
      reset();
      const errors = {
        "not-allowed": "Chrome 주소창의 사이트 설정에서 마이크를 허용해 주세요.",
        "audio-capture": "마이크 입력을 열 수 없어요. Mac의 사운드 입력 장치를 확인해 주세요.",
        "network": "음성 인식 서버에 연결할 수 없어요. 대시보드에서 한국어 음성 인식을 설치해 주세요.",
        "no-speech": "목소리가 들리지 않았어요. 마이크를 누른 뒤 말해 주세요."
      };
      status.textContent = errors[event.error] || "음성 인식을 시작하지 못했어요. 마이크를 다시 눌러 주세요.";
      feedback.error(status.textContent, {retry:listen, code:event.error === "not-allowed" || event.error === "service-not-allowed" ? "permission" : "recognition"});
    };
    session.onend = () => {
      clearTimeout(candidateTimer);
      if (active !== session) return;
      reset();
      if (document.visibilityState !== "visible") return;
      if (finishRequested && heardCandidate && act(heardCandidate)) return;
      status.textContent = unconfirmedWrite
        ? "음성 명령이 확정되지 않았어요. 다시 말하거나 화면의 버튼을 눌러 주세요."
        : "들은 내용이 없어요. 다시 말하려면 마이크를 눌러 주세요.";
    };
    try {
      session.start();
      following = true;
      feedback.show("listening", tips[stage], {finish:finishListening,cancel:cancelListening});
      mic.setAttribute("aria-pressed", "true");
      mic.setAttribute("aria-label", "말하기 마치기");
      mic.title = "말하기 마치기";
      status.textContent = "듣고 있어요. " + (awaitingRecipient ? "수신자 이름을 말해 주세요." : tips[stage]);
    } catch {
      reset();
      status.textContent = "마이크를 시작하지 못했어요. 권한과 입력 장치를 확인해 주세요.";
      feedback.error(status.textContent, {retry:listen});
    }
  }
  mic.hidden = false;
  mic.addEventListener("click", listen);
  document.addEventListener("submit", event => {
    stop();
    if (!["/mail/start", "/mail/action"].includes(event.target.getAttribute("action"))) return;
    feedback.show("processing", "다음 화면을 준비하고 있어요. 잠시 기다려 주세요.");
    if (!following && !["change_purpose","change_recipient"].includes(event.submitter?.value)) return;
    const actions = {confirm_request:"recipient", change_purpose:"purpose", change_recipient:"recipient", update:"draft", connect_mail:"draft", send:"sent", draft:"draft", recipient:"purpose", calendar_yes:"calendar",calendar_save:"done",connect_calendar:"done",duplicate_continue:stage === "duplicate_mail" ? "sent" : "done",duplicate_cancel:stage === "duplicate_mail" ? "draft" : "calendar"};
    const action = event.submitter?.name === "action" ? event.submitter.value : event.target.querySelector('input[name="action"]')?.value;
    const next = event.target.id === "mail-start" ? "recipient" : actions[action];
    if (!next) return;
    try { sessionStorage.setItem(storageKey, JSON.stringify({stage:next, at:Date.now()})); } catch {}
  });
  document.addEventListener("input", event => {
    if ((active || prompt) && event.target.matches("textarea,input:not([type=hidden]),select")) cancelListening();
  });
  window.addEventListener("pagehide", stop);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "visible" && (active || prompt)) cancelListening();
  });
  function promptThenListen(question) {
    const prompts = {
      duplicate_mail:"같은 메일 이력이 있어요. 그래도 보내려면 그래도 보내줘, 돌아가려면 취소라고 말해 주세요.",
      duplicate_calendar:"같은 일정이 있어요. 그래도 저장하려면 그래도 저장해줘, 돌아가려면 취소라고 말해 주세요.",
      clarify: "이 내용으로 새 메일을 작성할까요?",
      recipient: "어느 회사의 수신자에게 보낼까요?",
      purpose: "선적 미팅에서 무엇을 논의할까요? 약속 시간 또는 추가 선적 물품을 선택해 주세요.",
      draft: "메일 초안을 작성했어요. 내용을 확인한 뒤 보내 줘라고 말해 주세요.",
      calendar: "새 일정이에요. 날짜부터 말해 주세요.",
      sent: "일정표에도 넣을까요?"
    };
    const synth = window.speechSynthesis;
    const message = question || prompts[stage];
    if (!synth || !window.SpeechSynthesisUtterance || !message) { listen(); return; }
    const voices = synth.getVoices().filter(voice => /^ko(?:[-_]|$)/i.test(voice.lang));
    const voice = voices.find(item => item.localService) || voices[0];

    const utterance = new SpeechSynthesisUtterance(message);
    utterance.lang = "ko-KR";
    if (voice) utterance.voice = voice;
    const turn = {timer:null};
    prompt = turn;
    mic.setAttribute("aria-pressed", "true");
    mic.setAttribute("aria-label", "안내를 건너뛰고 말하기");
    mic.title = "안내를 건너뛰고 말하기";
    status.textContent = message;
    function finish() {
      if (prompt !== turn) return;
      clearTimeout(turn.timer);
      utterance.onend = utterance.onerror = null;
      turn.timer = setTimeout(() => {
        if (prompt !== turn) return;
        prompt = null;
        reset();
        if (synth.speaking || synth.pending) {
          status.textContent = "답하려면 마이크를 눌러 주세요.";
        } else {
          listen();
        }
      }, 180);
    }
    utterance.onend = utterance.onerror = finish;
    turn.timer = setTimeout(() => { synth.cancel(); finish(); }, 9000);
    try { synth.speak(utterance); } catch { finish(); }
  }
  if (resume && !document.querySelector('[role="alert"]')) promptThenListen();
})();
