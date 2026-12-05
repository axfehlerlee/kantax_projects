{% raw %}
// 모든 음성 입력 화면의 듣기·처리 상태와 중단 버튼
window.voiceFeedback = (() => {
  const popup = document.createElement("dialog");
  popup.id = "voice-feedback";
  popup.setAttribute("aria-labelledby", "voice-feedback-title");
  popup.innerHTML = '<div class="voice-indicator" aria-hidden="true">●</div><h2 id="voice-feedback-title"></h2><p id="voice-feedback-detail" role="status" aria-live="polite"></p><p data-permission-guide hidden>Chrome 주소창의 사이트 설정에서 마이크를 허용해 주세요. Mac의 시스템 설정 → 개인정보 보호 및 보안 → 마이크에서도 Chrome을 허용해 주세요. 내장 브라우저에서 계속 차단되면 아래 주소를 복사해 Chrome에서 열어 주세요.</p><div class="voice-feedback-actions"><button type="button" data-finish>말하기 마치기</button><button type="button" data-retry hidden>다시 시도</button><button type="button" data-copy hidden>앱 주소 복사</button><button type="button" data-cancel>듣기 취소</button></div>';
  const css = document.createElement("style");
  css.textContent = `#voice-feedback{position:fixed;inset:0;margin:auto;width:min(26rem,calc(100% - 2rem));box-sizing:border-box;padding:2rem;border:1px solid #8b8b8b50;border-radius:1.6rem;background:var(--card,var(--group,#202124));color:var(--text,var(--ink,#fff));text-align:center;box-shadow:0 1rem 5rem #0005}#voice-feedback::backdrop{background:#0006;backdrop-filter:blur(5px)}#voice-feedback h2{font-size:1.4rem;margin:1rem 0 .7rem}#voice-feedback p{line-height:1.6;font-size:1rem}#voice-feedback .voice-indicator{color:#64a8ff;font-size:2rem;animation:voice-pulse 1s ease-in-out infinite alternate}#voice-feedback .voice-feedback-actions{display:flex;flex-wrap:wrap;justify-content:center;gap:.7rem;margin-top:1.4rem}#voice-feedback button{background:#3784ec;color:#fff;border:0;border-radius:.8rem;padding:.8rem 1rem;font:inherit;cursor:pointer}#voice-feedback button[data-cancel]{background:#7773;color:inherit}#voice-feedback button[hidden]{display:none}@keyframes voice-pulse{to{opacity:.3;transform:scale(.8)}}@media(prefers-reduced-motion:reduce){#voice-feedback .voice-indicator{animation:none}}`;
  document.head.append(css);
  document.body.append(popup);
  let finish, cancel, retry;
  popup.querySelector("[data-finish]").onclick = () => finish?.();
  popup.querySelector("[data-cancel]").onclick = () => cancel?.();
  popup.querySelector("[data-retry]").onclick = () => { const next = retry; close(); next?.(); };
  popup.querySelector("[data-copy]").onclick = async () => {
    const address = location.origin + location.pathname;
    try {
      await navigator.clipboard.writeText(address);
      popup.querySelector("[data-copy]").textContent = "주소 복사됨";
    } catch { popup.querySelector("[data-permission-guide]").textContent = "Chrome에서 열 주소: " + address; }
  };
  popup.addEventListener("cancel", event => { event.preventDefault(); cancel?.(); });
  function close() { if (popup.open) popup.close(); finish = cancel = retry = null; }
  function show(mode, detail, handlers = {}) {
    finish = handlers.finish;
    cancel = handlers.cancel;
    retry = handlers.retry;
    popup.dataset.mode = mode;
    popup.querySelector("h2").textContent = {opening:"마이크를 여는 중이에요",listening:"듣고 있어요",processing:"말씀을 처리하고 있어요",error:handlers.code === "permission" ? "마이크 사용이 차단됐어요" : "음성 입력을 마치지 못했어요"}[mode];
    popup.querySelector("p").textContent = detail || (mode === "processing" ? "한 번만 말씀하시면 돼요. 결과가 나올 때까지 잠시 기다려 주세요." : "말씀하신 뒤 잠시 멈춰 주세요.");
    popup.querySelector("[data-finish]").hidden = mode !== "listening";
    popup.querySelector("[data-cancel]").hidden = !cancel;
    popup.querySelector("[data-cancel]").textContent = mode === "error" ? "닫기" : "듣기 취소";
    popup.querySelector("[data-retry]").hidden = !retry;
    popup.querySelector("[data-retry]").textContent = handlers.code === "permission" ? "권한 허용 후 다시 시도" : "다시 시도";
    popup.querySelector("[data-copy]").hidden = handlers.code !== "permission";
    popup.querySelector("[data-copy]").textContent = "앱 주소 복사";
    popup.querySelector("[data-permission-guide]").hidden = handlers.code !== "permission";
    popup.querySelector(".voice-indicator").style.animationPlayState = mode === "error" ? "paused" : "running";
    if (!popup.open) popup.showModal();
  }
  return {show, close, error(message, {retry, code} = {}) { show("error", message, {retry, code, cancel:close}); }};
})();

{% endraw %}
