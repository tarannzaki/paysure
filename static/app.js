(() => {
  "use strict";

  const formView = document.getElementById("check-form");
  const loadingView = document.getElementById("loading-stage");
  const loadingText = document.getElementById("loading-text");
  const errorView = document.getElementById("error-section");
  const errorMessage = document.getElementById("error-message");
  const retryBtn = document.getElementById("retry-btn");
  const errorBackBtn = document.getElementById("error-back-btn");

  const verdictView = document.getElementById("verdict-view");
  const verdictLamp = document.getElementById("verdict-section");
  const verdictIcon = document.getElementById("verdict-icon");
  const verdictTitle = document.getElementById("verdict-title");
  const verdictReason = document.getElementById("verdict-reason");
  const verdictNext = document.getElementById("verdict-next");
  const nextCheckBtn = document.getElementById("next-check-btn");

  const lateSmsForm = document.getElementById("late-sms-form");
  const lateSmsInput = document.getElementById("late-sms-input");
  const lateRecheckBtn = document.getElementById("late-recheck-btn");

  const dropzone = document.getElementById("dropzone");
  const fileInput = document.getElementById("screenshot-input");
  const fileHint = document.getElementById("file-hint");
  const previewWrap = document.getElementById("preview-wrap");
  const previewImg = document.getElementById("preview-img");
  const previewCaption = document.getElementById("preview-caption");
  const clearFileBtn = document.getElementById("clear-file-btn");
  const smsInput = document.getElementById("sms-input");
  const checkBtn = document.getElementById("check-btn");

  const seeWhy = document.getElementById("see-why");
  const compareTbody = document.getElementById("compare-tbody");
  const editingList = document.getElementById("editing-list");
  const pixelBlock = document.getElementById("pixel-check-block");
  const elaImage = document.getElementById("ela-image");
  const elaOrigImage = document.getElementById("ela-orig-image");
  const elaToggleButtons = Array.from(document.querySelectorAll("[data-ela-mode]"));
  const metaLine = document.getElementById("meta-line");

  const sampleButtons = Array.from(document.querySelectorAll("[data-sample-id]"));
  const resetDemoBtn = document.getElementById("reset-demo-btn");
  const resetToast = document.getElementById("reset-toast");

  const MAX_DIRECT_UPLOAD_BYTES = 6 * 1024 * 1024;

  let selectedFile = null;
  let previewObjectUrl = null;
  let samplesById = {};
  let isChecking = false;
  let toastTimer = null;

  const ICONS = {
    green:
      '<svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"></polyline></svg>',
    amber:
      '<svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"></circle><polyline points="12 7 12 12 15.5 14"></polyline></svg>',
    red:
      '<svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>',
  };

  function showOnly(active) {
    formView.classList.toggle("hidden", active !== "form");
    loadingView.classList.toggle("hidden", active !== "loading");
    errorView.classList.toggle("hidden", active !== "error");
    verdictView.classList.toggle("hidden", active !== "verdict");
  }

  function setDisabled(disabled) {
    isChecking = disabled;
    checkBtn.disabled = disabled;
    lateRecheckBtn.disabled = disabled;
    resetDemoBtn.disabled = disabled;
    for (const btn of sampleButtons) {
      btn.disabled = disabled;
    }
  }

  function showInlineFileHint(msg) {
    if (!msg) {
      fileHint.textContent = "";
      fileHint.classList.add("hidden");
      dropzone.classList.remove("is-missing");
      return;
    }
    fileHint.textContent = msg;
    fileHint.classList.remove("hidden");
    dropzone.classList.add("is-missing");
  }

  function showResetNote(text) {
    if (toastTimer) clearTimeout(toastTimer);
    resetToast.textContent = text;
    resetToast.classList.remove("hidden");
    toastTimer = setTimeout(() => {
      resetToast.classList.add("hidden");
    }, 4000);
  }

  function setFile(file, displayName) {
    if (previewObjectUrl) {
      URL.revokeObjectURL(previewObjectUrl);
      previewObjectUrl = null;
    }
    selectedFile = file;
    showInlineFileHint("");

    if (!file) {
      previewWrap.classList.add("hidden");
      dropzone.classList.remove("hidden");
      previewImg.removeAttribute("src");
      elaOrigImage.removeAttribute("src");
      previewCaption.textContent = "";
      return;
    }
    previewObjectUrl = URL.createObjectURL(file);
    previewImg.src = previewObjectUrl;
    elaOrigImage.src = previewObjectUrl;
    previewCaption.textContent = displayName || file.name;
    dropzone.classList.add("hidden");
    previewWrap.classList.remove("hidden");
  }

  function resetToForm() {
    fileInput.value = "";
    setFile(null);
    smsInput.value = "";
    lateSmsInput.value = "";
    lateSmsForm.classList.add("hidden");
    seeWhy.open = false;
    showOnly("form");
  }

  function setElaMode(mode) {
    const showOrig = mode === "original";
    elaImage.classList.toggle("hidden", showOrig);
    elaOrigImage.classList.toggle("hidden", !showOrig);
    for (const btn of elaToggleButtons) {
      btn.classList.toggle("is-active", btn.getAttribute("data-ela-mode") === mode);
    }
  }

  /* Auto-downscale only huge (>6MB) camera photos so shopkeepers never get stuck
     on a size error; normal screenshots stay byte-identical to preserve ELA. */
  async function prepareFileForUpload(file) {
    if (!file || file.size <= MAX_DIRECT_UPLOAD_BYTES) return file;
    try {
      const bitmap = await createImageBitmap(file);
      const maxDim = 1600;
      const scale = Math.min(1, maxDim / Math.max(bitmap.width, bitmap.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(bitmap.width * scale));
      canvas.height = Math.max(1, Math.round(bitmap.height * scale));
      const ctx = canvas.getContext("2d");
      ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      bitmap.close();
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.92));
      if (!blob) return file;
      return new File([blob], file.name.replace(/\.[^.]+$/, "") + ".jpg", { type: "image/jpeg" });
    } catch (_err) {
      return file;
    }
  }

  function addCompareRow(label, scrVal, smsVal, rowClass, mono) {
    const tr = document.createElement("tr");
    if (rowClass) tr.className = rowClass;

    const td1 = document.createElement("td");
    td1.textContent = label;

    const td2 = document.createElement("td");
    td2.textContent = scrVal || "—";
    if (mono) td2.className = "cell-mono";

    const td3 = document.createElement("td");
    td3.textContent = smsVal || "—";
    if (mono) td3.className = "cell-mono";

    tr.append(td1, td2, td3);
    compareTbody.appendChild(tr);
  }

  function renderVerdict(data) {
    const v = data.verdict;
    const scr = data.comparison.screenshot;
    const sms = data.comparison.sms;

    verdictLamp.className = `verdict-lamp verdict-${v.color} is-entering`;
    verdictIcon.innerHTML = ICONS[v.color] || ICONS.amber;
    verdictTitle.textContent = v.title;
    verdictReason.textContent = v.reason;
    verdictNext.textContent = v.next_step;

    // Show inline late-SMS re-check box whenever waiting on bank alert
    if (v.code === "NOT_CREDITED" && selectedFile) {
      lateSmsInput.value = "";
      lateSmsForm.classList.remove("hidden");
    } else {
      lateSmsForm.classList.add("hidden");
    }

    compareTbody.innerHTML = "";
    const smsEmpty = sms.provided ? "Not found" : "Not pasted";
    const amountCls =
      sms.provided && sms.is_credit && scr.amount_formatted && sms.amount_formatted
        ? scr.amount_formatted === sms.amount_formatted
          ? "row-match"
          : "row-mismatch"
        : "";
    const utrCls =
      sms.provided && sms.is_credit && scr.utr && sms.utr
        ? scr.utr === sms.utr
          ? "row-match"
          : "row-mismatch"
        : "";

    addCompareRow("Amount", scr.amount_formatted || "Not found", sms.amount_formatted || smsEmpty, amountCls, true);
    addCompareRow("UTR", scr.utr || "Not found", sms.utr || smsEmpty, utrCls, true);
    addCompareRow(
      "Status",
      scr.is_payment_screen ? scr.status : "Not a payment",
      sms.provided ? (sms.is_credit ? "Credit" : "Not a credit") : "Not pasted",
      sms.provided && !sms.is_credit ? "row-mismatch" : "",
      false
    );
    addCompareRow("Payee", scr.payee || "—", "—", "", false);

    editingList.innerHTML = "";
    const signs = (data.forensics && data.forensics.editing_signs) || [];
    if (signs.length > 0) {
      for (const s of signs) {
        const li = document.createElement("li");
        li.textContent = s;
        editingList.appendChild(li);
      }
      editingList.classList.remove("hidden");
    } else {
      editingList.classList.add("hidden");
    }

    if (data.forensics && data.forensics.ela_available && data.forensics.ela_heatmap_data_uri) {
      elaImage.src = data.forensics.ela_heatmap_data_uri;
      setElaMode("ela");
      pixelBlock.classList.remove("hidden");
    } else {
      elaImage.removeAttribute("src");
      pixelBlock.classList.add("hidden");
    }

    if (data.meta) {
      metaLine.textContent = `${data.meta.model} · ${(data.meta.elapsed_ms / 1000).toFixed(1)}s`;
    } else {
      metaLine.textContent = "";
    }

    seeWhy.open = false;
    showOnly("verdict");
    requestAnimationFrame(() => {
      verdictLamp.classList.remove("is-entering");
    });
    verdictLamp.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: "auto" });
  }

  async function runCheck() {
    if (isChecking) return;
    if (!selectedFile) {
      showOnly("form");
      showInlineFileHint("Add a payment screenshot first, or tap a sample below.");
      fileInput.focus();
      return;
    }

    resetToast.classList.add("hidden");
    showInlineFileHint("");
    setDisabled(true);
    loadingText.textContent = "Checking screenshot and bank SMS…";
    showOnly("loading");

    try {
      const uploadFile = await prepareFileForUpload(selectedFile);
      const formData = new FormData();
      formData.append("screenshot", uploadFile, uploadFile.name || "screenshot.jpg");
      formData.append("sms_text", smsInput.value || "");

      const resp = await fetch("/api/check", { method: "POST", body: formData });
      const payload = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        errorMessage.textContent = payload.detail || "Could not check this payment.";
        showOnly("error");
        return;
      }
      renderVerdict(payload);
    } catch (_err) {
      errorMessage.textContent = "Network error. Check your connection and try again.";
      showOnly("error");
    } finally {
      setDisabled(false);
    }
  }

  async function loadSamples() {
    try {
      const resp = await fetch("/api/samples");
      if (!resp.ok) return;
      for (const item of await resp.json()) {
        samplesById[item.id] = item;
      }
    } catch (_err) {
      // retry on demand
    }
  }

  async function runSample(sampleId) {
    if (isChecking) return;
    resetToast.classList.add("hidden");
    showInlineFileHint("");

    let sample = samplesById[sampleId];
    if (!sample) {
      await loadSamples();
      sample = samplesById[sampleId];
    }
    if (!sample) {
      errorMessage.textContent = "Could not load sample.";
      showOnly("error");
      return;
    }

    setDisabled(true);
    loadingText.textContent = `Checking ${sample.label.toLowerCase()} sample…`;
    showOnly("loading");

    try {
      const imgResp = await fetch(sample.image_url);
      if (!imgResp.ok) throw new Error("Sample missing");
      const blob = await imgResp.blob();
      const file = new File([blob], sample.filename, { type: blob.type || "image/jpeg" });
      fileInput.value = "";
      setFile(file, sample.label);
      smsInput.value = sample.sms_text || "";
    } catch (_err) {
      setDisabled(false);
      errorMessage.textContent = "Could not load sample image.";
      showOnly("error");
      return;
    }

    setDisabled(false);
    await runCheck();
  }

  fileInput.addEventListener("change", () => {
    const file = fileInput.files && fileInput.files[0];
    if (file) setFile(file, file.name);
  });

  // Allow pasting a screenshot image directly with Ctrl+V anywhere on the page
  document.addEventListener("paste", (event) => {
    if (isChecking) return;
    const items = event.clipboardData && event.clipboardData.items;
    if (!items) return;
    for (const item of items) {
      if (item.type && item.type.startsWith("image/")) {
        const file = item.getAsFile();
        if (file) {
          event.preventDefault();
          setFile(file, file.name || "pasted-screenshot.png");
          showOnly("form");
          break;
        }
      }
    }
  });

  ["dragenter", "dragover"].forEach((evt) => {
    dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      dropzone.classList.add("is-dragover");
    });
  });

  ["dragleave", "drop"].forEach((evt) => {
    dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      dropzone.classList.remove("is-dragover");
    });
  });

  dropzone.addEventListener("drop", (e) => {
    const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (file) setFile(file, file.name);
  });

  clearFileBtn.addEventListener("click", () => {
    fileInput.value = "";
    setFile(null);
  });

  formView.addEventListener("submit", (e) => {
    e.preventDefault();
    runCheck();
  });

  lateSmsForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const pasted = lateSmsInput.value.trim();
    if (!pasted) {
      lateSmsInput.focus();
      return;
    }
    smsInput.value = pasted;
    runCheck();
  });

  retryBtn.addEventListener("click", runCheck);
  errorBackBtn.addEventListener("click", () => showOnly("form"));
  nextCheckBtn.addEventListener("click", resetToForm);

  for (const btn of sampleButtons) {
    btn.addEventListener("click", () => {
      const id = btn.getAttribute("data-sample-id");
      if (id) runSample(id);
    });
  }

  for (const btn of elaToggleButtons) {
    btn.addEventListener("click", () => {
      const mode = btn.getAttribute("data-ela-mode");
      if (mode) setElaMode(mode);
    });
  }

  resetDemoBtn.addEventListener("click", async () => {
    if (isChecking) return;
    resetDemoBtn.disabled = true;
    try {
      const resp = await fetch("/api/reset-demo", { method: "POST" });
      if (!resp.ok) {
        showResetNote("Reset failed.");
      } else {
        resetToForm();
        showResetNote("Demo reset — ready for a fresh run.");
      }
    } catch (_err) {
      showResetNote("Network error.");
    } finally {
      resetDemoBtn.disabled = false;
    }
  });

  loadSamples();
})();
