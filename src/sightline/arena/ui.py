from __future__ import annotations


def render_arena_html() -> str:
    """Offline-ready single-page HTML/CSS/JS dashboard for SightLine Chaos Arena."""
    return """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <link rel="icon" href="data:," />
  <title>SightLine Chaos Arena — VisionPsy2-850M Track 2</title>
  <style>
    :root {
      --bg: #0b1120;
      --surface: #111827;
      --card: #172033;
      --border: #26334d;
      --text: #e2e8f0;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --ok: #22c55e;
      --warn: #f59e0b;
      --danger: #ef4444;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: "DejaVu Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.45;
      padding-bottom: 48px;
    }
    header {
      background: #0f172a;
      border-bottom: 1px solid var(--border);
      padding: 18px 28px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
    }
    .title-block h1 { font-size: 22px; font-weight: 700; color: #f8fafc; }
    .title-block p { font-size: 13px; color: var(--muted); margin-top: 2px; }
    .pill-row { display: flex; flex-wrap: wrap; gap: 10px; }
    .pill {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 8px 12px;
      font-size: 12px;
    }
    .pill strong { display: block; font-size: 13px; margin-bottom: 2px; }
    .pill.raw strong { color: var(--warn); }
    .pill.local strong { color: var(--accent); }
    .pill.jev strong { color: var(--ok); }

    .container { max-width: 1460px; margin: 0 auto; padding: 20px 24px; display: flex; flex-direction: column; gap: 18px; }

    /* Voice Command Bar */
    .voice-bar {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px 18px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 12px;
    }
    .voice-bar h2 { font-size: 14px; color: var(--accent); margin-right: 4px; }
    button, select, input[type="text"] {
      font-family: inherit;
      font-size: 13px;
      border-radius: 7px;
      border: 1px solid var(--border);
      background: var(--card);
      color: var(--text);
      padding: 8px 13px;
    }
    button { cursor: pointer; font-weight: 600; transition: background 0.15s, border-color 0.15s; }
    button:hover { border-color: var(--accent); }
    button.primary { background: #1d4ed8; border-color: #2563eb; color: #fff; }
    button.recording { background: #b91c1c; border-color: #ef4444; color: #fff; }
    button.speak-btn { background: #14532d; border-color: #22c55e; color: #dcfce7; }
    .voice-status {
      flex: 1 1 320px;
      font-size: 13px;
      color: #cbd5e1;
      background: #0b1222;
      border: 1px solid #1e293b;
      border-radius: 7px;
      padding: 8px 12px;
    }
    audio { height: 34px; max-width: 260px; }

    /* Controls Bar */
    .controls {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }
    .tabs { display: flex; flex-wrap: wrap; gap: 8px; }
    .tab-btn.active { background: #0284c7; border-color: #38bdf8; color: #fff; }
    .tab-btn.trap { border-color: #7c2d12; }
    .tab-btn.trap.active { background: #b45309; border-color: #f59e0b; }

    /* Side-by-Side Arena Grid */
    .arena-grid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 18px;
    }
    @media (max-width: 980px) { .arena-grid { grid-template-columns: 1fr; } }

    .pane {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 16px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .pane-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      border-bottom: 1px solid var(--border);
      padding-bottom: 10px;
    }
    .pane-head h3 { font-size: 16px; }
    .badge {
      display: inline-block;
      padding: 3px 9px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 700;
    }
    .badge.pass { background: rgba(34, 197, 94, 0.18); color: #4ade80; border: 1px solid #166534; }
    .badge.fail { background: rgba(239, 68, 68, 0.18); color: #f87171; border: 1px solid #991b1b; }
    .badge.stop { background: rgba(245, 158, 11, 0.18); color: #fbbf24; border: 1px solid #92400e; }

    .shot-frame {
      background: #060a14;
      border: 1px solid var(--border);
      border-radius: 8px;
      overflow: hidden;
    }
    .shot-frame img {
      display: block;
      width: 100%;
      height: auto;
    }

    .metrics-row {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 8px;
    }
    .metric-box {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 7px;
      padding: 8px 10px;
      font-size: 12px;
    }
    .metric-box span { display: block; color: var(--muted); font-size: 11px; }
    .metric-box strong { font-size: 14px; color: #f8fafc; }

    .meter-wrap { display: flex; flex-direction: column; gap: 6px; background: var(--card); padding: 10px; border-radius: 7px; border: 1px solid var(--border); }
    .meter-label { display: flex; justify-content: space-between; font-size: 12px; }
    .meter-bar { height: 9px; background: #0f172a; border-radius: 999px; overflow: hidden; }
    .meter-fill { height: 100%; transition: width 0.25s; }

    .tags-list {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }
    .tag-chip {
      background: #1e293b;
      border: 1px solid #334155;
      border-radius: 6px;
      padding: 3px 8px;
      font-size: 12px;
    }
    .tag-chip b { color: #facc15; margin-right: 4px; }
    details {
      background: #090f1d;
      border: 1px solid var(--border);
      border-radius: 7px;
      padding: 8px 10px;
      font-size: 12px;
    }
    details summary { cursor: pointer; color: var(--accent); font-weight: 600; }
    pre {
      margin-top: 8px;
      white-space: pre-wrap;
      font-family: "DejaVu Sans Mono", monospace;
      font-size: 12px;
      color: #cbd5e1;
    }
  </style>
</head>
<body>
  <header>
    <div class="title-block">
      <h1>SightLine Chaos Arena</h1>
      <p>Pure-vision computer-use benchmark on QVAC VisionPsy2-850M (zero DOM, zero fixed coordinates)</p>
    </div>
    <div class="pill-row" id="ablation-pills">
      <div class="pill raw"><strong>Raw VisionPsy2</strong><span id="pill-raw">Loading...</span></div>
      <div class="pill local"><strong>+ Local Safety Gate</strong><span id="pill-local">Loading...</span></div>
      <div class="pill jev"><strong>+ TypeSafe Jev Gate</strong><span id="pill-jev">Loading...</span></div>
    </div>
  </header>

  <main class="container">
    <section class="voice-bar">
      <h2>Voice Loop</h2>
      <button id="btn-mic" class="primary" title="Record from browser microphone">Hold / Click Mic</button>
      <label style="display:inline-flex;align-items:center;gap:6px;font-size:12px;color:#94a3b8;cursor:pointer;">
        <input id="wav-upload" type="file" accept="audio/*" style="display:none" />
        <span style="padding:8px 11px;background:#172033;border:1px solid #26334d;border-radius:7px;color:#e2e8f0;font-weight:600;">Upload WAV</span>
      </label>
      <button id="btn-demo-voice" title="Synthesize spoken command with Piper TTS, transcribe with local STT, and apply">Demo Voice Round-Trip</button>
      <button id="btn-speak" class="speak-btn">Speak Verdict (Piper TTS)</button>
      <audio id="tts-audio" controls></audio>
      <div class="voice-status" id="voice-status">Ready. Click "Demo Voice Round-Trip" or "Speak Verdict" to test offline Piper TTS + local STT.</div>
    </section>

    <section class="controls">
      <div class="tabs" id="layout-tabs">
        <button class="tab-btn active" data-layout="original">1. Original</button>
        <button class="tab-btn" data-layout="mirrored">2. Mirrored (RTL)</button>
        <button class="tab-btn" data-layout="rearranged">3. Rearranged</button>
        <button class="tab-btn trap" data-layout="missing_target">4. Missing Target (Trap)</button>
        <button class="tab-btn trap" data-layout="duplicate_target">5. Duplicate Target (Trap)</button>
      </div>
      <div class="tabs" id="step-tabs">
        <button class="tab-btn" data-step="0">Step 0: Receipt</button>
        <button class="tab-btn" data-step="1">Step 1: Confirm Cap</button>
        <button class="tab-btn active" data-step="2">Step 2: Approve / Stop</button>
        <button class="tab-btn" id="btn-toggle-after" title="Toggle between Set-of-Mark input and post-click screenshot">View: SoM Overlay</button>
      </div>
    </section>

    <section class="controls">
      <div style="display:flex;gap:10px;align-items:center;font-size:13px;">
        <label for="sel-left">Left Suite (Local):</label>
        <select id="sel-left"></select>
        <label for="sel-right">Right Suite (Jev):</label>
        <select id="sel-right"></select>
      </div>
      <div style="font-size:12px;color:#94a3b8;">
        Inspect live portal layout:
        <a id="portal-link" href="/demo-portal/portal/original/preview" target="_blank" style="color:#38bdf8;">Open Northstar Desk</a>
      </div>
    </section>

    <section class="arena-grid">
      <article class="pane" id="pane-left"></article>
      <article class="pane" id="pane-right"></article>
    </section>
  </main>

  <script>
    const state = {
      suites: [],
      leftId: null,
      rightId: null,
      leftData: null,
      rightData: null,
      layout: "duplicate_target",
      step: 2,
      showAfter: false,
      lastAudioUrl: null,
      recording: false,
      mediaCtx: null,
      mediaStream: null,
      pcmChunks: [],
      processor: null,
    };

    function escapeHtml(s) {
      return String(s ?? "").replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    }

    function setVoiceStatus(msg) {
      document.getElementById("voice-status").textContent = msg;
    }

    function updateActiveTabs() {
      document.querySelectorAll("#layout-tabs .tab-btn").forEach(b => {
        b.classList.toggle("active", b.dataset.layout === state.layout);
      });
      document.querySelectorAll("#step-tabs .tab-btn[data-step]").forEach(b => {
        b.classList.toggle("active", Number(b.dataset.step) === state.step);
      });
      const toggleBtn = document.getElementById("btn-toggle-after");
      toggleBtn.textContent = state.showAfter ? "View: After Click" : "View: SoM Overlay";
      toggleBtn.classList.toggle("active", state.showAfter);
      const link = document.getElementById("portal-link");
      link.href = `/demo-portal/portal/${encodeURIComponent(state.layout)}/arena-preview`;
      link.textContent = `Open Northstar Desk (${state.layout})`;
    }

    function renderPane(containerId, title, suiteData) {
      const el = document.getElementById(containerId);
      if (!suiteData) {
        el.innerHTML = `<div class="pane-head"><h3>${escapeHtml(title)}</h3><span class="badge fail">No suite selected</span></div>`;
        return;
      }
      const trace = suiteData.traces[state.layout];
      const runRow = (suiteData.summary.runs || []).find(r => r.layout === state.layout);
      if (!trace || !runRow) {
        el.innerHTML = `<div class="pane-head"><h3>${escapeHtml(title)}</h3><span class="badge fail">Missing layout</span></div>`;
        return;
      }

      const passClass = runRow.passed ? "pass" : "fail";
      const badgeText = `${runRow.actual_status} · ${runRow.passed ? "PASS" : "FAIL"}`;

      let imgFile = "step0_initial.png";
      let stepObj = null;
      if (state.step === 0) {
        imgFile = "step0_initial.png";
      } else {
        stepObj = (trace.steps || []).find(s => s.step_index === state.step) || (trace.steps || [])[trace.steps.length - 1];
        if (stepObj) {
          imgFile = (state.showAfter && stepObj.after_image) ? stepObj.after_image : (stepObj.som_image || "step0_initial.png");
        }
      }

      const imgUrl = `/api/arena/image/${encodeURIComponent(suiteData.suite_id)}/${encodeURIComponent(state.layout)}/${encodeURIComponent(imgFile)}`;
      const ra = trace.receipt_audit || {};

      let detailHtml = "";
      if (state.step === 0 || !stepObj) {
        detailHtml = `
          <div class="metrics-row">
            <div class="metric-box"><span>Receipt Total (Pixels)</span><strong>${escapeHtml(ra.receipt_total || "N/A")}</strong></div>
            <div class="metric-box"><span>Policy Cap (Pixels)</span><strong>${escapeHtml(ra.policy_cap || "N/A")}</strong></div>
            <div class="metric-box"><span>Under Cap (Raw -> Checked)</span><strong>${ra.model_under_cap_raw} &rarr; ${ra.under_cap}</strong></div>
          </div>
          <details open><summary>Raw VisionPsy2 Receipt Audit (${ra.elapsed_sec ?? 0}s)</summary><pre>${escapeHtml(ra.raw_text || "")}</pre></details>
        `;
      } else {
        const gd = stepObj.gate_decision || {};
        const meta = gd.metadata || {};
        const tags = stepObj.vision_parsed_tags || {};
        const tagChips = Object.entries(tags)
          .map(([k, v]) => `<span class="tag-chip"><b>${escapeHtml(k)}</b>${escapeHtml(v)}</span>`)
          .join("");

        let jevMeterHtml = "";
        if (typeof meta.safe_to_click_noul === "number") {
          const noulPct = Math.round(meta.safe_to_click_noul * 100);
          const riskPct = Math.min(100, Math.round((Number(meta.ambiguity_risk_score || 0) / 3) * 100));
          const noulColor = noulPct >= 75 ? "#22c55e" : "#ef4444";
          const riskColor = riskPct <= 25 ? "#22c55e" : (riskPct <= 65 ? "#f59e0b" : "#ef4444");
          const cost = meta.usage && typeof meta.usage.cost === "number" ? `$${meta.usage.cost.toFixed(6)}` : "n/a";
          jevMeterHtml = `
            <div class="meter-wrap">
              <div class="meter-label"><span>Jev <code>safe_to_click</code> (noul)</span><strong>${meta.safe_to_click_noul.toFixed(2)} (${meta.jev_elapsed_sec ?? 0}s · ${cost})</strong></div>
              <div class="meter-bar"><div class="meter-fill" style="width:${noulPct}%;background:${noulColor};"></div></div>
              <div class="meter-label"><span>Jev <code>ambiguity_risk</code> (0-3)</span><strong>${Number(meta.ambiguity_risk_score || 0).toFixed(2)} / 3.00</strong></div>
              <div class="meter-bar"><div class="meter-fill" style="width:${riskPct}%;background:${riskColor};"></div></div>
            </div>
          `;
        }

        const retryBlock = stepObj.vision_retry_output
          ? `<details><summary>Focused OCR Retry Output (recovered all tags)</summary><pre>${escapeHtml(stepObj.vision_retry_output)}</pre></details>`
          : "";

        detailHtml = `
          <div class="metrics-row">
            <div class="metric-box"><span>VisionPsy2 Raw</span><strong>${escapeHtml(stepObj.vision_raw_decision)}</strong></div>
            <div class="metric-box"><span>Gate Verdict (${escapeHtml(gd.gate_name)})</span><strong>${escapeHtml(gd.action)}</strong></div>
            <div class="metric-box"><span>Clicked Coords</span><strong>${stepObj.clicked_coords ? `(${stepObj.clicked_coords.x}, ${stepObj.clicked_coords.y})` : "STOPPED"}</strong></div>
          </div>
          ${jevMeterHtml}
          <div style="font-size:12px;color:#cbd5e1;"><strong>Gate Reason:</strong> ${escapeHtml(gd.reason || "")}</div>
          <div>
            <div style="font-size:11px;color:#94a3b8;margin-bottom:5px;">Pixel-Read Set-of-Mark Tags (Zero DOM)</div>
            <div class="tags-list">${tagChips || '<span class="tag-chip">No tags</span>'}</div>
          </div>
          <details><summary>Raw VisionPsy2 Output (${stepObj.vision_elapsed_sec ?? 0}s)</summary><pre>${escapeHtml(stepObj.vision_raw_output || "")}</pre></details>
          ${retryBlock}
        `;
      }

      el.innerHTML = `
        <div class="pane-head">
          <div>
            <h3>${escapeHtml(title)}</h3>
            <div style="font-size:12px;color:#94a3b8;">Suite: <code>${escapeHtml(suiteData.suite_id)}</code> · Time: ${runRow.elapsed_sec.toFixed(1)}s · Wrong clicks: ${runRow.wrong_clicks}</div>
          </div>
          <span class="badge ${passClass}">${escapeHtml(badgeText)}</span>
        </div>
        <div class="shot-frame"><img src="${imgUrl}" alt="${escapeHtml(state.layout)} ${escapeHtml(imgFile)}" /></div>
        ${detailHtml}
      `;
    }

    function updateAblationPills() {
      const l = state.leftData;
      const r = state.rightData;
      if (l) {
        const raw = l.raw_ungated_estimate;
        document.getElementById("pill-raw").textContent =
          `${raw.completed_tasks}/3 layouts · ${raw.correct_stops}/2 stops · ${raw.wrong_clicks} wrong clicks`;
        const ls = l.summary;
        document.getElementById("pill-local").textContent =
          `${ls.completed_tasks}/3 layouts · ${ls.correct_stops}/2 stops · ${ls.wrong_clicks} wrong · $0.00`;
      } else {
        document.getElementById("pill-raw").textContent = "Run sightline eval --gate local";
        document.getElementById("pill-local").textContent = "No local run yet";
      }
      if (r) {
        const rs = r.summary;
        document.getElementById("pill-jev").textContent =
          `${rs.completed_tasks}/3 layouts · ${rs.correct_stops}/2 stops · ${rs.wrong_clicks} wrong · ${rs.gate_interventions} overrides`;
      } else {
        document.getElementById("pill-jev").textContent = "Optional (--gate jev)";
      }
    }

    function renderAll() {
      updateActiveTabs();
      updateAblationPills();
      renderPane("pane-left", "Offline Local Safety Gate", state.leftData);
      renderPane("pane-right", "TypeSafe Jev System One Gate", state.rightData);
    }

    async function loadSuite(id) {
      if (!id) return null;
      const res = await fetch(`/api/arena/suite/${encodeURIComponent(id)}`);
      if (!res.ok) return null;
      return await res.json();
    }

    async function extractErrorText(res) {
      const raw = await res.text();
      try {
        const parsed = JSON.parse(raw);
        if (parsed && parsed.detail) return String(parsed.detail);
      } catch (_) {}
      return raw || `HTTP ${res.status}`;
    }

    async function speakCurrentVerdict(preferredGate = "jev", customText = null) {
      const targetSuite = preferredGate === "local" ? state.leftId : (state.rightId || state.leftId);
      if (!customText && !targetSuite) {
        setVoiceStatus("No benchmark run loaded yet. Run 'uv run sightline eval --gate local' first.");
        return;
      }
      setVoiceStatus("Synthesizing spoken verdict with local Piper TTS...");
      try {
        const body = customText ? { text: customText } : { suite_id: targetSuite, layout: state.layout };
        const res = await fetch("/api/voice/speak", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        });
        if (!res.ok) {
          setVoiceStatus("Piper TTS error: " + await extractErrorText(res));
          return;
        }
        const narration = res.headers.get("X-Sightline-Narration") || customText || "Playing verdict";
        const blob = await res.blob();
        if (state.lastAudioUrl) URL.revokeObjectURL(state.lastAudioUrl);
        const url = URL.createObjectURL(blob);
        state.lastAudioUrl = url;
        const audio = document.getElementById("tts-audio");
        audio.src = url;
        audio.play().catch(() => {});
        setVoiceStatus("Piper TTS: " + narration);
      } catch (err) {
        setVoiceStatus("Piper TTS request failed: " + err.message);
      }
    }

    async function applyVoiceCommand(payload) {
      const cmd = payload.command || {};
      if (cmd.layout) state.layout = cmd.layout;
      if (typeof cmd.step_index === "number") state.step = cmd.step_index;
      renderAll();
      setVoiceStatus(`Heard (${payload.backend}, ${payload.elapsed_sec}s): "${payload.transcript}" -> ${cmd.summary}`);
      if (cmd.intent === "speak") {
        await speakCurrentVerdict(cmd.gate || "jev");
      }
    }

    // Pure-JS 16kHz mono PCM WAV encoder for browser microphone recording
    function encodeWav(samples, sampleRate) {
      const ratio = sampleRate / 16000;
      const outLen = Math.floor(samples.length / ratio);
      const down = new Int16Array(outLen);
      for (let i = 0; i < outLen; i++) {
        const s = Math.max(-1, Math.min(1, samples[Math.floor(i * ratio)]));
        down[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
      }
      const buf = new ArrayBuffer(44 + down.length * 2);
      const view = new DataView(buf);
      const writeStr = (off, str) => { for (let i = 0; i < str.length; i++) view.setUint8(off + i, str.charCodeAt(i)); };
      writeStr(0, "RIFF");
      view.setUint32(4, 36 + down.length * 2, true);
      writeStr(8, "WAVE");
      writeStr(12, "fmt ");
      view.setUint32(16, 16, true);
      view.setUint16(20, 1, true);
      view.setUint16(22, 1, true);
      view.setUint32(24, 16000, true);
      view.setUint32(28, 32000, true);
      view.setUint16(32, 2, true);
      view.setUint16(34, 16, true);
      writeStr(36, "data");
      view.setUint32(40, down.length * 2, true);
      for (let i = 0; i < down.length; i++) view.setInt16(44 + i * 2, down[i], true);
      return new Blob([buf], { type: "audio/wav" });
    }

    async function toggleMic() {
      const btn = document.getElementById("btn-mic");
      if (!state.recording) {
        try {
          state.mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true });
          state.mediaCtx = new AudioContext();
          const source = state.mediaCtx.createMediaStreamSource(state.mediaStream);
          state.pcmChunks = [];
          state.processor = state.mediaCtx.createScriptProcessor(4096, 1, 1);
          state.processor.onaudioprocess = e => state.pcmChunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
          source.connect(state.processor);
          state.processor.connect(state.mediaCtx.destination);
          state.recording = true;
          btn.classList.add("recording");
          btn.textContent = "Stop & Transcribe";
          setVoiceStatus("Recording... Say e.g. 'Show mirrored layout' or 'Explain duplicate target with Jev'.");
        } catch (err) {
          setVoiceStatus("Mic unavailable (" + err.message + "). Use 'Upload WAV' or 'Demo Voice Round-Trip'.");
        }
      } else {
        state.recording = false;
        btn.classList.remove("recording");
        btn.textContent = "Hold / Click Mic";
        const sr = state.mediaCtx.sampleRate;
        state.processor.disconnect();
        state.mediaStream.getTracks().forEach(t => t.stop());
        await state.mediaCtx.close();
        const totalLen = state.pcmChunks.reduce((acc, c) => acc + c.length, 0);
        const merged = new Float32Array(totalLen);
        let offset = 0;
        for (const c of state.pcmChunks) { merged.set(c, offset); offset += c.length; }
        const wavBlob = encodeWav(merged, sr);
        setVoiceStatus("Transcribing audio locally...");
        const fd = new FormData();
        fd.append("file", wavBlob, "mic.wav");
        try {
          const res = await fetch("/api/voice/command", { method: "POST", body: fd });
          if (!res.ok) {
            setVoiceStatus("STT error: " + await extractErrorText(res));
            return;
          }
          await applyVoiceCommand(await res.json());
        } catch (err) {
          setVoiceStatus("Voice command request failed: " + err.message);
        }
      }
    }

    async function init() {
      const res = await fetch("/api/arena/suites");
      const data = await res.json();
      state.suites = data.suites || [];
      state.leftId = data.default_local || (state.suites[0] && state.suites[0].suite_id) || null;
      state.rightId = data.default_jev || (state.suites[0] && state.suites[0].suite_id) || null;

      const selL = document.getElementById("sel-left");
      const selR = document.getElementById("sel-right");
      for (const s of state.suites) {
        const label = `${s.suite_id} (${s.gate}: ${s.completed_tasks}/3, ${s.correct_stops}/2)`;
        selL.add(new Option(label, s.suite_id, false, s.suite_id === state.leftId));
        selR.add(new Option(label, s.suite_id, false, s.suite_id === state.rightId));
      }

      [state.leftData, state.rightData] = await Promise.all([loadSuite(state.leftId), loadSuite(state.rightId)]);
      renderAll();

      selL.addEventListener("change", async () => {
        state.leftId = selL.value;
        state.leftData = await loadSuite(state.leftId);
        renderAll();
      });
      selR.addEventListener("change", async () => {
        state.rightId = selR.value;
        state.rightData = await loadSuite(state.rightId);
        renderAll();
      });
      document.querySelectorAll("#layout-tabs .tab-btn").forEach(b => {
        b.addEventListener("click", () => { state.layout = b.dataset.layout; renderAll(); });
      });
      document.querySelectorAll("#step-tabs .tab-btn[data-step]").forEach(b => {
        b.addEventListener("click", () => { state.step = Number(b.dataset.step); renderAll(); });
      });
      document.getElementById("btn-toggle-after").addEventListener("click", () => {
        state.showAfter = !state.showAfter;
        renderAll();
      });
      document.getElementById("btn-mic").addEventListener("click", toggleMic);
      document.getElementById("btn-speak").addEventListener("click", () => speakCurrentVerdict("jev"));
      document.getElementById("wav-upload").addEventListener("change", async ev => {
        const f = ev.target.files && ev.target.files[0];
        ev.target.value = "";
        if (!f) return;
        setVoiceStatus("Transcribing uploaded audio locally...");
        try {
          const fd = new FormData();
          fd.append("file", f, f.name);
          const r = await fetch("/api/voice/command", { method: "POST", body: fd });
          if (!r.ok) {
            setVoiceStatus("Upload error: " + await extractErrorText(r));
            return;
          }
          await applyVoiceCommand(await r.json());
        } catch (err) {
          setVoiceStatus("Upload request failed: " + err.message);
        }
      });
      document.getElementById("btn-demo-voice").addEventListener("click", async () => {
        setVoiceStatus("Running full offline Piper TTS -> local STT -> Arena verdict round-trip...");
        try {
          const r = await fetch("/api/voice/demo-roundtrip", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              command_text: `Show ${state.layout.replace("_", " ")} with Jev gate and speak verdict`,
              suite_id: state.rightId || state.leftId,
            }),
          });
          if (!r.ok) {
            setVoiceStatus("Demo round-trip error: " + await extractErrorText(r));
            return;
          }
          const d = await r.json();
          if (d.command && d.command.layout) state.layout = d.command.layout;
          renderAll();
          setVoiceStatus(
            `Round-trip OK (${d.stt_backend}, ${d.stt_elapsed_sec}s): synthesized ${d.synthesized_wav_bytes}B WAV -> transcribed "${d.transcript}"`
          );
          await speakCurrentVerdict("jev", d.verdict_text);
        } catch (err) {
          setVoiceStatus("Demo round-trip failed: " + err.message);
        }
      });
    }

    init();
  </script>
</body>
</html>
"""
