(() => {
  const byId = (id) => document.getElementById(id);
  const meeting = byId("meeting-form");
  const field = (name) => meeting.elements.namedItem(name);
  const dialog = byId("voice-edit-dialog");
  if (typeof dialog.showModal !== "function") return;

  const command = byId("voice-command");
  const mic = byId("voice-mic");
  const status = byId("voice-status");
  const apply = byId("voice-apply");
  const book = {{ voice_contacts|tojson }};
  const fieldLabels = {
    zone: "기준 지역", date: "날짜", time: "시작 시각",
    duration: "소요 시간", topic: "미팅 주제", recipient: "수신자"
  };
  const zones = {서울: "Asia/Seoul", 도쿄: "Asia/Tokyo"};
  const reviewOpen = () => Boolean(byId("review-dialog")?.open);
  let pending = null;
  let active = null;
  let stopTimeout;

  const compact = (text) => text.toLowerCase().replace(/\s+/g, "");
  function findRecipients(input) {
    const words = compact(input).replace(/(?:상|씨|님|さん|様)$/u, "");
    return book.filter(({name, company, email, names:aliases, company_aliases}) => {
      const names = [name, ...aliases].filter(Boolean).map(compact);
      const companies = [company, ...company_aliases].filter(Boolean).map(compact);
      if ([...names, ...companies, compact(email)].includes(words)) return true;
      return companies.some((c) => names.some((n) =>
        [c + n, c + "의" + n, n + c, c + "소속" + n].includes(words)
      ));
    });
  }

  const pad = (number) => String(number).padStart(2, "0");
  function parseEdit(transcript) {
    const text = transcript.trim().replace(/[.!?。]+$/, "").trim()
      .replace(/(?:으?로)?\s*(?:바꿔|변경해|수정해|설정해|해)\s*(?:줘|주세요|줄래|줘요)$/, "").trim();
    const topic = text.match(/^(?:(?:미팅|회의)\s*)?주제(?:를|는|은)?\s+(.+)$/);
    if (topic) return {fields: {topic: topic[1].trim()}};

    const addressed = text.match(/^(?:수신자|받는\s*사람)(?:를|을|는|은)?\s+(.+)$/);
    const candidates = findRecipients(addressed ? addressed[1] : text);
    if (candidates.length === 1) return {fields: {recipient: candidates[0].value}};
    if (candidates.length > 1) return {fields: {}, candidates};
    if (addressed) throw new Error("주소록에서 찾지 못했어요. 수신자 이름과 회사를 확인해 주세요.");

    const dateText = text.replace(/^(?:(?:미팅|회의)\s*)?날짜(?:를|는)?\s*/, "");
    const day = dateText.match(/^(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일$/)
      || dateText.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
    if (day) {
      const iso = day[1] + "-" + pad(day[2]) + "-" + pad(day[3]);
      const parsed = new Date(iso + "T00:00:00Z");
      if (day[1] === "0000" || !Number.isFinite(+parsed) || !parsed.toISOString().startsWith(iso)) {
        throw new Error("달력에 있는 날짜를 말해 주세요.");
      }
      return {fields: {date: iso}};
    }

    const duration = text.replace(/^(?:소요\s*시간|(?:미팅|회의)\s*(?:길이|시간))(?:을|는|은)?\s*/, "")
      .match(/^(?:(\d+)\s*시간\s*)?(?:(\d+)\s*분)?$/);
    if (duration && (duration[1] || duration[2])) {
      const minutes = Number(duration[1] || 0) * 60 + Number(duration[2] || 0);
      if (minutes < 1 || minutes > 1440) throw new Error("소요 시간은 1분에서 1440분 사이로 말해 주세요.");
      return {fields: {duration: String(minutes)}};
    }

    let clockText = text.replace(/^(?:시작\s*(?:시간|시각))(?:을|은)?\s*/, "");
    const city = clockText.match(/^(서울|도쿄)\s*(?:(?:현지\s*)?(?:시간|시각)\s*)?(?:기준(?:으로)?\s*)?/);
    const fields = {};
    if (city) {
      fields.zone = zones[city[1]];
      clockText = clockText.slice(city[0].length).trim();
      if (!clockText) return {fields};
    }
    const hourWords = {한: 1, 두: 2, 세: 3, 네: 4, 다섯: 5, 여섯: 6, 일곱: 7, 여덟: 8, 아홉: 9, 열: 10, 열한: 11, 열두: 12};
    const spoken = clockText.match(/^(오전|오후)?\s*(\d{1,2}|[가-힣\s]+?)\s*시(?:\s*(?:(\d{1,2})\s*분|(반)))?$/);
    const digital = clockText.match(/^(\d{1,2}):(\d{2})$/);
    if (spoken || digital) {
      const hourToken = spoken ? compact(spoken[2]) : digital[1];
      let hour = hourWords[hourToken] ?? Number(hourToken);
      const minute = digital ? Number(digital[2]) : Number(spoken[3] || (spoken[4] ? 30 : 0));
      const period = spoken?.[1];
      if (!Number.isInteger(hour) || hour < 0 || hour > 23 || minute > 59 || (period && (hour < 1 || hour > 12))) {
        throw new Error("시작 시각을 다시 확인해 주세요.");
      }
      if (spoken && !period && hour >= 1 && hour <= 12) throw new Error("오전인지 오후인지 함께 말해 주세요.");
      if (period) hour = hour % 12 + (period === "오후" ? 12 : 0);
      fields.time = pad(hour) + ":" + pad(minute);
      return {fields};
    }
    throw new Error("예시처럼 바꿀 항목 하나를 말하거나 아래 양식에 직접 입력해 주세요.");
  }

  function contactLabel(person) {
    return [person.name, person.company, person.email].join(" · ");
  }
  function displayValue(name, value) {
    if (!value) return "미입력";
    if (name === "zone") return [...field(name).options].find((o) => o.value === value)?.textContent ?? value;
    if (name === "recipient") {
      const person = book.find((p) => p.value === value);
      return person ? contactLabel(person) : "미입력";
    }
    if (name === "duration") return value + "분";
    return value;
  }

  function showChanges(fields) {
    const list = byId("voice-changes");
    list.replaceChildren();
    for (const [name, value] of Object.entries(fields)) {
      const row = document.createElement("div");
      row.className = "info-row";
      const label = document.createElement("dt");
      label.textContent = fieldLabels[name];
      const change = document.createElement("dd");
      const current = name === "recipient"
        ? meeting.querySelector('input[name="recipient"]:checked')?.value : field(name).value;
      change.textContent = displayValue(name, current) + " → " + displayValue(name, value);
      row.append(label, change);
      list.append(row);
    }
  }
  function preview(transcript) {
    if (reviewOpen() || dialog.open) return;
    if (!transcript.trim()) {
      status.textContent = "바꾸고 싶은 내용을 입력해 주세요.";
      command.focus();
      return;
    }
    try {
      if (transcript.length > command.maxLength) throw new Error("바꿀 항목을 240자 안으로 입력해 주세요.");
      pending = parseEdit(transcript);
    } catch (error) {
      status.textContent = error.message;
      return;
    }
    status.textContent = "";
    byId("voice-quote").textContent = "입력한 내용 · " + transcript;
    const choices = byId("voice-choices");
    choices.replaceChildren();
    byId("voice-candidates").hidden = !pending.candidates;
    apply.disabled = Boolean(pending.candidates);
    for (const person of pending.candidates || []) {
      const line = document.createElement("label");
      line.className = "contact-option";
      const name = document.createElement("span");
      name.textContent = contactLabel(person);
      const radio = document.createElement("input");
      radio.type = "radio";
      radio.name = "voice-recipient-choice";
      radio.value = person.value;
      const avatar = document.createElement("span");
      avatar.className = "avatar";
      avatar.setAttribute("aria-hidden", "true");
      line.append(avatar, name, radio);
      radio.addEventListener("change", () => {
        pending.fields.recipient = person.value;
        apply.disabled = false;
        showChanges(pending.fields);
      });
      choices.append(line);
    }
    showChanges(pending.fields);
    dialog.showModal();
    byId("voice-question").focus();
  }

  apply.addEventListener("click", () => {
    if (reviewOpen() || !dialog.open || !pending || apply.disabled) return;
    const fields = pending.fields;
    if ("topic" in fields && fields.topic !== field("topic").value) {
      field("email_topic_en").value = "";
      field("email_topic_source").value = "";
    }
    for (const [name, value] of Object.entries(fields)) {
      if (name === "recipient") {
        for (const radio of meeting.querySelectorAll('input[name="recipient"]')) radio.checked = radio.value === value;
      } else {
        field(name).value = value;
      }
    }
    field("reviewed_schedule").value = "";
    command.value = "";
    dialog.close();
    status.textContent = "양식에 반영했어요. 미팅 정보 확인을 눌러 전체 일정을 검토하세요.";
  });
  byId("voice-cancel").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => { if (!dialog.open) pending = null; });

  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const serverVoice = {{ server_voice|default(false)|tojson }};
  const feedback = window.voiceFeedback;
  function idle() {
    feedback.close();
    window.clearTimeout(stopTimeout);
    active = null;
    mic.textContent = "마이크 켜기";
    mic.disabled = false;
    byId("voice-review").disabled = false;
  }
  function abort() {
    const recognition = active;
    if (!recognition) return;
    idle();
    try { recognition.abort(); } catch { /* 종료된 인식 세션 */ }
  }
  command.addEventListener("input", () => {
    if (active) {
      abort();
      status.textContent = "직접 입력한 내용으로 변경을 확인해 주세요.";
    }
  });
  byId("voice-command-form").addEventListener("submit", (event) => {
    event.preventDefault();
    if (!active) preview(command.value);
  });
  if (serverVoice && window.isSecureContext) {
    byId("voice-privacy").textContent = "녹음한 구간을 OpenAI에서 한국어로 받아써요.";
    mic.addEventListener("click", () => {
      if (reviewOpen() || dialog.open) return;
      if (active) { active.finish(); return; }
      const session = commandRecorder({
        endpoint:"/mail/transcribe", csrf:meeting.elements.namedItem("csrf").value,
        onReady() { feedback.show("listening", "바꾸고 싶은 항목을 한 가지씩 말해 주세요.", {finish:session.finish,cancel:abort}); mic.textContent="말하기 마치기"; status.textContent="듣고 있어요."; },
        onUpload() { feedback.show("processing", "", {cancel:abort}); status.textContent="말한 내용을 확인하고 있어요."; },
        onText(transcript) { if (active !== session) return; idle(); command.value=transcript; preview(transcript); },
        onError(message, details) { if (active !== session) return; idle(); status.textContent=message; feedback.error(message, {retry:() => mic.click(),code:details?.code}); }
      });
      active=session;
      byId("voice-review").disabled=true;
      feedback.show("opening", "", {cancel:abort});
      session.start();
    });
    meeting.addEventListener("submit", abort);
    window.addEventListener("pagehide", abort);
  } else if (Recognition && window.isSecureContext) {
    mic.addEventListener("click", () => {
      if (reviewOpen() || dialog.open) return;
      if (active) {
        mic.disabled = true;
        feedback.show("processing", "", {cancel:abort});
        status.textContent = "듣기를 마치고 있어요.";
        stopTimeout = window.setTimeout(() => {
          abort();
          status.textContent = "직접 입력하거나 다시 말해 주세요.";
        }, 3500);
        try { active.stop(); } catch { abort(); status.textContent = "직접 입력하거나 다시 말해 주세요."; }
        return;
      }
      const parts = [];
      try {
        const recognition = new Recognition();
        active = recognition;
        recognition.lang = "ko-KR";
        recognition.continuous = false;
        recognition.interimResults = false;
        recognition.onresult = (event) => {
          if (active !== recognition || reviewOpen()) return;
          for (let i = event.resultIndex; i < event.results.length; i++) {
            if (event.results[i].isFinal) parts[i] = event.results[i][0].transcript.trim();
          }
        };
        recognition.onerror = (event) => {
          if (active !== recognition) return;
          idle();
          status.textContent = ({"not-allowed": "마이크 권한을 확인하거나 직접 입력해 주세요.",
            "no-speech": "음성을 듣지 못했어요. 다시 말하거나 직접 입력해 주세요."})[event.error]
            || "음성 인식을 사용할 수 없어요. 직접 입력해 주세요.";
          feedback.error(status.textContent, {retry:() => mic.click(),code:event.error === "not-allowed" || event.error === "service-not-allowed" ? "permission" : "recognition"});
        };
        recognition.onend = () => {
          if (active !== recognition) return;
          idle();
          if (reviewOpen()) return;
          const transcript = parts.filter(Boolean).join(" ");
          if (transcript) {
            command.value = transcript;
            preview(transcript);
          } else {
            status.textContent = "인식된 내용이 없어요. 다시 말하거나 직접 입력해 주세요.";
          }
        };
        byId("voice-review").disabled = true;
        mic.textContent = "듣기 종료";
        status.textContent = "듣고 있어요. 한 가지 변경을 말해 주세요.";
        recognition.start();
        feedback.show("listening", "바꾸고 싶은 항목을 한 가지씩 말해 주세요.", {finish:() => { feedback.show("processing", "", {cancel:abort}); recognition.stop(); },cancel:abort});
      } catch {
        idle();
        status.textContent = "마이크를 시작할 수 없어요. 직접 입력해 주세요.";
        feedback.error(status.textContent, {retry:() => mic.click()});
      }
    });
    meeting.addEventListener("submit", abort);
    window.addEventListener("pagehide", abort);
  } else {
    mic.hidden = true;
    byId("voice-privacy").textContent = "이 브라우저에서는 변경 내용을 직접 입력해 주세요.";
  }
  byId("meeting-voice").hidden = false;
})();
