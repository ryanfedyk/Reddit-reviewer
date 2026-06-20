"use strict";

const listEl = document.getElementById("list");
const tplEl = document.getElementById("card-tpl");
let currentStatus = "pending";

const TYPE_LABELS = {
  comment_reply: "reply",
  submission_reply: "post reply",
  mention: "mention",
  keyword: "keyword",
};

// Set by setupAuth() when Firebase auth is enabled; returns a fresh ID token.
let getIdToken = async () => null;

async function api(method, url, body) {
  const headers = { "Content-Type": "application/json" };
  const token = await getIdToken();
  if (token) headers["Authorization"] = "Bearer " + token;
  const opts = { method, headers };
  if (body !== undefined) opts.body = JSON.stringify(body);
  const res = await fetch(url, opts);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail || detail;
    } catch (_) {}
    throw new Error(detail);
  }
  return res.status === 204 ? null : res.json();
}

function toast(msg, isError) {
  const el = document.createElement("div");
  el.className = "toast" + (isError ? " error" : "");
  el.textContent = msg;
  document.body.appendChild(el);
  requestAnimationFrame(() => el.classList.add("show"));
  setTimeout(() => {
    el.classList.remove("show");
    setTimeout(() => el.remove(), 300);
  }, isError ? 5000 : 2500);
}

function timeAgo(utc) {
  if (!utc) return "";
  const secs = Date.now() / 1000 - utc;
  if (secs < 3600) return Math.round(secs / 60) + "m ago";
  if (secs < 86400) return Math.round(secs / 3600) + "h ago";
  return Math.round(secs / 86400) + "d ago";
}

function renderCard(item) {
  const node = tplEl.content.cloneNode(true);
  const card = node.querySelector(".card");
  card.dataset.id = item.id;

  node.querySelector(".type-badge").textContent = TYPE_LABELS[item.type] || item.type;
  const link = node.querySelector(".permalink");
  link.href = item.permalink || "#";
  node.querySelector(".when").textContent = timeAgo(item.created_utc);
  node.querySelector(".context").textContent = item.context || "";
  node.querySelector(".their-comment").textContent =
    "u/" + (item.author || "?") + ": " + (item.body || "");

  const draft = node.querySelector(".draft");
  draft.value = item.draft || "";

  const errEl = node.querySelector(".error");
  if (item.error) errEl.textContent = "Draft error: " + item.error;

  const postBtn = node.querySelector(".post");
  const saveBtn = node.querySelector(".save");
  const regenBtn = node.querySelector(".regen");
  const dismissBtn = node.querySelector(".dismiss");

  if (item.status !== "pending") {
    [postBtn, saveBtn, regenBtn, dismissBtn].forEach((b) => (b.disabled = true));
    draft.disabled = true;
    if (item.status === "posted") {
      postBtn.textContent = "Posted ✓";
    }
  }

  postBtn.addEventListener("click", async () => {
    if (!confirm("Post this reply to Reddit?")) return;
    postBtn.disabled = true;
    try {
      await api("POST", `/api/drafts/${item.id}/post`, { draft: draft.value });
      toast("Posted to Reddit ✓");
      load();
    } catch (e) {
      toast(e.message, true);
      postBtn.disabled = false;
    }
  });

  saveBtn.addEventListener("click", async () => {
    try {
      await api("PUT", `/api/drafts/${item.id}`, { draft: draft.value });
      toast("Saved");
    } catch (e) {
      toast(e.message, true);
    }
  });

  regenBtn.addEventListener("click", async () => {
    regenBtn.disabled = true;
    regenBtn.textContent = "Regenerating…";
    errEl.textContent = "";
    try {
      const updated = await api("POST", `/api/drafts/${item.id}/regenerate`);
      draft.value = updated.draft || "";
      toast("Regenerated");
    } catch (e) {
      errEl.textContent = e.message;
      toast(e.message, true);
    } finally {
      regenBtn.disabled = false;
      regenBtn.textContent = "Regenerate";
    }
  });

  dismissBtn.addEventListener("click", async () => {
    try {
      await api("POST", `/api/drafts/${item.id}/dismiss`);
      load();
    } catch (e) {
      toast(e.message, true);
    }
  });

  return node;
}

async function load() {
  try {
    const items = await api("GET", `/api/drafts?status=${currentStatus}`);
    listEl.innerHTML = "";
    if (!items.length) {
      listEl.innerHTML = `<p class="empty">Nothing here yet.</p>`;
      return;
    }
    items.forEach((item) => listEl.appendChild(renderCard(item)));
  } catch (e) {
    listEl.innerHTML = `<p class="empty">Failed to load: ${e.message}</p>`;
  }
}

async function refreshStatus() {
  const pill = document.getElementById("status-pill");
  try {
    const s = await api("GET", "/api/status");
    const parts = [];
    if (s.username) parts.push("u/" + s.username);
    if (!s.reddit_configured) parts.push("Reddit ⚠");
    if (!s.gemini_configured) parts.push("Gemini ⚠");
    pill.textContent = parts.length ? parts.join(" · ") : "ready";
    pill.className = "pill " + (s.reddit_configured && s.gemini_configured ? "ok" : "bad");
  } catch (e) {
    pill.textContent = "offline";
    pill.className = "pill bad";
  }
}

document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
    tab.classList.add("active");
    currentStatus = tab.dataset.status;
    load();
  });
});

document.getElementById("scan-btn").addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  btn.disabled = true;
  btn.textContent = "Scanning…";
  try {
    const res = await api("POST", "/api/scan");
    toast(`Scan complete: ${res.new} new draft(s)`);
    refreshStatus();
    if (currentStatus === "pending") load();
  } catch (e) {
    toast(e.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "Scan now";
  }
});

function startApp() {
  refreshStatus();
  load();
  setInterval(refreshStatus, 30000);
}

// --- Firebase auth bootstrap ------------------------------------------------
async function setupAuth() {
  let cfg;
  try {
    cfg = await (await fetch("/api/web-config")).json();
  } catch (_) {
    cfg = { auth_enabled: false };
  }

  if (!cfg.auth_enabled) {
    startApp(); // local/no-auth mode: behaves exactly as before
    return;
  }

  const overlay = document.getElementById("login-overlay");
  const signinBtn = document.getElementById("google-signin");
  const signoutBtn = document.getElementById("signout-btn");
  const loginError = document.getElementById("login-error");

  const base = "https://www.gstatic.com/firebasejs/10.12.2";
  const { initializeApp } = await import(`${base}/firebase-app.js`);
  const {
    getAuth,
    GoogleAuthProvider,
    signInWithPopup,
    signOut,
    onAuthStateChanged,
  } = await import(`${base}/firebase-auth.js`);

  const fbApp = initializeApp(cfg.firebase);
  const auth = getAuth(fbApp);
  const provider = new GoogleAuthProvider();
  getIdToken = async () =>
    auth.currentUser ? auth.currentUser.getIdToken() : null;

  signinBtn.addEventListener("click", async () => {
    loginError.textContent = "";
    try {
      await signInWithPopup(auth, provider);
    } catch (e) {
      loginError.textContent = e.message;
    }
  });
  signoutBtn.addEventListener("click", () => signOut(auth));

  let started = false;
  onAuthStateChanged(auth, (user) => {
    if (user) {
      overlay.classList.add("hidden");
      signoutBtn.classList.remove("hidden");
      if (!started) {
        started = true;
        startApp();
      } else {
        refreshStatus();
        load();
      }
    } else {
      overlay.classList.remove("hidden");
      signoutBtn.classList.add("hidden");
    }
  });
}

setupAuth();
