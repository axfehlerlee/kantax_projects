(() => {
  const stage = document.querySelector("main").dataset.mailStage;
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
      return saved.stage === stage && age >= 0 && age < 45000;
    } catch { return false; }
  }
  const resume = takeNextTurn();
  if (!mic || !status) return;

  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Recognition || !window.isSecureContext) {
    if (stage === "dashboard") status.textContent = "이 브라우저에서는 요청을 직접 입력해 주세요.";
    return;
  }
  let localKoreanAvailable = false;
  if (typeof Recognition.available === "function") {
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
    dashboard: "받는 사람과 용건을 말해 주세요.",
    recipient: "회사 이름이나 후보 번호를 말해 주세요.",
    purpose: "약속 시간 또는 추가 선적 물품이라고 말해 주세요.",
    draft: "보내려면 ‘보내 줘’라고 말해 주세요.",
    calendar: "날짜, 시작 시각, 소요 시간을 말하거나 내용을 확인한 뒤 저장해줘라고 말해 주세요.",
    sent: "일정을 추가하려면 ‘응’ 또는 ‘그래’, 마치려면 ‘아니’라고 말해 주세요."
  };
  let active;
  let finishListening;
  let prompt;
  let following = resume;
  const reset = () => {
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
  const purposeWords = words => words === "추가선정물품" ? "추가선적물품" : words;
  function matchContact(words) {
    const options = [...document.querySelectorAll("[data-contact]")];
    const choice = words.replace(/(?:에게|한테|께|으로|로)?(?:보내줘요?|보내주세요|선택해줘요?|선택해주세요|해줘)$/u, "");
    const ordinal = choice.match(/^(?:(\d+|일|이|삼|사|오)(?:번째|번)|((?:다섯|첫|한|두|세|네)번째|첫째|둘째|셋째|넷째|다섯째))(.*)$/u);
    if (ordinal) {
      const ordinals = {첫번째:1, 한번째:1, 첫째:1, 두번째:2, 둘째:2, 세번째:3, 셋째:3, 네번째:4, 넷째:4, 다섯번째:5, 다섯째:5};
      const number = ordinal[1]
        ? (/^\d+$/u.test(ordinal[1]) ? Number(ordinal[1]) : "일이삼사오".indexOf(ordinal[1]) + 1)
        : ordinals[ordinal[2]];
      const option = options[number - 1];
      if (!option) return null;
      const name = ordinal[3].replace(/(?:이요|요|으로|로)$/u, "").replace(/(?:상|씨|님|さん|様)$/u, "");
      if (!name) return option;
      const names = JSON.parse(option.dataset.names).flatMap(alias => [alias, ...alias.split(/\s+/u)]);
      return names.some(alias => compact(alias) === name) ? option : null;
    }
    const reference = choice.replace(/(?:(?:쪽|소속)(?:이요|으로|으로해줘)?|이요|입니다|으로해줘|로해줘|요)$/u, "");
    const matches = options.filter(option => {
      const company = compact(option.dataset.company);
      const aliases = JSON.parse(option.dataset.aliases || "[]");
      return [company, option.dataset.email, ...aliases].some(alias => reference === compact(alias));
    });
    return matches.length === 1 ? matches[0] : null;
  }
  const sendRequest = /^(?:(?:이|작성한)?(?:이메일|메일)(?:을)?)?(?:보내|보내줘|보내줘요|보내주세요|보내세요|발송해줘|발송해주세요|발송해)$/u;
  let awaitingRecipient = false;
  function calendarChoice(words) {
    const yes = /^(그래|그래줘|응|네|예|좋아|추가해줘|(?:일정(?:표)?(?:에|에도)?)(?:넣어줘|추가해줘|저장해줘))$/u.test(words);
    const no = /^(아니|아니요|아니오|괜찮아|됐어|넣지마|추가하지마)$/u.test(words);
    if (!yes && !no) return null;
    return document.querySelector(`button[value="calendar_${yes ? "yes" : "no"}"]`);
  }
  const saveSchedule = /^(?:(?:이)?일정(?:을)?)?저장(?:해줘요?|해주세요)$/u;
  function parseSchedule(words) {
    const parts = words.match(/^(?:(\d{4})년)?(\d{1,2})월(\d{1,2})일(오전|오후)(\d{1,2}|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|열한|열두)시(?:(\d{1,2})분)?(?:동안|소요시간)?(\d{1,4})분(?:동안|간)?$/u);
    if (!parts) return null;
    const [, spokenYear, month, day, period, hourText, minutes, length] = parts;
    const zone = document.querySelector('[name=zone]').value;
    if (!zone || spokenYear === "0000") return null;
    const year = spokenYear || new Intl.DateTimeFormat("en", {year:"numeric", timeZone:zone}).format(new Date());
    const pad = value => String(Number(value)).padStart(2, "0");
    const date = year + "-" + pad(month) + "-" + pad(day);
    const checked = new Date(date + "T00:00:00Z");
    const hours = ["한","두","세","네","다섯","여섯","일곱","여덟","아홉","열","열한","열두"];
    const hour = Number(hourText) || hours.indexOf(hourText) + 1;
    if (!Number.isFinite(+checked) || !checked.toISOString().startsWith(date) || hour < 1 || hour > 12 ||
        Number(minutes || 0) > 59 || Number(length) < 1 || Number(length) > 1440) return null;
    const time = pad(hour % 12 + (period === "오후" ? 12 : 0)) + ":" + pad(minutes || 0);
    return {date, time, duration:String(Number(length))};
  }
  function act(transcript) {
    const words = compact(transcript);
    if (stage === "dashboard") {
      if (sendRequest.test(words)) {
        awaitingRecipient = true;
        const question = "선적 미팅 메일을 누구에게 쓸까요? 수신자 이름을 말해 주세요.";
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
    if (stage === "calendar") {
      if (saveSchedule.test(words)) {
        const button = document.querySelector('button[value=calendar_save],button[value=connect_calendar]');
        if (button && button.form.reportValidity()) return submit(button);
        status.textContent = button ? "저장할 날짜와 시각을 확인해 주세요." : "저장하려면 Google 캘린더 연결 설정이 필요해요.";
        return true;
      }
      if (!document.querySelector('[name=zone]').value) {
        status.textContent = "시각의 기준에서 서울 또는 도쿄를 선택해 주세요.";
        return true;
      }
      const fields = parseSchedule(words);
      if (!fields) return false;
      for (const [name, value] of Object.entries(fields)) document.querySelector(`[name="${name}"]`).value = value;
      promptThenListen(fields.date + " " + fields.time + ", " + fields.duration + "분으로 입력했어요. 맞으면 저장해줘라고 말해 주세요.");
      return true;
    }
    if (stage === "recipient") return submit(matchContact(words));
    if (stage === "purpose") {
      const keywords = [
        ["time", /(?:약속시간|미팅시간|시간조율|일정조율)/u],
        ["cargo", /(?:추가선적물품|추가선적|추가물품|선적품목)/u]
      ];
      const matched = keywords.filter(([, pattern]) => pattern.test(purposeWords(words)));
      if (matched.length === 1) return submit(document.querySelector(`button[name=purpose][value="${matched[0][0]}"]`));
    }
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
        const calendarInput = stage === "calendar" && parseSchedule(words);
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
      mic.setAttribute("aria-pressed", "true");
      mic.setAttribute("aria-label", "말하기 마치기");
      mic.title = "말하기 마치기";
      status.textContent = "듣고 있어요. " + (awaitingRecipient ? "수신자 이름을 말해 주세요." : tips[stage]);
    } catch {
      reset();
      status.textContent = "말하려면 마이크를 눌러 주세요.";
    }
  }
  mic.hidden = false;
  mic.addEventListener("click", listen);
  document.addEventListener("submit", event => {
    stop();
    if (!following || !["/mail/start", "/mail/action"].includes(event.target.getAttribute("action"))) return;
    const actions = {send:"sent", draft:"draft", recipient:"purpose", calendar_yes:"calendar"};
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
      recipient: "어느 회사의 수신자에게 보낼까요?",
      purpose: "선적 미팅에서 무엇을 논의할까요? 약속 시간 또는 추가 선적 물품을 선택해 주세요.",
      draft: "메일 초안을 작성했어요. 내용을 확인한 뒤 보내 줘라고 말해 주세요.",
      calendar: "새 일정이에요. 날짜, 시작 시각, 소요 시간을 순서대로 말해 주세요.",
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
