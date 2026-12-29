// DesignLens Studio — Light/Dark Blueprint Theme

function initMermaid(isDark) {
  if (typeof mermaid === "undefined") return;
  mermaid.initialize({
    startOnLoad: false,
    theme: isDark ? "dark" : "base",
    themeVariables: isDark
      ? {
          primaryColor: "#1E1F26",
          primaryTextColor: "#E3E1EB",
          primaryBorderColor: "#B8C4FF",
          lineColor: "#8E909F",
          secondaryColor: "#29A195",
          tertiaryColor: "#1A1B22",
        }
      : {
          primaryColor: "#FFFFFF",
          primaryTextColor: "#1A1B22",
          primaryBorderColor: "#00288E",
          lineColor: "#444653",
          secondaryColor: "#86F2E4",
          tertiaryColor: "#F4F2FC",
          fontFamily: '"Geist", "Inter", sans-serif',
        },
    securityLevel: "strict",
    class: {
      htmlLabels: false,
    },
  });
}

const state = {
  currentDesign: null,
  activeMode: "generate",
  activeView: "diagram",
  isDark: false,
  zoom: 1,
  panX: 24,
  panY: 24,
  isDragging: false,
  dragStartX: 0,
  dragStartY: 0,
  samples: { requirements: [], code_samples: [] },
};

initMermaid(false);

const el = {
  themeToggleBtn: document.getElementById("themeToggleBtn"),
  themeIconSun: document.getElementById("themeIconSun"),
  themeIconMoon: document.getElementById("themeIconMoon"),
  projectSubtitle: document.getElementById("projectSubtitle"),
  tabGenerate: document.getElementById("tabGenerate"),
  tabText: document.getElementById("tabText"),
  tabAnalyze: document.getElementById("tabAnalyze"),
  generatePane: document.getElementById("generatePane"),
  textPane: document.getElementById("textPane"),
  analyzePane: document.getElementById("analyzePane"),
  requirementInput: document.getElementById("requirementInput"),
  includeSequenceGen: document.getElementById("includeSequenceGen"),
  generateBtn: document.getElementById("generateBtn"),
  requirementPresets: document.getElementById("requirementPresets"),
  textMermaidInput: document.getElementById("textMermaidInput"),
  loadTextTemplateBtn: document.getElementById("loadTextTemplateBtn"),
  createFromTextBtn: document.getElementById("createFromTextBtn"),
  codeInput: document.getElementById("codeInput"),
  languageSelect: document.getElementById("languageSelect"),
  analyzeBtn: document.getElementById("analyzeBtn"),
  codePresets: document.getElementById("codePresets"),
  promptForm: document.getElementById("promptForm"),
  iterateInput: document.getElementById("iterateInput"),
  iterateBtn: document.getElementById("iterateBtn"),
  iterateHint: document.getElementById("iterateHint"),
  versionList: document.getElementById("versionList"),
  versionCountLabel: document.getElementById("versionCountLabel"),
  engineBadge: document.getElementById("engineBadge"),
  versionBadge: document.getElementById("versionBadge"),
  statusBadge: document.getElementById("statusBadge"),
  confidenceBadge: document.getElementById("confidenceBadge"),
  humanReviewBadge: document.getElementById("humanReviewBadge"),
  finalizeBtn: document.getElementById("finalizeBtn"),
  openExportBtn: document.getElementById("openExportBtn"),
  summaryText: document.getElementById("summaryText"),
  diagramViewport: document.getElementById("diagramViewport"),
  diagramStage: document.getElementById("diagramStage"),
  emptyState: document.getElementById("emptyState"),
  sequenceStage: document.getElementById("sequenceStage"),
  sequenceEmpty: document.getElementById("sequenceEmpty"),
  patternsContainer: document.getElementById("patternsContainer"),
  solidContainer: document.getElementById("solidContainer"),
  autoFixSolidBtn: document.getElementById("autoFixSolidBtn"),
  entitiesContainer: document.getElementById("entitiesContainer"),
  relationshipsContainer: document.getElementById("relationshipsContainer"),
  mermaidEditorInput: document.getElementById("mermaidEditorInput"),
  editorValidationStatus: document.getElementById("editorValidationStatus"),
  validateMermaidBtn: document.getElementById("validateMermaidBtn"),
  applyMermaidEditBtn: document.getElementById("applyMermaidEditBtn"),
  editorErrorsBox: document.getElementById("editorErrorsBox"),
  zoomControls: document.getElementById("zoomControls"),
  zoomLabel: document.getElementById("zoomLabel"),
  zoomInBtn: document.getElementById("zoomInBtn"),
  zoomOutBtn: document.getElementById("zoomOutBtn"),
  zoomResetBtn: document.getElementById("zoomResetBtn"),
  exportModal: document.getElementById("exportModal"),
  closeExportBtn: document.getElementById("closeExportBtn"),
  cancelExportBtn: document.getElementById("cancelExportBtn"),
  copyMermaidBtn: document.getElementById("copyMermaidBtn"),
  exportPanelImages: document.getElementById("exportPanelImages"),
  exportPanelSyntax: document.getElementById("exportPanelSyntax"),
  exportPanelJson: document.getElementById("exportPanelJson"),
  exportMermaidPreview: document.getElementById("exportMermaidPreview"),
  exportJsonPreview: document.getElementById("exportJsonPreview"),
  svgFilenameLabel: document.getElementById("svgFilenameLabel"),
  pngFilenameLabel: document.getElementById("pngFilenameLabel"),
  downloadSvgBtn: document.getElementById("downloadSvgBtn"),
  downloadPngBtn: document.getElementById("downloadPngBtn"),
  downloadMmdBtn: document.getElementById("downloadMmdBtn"),
  downloadMdBtn: document.getElementById("downloadMdBtn"),
  downloadJsonBtn: document.getElementById("downloadJsonBtn"),
  toast: document.getElementById("toast"),
};

function showToast(msg) {
  el.toast.textContent = msg;
  el.toast.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.toast.classList.add("hidden"), 2800);
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

async function apiFetch(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    let errMsg = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      errMsg = body.detail || errMsg;
    } catch (_) {}
    throw new Error(errMsg);
  }
  return res.json();
}

// Theme Toggle
el.themeToggleBtn.addEventListener("click", async () => {
  state.isDark = !state.isDark;
  document.documentElement.classList.toggle("dark", state.isDark);
  el.themeIconSun.classList.toggle("hidden", !state.isDark);
  el.themeIconMoon.classList.toggle("hidden", state.isDark);
  initMermaid(state.isDark);
  if (state.currentDesign) {
    await renderDiagramsOnly(state.currentDesign);
  }
});

// Input Mode Switching
function setMode(mode) {
  state.activeMode = mode;
  el.tabGenerate.classList.toggle("active", mode === "generate");
  el.tabText.classList.toggle("active", mode === "text");
  el.tabAnalyze.classList.toggle("active", mode === "analyze");
  el.generatePane.classList.toggle("hidden", mode !== "generate");
  el.textPane.classList.toggle("hidden", mode !== "text");
  el.analyzePane.classList.toggle("hidden", mode !== "analyze");
}

el.tabGenerate.addEventListener("click", () => setMode("generate"));
el.tabText.addEventListener("click", () => setMode("text"));
el.tabAnalyze.addEventListener("click", () => setMode("analyze"));

// Right View Switching
function setView(view) {
  state.activeView = view;
  document.querySelectorAll(".diagram-tab").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === view);
  });
  const map = {
    diagram: document.getElementById("viewDiagram"),
    sequence: document.getElementById("viewSequence"),
    review: document.getElementById("viewReview"),
    entities: document.getElementById("viewEntities"),
    editor: document.getElementById("viewEditor"),
  };
  Object.entries(map).forEach(([k, pane]) => {
    pane.classList.toggle("hidden", k !== view);
    pane.classList.toggle("active", k === view);
  });
  el.zoomControls.classList.toggle("hidden", view !== "diagram");
}

document.querySelectorAll(".diagram-tab").forEach((btn) => {
  btn.addEventListener("click", () => setView(btn.dataset.view));
});

// Pan & Zoom
function applyTransform() {
  el.diagramStage.style.transform = `translate(${state.panX}px, ${state.panY}px) scale(${state.zoom})`;
  el.zoomLabel.textContent = `${Math.round(state.zoom * 100)}%`;
}

el.zoomInBtn.addEventListener("click", () => {
  state.zoom = Math.min(2.5, +(state.zoom + 0.15).toFixed(2));
  applyTransform();
});
el.zoomOutBtn.addEventListener("click", () => {
  state.zoom = Math.max(0.35, +(state.zoom - 0.15).toFixed(2));
  applyTransform();
});
el.zoomResetBtn.addEventListener("click", () => {
  state.zoom = 1;
  state.panX = 24;
  state.panY = 24;
  applyTransform();
});

el.diagramViewport.addEventListener("mousedown", (e) => {
  state.isDragging = true;
  state.dragStartX = e.clientX - state.panX;
  state.dragStartY = e.clientY - state.panY;
});
window.addEventListener("mousemove", (e) => {
  if (!state.isDragging) return;
  state.panX = e.clientX - state.dragStartX;
  state.panY = e.clientY - state.dragStartY;
  applyTransform();
});
window.addEventListener("mouseup", () => {
  state.isDragging = false;
});
el.diagramViewport.addEventListener(
  "wheel",
  (e) => {
    if (!state.currentDesign) return;
    e.preventDefault();
    const delta = e.deltaY < 0 ? 0.08 : -0.08;
    state.zoom = Math.min(2.5, Math.max(0.35, +(state.zoom + delta).toFixed(2)));
    applyTransform();
  },
  { passive: false }
);

async function renderDiagramsOnly(design) {
  try {
    const uid = `mmd_${Date.now()}`;
    const { svg } = await mermaid.render(uid, design.mermaid);
    el.diagramStage.innerHTML = svg;
    applyTransform();
  } catch (err) {
    el.diagramStage.innerHTML = `<pre class="editor-errors">Mermaid render error: ${escapeHtml(err.message)}\n\n${escapeHtml(design.mermaid)}</pre>`;
  }

  if (design.sequence_mermaid) {
    el.sequenceEmpty.classList.add("hidden");
    try {
      const uidSeq = `mmd_seq_${Date.now()}`;
      const { svg } = await mermaid.render(uidSeq, design.sequence_mermaid);
      el.sequenceStage.innerHTML = svg;
      el.sequenceStage.style.transform = "translate(24px, 24px)";
    } catch (err) {
      el.sequenceStage.innerHTML = `<pre class="editor-errors">${escapeHtml(err.message)}</pre>`;
    }
  } else {
    el.sequenceEmpty.classList.remove("hidden");
    el.sequenceStage.innerHTML = "";
  }
}

// Render Full Design State
async function renderDesign(design) {
  state.currentDesign = design;
  el.emptyState.classList.add("hidden");
  el.projectSubtitle.textContent = design.title;

  el.versionBadge.textContent = `v${design.version} · ${design.status === "finalized" ? "Final" : "Active"}`;
  el.statusBadge.textContent = design.status === "finalized" ? "Finalized" : "Draft";
  el.statusBadge.className = `pill ${design.status === "finalized" ? "pill-teal" : "pill-primary"}`;

  el.confidenceBadge.textContent = `${Math.round(design.confidence * 100)}% confidence`;
  el.confidenceBadge.classList.remove("hidden");
  el.humanReviewBadge.classList.toggle("hidden", !design.needs_human_review);

  el.finalizeBtn.disabled = false;
  if (design.status === "finalized") {
    el.finalizeBtn.textContent = "Reopen Draft";
    el.finalizeBtn.classList.add("btn-secondary-solid");
  } else {
    el.finalizeBtn.textContent = "Finalize Design";
    el.finalizeBtn.classList.remove("btn-secondary-solid");
  }
  el.openExportBtn.disabled = false;

  // Enable composer
  el.iterateInput.disabled = false;
  el.iterateBtn.disabled = false;
  el.applyMermaidEditBtn.textContent = "Save as New Version";
  el.iterateHint.textContent = `Iterating on v${design.version}`;
  document.querySelectorAll(".quick-chips .chip-btn").forEach((b) => (b.disabled = false));

  // Footer summary
  const reviewWarn =
    design.needs_human_review && design.review_reasons?.length
      ? ` · Review: ${design.review_reasons.join(" ")}`
      : "";
  el.summaryText.textContent = `${design.title} — ${design.summary}${reviewWarn}`;

  state.zoom = 1;
  state.panX = 24;
  state.panY = 24;
  await renderDiagramsOnly(design);

  // Patterns
  if (design.patterns?.length) {
    el.patternsContainer.innerHTML = design.patterns
      .map(
        (p) => `
      <div class="info-item">
        <div class="info-item-header">
          <span>${escapeHtml(p.name)}</span>
          <span class="pill pill-teal">${escapeHtml(p.category)} · ${Math.round(p.score * 100)}%</span>
        </div>
        <div class="info-item-body">${escapeHtml(p.reason)}</div>
        ${p.participants?.length ? `<div class="info-item-fix mono-code">Participants: ${escapeHtml(p.participants.join(", "))}</div>` : ""}
      </div>`
      )
      .join("");
  } else {
    el.patternsContainer.innerHTML = `<p class="version-card-desc">No specific GoF patterns required or detected.</p>`;
  }

  // SOLID Findings
  el.autoFixSolidBtn.classList.toggle("hidden", !(design.solid_findings?.length));
  if (design.solid_findings?.length) {
    el.solidContainer.innerHTML = design.solid_findings
      .map(
        (s) => `
      <div class="info-item">
        <div class="info-item-header">
          <span>${escapeHtml(s.principle)} — ${escapeHtml(s.target)}</span>
          <span class="pill ${s.severity === "high" ? "pill-danger" : "pill-warning"}">${escapeHtml(s.severity.toUpperCase())}</span>
        </div>
        <div class="info-item-body">${escapeHtml(s.issue)}</div>
        <div class="info-item-fix">Fix: ${escapeHtml(s.fix)}</div>
      </div>`
      )
      .join("");
  } else {
    el.solidContainer.innerHTML = `<div class="info-item"><div class="info-item-body">No major SOLID or coupling violations flagged.</div></div>`;
  }

  // Entities & Relations
  el.entitiesContainer.innerHTML = (design.entities || [])
    .map(
      (e) => `
    <div class="info-item">
      <div class="info-item-header">
        <span>${escapeHtml(e.name)}</span>
        <span class="pill pill-neutral">${escapeHtml(e.kind)}</span>
      </div>
      <div class="info-item-body">
        ${e.description ? `<div>${escapeHtml(e.description)}</div>` : ""}
        ${e.fields?.length ? `<div class="mono-code" style="margin-top:4px;">Fields: ${escapeHtml(e.fields.map((f) => `${f.visibility}${f.type_hint} ${f.name}`).join(", "))}</div>` : ""}
        ${e.methods?.length ? `<div class="mono-code" style="margin-top:2px;">Methods: ${escapeHtml(e.methods.map((m) => `${m.visibility}${m.name}(${(m.params || []).join(", ")}) -> ${m.return_type}`).join(", "))}</div>` : ""}
      </div>
    </div>`
    )
    .join("");

  el.relationshipsContainer.innerHTML = (design.relationships || []).length
    ? design.relationships
        .map(
          (r) => `
      <div class="info-item">
        <div class="info-item-header">
          <span>${escapeHtml(r.source)} → ${escapeHtml(r.target)}</span>
          <span class="pill pill-neutral">${escapeHtml(r.rel_type)}</span>
        </div>
        <div class="info-item-body mono-code">
          ${r.label ? `label: ${escapeHtml(r.label)}` : ""}
          ${r.source_cardinality || r.target_cardinality ? ` · ${escapeHtml(r.source_cardinality || "*")} : ${escapeHtml(r.target_cardinality || "*")}` : ""}
        </div>
      </div>`
        )
        .join("")
    : `<p class="version-card-desc">No relationships mapped.</p>`;

  // Live Mermaid Editor
  el.mermaidEditorInput.value = design.mermaid;
  el.editorValidationStatus.textContent = design.diagram_valid ? "Syntax valid" : "Syntax invalid";
  el.editorValidationStatus.className = `pill ${design.diagram_valid ? "pill-teal" : "pill-danger"}`;
  el.editorErrorsBox.classList.add("hidden");

  // Iteration History Cards
  const versions = design.versions || [];
  el.versionCountLabel.textContent = `${versions.length} version${versions.length === 1 ? "" : "s"}`;
  el.versionList.innerHTML = [...versions]
    .reverse()
    .map(
      (v) => `
    <article class="version-card ${v.version === design.version ? "active" : ""}" data-version="${v.version}">
      <div class="version-card-top">
        <span class="version-card-title">Iteration v${v.version}</span>
        ${v.version === design.version ? `<span class="pill pill-teal">Current</span>` : `<span class="version-card-meta">${Math.round(v.confidence * 100)}%</span>`}
      </div>
      <div class="version-card-meta">${v.entity_count} classes · ${v.diagram_valid ? "valid" : "invalid"}</div>
      <p class="version-card-desc">${escapeHtml(v.instruction)}</p>
    </article>`
    )
    .join("");

  el.versionList.querySelectorAll(".version-card").forEach((item) => {
    item.addEventListener("click", async () => {
      const ver = Number(item.dataset.version);
      try {
        const data = await apiFetch(`/api/sessions/${design.session_id}?version=${ver}`);
        await renderDesign(data);
        showToast(`Loaded v${ver}`);
      } catch (err) {
        showToast(err.message);
      }
    });
  });

  // Update Export Modal filenames & previews
  const base = getFileBase();
  el.svgFilenameLabel.textContent = `${base}.svg`;
  el.pngFilenameLabel.textContent = `${base}.png`;
  el.exportMermaidPreview.textContent = design.mermaid;
  el.exportJsonPreview.textContent = JSON.stringify(design, null, 2);
}

// Create via AI Prompt
el.generateBtn.addEventListener("click", async () => {
  const requirement = el.requirementInput.value.trim();
  if (requirement.length < 3) {
    showToast("Please enter a system requirement first.");
    return;
  }
  el.generateBtn.disabled = true;
  el.generateBtn.textContent = "Generating...";
  try {
    const data = await apiFetch("/api/generate", {
      method: "POST",
      body: JSON.stringify({
        requirement,
        include_sequence: el.includeSequenceGen.checked,
      }),
    });
    await renderDesign(data);
    setView("diagram");
    showToast(`Generated v${data.version}`);
  } catch (err) {
    showToast(`Error: ${err.message}`);
  } finally {
    el.generateBtn.disabled = false;
    el.generateBtn.textContent = "Generate LLD";
  }
});

// Create via Mermaid Text
const STARTER_MERMAID = `classDiagram
    class PaymentStrategy {
        <<interface>>
        +pay(float amount)* bool
    }
    class CardPayment {
        +pay(float amount) bool
    }
    class OrderService {
        -PaymentStrategy payment
        +checkout(float total) bool
    }
    PaymentStrategy <|.. CardPayment
    OrderService "1" o-- "1" PaymentStrategy : uses`;

el.loadTextTemplateBtn.addEventListener("click", () => {
  el.textMermaidInput.value = STARTER_MERMAID;
});

async function createDesignFromText(mermaidText) {
  el.createFromTextBtn.disabled = true;
  el.createFromTextBtn.textContent = "Visualizing...";
  try {
    const data = await apiFetch("/api/from-text", {
      method: "POST",
      body: JSON.stringify({
        mermaid: mermaidText,
        title: "Custom Text LLD",
        include_sequence: el.includeSequenceGen.checked,
      }),
    });
    await renderDesign(data);
    setView("diagram");
    showToast(`Created v${data.version} from Mermaid text`);
  } catch (err) {
    showToast(`Error: ${err.message}`);
  } finally {
    el.createFromTextBtn.disabled = false;
    el.createFromTextBtn.textContent = "Visualize Text Diagram";
  }
}

el.createFromTextBtn.addEventListener("click", () => {
  const mmd = el.textMermaidInput.value.trim();
  if (mmd.length < 5) {
    showToast("Enter Mermaid classDiagram text or click Load Starter.");
    return;
  }
  createDesignFromText(mmd);
});

// Create via Code AST
el.analyzeBtn.addEventListener("click", async () => {
  const code = el.codeInput.value.trim();
  if (code.length < 5) {
    showToast("Please paste Python or Java code first.");
    return;
  }
  el.analyzeBtn.disabled = true;
  el.analyzeBtn.textContent = "Analyzing AST...";
  try {
    const data = await apiFetch("/api/analyze", {
      method: "POST",
      body: JSON.stringify({
        code,
        language: el.languageSelect.value,
      }),
    });
    await renderDesign(data);
    setView("diagram");
    showToast(`Analyzed ${data.language} code (v${data.version})`);
  } catch (err) {
    showToast(`Parse error: ${err.message}`);
  } finally {
    el.analyzeBtn.disabled = false;
    el.analyzeBtn.textContent = "Analyze Code Structure";
  }
});

function buildFallbackSnapshot(d) {
  if (!d) return null;
  return {
    title: d.title || "Low-Level Design",
    mode: d.mode || "generate",
    requirement_or_source: d.requirement_or_source || "",
    language: d.language || null,
    version: d.version || 1,
    entities: d.entities || [],
    relationships: d.relationships || [],
    patterns: d.patterns || [],
    solid_findings: d.solid_findings || [],
    mermaid: d.mermaid || "",
    sequence_mermaid: d.sequence_mermaid || "",
    confidence: d.confidence ?? 0.8,
    needs_human_review: Boolean(d.needs_human_review),
    diagram_valid: Boolean(d.diagram_valid),
    summary: d.summary || "",
  };
}

// Iterate
async function runIteration(instruction, applySolidFixes = false, mermaidOverride = null) {
  if (!state.currentDesign) return;
  el.iterateBtn.disabled = true;
  el.iterateBtn.textContent = "Iterating...";
  try {
    const data = await apiFetch("/api/iterate", {
      method: "POST",
      body: JSON.stringify({
        session_id: state.currentDesign.session_id,
        instruction,
        apply_solid_fixes: applySolidFixes,
        mermaid_override: mermaidOverride,
        include_sequence: el.includeSequenceGen.checked,
        fallback_snapshot: buildFallbackSnapshot(state.currentDesign),
      }),
    });
    await renderDesign(data);
    el.iterateInput.value = "";
    showToast(`Created v${data.version}`);
  } catch (err) {
    showToast(`Iteration error: ${err.message}`);
  } finally {
    el.iterateBtn.disabled = false;
    el.iterateBtn.textContent = "Iterate LLD";
  }
}

el.promptForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const inst = el.iterateInput.value.trim();
  if (inst.length < 2) {
    showToast("Enter an iteration instruction.");
    return;
  }
  runIteration(inst, false, null);
});

document.querySelectorAll(".quick-chips .chip-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const inst = btn.dataset.instruction;
    const applySolid = btn.dataset.applySolid === "true";
    runIteration(inst, applySolid, null);
  });
});

el.autoFixSolidBtn.addEventListener("click", () => {
  runIteration("Auto-fix detected SOLID violations", true, null);
});

// Live Mermaid Editor
el.validateMermaidBtn.addEventListener("click", async () => {
  const mmd = el.mermaidEditorInput.value;
  try {
    const res = await apiFetch("/api/validate", {
      method: "POST",
      body: JSON.stringify({ mermaid: mmd }),
    });
    if (res.valid) {
      el.editorValidationStatus.textContent = "Syntax valid";
      el.editorValidationStatus.className = "pill pill-teal";
      el.editorErrorsBox.classList.add("hidden");
    } else {
      el.editorValidationStatus.textContent = "Syntax invalid";
      el.editorValidationStatus.className = "pill pill-danger";
      el.editorErrorsBox.textContent = res.errors.join("\n");
      el.editorErrorsBox.classList.remove("hidden");
    }
  } catch (err) {
    showToast(err.message);
  }
});

el.applyMermaidEditBtn.addEventListener("click", async () => {
  const mmd = el.mermaidEditorInput.value.trim();
  if (!mmd) {
    showToast("Enter Mermaid classDiagram text first.");
    return;
  }
  if (!state.currentDesign) {
    await createDesignFromText(mmd);
  } else {
    await runIteration("Manual Mermaid diagram edit", false, mmd);
  }
  setView("diagram");
});

// Finalize Toggle
el.finalizeBtn.addEventListener("click", async () => {
  if (!state.currentDesign) return;
  const nextFinalized = state.currentDesign.status !== "finalized";
  try {
    const data = await apiFetch("/api/finalize", {
      method: "POST",
      body: JSON.stringify({
        session_id: state.currentDesign.session_id,
        finalized: nextFinalized,
        fallback_snapshot: buildFallbackSnapshot(state.currentDesign),
      }),
    });
    await renderDesign(data);
    showToast(nextFinalized ? "Design finalized and ready to export!" : "Design reopened as draft.");
  } catch (err) {
    showToast(err.message);
  }
});

// Export Modal
el.openExportBtn.addEventListener("click", () => {
  if (!state.currentDesign) return;
  el.exportModal.showModal();
});
el.closeExportBtn.addEventListener("click", () => el.exportModal.close());
el.cancelExportBtn.addEventListener("click", () => el.exportModal.close());

document.querySelectorAll(".export-tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".export-tab").forEach((t) => t.classList.remove("active"));
    tab.classList.add("active");
    const target = tab.dataset.exportTab;
    el.exportPanelImages.classList.toggle("hidden", target !== "images");
    el.exportPanelSyntax.classList.toggle("hidden", target !== "syntax");
    el.exportPanelJson.classList.toggle("hidden", target !== "json");
  });
});

function getFileBase() {
  if (!state.currentDesign) return "designlens";
  const slug = state.currentDesign.title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
  return `${slug || "design"}-v${state.currentDesign.version}`;
}

function triggerDownloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

el.downloadSvgBtn.addEventListener("click", () => {
  const svgEl = el.diagramStage.querySelector("svg");
  if (!svgEl) return showToast("No rendered SVG found.");
  const clone = svgEl.cloneNode(true);
  clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  const xml = new XMLSerializer().serializeToString(clone);
  triggerDownloadBlob(new Blob([xml], { type: "image/svg+xml;charset=utf-8" }), `${getFileBase()}.svg`);
  showToast(`Downloaded ${getFileBase()}.svg`);
});

el.downloadPngBtn.addEventListener("click", () => {
  const svgEl = el.diagramStage.querySelector("svg");
  if (!svgEl) return showToast("No rendered diagram found.");
  const clone = svgEl.cloneNode(true);
  clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  const rect = svgEl.getBoundingClientRect();
  const bbox = svgEl.viewBox?.baseVal;
  const width = Math.max(800, Math.ceil((bbox && bbox.width) || rect.width || 1200));
  const height = Math.max(500, Math.ceil((bbox && bbox.height) || rect.height || 800));
  clone.setAttribute("width", String(width));
  clone.setAttribute("height", String(height));

  const xml = new XMLSerializer().serializeToString(clone);
  const svgDataUrl = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(xml);
  const img = new Image();
  img.onload = () => {
    const scale = 2;
    const canvas = document.createElement("canvas");
    canvas.width = width * scale;
    canvas.height = height * scale;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = state.isDark ? "#12131A" : "#FBF8FF";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.scale(scale, scale);
    ctx.drawImage(img, 0, 0, width, height);
    canvas.toBlob((blob) => {
      if (blob) {
        triggerDownloadBlob(blob, `${getFileBase()}.png`);
        showToast(`Downloaded ${getFileBase()}.png`);
      }
    }, "image/png");
  };
  img.onerror = () => showToast("PNG conversion failed; try SVG export.");
  img.src = svgDataUrl;
});

function buildLocalMarkdownExport(d) {
  const lines = [
    `# ${d.title} (v${d.version})`,
    "",
    `- **Mode:** \`${d.mode}\``,
    `- **Status:** \`${d.status}\``,
    `- **Confidence:** \`${Number(d.confidence || 0).toFixed(2)}\``,
    "",
    "## Summary",
    d.summary || "N/A",
    "",
    "## Class Diagram",
    "```mermaid",
    d.mermaid || "",
    "```",
    "",
  ];
  if (d.sequence_mermaid) {
    lines.push("## Sequence Diagram", "```mermaid", d.sequence_mermaid, "```", "");
  }
  lines.push("## Design Patterns");
  (d.patterns || []).forEach((p) => lines.push(`- **${p.name}**: ${p.reason}`));
  lines.push("", "## SOLID Review");
  (d.solid_findings || []).forEach((s) =>
    lines.push(`- **[${String(s.severity).toUpperCase()}] ${s.principle}** (\`${s.target}\`): ${s.issue} — *Fix:* ${s.fix}`)
  );
  return lines.join("\n");
}

async function downloadApiFormat(fmt) {
  if (!state.currentDesign) return;
  const d = state.currentDesign;
  const url = `/api/export/${d.session_id}?format=${fmt}&version=${d.version}`;
  try {
    const res = await fetch(url);
    if (res.ok) {
      const blob = await res.blob();
      triggerDownloadBlob(blob, `${getFileBase()}.${fmt}`);
      showToast(`Downloaded ${getFileBase()}.${fmt}`);
      return;
    }
  } catch (_) {}

  // Stateless serverless fallback if instance rotated
  if (fmt === "mmd") {
    triggerDownloadBlob(new Blob([d.mermaid || ""], { type: "text/plain;charset=utf-8" }), `${getFileBase()}.mmd`);
  } else if (fmt === "json") {
    triggerDownloadBlob(new Blob([JSON.stringify(d, null, 2)], { type: "application/json" }), `${getFileBase()}.json`);
  } else {
    triggerDownloadBlob(new Blob([buildLocalMarkdownExport(d)], { type: "text/markdown;charset=utf-8" }), `${getFileBase()}.md`);
  }
  showToast(`Downloaded ${getFileBase()}.${fmt}`);
}

el.downloadMmdBtn.addEventListener("click", () => downloadApiFormat("mmd"));
el.downloadMdBtn.addEventListener("click", () => downloadApiFormat("md"));
el.downloadJsonBtn.addEventListener("click", () => downloadApiFormat("json"));

el.copyMermaidBtn.addEventListener("click", async () => {
  if (!state.currentDesign) return;
  try {
    await navigator.clipboard.writeText(state.currentDesign.mermaid);
    showToast("Mermaid source copied to clipboard.");
  } catch (_) {
    showToast("Clipboard unavailable; use Mermaid Source (.mmd) download.");
  }
});

// Bootstrapping
async function loadHealth() {
  try {
    const h = await apiFetch("/api/health");
    el.engineBadge.textContent = h.live_llm ? "Engine: Gemini AI" : "Engine: Local";
    el.engineBadge.className = `pill ${h.live_llm ? "pill-teal" : "pill-neutral"}`;
  } catch (_) {}
}

async function loadSamples() {
  try {
    const data = await apiFetch("/api/samples");
    state.samples = data;
    el.requirementPresets.innerHTML = (data.requirements || [])
      .map((r) => `<button class="chip-btn" data-req-id="${escapeHtml(r.id)}" type="button">${escapeHtml(r.title)}</button>`)
      .join("");
    el.requirementPresets.querySelectorAll(".chip-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const match = data.requirements.find((r) => r.id === btn.dataset.reqId);
        if (match) el.requirementInput.value = match.requirement;
      });
    });

    el.codePresets.innerHTML = (data.code_samples || [])
      .map((c) => `<button class="chip-btn" data-code-id="${escapeHtml(c.id)}" type="button">${escapeHtml(c.title)}</button>`)
      .join("");
    el.codePresets.querySelectorAll(".chip-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const match = data.code_samples.find((c) => c.id === btn.dataset.codeId);
        if (match) {
          el.codeInput.value = match.code;
          el.languageSelect.value = match.language;
        }
      });
    });
  } catch (_) {}
}

loadHealth();
loadSamples();
