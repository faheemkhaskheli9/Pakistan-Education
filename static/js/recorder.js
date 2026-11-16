// Records camera, screen or microphone in the browser and attaches the result to a file input.
// Markup: templates/_recorder.html. Low bitrates keep uploads small on mobile data.
(function () {
  function fmt(s) { return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); }

  function setup(box) {
    var input = document.getElementById(box.dataset.target);
    if (!input || !navigator.mediaDevices || !window.MediaRecorder || !window.DataTransfer) return;
    var audioOnly = box.dataset.mode === "audio";
    var max = +box.dataset.max || 0, min = +box.dataset.min || 0;
    var durationInput = box.dataset.durationTarget ? document.getElementById(box.dataset.durationTarget) : null;
    var q = function (sel) { return box.querySelector(sel); };
    var view = q(".rec-view"), audio = q(".rec-audio"), startBtn = q(".rec-start"), screenBtn = q(".rec-screen");
    var stopBtn = q(".rec-stop"), status = q(".rec-status");
    var recorder, stream, chunks, timer, seconds;

    box.hidden = false;
    if (screenBtn && navigator.mediaDevices.getDisplayMedia) screenBtn.hidden = false;
    var types = audioOnly
      ? ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"]
      : ["video/webm;codecs=vp8,opus", "video/webm", "video/mp4"];
    var type = types.find(function (t) { return MediaRecorder.isTypeSupported(t); }) || "";

    function showButtons(recording) {
      startBtn.hidden = recording;
      if (screenBtn) screenBtn.hidden = recording || !navigator.mediaDevices.getDisplayMedia;
      stopBtn.hidden = !recording;
    }

    function start(s) {
      stream = s; chunks = []; seconds = 0;
      if (!audioOnly) { view.hidden = false; view.srcObject = s; view.muted = true; view.controls = false; view.play(); }
      audio.hidden = true;
      var opts = audioOnly ? { audioBitsPerSecond: 32000 } : { videoBitsPerSecond: 350000, audioBitsPerSecond: 48000 };
      if (type) opts.mimeType = type;
      recorder = new MediaRecorder(s, opts);
      recorder.ondataavailable = function (e) { if (e.data.size) chunks.push(e.data); };
      recorder.onstop = finish;
      recorder.start(1000);
      showButtons(true);
      timer = setInterval(function () {
        seconds++;
        status.textContent = "● " + fmt(seconds) + (max ? " / " + fmt(max) : "");
        if (max && seconds >= max) stop();
      }, 1000);
      var vt = s.getVideoTracks()[0];
      if (vt) vt.onended = stop;
    }

    function stop() { if (recorder && recorder.state !== "inactive") recorder.stop(); }

    function finish() {
      clearInterval(timer);
      stream.getTracks().forEach(function (t) { t.stop(); });
      showButtons(false);
      if (!audioOnly) view.srcObject = null;
      if (min && seconds < min) {
        view.hidden = true;
        status.textContent = status.dataset.tooShort + " " + fmt(min);
        return;
      }
      var mime = recorder.mimeType || type || (audioOnly ? "audio/webm" : "video/webm");
      var ext = mime.indexOf("mp4") > -1 ? (audioOnly ? ".m4a" : ".mp4") : mime.indexOf("ogg") > -1 ? ".ogg" : ".webm";
      var file = new File(chunks, "recording-" + Date.now() + ext, { type: mime });
      var dt = new DataTransfer(); dt.items.add(file); input.files = dt.files;
      var player = audioOnly ? audio : view;
      player.hidden = false; player.src = URL.createObjectURL(file); player.muted = false; player.controls = true;
      if (durationInput) durationInput.value = seconds;
      status.textContent = status.dataset.attached + " (" + fmt(seconds) + ", " + (file.size / 1048576).toFixed(1) + " MB)";
      input.dispatchEvent(new CustomEvent("recorded"));
    }

    function fail(err) { status.textContent = status.dataset.failed + ": " + err.message; }

    startBtn.onclick = function () {
      var constraints = audioOnly
        ? { audio: true }
        : { video: { width: { ideal: 640 }, height: { ideal: 360 }, facingMode: "user" }, audio: true };
      navigator.mediaDevices.getUserMedia(constraints).then(start, fail);
    };
    if (screenBtn) screenBtn.onclick = function () {
      navigator.mediaDevices.getDisplayMedia({ video: { frameRate: 10 } }).then(function (screen) {
        return navigator.mediaDevices.getUserMedia({ audio: true }).then(function (mic) {
          start(new MediaStream(screen.getVideoTracks().concat(mic.getAudioTracks())));
        });
      }).catch(fail);
    };
    stopBtn.onclick = stop;

    // For a chosen file (not recorded here), measure its length in the browser.
    if (durationInput) input.addEventListener("change", function () {
      var f = input.files[0];
      if (!f) return;
      var probe = document.createElement("video");
      probe.preload = "metadata";
      probe.onloadedmetadata = function () {
        if (isFinite(probe.duration)) durationInput.value = Math.round(probe.duration);
        URL.revokeObjectURL(probe.src);
      };
      probe.src = URL.createObjectURL(f);
    });
  }

  document.querySelectorAll(".recorder").forEach(setup);
})();
