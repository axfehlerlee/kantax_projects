// 한 번의 마이크 입력, 무음 감지와 서버 받아쓰기
function commandRecorder({endpoint, csrf, onReady, onUpload, onText, onError}) {
  const controller = new AbortController();
  let stream, context, recorder, meterTimer, limitTimer;
  let cancelled = false, finished = false, heard = false, monitor = false;
  const chunks = [];

  function release() {
    clearInterval(meterTimer);
    clearTimeout(limitTimer);
    stream?.getTracks().forEach(track => track.stop());
    if (context && context.state !== "closed") context.close().catch(() => {});
  }
  function abort() {
    cancelled = true;
    controller.abort();
    if (recorder?.state === "recording") recorder.stop();
    release();
  }
  function fail(message, code = "recording") {
    if (cancelled) return;
    abort();
    onError(message, {code});
  }
  function finish() {
    if (cancelled || finished) return;
    if (recorder?.state !== "recording") {
      fail("녹음을 취소했어요.");
      return;
    }
    finished = true;
    recorder.stop();
  }
  async function upload() {
    release();
    if (cancelled) return;
    if (monitor && !heard) {
      fail("목소리가 들리지 않았어요. 마이크의 입력 장치를 확인해 주세요.");
      return;
    }
    const type = recorder.mimeType || chunks[0]?.type;
    const clip = new Blob(chunks, {type});
    if (!clip.size || clip.size > 1048576) {
      fail("녹음을 읽을 수 없어요. 짧게 다시 말해 주세요.");
      return;
    }
    onUpload();
    let result;
    try {
      const response = await fetch(endpoint, {
        method: "POST", credentials: "same-origin", redirect: "error", cache: "no-store",
        headers: {"Content-Type": type, "X-CSRF-Token": csrf}, body: clip, signal: controller.signal
      });
      result = await response.json();
      if (!response.ok || !result.text) {
        fail(result.error || "받아쓰기를 마치지 못했어요. 다시 말해 주세요.");
        return;
      }
    } catch {
      fail("음성 서버에 연결할 수 없어요. 연결을 확인하고 다시 말해 주세요.");
      return;
    }
    if (!cancelled) onText(result.text);
  }
  async function start() {
    try {
      const formats = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus", "audio/webm"];
      const mimeType = formats.find(type => MediaRecorder.isTypeSupported(type));
      if (!mimeType) { fail("이 브라우저에서 지원하는 녹음 형식이 없어요. Chrome 또는 Safari에서 열어 주세요."); return; }
      const Audio = window.AudioContext || window.webkitAudioContext;
      if (Audio) {
        context = new Audio();
        if (context.state === "suspended") context.resume().catch(() => {});
      }
      stream = await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true, noiseSuppression:true}});
      if (cancelled) { release(); return; }
      recorder = new MediaRecorder(stream, {mimeType, audioBitsPerSecond:48000});
      recorder.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
      recorder.onstop = upload;
      recorder.onerror = () => fail("마이크 연결이 끊겼어요. 입력 장치를 확인해 주세요.");
      recorder.start();
      onReady();
      if (context) {
        const analyser = context.createAnalyser();
        analyser.fftSize = 1024;
        context.createMediaStreamSource(stream).connect(analyser);
        const samples = new Float32Array(analyser.fftSize);
        const began = performance.now();
        let lastVoice = began, voicedFrames = 0;
        meterTimer = setInterval(() => {
          if (context.state !== "running") return;
          monitor = true;
          analyser.getFloatTimeDomainData(samples);
          let energy = 0;
          for (const value of samples) energy += value * value;
          const now = performance.now();
          if (Math.sqrt(energy / samples.length) > 0.009) {
            lastVoice = now;
            if (++voicedFrames >= 2) heard = true;
          }
          if ((heard && now - lastVoice > 1100) || (!heard && now - began > 6500)) finish();
        }, 60);
      }
      // 자동 무음 감지가 불가능한 브라우저의 명시적 종료
      limitTimer = setTimeout(() => {
        if (monitor) finish();
        else fail("녹음 시간이 끝났어요. 다시 말하고 마이크를 눌러 마쳐 주세요.");
      }, 18000);
    } catch (error) {
      const messages = {
        NotAllowedError:"이 브라우저에서 마이크가 차단됐어요. 사이트의 마이크 권한을 허용한 뒤 다시 눌러 주세요. 내장 브라우저에서 계속 막히면 이 주소를 Chrome에서 열어 주세요.",
        NotFoundError:"마이크를 찾지 못했어요. 입력 장치를 연결해 주세요.",
        NotReadableError:"마이크를 열 수 없어요. 사용 중인 앱과 입력 장치를 확인해 주세요."
      };
      fail(messages[error.name] || "녹음을 시작할 수 없어요. 브라우저의 마이크 권한을 확인해 주세요.", error.name === "NotAllowedError" || error.name === "SecurityError" ? "permission" : "recording");
    }
  }
  return {start, finish, abort};
}
