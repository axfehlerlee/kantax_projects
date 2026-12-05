// 미팅 편집기 확인 화면의 일정·초대·중복 저장 음성 선택
(() => {
  const duplicate = document.getElementById("duplicate-confirm");
  const form = duplicate?.querySelector("form") || document.getElementById("calendar-save-form");
  const mic = document.getElementById("calendar-review-mic");
  const status = document.getElementById("calendar-review-status");
  const serverVoice = {{ server_voice|default(false)|tojson }};
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!form || !mic || !(serverVoice ? navigator.mediaDevices?.getUserMedia && window.MediaRecorder : Recognition)) return;
  let active;
  const feedback = window.voiceFeedback;
  function reset() { active = null; feedback.close(); mic.disabled = false; }
  function cancel() { const old = active; reset(); try { old?.abort(); } catch {} status.textContent = "듣기를 껐어요."; }
  function act(text) {
    const words = text.normalize("NFKC").replace(/[\s.!?。]/gu, "");
    if (duplicate) {
      const choice = /^(그래도|중복이어도)(일정)?(저장해줘|저장해주세요|추가해줘)$/u.test(words) ? "continue" : /^(취소|아니요?|돌아가)$/u.test(words) ? "cancel" : "";
      if (choice) form.requestSubmit(form.querySelector(`[value="${choice}"]`));
      else status.textContent = "그래도 저장해줘 또는 취소라고 말해 주세요.";
    } else if (/^(?:일정|캘린더에)?(?:저장해줘|저장해주세요|추가해줘|등록해줘)$/u.test(words)) {
      form.requestSubmit();
    } else if (/^(?:참석자에게)?초대(?:알림)?(?:보내줘|보내주세요)$/u.test(words)) {
      form.querySelector('[name=invite][value=send]').checked = true;
      status.textContent = "초대 보내기를 선택했어요. 이메일 주소를 확인하고 저장해줘라고 말해 주세요.";
    } else if (/^(나만|개인일정으로)(저장|저장해줘|해줘)$/u.test(words)) {
      form.querySelector('[name=invite][value=none]').checked = true;
      status.textContent = "개인 일정을 선택했어요. 저장해줘라고 말해 주세요.";
    } else status.textContent = "저장해줘, 초대 보내줘 또는 나만 저장해줘라고 말해 주세요.";
  }
  mic.hidden = false;
  mic.onclick = () => {
    if (active) return;
    const ready = () => feedback.show("listening", duplicate ? "그래도 저장해줘 또는 취소라고 말해 주세요." : "일정 저장 또는 초대 여부를 말해 주세요.", {finish:() => { feedback.show("processing", "", {cancel}); active.finish ? active.finish() : active.stop(); },cancel});
    if (serverVoice) {
      const session = commandRecorder({endpoint:"/mail/transcribe",csrf:form.elements.namedItem("csrf").value,
        onReady:ready,onUpload:() => feedback.show("processing", "", {cancel}),
        onText(text) { if (active !== session) return; reset(); act(text); },
        onError(message, details) { if (active !== session) return; reset(); status.textContent = message; feedback.error(message, {retry:() => mic.click(),code:details?.code}); }});
      active = session;
      feedback.show("opening", "", {cancel});
      session.start();
    } else {
      const session = new Recognition(); active = session; session.lang = "ko-KR"; session.interimResults = false;
      session.onresult = event => { if (active !== session) return; const text = Array.from(event.results).filter(row => row.isFinal).map(row => row[0].transcript).join(" "); reset(); try { session.stop(); } catch {} if (text) act(text); };
      session.onerror = event => { if (active !== session) return; reset(); status.textContent = "마이크 권한과 입력 장치를 확인해 주세요."; feedback.error(status.textContent, {retry:() => mic.click(),code:event.error === "not-allowed" || event.error === "service-not-allowed" ? "permission" : "recognition"}); };
      session.onend = () => { if (active === session) reset(); };
      try { session.start(); ready(); } catch { reset(); status.textContent = "마이크를 열지 못했어요."; feedback.error(status.textContent, {retry:() => mic.click()}); }
    }
  };
  form.addEventListener("submit", () => { cancel(); feedback.show("processing", "일정 저장 결과를 기다리고 있어요."); });
  window.addEventListener("pagehide", cancel);
  document.addEventListener("visibilitychange", () => { if (document.hidden) cancel(); });
})();
