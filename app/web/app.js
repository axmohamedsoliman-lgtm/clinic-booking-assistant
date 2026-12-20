const state = { language: "en", history: [], busy: false };
const byId = (id) => document.getElementById(id);

function tr(en, ar) {
  return state.language === "ar" ? ar : en;
}

function applyLanguage() {
  document.documentElement.lang = state.language;
  document.documentElement.dir = state.language === "ar" ? "rtl" : "ltr";
  document.querySelectorAll("[data-en][data-ar]").forEach((node) => {
    node.innerHTML = state.language === "ar" ? node.dataset.ar : node.dataset.en;
  });
  byId("language-toggle").innerHTML = state.language === "ar"
    ? 'English <span aria-hidden="true">↗</span>'
    : 'عربي <span aria-hidden="true">↗</span>';
  byId("message-input").placeholder = tr("Ask us anything…", "اكتب سؤالك هنا…");
  byId("message-input").setAttribute("aria-label", tr("Your message", "رسالتك"));
  byId("send-button").setAttribute("aria-label", tr("Send message", "إرسال الرسالة"));
  document.querySelectorAll(".suggestion").forEach((button) => {
    button.dataset.message = state.language === "ar" ? button.dataset.messageAr : button.dataset.messageEn;
  });
  loadDoctors();
}

function appendMessage(role, text, extras = {}) {
  byId("welcome").hidden = true;
  const row = document.createElement("article");
  row.className = `message ${role}`;
  if (role === "assistant") {
    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.textContent = "✳";
    avatar.setAttribute("aria-hidden", "true");
    row.append(avatar);
  }
  const body = document.createElement("div");
  body.className = "message-body";
  const bubble = document.createElement("div");
  bubble.className = "message-bubble";
  bubble.textContent = text;
  body.append(bubble);
  row.append(body);
  byId("messages").append(row);
  if (extras.sources?.length) addSources(body, extras.sources);
  if (extras.booking_proposal) addProposal(body, extras.booking_proposal);
  row.scrollIntoView({ behavior: "smooth", block: "nearest" });
  return row;
}

function addSources(parent, sources) {
  const list = document.createElement("div");
  list.className = "sources";
  sources.forEach((source) => {
    const card = document.createElement("div");
    card.className = "source-card";
    const title = document.createElement("div");
    title.className = "source-title";
    title.textContent = `${source.filename}${source.page_number ? ` · ${tr("page", "صفحة")} ${source.page_number}` : ""}`;
    const excerpt = document.createElement("div");
    excerpt.textContent = source.content;
    card.append(title, excerpt);
    list.append(card);
  });
  parent.append(list);
}

function addProposal(parent, proposal) {
  const card = document.createElement("form");
  card.className = "proposal-card";
  const title = document.createElement("p");
  title.className = "proposal-title";
  title.textContent = tr("Please confirm this appointment", "يرجى تأكيد هذا الموعد");
  const meta = document.createElement("p");
  meta.className = "proposal-meta";
  const doctor = state.language === "ar" ? proposal.name_ar : proposal.name_en;
  const specialty = state.language === "ar" ? proposal.specialty_ar : proposal.specialty_en;
  meta.textContent = `${doctor} · ${specialty}\n${new Date(proposal.starts_at).toLocaleString(state.language === "ar" ? "ar" : "en", { dateStyle: "medium", timeStyle: "short" })}`;
  const fields = document.createElement("div");
  fields.className = "patient-fields";
  const name = document.createElement("input");
  name.required = true;
  name.minLength = 2;
  name.maxLength = 100;
  name.autocomplete = "name";
  name.placeholder = tr("Patient name", "اسم المريض");
  name.setAttribute("aria-label", name.placeholder);
  const phone = document.createElement("input");
  phone.required = true;
  phone.minLength = 6;
  phone.maxLength = 30;
  phone.autocomplete = "tel";
  phone.placeholder = tr("Phone number", "رقم الهاتف");
  phone.setAttribute("aria-label", phone.placeholder);
  fields.append(name, phone);
  const actions = document.createElement("div");
  actions.className = "proposal-actions";
  const confirm = document.createElement("button");
  confirm.className = "confirm-button";
  confirm.type = "submit";
  confirm.textContent = tr("Confirm booking", "تأكيد الحجز");
  const decline = document.createElement("button");
  decline.className = "decline-button";
  decline.type = "button";
  decline.textContent = tr("Not now", "ليس الآن");
  actions.append(confirm, decline);
  card.append(title, meta, fields, actions);
  parent.append(card);

  card.addEventListener("submit", async (event) => {
    event.preventDefault();
    confirm.disabled = true;
    confirm.textContent = tr("Confirming…", "جارٍ التأكيد…");
    try {
      const result = await api(`/api/bookings/${proposal.id}/confirm`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ patient_name: name.value.trim(), patient_phone: phone.value.trim() }),
      });
      card.replaceChildren();
      const done = document.createElement("p");
      done.className = "proposal-title";
      done.textContent = `${tr("Appointment confirmed · reference", "تم تأكيد الموعد · رقم المرجع")}: ${result.reference}`;
      card.append(done);
    } catch (error) {
      confirm.disabled = false;
      confirm.textContent = tr("Confirm booking", "تأكيد الحجز");
      showError(error.message);
    }
  });
  decline.addEventListener("click", async () => {
    try {
      await api(`/api/bookings/${proposal.id}/decline`, { method: "POST" });
      card.remove();
    } catch (error) {
      showError(error.message);
    }
  });
}

async function api(url, options = {}) {
  const response = await fetch(url, options);
  if (response.status === 204) return null;
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(result.detail || `Request failed (${response.status})`);
  return result;
}

function showError(message) {
  appendMessage("assistant", message);
}

async function sendMessage(text) {
  if (state.busy || !text.trim()) return;
  const message = text.trim();
  appendMessage("user", message);
  const pending = appendMessage("assistant", tr("Looking through clinic information…", "جارٍ البحث في معلومات العيادة…"));
  pending.querySelector(".message-bubble").classList.add("typing");
  state.busy = true;
  byId("send-button").disabled = true;
  try {
    const response = await fetch("/api/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, language: state.language, history: state.history.slice(-8) }),
    });
    if (!response.ok) {
      const result = await response.json().catch(() => ({}));
      throw new Error(result.detail || `Request failed (${response.status})`);
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let result = null;
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop();
      for (const block of blocks) {
        const eventName = block.match(/^event: (.+)$/m)?.[1];
        const data = block.match(/^data: (.+)$/m)?.[1];
        if (!data) continue;
        const payload = JSON.parse(data);
        if (eventName === "error") throw new Error(payload.message);
        if (eventName === "response") result = payload;
      }
      if (done) break;
    }
    if (!result) throw new Error(tr("The assistant returned no response.", "لم يصل رد من المساعد."));
    pending.querySelector(".message-bubble").classList.remove("typing");
    pending.querySelector(".message-bubble").textContent = result.answer;
    if (result.sources?.length) addSources(pending.querySelector(".message-body"), result.sources);
    if (result.booking_proposal) addProposal(pending.querySelector(".message-body"), result.booking_proposal);
    state.history.push({ role: "user", content: message }, { role: "assistant", content: result.answer });
  } catch (error) {
    pending.remove();
    showError(error.message);
  } finally {
    state.busy = false;
    byId("send-button").disabled = false;
    byId("message-input").focus();
  }
}

async function loadDoctors() {
  try {
    const doctors = await api("/api/doctors");
    const list = byId("doctors");
    list.replaceChildren();
    doctors.forEach((doctor) => {
      const item = document.createElement("div");
      item.className = "doctor-item";
      const avatar = document.createElement("div");
      avatar.className = "avatar";
      avatar.textContent = (state.language === "ar" ? doctor.name_ar : doctor.name_en).replace(/^Dr\.\s*/i, "").slice(0, 2);
      const info = document.createElement("div");
      const name = document.createElement("div");
      name.className = "doctor-name";
      name.textContent = state.language === "ar" ? doctor.name_ar : doctor.name_en;
      const specialty = document.createElement("div");
      specialty.className = "doctor-specialty";
      specialty.textContent = state.language === "ar" ? doctor.specialty_ar : doctor.specialty_en;
      info.append(name, specialty);
      item.append(avatar, info);
      list.append(item);
    });
  } catch (error) {
    byId("doctors").textContent = error.message;
  }
}

async function loadDocuments() {
  try {
    const docs = await api("/api/documents");
    byId("document-count").textContent = docs.length;
    const list = byId("documents");
    list.replaceChildren();
    docs.forEach((doc) => {
      const item = document.createElement("div");
      item.className = "document-item";
      const icon = document.createElement("span");
      icon.className = "file-icon";
      icon.textContent = doc.filename.split(".").pop().slice(0, 3).toUpperCase();
      const name = document.createElement("span");
      name.className = "document-name";
      name.textContent = doc.filename;
      name.title = `${doc.chunk_count} ${tr("searchable sections", "مقاطع قابلة للبحث")}`;
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "delete-document";
      remove.textContent = "×";
      remove.setAttribute("aria-label", `${tr("Remove", "إزالة")} ${doc.filename}`);
      remove.addEventListener("click", async () => {
        try {
          await api(`/api/documents/${doc.id}`, { method: "DELETE" });
          loadDocuments();
        } catch (error) {
          showError(error.message);
        }
      });
      item.append(icon, name, remove);
      list.append(item);
    });
  } catch (error) {
    byId("documents").textContent = error.message;
  }
}

async function checkHealth() {
  try {
    const health = await api("/api/health");
    const label = byId("connection-status");
    const dot = document.querySelector(".status-dot");
    if (health.ai_configured) {
      label.textContent = tr("AI assistant ready", "المساعد الذكي جاهز");
      dot.classList.add("ready");
    } else {
      label.textContent = tr("Add an AI key to enable chat", "أضف مفتاح الذكاء الاصطناعي لتفعيل المحادثة");
    }
  } catch (error) {
    byId("connection-status").textContent = error.message;
  }
}

byId("language-toggle").addEventListener("click", () => {
  state.language = state.language === "en" ? "ar" : "en";
  applyLanguage();
  loadDocuments();
  checkHealth();
});
byId("chat-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const input = byId("message-input");
  const message = input.value;
  input.value = "";
  sendMessage(message);
});
byId("message-input").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    byId("chat-form").requestSubmit();
  }
});
document.querySelectorAll(".suggestion").forEach((button) => {
  button.addEventListener("click", () => sendMessage(button.dataset.message));
});
byId("document-file").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  const form = new FormData();
  form.append("file", file);
  try {
    await api("/api/documents", { method: "POST", body: form });
    loadDocuments();
  } catch (error) {
    showError(error.message);
  } finally {
    event.target.value = "";
  }
});

applyLanguage();
loadDocuments();
checkHealth();
