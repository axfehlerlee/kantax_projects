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
      .then(state => { localKoreanAvailable = state === "available"; })
      .catch(() => {});
  }
  const micLabel = mic.getAttribute("aria-label");
  const tips = {
    dashboard: "받는 사람과 용건을 말해 주세요.",
    recipient: "회사 이름이나 후보 번호를 말해 주세요.",
    purpose: "약속 시간 또는 추가 선적 물품이라고 말해 주세요.",
    draft: "보내려면 ‘보내 줘’라고 말해 주세요.",
    sent: "일정을 추가하려면 ‘그래’, 마치려면 ‘아니’라고 말해 주세요."
  };
  let active;
  let prompt;
  let following = resume;
  const reset = () => {
    active = null;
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
  function matchContact(words) {
    const options = [...document.querySelectorAll("[data-contact]")];
    const ordinal = words.match(/^(1|2|3|4|5|일|이|삼|사|오)번(?:이요|요|으로|으로해줘)?$/);
    if (ordinal) {
      const num = Number(ordinal[1]) || "일이삼사오".indexOf(ordinal[1]) + 1;
      return options[num - 1];
    }
    const reference = words.replace(/(?:(?:쪽|소속)(?:이요|으로|으로해줘)?|이요|입니다|으로해줘|로해줘|요)$/u, "");
    const matches = options.filter(option => {
      const company = compact(option.dataset.company);
      const aliases = JSON.parse(option.dataset.aliases || "[]");
      return [company, option.dataset.email, ...aliases].some(alias => reference === compact(alias));
    });
    return matches.length === 1 ? matches[0] : null;
  }
  function act(transcript) {
    const words = compact(transcript);
    if (stage === "dashboard") {
      document.getElementById("mail-command").value = transcript;
      document.getElementById("mail-start").requestSubmit();
      return true;
    }
    if (stage === "recipient") return submit(matchContact(words));
    if (stage === "purpose") {
      const keywords = [
        ["time", /(?:약속시간|미팅시간|시간조율|일정조율)/u],
        ["cargo", /(?:추가선적물품|추가선적|추가물품|선적품목)/u]
      ];
      const matched = keywords.filter(([, pattern]) => pattern.test(words));
      if (matched.length === 1) return submit(document.querySelector(`button[name=purpose][value="${matched[0][0]}"]`));
    }
    if (stage === "draft" && /^(?:(?:이|작성한)?메일(?:을)?|보내기)?(?:보내|보내줘|보내주세요|보내세요|발송해줘|발송해주세요|발송해)$/u.test(words)) {
      const send = document.getElementById("send-mail") || document.getElementById("connect-mail");
      if (!send) {
        status.textContent = "메일을 보내려면 Google 연결 설정이 필요해요.";
        return true;
      }
      return submit(send);
    }
    if (stage === "sent") {
      const yes = /^(그래|그래줘|응|네|예|좋아|추가해줘|(?:일정(?:표)?(?:에|에도)?)(?:넣어줘|추가해줘|저장해줘))$/u.test(words);
      const no = /^(아니|아니요|아니오|괜찮아|됐어|넣지마|추가하지마)$/u.test(words);
      if (yes || no) return submit(document.querySelector(`button[value="calendar_${yes ? "yes" : "no"}"]`));
    }
    return false;
  }
  function listen() {
    if (active || prompt) { cancelListening(); return; }
    if (document.visibilityState !== "visible") return;
    const results = [];
    const session = new Recognition();
    active = session;
    session.lang = "ko-KR";
    if (localKoreanAvailable && "processLocally" in session) session.processLocally = true;
    session.interimResults = false;
    session.continuous = false;
    session.onresult = event => {
      if (active !== session) return;
      for (let i = event.resultIndex; i < event.results.length; i++) {
        if (event.results[i].isFinal) results[i] = event.results[i][0].transcript.trim();
      }
    };
    session.onerror = event => {
      if (active !== session) return;
      following = false;
      reset();
      status.textContent = event.error === "not-allowed" ? "마이크 권한을 확인하거나 화면에서 직접 선택해 주세요."
        : "다시 말하려면 마이크를 눌러 주세요.";
    };
    session.onend = () => {
      if (active !== session) return;
      reset();
      if (document.visibilityState !== "visible") return;
      const transcript = results.filter(Boolean).join(" ").trim();
      if (!transcript) {
        status.textContent = "들은 내용이 없어요. 다시 말하려면 마이크를 눌러 주세요.";
        return;
      }
      status.textContent = "들은 내용 · " + transcript;
      if (!act(transcript)) status.textContent = "‘" + transcript + "’ · " + tips[stage];
    };
    try {
      session.start();
      following = true;
      mic.setAttribute("aria-pressed", "true");
      mic.setAttribute("aria-label", "듣기 취소");
      mic.title = "듣기 취소";
      status.textContent = "듣고 있어요. " + tips[stage];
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
    const actions = {send:"sent", draft:"draft", recipient:"purpose"};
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
  function promptThenListen() {
    const prompts = {
      recipient: "어느 회사의 수신자에게 보낼까요?",
      purpose: "선적 미팅에서 무엇을 논의할까요? 약속 시간 또는 추가 선적 물품을 선택해 주세요.",
      draft: "메일 초안을 작성했어요. 내용을 확인한 뒤 보내 줘라고 말해 주세요.",
      sent: "일정표에도 넣을까요?"
    };
    const synth = window.speechSynthesis;
    if (!synth || !window.SpeechSynthesisUtterance || !prompts[stage]) { listen(); return; }
    const voices = synth.getVoices().filter(voice => /^ko(?:[-_]|$)/i.test(voice.lang));
    const voice = voices.find(item => item.localService) || voices[0];
    if (!voice) { listen(); return; }
    const utterance = new SpeechSynthesisUtterance(prompts[stage]);
    utterance.lang = "ko-KR";
    utterance.voice = voice;
    const turn = {timer:null};
    prompt = turn;
    mic.setAttribute("aria-pressed", "true");
    mic.setAttribute("aria-label", "음성 안내와 듣기 취소");
    mic.title = "음성 안내와 듣기 취소";
    status.textContent = "안내를 마치면 답을 들을게요.";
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
