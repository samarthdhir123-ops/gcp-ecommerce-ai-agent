const statusBadge = document.getElementById("status-badge");
const statusText = document.getElementById("status-text");
const ordersList = document.getElementById("orders-list");
const actionsList = document.getElementById("actions-list");
const actionsCount = document.getElementById("actions-count");
const messagesEl = document.getElementById("messages");
const chatForm = document.getElementById("chat-form");
const msgInput = document.getElementById("msg-input");
const sendBtn = document.getElementById("send-btn");
const resetBtn = document.getElementById("reset-btn");
const clearBtn = document.getElementById("clear-btn");
const toastEl = document.getElementById("toast");

let history = [];

function toast(msg) {
  toastEl.textContent = msg;
  toastEl.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (toastEl.hidden = true), 2800);
}

function statusClass(status) {
  if (status === "Delivered") return "st-delivered";
  if (status === "Exchange Requested") return "st-exchange";
  return "st-transit";
}

function renderState(state) {
  ordersList.innerHTML = "";
  (state.orders || []).forEach((o) => {
    const card = document.createElement("div");
    card.className = "order-card";
    const nonRet = o.returnable ? "" : `<div class="st-nonret">⚠ Non-returnable (custom)</div>`;
    card.innerHTML = `
      <div class="order-top">
        <span>#${o.order_id} · ${o.size}</span>
        <span class="status-tag ${statusClass(o.status)}">${o.status}</span>
      </div>
      <div class="order-item">${o.item_name}</div>
      <div class="order-item">INR ${o.amount_inr} · ${o.payment_mode} · ${o.courier}</div>
      ${nonRet}
    `;
    ordersList.appendChild(card);
  });

  const exchanges = state.exchanges || [];
  const tickets = state.tickets || [];
  const total = exchanges.length + tickets.length;
  actionsCount.textContent = String(total);

  if (!total) {
    actionsList.innerHTML = `<p class="muted-sm">Ask the agent to exchange an order or create a ticket.</p>`;
    return;
  }

  actionsList.innerHTML = "";
  exchanges.forEach((ex) => {
    const el = document.createElement("div");
    el.className = "action-card";
    el.innerHTML = `<strong>${ex.exchange_id}</strong> · Order #${ex.order_id}<br/>${ex.old_size} → ${ex.new_size} (${ex.pickup_status})`;
    actionsList.appendChild(el);
  });
  tickets.forEach((t) => {
    const el = document.createElement("div");
    el.className = "action-card ticket";
    el.innerHTML = `<strong>${t.ticket_id}</strong> · #${t.order_id || "General"} (${t.priority})<br/>${t.issue_summary}`;
    actionsList.appendChild(el);
  });
}

function appendMessage(role, content, trace = [], mode = null) {
  const welcome = messagesEl.querySelector(".welcome");
  if (welcome) welcome.remove();

  const el = document.createElement("div");
  el.className = `msg msg-${role}`;
  el.textContent = content;

  if (trace && trace.length) {
    const box = document.createElement("div");
    box.className = "trace-box";
    trace.forEach((t) => {
      const item = document.createElement("div");
      item.className = "trace-item";
      item.innerHTML = `<div class="trace-title">⚙ Tool Call: ${t.tool}(${JSON.stringify(t.args)})</div><div>→ ${JSON.stringify(t.result)}</div>`;
      box.appendChild(item);
    });
    el.appendChild(box);
  }

  if (mode) {
    const meta = document.createElement("div");
    meta.className = "msg-meta";
    meta.textContent = mode === "gemini" ? "Gemini Function Calling" : "Local Tool-Calling Agent (Zero API Key)";
    el.appendChild(meta);
  }

  messagesEl.appendChild(el);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return el;
}

async function fetchHealthAndState() {
  const [hRes, sRes] = await Promise.all([fetch("/health"), fetch("/api/state")]);
  const h = await hRes.json();
  const s = await sRes.json();
  if (h.gemini_configured) {
    statusBadge.className = "badge badge-live";
    statusText.textContent = `Live Gemini: ${h.model}`;
  } else {
    statusBadge.className = "badge badge-local";
    statusText.textContent = "Local Agent Mode (Zero Cost)";
  }
  renderState(s);
}

async function send(text) {
  appendMessage("user", text);
  const thinking = appendMessage("assistant", "Running tools...");
  sendBtn.disabled = true;

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text, history: history.slice(-6) }),
    });
    const data = await res.json();
    thinking.remove();

    appendMessage("assistant", data.reply, data.tool_trace || [], data.mode);
    history.push({ role: "user", content: text });
    history.push({ role: "assistant", content: data.reply });
    if (data.state) renderState(data.state);
  } catch (err) {
    thinking.remove();
    appendMessage("assistant", `Error: ${err.message}`);
  } finally {
    sendBtn.disabled = false;
    msgInput.focus();
  }
}

chatForm.onsubmit = (e) => {
  e.preventDefault();
  const q = msgInput.value.trim();
  if (!q) return;
  msgInput.value = "";
  send(q);
};

resetBtn.onclick = async () => {
  const res = await fetch("/api/reset", { method: "POST" });
  const data = await res.json();
  renderState(data);
  toast("Demo SQLite DB reset!");
};

clearBtn.onclick = () => {
  history = [];
  messagesEl.innerHTML = "";
  toast("Chat cleared");
};

document.querySelectorAll(".chip").forEach((c) => {
  c.onclick = () => send(c.dataset.q);
});

fetchHealthAndState();
