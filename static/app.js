(() => {
  "use strict";

  const form = document.getElementById("check-form");
  const fileInput = document.getElementById("screenshot-input");
  const fileNameEl = document.getElementById("file-name");
  const previewWrap = document.getElementById("preview-wrap");
  const previewImg = document.getElementById("preview-img");
  const clearFileBtn = document.getElementById("clear-file-btn");
  const smsInput = document.getElementById("sms-input");
  const checkBtn = document.getElementById("check-btn");
  const loadingStatus = document.getElementById("loading-status");

  const verdictSection = document.getElementById("verdict-section");
  const verdictIcon = document.getElementById("verdict-icon");
  const verdictLabel = document.getElementById("verdict-label");
  const verdictTitle = document.getElementById("verdict-title");
  const verdictReason = document.getElementById("verdict-reason");
  const verdictNext = document.getElementById("verdict-next");
  const nextCheckBtn = document.getElementById("next-check-btn");

  const errorSection = document.getElementById("error-section");
  const errorMessage = document.getElementById("error-message");
  const retryBtn = document.getElementById("retry-btn");

  const seeWhy = document.getElementById("see-why");
  const compareTbody = document.getElementById("compare-tbody");
  const editingBlock = document.getElementById("editing-block");
  const editingList = document.getElementById("editing-list");
  const pixelCheckBlock = document.getElementById("pixel-check-block");
  const elaImage = document.getElementById("ela-image");
  const metaLine = document.getElementById("meta-line");

  const sampleButtons = Array.from(document.querySelectorAll("[data-sample-id]"));
  const resetDemoBtn = document.getElementById("reset-demo-btn");
  const resetStatus = document.getElementById("reset-status");

  let selectedFile = null;
  let previewObjectUrl = null;
  let samplesById = {};
  let isChecking = false;

  const ICONS = {
    green:
      '<svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"></polyline></svg>',
    amber:
      '<svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"></circle><polyline points="12 7 12 12 15.5 14"></polyline></svg>',
    red:
      '<svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>',
  };

  const COLOR_LABELS = {
    green: "Verified against bank SMS",
    amber: "Wait before handover",
    red: "Stop — do not hand over",
  };

  function setBusy(busy) {
    isChecking = busy;
    checkBtn.disabled = busy;
    checkBtn.textContent = busy ? "Checking..." : "Check payment";
    loadingStatus.classList.toggle("hidden", !busy);
    resetDemoBtn.disabled = busy;
    clearFileBtn.disabled = busy;
    nextCheckBtn.disabled = busy;
    for (const btn of sampleButtons) {
      btn.disabled = busy;
    }
  }

  function clearAllForNextCheck() {
    fileInput.value = "";
    showPreview(null);
    smsInput.value = "";
    hideResults();
  }

  function showPreview(file, displayName) {
    if (previewObjectUrl) {
      URL.revokeObjectURL(previewObjectUrl);
      previewObjectUrl = null;
    }
    selectedFile = file;
    if (!file) {
      fileNameEl.textContent = "No screenshot selected";
      previewWrap.classList.add("hidden");
      previewImg.removeAttribute("src");
      return;
    }
    previewObjectUrl = URL.createObjectURL(file);
    previewImg.src = previewObjectUrl;
    fileNameEl.textContent = displayName || file.name;
    previewWrap.classList.remove("hidden");
  }

  function hideResults() {
    verdictSection.classList.add("hidden");
    errorSection.classList.add("hidden");
    seeWhy.classList.add("hidden");
    seeWhy.open = false;
  }

  function showError(msg) {
    verdictSection.classList.add("hidden");
    seeWhy.classList.add("hidden");
    errorMessage.textContent = msg;
    errorSection.classList.remove("hidden");
    scrollToEl(errorSection);
  }

  function scrollToEl(el) {
    const prefersReduced =
      window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    el.scrollIntoView({ behavior: prefersReduced ? "auto" : "smooth", block: "start" });
  }

  function addCompareRow(label, scrValue, smsValue, rowClass, monoValues) {
    const tr = document.createElement("tr");
    if (rowClass) tr.className = rowClass;

    const tdLabel = document.createElement("td");
    tdLabel.textContent = label;

    const tdScr = document.createElement("td");
    tdScr.textContent = scrValue || "Not found";
    if (monoValues) tdScr.className = "cell-mono";

    const tdSms = document.createElement("td");
    tdSms.textContent = smsValue || "Not provided";
    if (monoValues) tdSms.className = "cell-mono";

    tr.appendChild(tdLabel);
    tr.appendChild(tdScr);
    tr.appendChild(tdSms);
    compareTbody.appendChild(tr);
  }

  function renderResult(data) {
    errorSection.classList.add("hidden");
    const v = data.verdict;

    verdictSection.className = `verdict-card verdict-${v.color}`;
    verdictIcon.innerHTML = ICONS[v.color] || ICONS.amber;
    verdictLabel.textContent = COLOR_LABELS[v.color] || "Result";
    verdictTitle.textContent = v.title;
    verdictReason.textContent = v.reason;
    verdictNext.textContent = v.next_step;
    verdictSection.classList.remove("hidden");

    // Populate "See why" comparison table (collapsed by default)
    compareTbody.innerHTML = "";
    const scr = data.comparison.screenshot;
    const sms = data.comparison.sms;

    const smsMissingText = sms.provided ? "Not found" : "Not provided";
    const amountRowClass =
      sms.provided && sms.is_credit && scr.amount_formatted && sms.amount_formatted
        ? scr.amount_formatted === sms.amount_formatted
          ? "row-match"
          : "row-mismatch"
        : "";
    const utrRowClass =
      sms.provided && sms.is_credit && scr.utr && sms.utr
        ? scr.utr === sms.utr
          ? "row-match"
          : "row-mismatch"
        : "";

    addCompareRow(
      "Amount",
      scr.amount_formatted || "Not found",
      sms.amount_formatted || smsMissingText,
      amountRowClass,
      true
    );
    addCompareRow("UTR", scr.utr || "Not found", sms.utr || smsMissingText, utrRowClass, true);
    addCompareRow(
      "Status / Type",
      scr.is_payment_screen ? scr.status : "Not a payment screen",
      sms.provided ? (sms.is_credit ? "Credit (money in)" : "Not a credit") : "Not provided",
      sms.provided && !sms.is_credit ? "row-mismatch" : ""
    );
    addCompareRow("Payee", scr.payee || "Not found", "—", "");
    addCompareRow("Time", scr.date_time || "Not found", sms.date_time || smsMissingText, "");

    // Editing signs
    editingList.innerHTML = "";
    const signs = (data.forensics && data.forensics.editing_signs) || [];
    if (signs.length > 0) {
      for (const s of signs) {
        const li = document.createElement("li");
        li.textContent = s;
        editingList.appendChild(li);
      }
      editingBlock.classList.remove("hidden");
    } else {
      editingBlock.classList.add("hidden");
    }

    // ELA Pixel check heatmap
    if (data.forensics && data.forensics.ela_available && data.forensics.ela_heatmap_data_uri) {
      elaImage.src = data.forensics.ela_heatmap_data_uri;
      pixelCheckBlock.classList.remove("hidden");
    } else {
      elaImage.removeAttribute("src");
      pixelCheckBlock.classList.add("hidden");
    }

    if (data.meta) {
      const secs = (data.meta.elapsed_ms / 1000).toFixed(1);
      metaLine.textContent = `Checked live with ${data.meta.model} in ${secs}s.`;
    } else {
      metaLine.textContent = "";
    }

    seeWhy.open = false;
    seeWhy.classList.remove("hidden");
    verdictSection.focus({ preventScroll: true });
    scrollToEl(verdictSection);
  }

  async function runCheck() {
    if (isChecking) return;
    if (!selectedFile) {
      showError("Please choose a payment screenshot first, or press one of the sample buttons.");
      return;
    }

    resetStatus.textContent = "";
    errorSection.classList.add("hidden");
    setBusy(true);

    try {
      const formData = new FormData();
      formData.append("screenshot", selectedFile, selectedFile.name || "screenshot.jpg");
      formData.append("sms_text", smsInput.value || "");

      const resp = await fetch("/api/check", {
        method: "POST",
        body: formData,
      });

      const payload = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        showError(payload.detail || "Could not check this payment. Please press Try again.");
        return;
      }
      renderResult(payload);
    } catch (_err) {
      showError("Network error while checking the payment. Check your connection and press Try again.");
    } finally {
      setBusy(false);
    }
  }

  async function loadSamplesMetadata() {
    try {
      const resp = await fetch("/api/samples");
      if (!resp.ok) return;
      const items = await resp.json();
      for (const item of items) {
        samplesById[item.id] = item;
      }
    } catch (_err) {
      // Sample buttons will retry fetch on click if needed
    }
  }

  async function triggerSample(sampleId) {
    if (isChecking) return;
    resetStatus.textContent = "";

    let sample = samplesById[sampleId];
    if (!sample) {
      await loadSamplesMetadata();
      sample = samplesById[sampleId];
    }
    if (!sample) {
      showError("Could not load sample metadata. Please refresh the page.");
      return;
    }

    setBusy(true);
    try {
      const imgResp = await fetch(sample.image_url);
      if (!imgResp.ok) {
        throw new Error("Sample image unavailable");
      }
      const blob = await imgResp.blob();
      const file = new File([blob], sample.filename, { type: blob.type || "image/jpeg" });
      fileInput.value = "";
      showPreview(file, `Sample: ${sample.label} (${sample.filename})`);
      smsInput.value = sample.sms_text || "";
    } catch (_err) {
      setBusy(false);
      showError("Could not load the sample image. Please try again.");
      return;
    }

    setBusy(false);
    await runCheck();
  }

  fileInput.addEventListener("change", () => {
    const file = fileInput.files && fileInput.files[0];
    if (file) {
      showPreview(file, file.name);
      hideResults();
    }
  });

  clearFileBtn.addEventListener("click", () => {
    fileInput.value = "";
    showPreview(null);
    hideResults();
  });

  nextCheckBtn.addEventListener("click", () => {
    clearAllForNextCheck();
    scrollToEl(form);
  });

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    runCheck();
  });

  retryBtn.addEventListener("click", () => {
    runCheck();
  });

  for (const btn of sampleButtons) {
    btn.addEventListener("click", () => {
      const sampleId = btn.getAttribute("data-sample-id");
      if (sampleId) triggerSample(sampleId);
    });
  }

  resetDemoBtn.addEventListener("click", async () => {
    if (isChecking) return;
    resetDemoBtn.disabled = true;
    resetStatus.textContent = "Resetting...";
    try {
      const resp = await fetch("/api/reset-demo", { method: "POST" });
      if (!resp.ok) {
        const payload = await resp.json().catch(() => ({}));
        resetStatus.textContent = payload.detail || "Reset failed.";
      } else {
        clearAllForNextCheck();
        resetStatus.textContent = "Demo reset. Ready for a fresh run.";
      }
    } catch (_err) {
      resetStatus.textContent = "Network error while resetting demo.";
    } finally {
      resetDemoBtn.disabled = false;
    }
  });

  loadSamplesMetadata();
})();
