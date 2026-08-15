# Admin Portal & Chat Page (Frontend) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the stub admin panel and build a new standalone chat page — real login, a 4-section dashboard (Documentos, Configurações do bot, Métricas, Administradores), and a chat page with a welcome message and an animated "thinking" indicator — all in the "Moderno/Amigável" visual style with the new Zelo logo, consuming the session-cookie admin API that the backend plan already shipped.

**Architecture:** Plain HTML/CSS/JS, no build step, served as static files by FastAPI (`StaticFiles` at `/static`) — same approach as the existing `widget.js`. One shared stylesheet (design tokens + components) and one theme-bootstrap script are used by both the admin panel and the chat page, so they share a visual language and a `localStorage`-persisted light/dark preference. The admin panel is a single HTML shell with four pre-built (initially empty) section containers; each section's own JS file renders its content into its container once, right after login is confirmed — no client-side router, no HTML file touched by more than one task.

**Tech Stack:** Vanilla HTML/CSS/JS (ES2020+, no transpilation), `fetch` with same-origin cookies for the admin API, the existing raw `fetch`+`ReadableStream` SSE parsing pattern from `widget.js` for the chat page.

## Global Constraints

- No build step: every file here is served as-is by FastAPI's `StaticFiles`. No npm, no bundler, no framework.
- Any content that came from an admin or from the LLM (document titles, tenant name, assistant name, system prompt, `bot_scope`, admin e-mails, rejection reasons, chat answers, source titles) is inserted into the DOM via `.textContent` or `.value` — **never** via `innerHTML` string interpolation. Static, fully-hardcoded markup (labels, buttons, layout chrome) may use `innerHTML` with a literal string.
- Visual style: gradient `#7c5cff → #5a3cdc` as the accent color, rounded corners (12–20px), soft colored shadows (not flat gray), light theme by default with an opt-in dark theme via `data-theme="dark"` on `<html>`, persisted in `localStorage` under the key `zelo-theme`.
- Session-authenticated admin requests are same-origin `fetch` calls (the admin panel is served from the same host/port as the API) — the browser attaches the `zelo_session` cookie automatically; no `Authorization` header, no manual credential handling.
- The chat page authenticates only with a tenant's `public_key` (same mechanism as `widget.js`), never a session cookie — it must work for a visitor who is not logged into the admin panel.
- No new backend endpoints. Every screen in this plan is built entirely against the API surface the backend plan already shipped: `POST/DELETE /admin/*`, `GET/PATCH /tenants/me`, `GET/POST/DELETE /documents`, `POST /documents/{id}/reindex`, `GET /metrics`, `POST /chat`.
- No JS test framework exists in this project. Verification per task is manual: run the commands given, open the page in a browser, and confirm the described behavior.

---

## Task 1: Design tokens, shared stylesheet, theme bootstrap, and the Zelo logo

**Files:**
- Create: `backend/app/static/theme.js`
- Create: `backend/app/static/shared.css`
- Create: `backend/app/static/logo.svg`
- Test: none (manual, via Step 4 below)

**Interfaces:**
- Produces: `window.ZeloTheme.set(theme)`, `window.ZeloTheme.current() -> "light"|"dark"`, `window.ZeloTheme.toggle()` — applies/persists the theme by setting/removing `data-theme="dark"` on `<html>`. CSS custom properties consumed by every later task: `--zelo-grad` (accent gradient), `--zelo-bg`, `--zelo-surface`, `--zelo-border`, `--zelo-text`, `--zelo-text-muted`, `--zelo-radius-sm/md/lg`, `--zelo-shadow`, `--zelo-danger`, `--zelo-success`. CSS component classes: `.zbtn` (+ `.zbtn-primary`, `.zbtn-danger`, `.zbtn-ghost`), `.zinput`, `.zcard`, `.zbadge` (+ `.zbadge-ok`, `.zbadge-warn`, `.zbadge-error`), `.zsidebar`, `.zsidebar-item` (+ `.active`), `.ztopbar`, `.zbanner-error`, `.zdots` (the 3-dot loading indicator), `.zmodal-backdrop`/`.zmodal`.

- [ ] **Step 1: Write `theme.js`**

```js
(function () {
  const STORAGE_KEY = "zelo-theme";

  function readStoredTheme() {
    try {
      return localStorage.getItem(STORAGE_KEY);
    } catch (err) {
      return null;
    }
  }

  function apply(theme) {
    if (theme === "dark") {
      document.documentElement.setAttribute("data-theme", "dark");
    } else {
      document.documentElement.removeAttribute("data-theme");
    }
  }

  function set(theme) {
    try {
      localStorage.setItem(STORAGE_KEY, theme);
    } catch (err) {
      // localStorage unavailable (private mode, etc.) — theme just won't persist.
    }
    apply(theme);
  }

  function current() {
    return readStoredTheme() === "dark" ? "dark" : "light";
  }

  function toggle() {
    set(current() === "dark" ? "light" : "dark");
  }

  // Applied immediately (before first paint, since this script is loaded at
  // the top of <head>) so there's no flash of the wrong theme on reload.
  apply(readStoredTheme());

  window.ZeloTheme = { set, current, toggle };
})();
```

- [ ] **Step 2: Write `shared.css`**

```css
:root {
  --zelo-grad: linear-gradient(135deg, #7c5cff, #5a3cdc);
  --zelo-grad-bg: linear-gradient(160deg, #f0f4ff, #f9f6ff);
  --zelo-bg: #f5f3fb;
  --zelo-surface: #ffffff;
  --zelo-border: #ece8fb;
  --zelo-text: #2a2140;
  --zelo-text-muted: #8a7bc9;
  --zelo-radius-sm: 8px;
  --zelo-radius-md: 12px;
  --zelo-radius-lg: 20px;
  --zelo-shadow: 0 4px 14px rgba(90, 60, 220, 0.12);
  --zelo-shadow-lg: 0 10px 30px rgba(90, 60, 220, 0.15);
  --zelo-danger: #d6355f;
  --zelo-danger-bg: #fbe6ec;
  --zelo-success: #1f9d63;
  --zelo-success-bg: #e3f7ec;
  --zelo-warn: #b6790a;
  --zelo-warn-bg: #fbf0dc;
}

:root[data-theme="dark"] {
  --zelo-grad-bg: linear-gradient(160deg, #17141f, #1d1826);
  --zelo-bg: #131019;
  --zelo-surface: #211c2e;
  --zelo-border: #342c47;
  --zelo-text: #efeaff;
  --zelo-text-muted: #b8a6f5;
  --zelo-shadow: 0 4px 14px rgba(124, 92, 255, 0.25);
  --zelo-shadow-lg: 0 10px 30px rgba(124, 92, 255, 0.3);
  --zelo-danger-bg: #3a1c26;
  --zelo-success-bg: #163527;
  --zelo-warn-bg: #372a10;
}

* { box-sizing: border-box; }

body {
  margin: 0;
  font-family: -apple-system, "Segoe UI", Roboto, sans-serif;
  background: var(--zelo-bg);
  color: var(--zelo-text);
}

h1, h2, h3 { margin: 0 0 4px; }
p { margin: 0 0 12px; color: var(--zelo-text-muted); }

.zbtn {
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  border: none;
  border-radius: var(--zelo-radius-md);
  padding: 9px 16px;
  cursor: pointer;
  background: var(--zelo-surface);
  color: var(--zelo-text);
  border: 1px solid var(--zelo-border);
}

.zbtn-primary {
  background: var(--zelo-grad);
  color: #fff;
  border: none;
  box-shadow: var(--zelo-shadow);
}

.zbtn-danger {
  background: var(--zelo-danger-bg);
  color: var(--zelo-danger);
  border: none;
}

.zbtn-ghost {
  background: transparent;
  border: 1px solid var(--zelo-border);
}

.zbtn:disabled { opacity: 0.6; cursor: default; }

.zinput, textarea.zinput, select.zinput {
  font: inherit;
  font-size: 13px;
  width: 100%;
  padding: 9px 12px;
  border-radius: var(--zelo-radius-sm);
  border: 1px solid var(--zelo-border);
  background: var(--zelo-surface);
  color: var(--zelo-text);
}

label {
  display: block;
  font-size: 12px;
  font-weight: 600;
  color: var(--zelo-text-muted);
  margin-bottom: 4px;
}

.zfield { margin-bottom: 14px; }

.zcard {
  background: var(--zelo-surface);
  border-radius: var(--zelo-radius-lg);
  box-shadow: var(--zelo-shadow);
  padding: 20px;
}

.zbadge {
  display: inline-block;
  font-size: 11px;
  font-weight: 700;
  padding: 2px 9px;
  border-radius: 999px;
}
.zbadge-ok { background: var(--zelo-success-bg); color: var(--zelo-success); }
.zbadge-warn { background: var(--zelo-warn-bg); color: var(--zelo-warn); }
.zbadge-error { background: var(--zelo-danger-bg); color: var(--zelo-danger); }

.zbanner-error {
  background: var(--zelo-danger-bg);
  color: var(--zelo-danger);
  border-radius: var(--zelo-radius-sm);
  padding: 10px 14px;
  font-size: 13px;
  margin-bottom: 14px;
}

.zapp { display: flex; min-height: 100vh; }

.zsidebar {
  width: 220px;
  flex-shrink: 0;
  background: var(--zelo-surface);
  border-right: 1px solid var(--zelo-border);
  padding: 18px 12px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.zsidebar-brand {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px 18px;
}
.zsidebar-brand img { width: 28px; height: 28px; }
.zsidebar-brand span { font-weight: 800; font-size: 16px; }

.zsidebar-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 12px;
  border-radius: var(--zelo-radius-md);
  color: var(--zelo-text-muted);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  border: none;
  background: none;
  text-align: left;
  width: 100%;
}
.zsidebar-item:hover { background: var(--zelo-bg); }
.zsidebar-item.active { background: var(--zelo-grad); color: #fff; }

.zmain { flex: 1; padding: 28px 36px; max-width: 900px; }

.ztopbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 22px;
}
.ztopbar .zwhoami { font-size: 12px; color: var(--zelo-text-muted); }

.zsection[hidden] { display: none; }

table.zlist { width: 100%; border-collapse: collapse; font-size: 13px; }
table.zlist th {
  text-align: left;
  font-size: 11px;
  text-transform: uppercase;
  color: var(--zelo-text-muted);
  padding: 8px 10px;
  border-bottom: 1px solid var(--zelo-border);
}
table.zlist td { padding: 10px; border-bottom: 1px solid var(--zelo-border); vertical-align: middle; }
table.zlist tr:last-child td { border-bottom: none; }

.zstat-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 14px; }
.zstat-card { background: var(--zelo-surface); border-radius: var(--zelo-radius-md); box-shadow: var(--zelo-shadow); padding: 16px; }
.zstat-card .zstat-label { font-size: 11px; color: var(--zelo-text-muted); text-transform: uppercase; }
.zstat-card .zstat-value { font-size: 24px; font-weight: 800; margin-top: 4px; }

details.zadvanced { margin-top: 10px; }
details.zadvanced summary { cursor: pointer; font-weight: 600; font-size: 13px; margin-bottom: 10px; }

.zdots { display: inline-flex; gap: 4px; align-items: center; padding: 6px 2px; }
.zdots span {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--zelo-text-muted);
  animation: zdots-pulse 1.1s infinite ease-in-out both;
}
.zdots span:nth-child(1) { animation-delay: -0.28s; }
.zdots span:nth-child(2) { animation-delay: -0.14s; }
@keyframes zdots-pulse {
  0%, 80%, 100% { transform: scale(0.6); opacity: 0.5; }
  40% { transform: scale(1); opacity: 1; }
}

.zmodal-backdrop {
  position: fixed; inset: 0; background: rgba(20, 14, 40, 0.45);
  display: flex; align-items: center; justify-content: center; z-index: 20;
}
.zmodal { width: 360px; }

.zlogin-wrap {
  min-height: 100vh; display: flex; align-items: center; justify-content: center;
  background: var(--zelo-grad-bg);
}
.zlogin-card { width: 340px; text-align: center; }
.zlogin-card img { width: 48px; height: 48px; margin-bottom: 10px; }
```

- [ ] **Step 3: Write `logo.svg`**

The "Diálogo" mark chosen during design brainstorming — two overlapping chat bubbles, gradient fill, on a rounded square background:

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="zeloGrad" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#7c5cff"/>
      <stop offset="1" stop-color="#5a3cdc"/>
    </linearGradient>
  </defs>
  <rect width="64" height="64" rx="16" fill="url(#zeloGrad)"/>
  <circle cx="26" cy="30" r="14" fill="#ffffff" fill-opacity="0.55"/>
  <circle cx="38" cy="36" r="14" fill="#ffffff"/>
</svg>
```

- [ ] **Step 4: Manually verify the theme bootstrap and stylesheet**

Create a scratch file `backend/app/static/_theme_check.html` (temporary, deleted in Step 6) with:

```html
<!doctype html>
<html>
  <head>
    <meta charset="utf-8" />
    <script src="theme.js"></script>
    <link rel="stylesheet" href="shared.css" />
  </head>
  <body style="padding:24px">
    <img src="logo.svg" width="48" height="48" />
    <div class="zcard" style="margin-top:16px;max-width:300px">
      <p>Cartão de teste</p>
      <button class="zbtn zbtn-primary" onclick="ZeloTheme.toggle()">Alternar tema</button>
    </div>
  </body>
</html>
```

With the stack running (`docker compose up -d` from the repo root, or point a static file server at `backend/app/static/`), open `http://localhost:8000/static/_theme_check.html` in a browser. Confirm: the logo renders as two overlapping purple-gradient bubbles, the card has rounded corners and a soft purple shadow, and clicking "Alternar tema" flips the background/card colors to dark and reloading the page keeps the dark theme (proves `localStorage` persistence).

- [ ] **Step 5: Commit**

```bash
git add backend/app/static/theme.js backend/app/static/shared.css backend/app/static/logo.svg
git commit -m "feat: add shared design tokens, stylesheet, theme persistence, and the Zelo logo"
```

- [ ] **Step 6: Delete the scratch file** (not committed, or committed then removed in the same commit — your call, but it must not remain in the final tree)

```bash
rm backend/app/static/_theme_check.html
```

---

## Task 2: Admin panel shell — login, session check, logout, sidebar navigation

**Files:**
- Create: `backend/app/static/admin/index.html` (replaces the old stub entirely)
- Create: `backend/app/static/admin/api.js`
- Create: `backend/app/static/admin/app.js`

**Interfaces:**
- Consumes: `window.ZeloTheme` (Task 1); `GET /admin/me` (200 `{id, email, created_at}` | 401), `POST /admin/login` (`{email, password}` → 200 `{email}` | 401 | 429), `POST /admin/logout` (204).
- Produces: `window.ZeloApi.get(path)`, `window.ZeloApi.post(path, body)`, `window.ZeloApi.patch(path, body)`, `window.ZeloApi.del(path)`, `window.ZeloApi.upload(path, formData)` — each returns a `Promise` resolving to the parsed JSON body (or `null` for a 204), and **rejects with an `Error` whose `.message` is the server's `detail` string** on any non-2xx response (this is what every later section task uses for error display). `window.ZeloApp.showBanner(sectionEl, message)` — inserts/updates a `.zbanner-error` as the first child of `sectionEl` with `message` as `.textContent`. The four section containers later tasks render into: `#section-documents`, `#section-config`, `#section-metrics`, `#section-admins` (all present in the DOM from this task on, `hidden` until their nav item is selected).

- [ ] **Step 1: Write `api.js`**

```js
window.ZeloApi = (function () {
  async function request(path, options) {
    const response = await fetch(path, {
      ...options,
      headers: { "Content-Type": "application/json", ...(options && options.headers) },
    });
    if (response.status === 204) return null;
    let body = null;
    try {
      body = await response.json();
    } catch (err) {
      body = null;
    }
    if (!response.ok) {
      const message = (body && body.detail) || `Erro ${response.status}`;
      throw new Error(typeof message === "string" ? message : JSON.stringify(message));
    }
    return body;
  }

  function get(path) {
    return request(path, { method: "GET" });
  }
  function post(path, body) {
    return request(path, { method: "POST", body: JSON.stringify(body || {}) });
  }
  function patch(path, body) {
    return request(path, { method: "PATCH", body: JSON.stringify(body || {}) });
  }
  function del(path) {
    return request(path, { method: "DELETE" });
  }
  async function upload(path, formData) {
    const response = await fetch(path, { method: "POST", body: formData });
    let body = null;
    try {
      body = await response.json();
    } catch (err) {
      body = null;
    }
    if (!response.ok) {
      const message = (body && body.detail) || `Erro ${response.status}`;
      throw new Error(typeof message === "string" ? message : JSON.stringify(message));
    }
    return body;
  }

  return { get, post, patch, del, upload };
})();
```

- [ ] **Step 2: Write `index.html`**

```html
<!doctype html>
<html lang="pt-BR">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Zelo — Painel Admin</title>
    <link rel="icon" href="/static/logo.svg" />
    <script src="/static/theme.js"></script>
    <link rel="stylesheet" href="/static/shared.css" />
  </head>
  <body>
    <div id="login-screen" class="zlogin-wrap">
      <div class="zcard zlogin-card">
        <img src="/static/logo.svg" alt="Zelo" />
        <h2>Entrar no painel</h2>
        <p>Use a conta de administrador da sua empresa.</p>
        <div id="login-error"></div>
        <form id="login-form">
          <div class="zfield">
            <label for="login-email">E-mail</label>
            <input class="zinput" id="login-email" type="email" required autocomplete="username" />
          </div>
          <div class="zfield">
            <label for="login-password">Senha</label>
            <input class="zinput" id="login-password" type="password" required autocomplete="current-password" />
          </div>
          <button class="zbtn zbtn-primary" type="submit" style="width:100%">Entrar</button>
        </form>
      </div>
    </div>

    <div id="app-screen" class="zapp" hidden>
      <nav class="zsidebar">
        <div class="zsidebar-brand">
          <img src="/static/logo.svg" alt="Zelo" />
          <span>Zelo</span>
        </div>
        <button class="zsidebar-item active" data-section="documents">📄 Documentos</button>
        <button class="zsidebar-item" data-section="config">⚙️ Configurações do bot</button>
        <button class="zsidebar-item" data-section="metrics">📊 Métricas</button>
        <button class="zsidebar-item" data-section="admins">👤 Administradores</button>
      </nav>
      <main class="zmain">
        <div class="ztopbar">
          <div class="zwhoami">Logado como <span id="whoami-email"></span></div>
          <button class="zbtn zbtn-ghost" id="logout-button">Sair</button>
        </div>
        <section id="section-documents" class="zsection"></section>
        <section id="section-config" class="zsection" hidden></section>
        <section id="section-metrics" class="zsection" hidden></section>
        <section id="section-admins" class="zsection" hidden></section>
      </main>
    </div>

    <script src="/static/admin/api.js"></script>
    <script src="/static/admin/documents.js"></script>
    <script src="/static/admin/config.js"></script>
    <script src="/static/admin/metrics.js"></script>
    <script src="/static/admin/admins.js"></script>
    <script src="/static/admin/app.js"></script>
  </body>
</html>
```

- [ ] **Step 3: Write `app.js`**

```js
window.ZeloApp = (function () {
  function showBanner(sectionEl, message) {
    let banner = sectionEl.querySelector(":scope > .zbanner-error");
    if (!banner) {
      banner = document.createElement("div");
      banner.className = "zbanner-error";
      sectionEl.prepend(banner);
    }
    banner.textContent = message;
  }

  const loginScreen = document.getElementById("login-screen");
  const appScreen = document.getElementById("app-screen");
  const loginForm = document.getElementById("login-form");
  const loginError = document.getElementById("login-error");
  const whoamiEmail = document.getElementById("whoami-email");
  const logoutButton = document.getElementById("logout-button");

  const SECTIONS = ["documents", "config", "metrics", "admins"];
  let sectionsRendered = false;

  function activateSection(name) {
    for (const section of SECTIONS) {
      document.getElementById(`section-${section}`).hidden = section !== name;
    }
    for (const item of document.querySelectorAll(".zsidebar-item")) {
      item.classList.toggle("active", item.dataset.section === name);
    }
  }

  function renderSectionsOnce() {
    if (sectionsRendered) return;
    sectionsRendered = true;
    window.ZeloSections.documents(document.getElementById("section-documents"));
    window.ZeloSections.config(document.getElementById("section-config"));
    window.ZeloSections.metrics(document.getElementById("section-metrics"));
    window.ZeloSections.admins(document.getElementById("section-admins"));
  }

  function showApp(email) {
    loginScreen.hidden = true;
    appScreen.hidden = false;
    whoamiEmail.textContent = email;
    renderSectionsOnce();
  }

  function showLogin() {
    appScreen.hidden = true;
    loginScreen.hidden = false;
  }

  for (const item of document.querySelectorAll(".zsidebar-item")) {
    item.addEventListener("click", () => activateSection(item.dataset.section));
  }

  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    loginError.textContent = "";
    const email = document.getElementById("login-email").value;
    const password = document.getElementById("login-password").value;
    try {
      const result = await window.ZeloApi.post("/admin/login", { email, password });
      showApp(result.email);
    } catch (err) {
      loginError.textContent = err.message;
    }
  });

  logoutButton.addEventListener("click", async () => {
    await window.ZeloApi.post("/admin/logout").catch(() => {});
    showLogin();
  });

  (async function bootstrap() {
    try {
      const me = await window.ZeloApi.get("/admin/me");
      showApp(me.email);
    } catch (err) {
      showLogin();
    }
  })();

  return { showBanner };
})();
```

- [ ] **Step 4: Manually verify**

Rebuild and restart the backend so the new static files are picked up: `docker compose up --build -d backend`. Open `http://localhost:8000/static/admin/index.html`. Confirm: a login card renders (not the old "Admin key" stub); submitting an unknown e-mail shows an error message from the API (not a blank failure); logging in with a real admin's credentials (create one via `docker compose exec backend python -m scripts.create_admin --tenant <name-or-id> --email you@example.com --password senha12345` if you don't already have one) shows the sidebar + topbar with your e-mail, and reloading the page keeps you logged in (proves the `GET /admin/me` bootstrap check works); clicking "Sair" returns to the login screen and reloading afterward does **not** log you back in (proves logout actually revokes the session, not just a client-side flag).

- [ ] **Step 5: Commit**

```bash
git add backend/app/static/admin/index.html backend/app/static/admin/api.js backend/app/static/admin/app.js
git commit -m "feat: add real login screen and session-aware admin panel shell"
```

---

## Task 3: Admin panel — Documentos section

**Files:**
- Create: `backend/app/static/admin/documents.js`

**Interfaces:**
- Consumes: `window.ZeloApi` (Task 2), `window.ZeloApp.showBanner` (Task 2). `GET /documents` → `[{id, title, filename, content_type, status}]`. `POST /documents` (multipart, field `file`) → `{id, title, filename, content_type, status, chunks_indexed}` | 400 (`detail` = rejection/extraction reason) | 413. `DELETE /documents/{id}` → 204. `POST /documents/{id}/reindex` (multipart, field `file`) → same shape as upload | 400.
- Produces: `window.ZeloSections.documents(containerEl)` — called once by `app.js`.

- [ ] **Step 1: Write `documents.js`**

```js
window.ZeloSections = window.ZeloSections || {};

window.ZeloSections.documents = function (container) {
  container.innerHTML = `
    <h2>Documentos</h2>
    <p>Envie os arquivos que o assistente vai usar para responder.</p>
    <div class="zcard" style="margin-bottom:18px">
      <form id="doc-upload-form">
        <div class="zfield">
          <label for="doc-file-input">Novo documento</label>
          <input class="zinput" id="doc-file-input" type="file" required />
        </div>
        <button class="zbtn zbtn-primary" type="submit">Enviar</button>
      </form>
    </div>
    <div class="zcard">
      <table class="zlist">
        <thead>
          <tr><th>Título</th><th>Status</th><th></th></tr>
        </thead>
        <tbody id="doc-list-body"></tbody>
      </table>
      <p id="doc-empty" hidden>Nenhum documento enviado ainda.</p>
    </div>
  `;

  const form = container.querySelector("#doc-upload-form");
  const fileInput = container.querySelector("#doc-file-input");
  const listBody = container.querySelector("#doc-list-body");
  const emptyMessage = container.querySelector("#doc-empty");

  const STATUS_BADGE = {
    ready: "zbadge-ok",
    processing: "zbadge-warn",
    failed: "zbadge-error",
  };

  async function refresh() {
    const documents = await window.ZeloApi.get("/documents");
    listBody.innerHTML = "";
    emptyMessage.hidden = documents.length > 0;
    for (const doc of documents) {
      const row = document.createElement("tr");

      const titleCell = document.createElement("td");
      titleCell.textContent = doc.title;
      row.appendChild(titleCell);

      const statusCell = document.createElement("td");
      const badge = document.createElement("span");
      badge.className = "zbadge " + (STATUS_BADGE[doc.status] || "zbadge-warn");
      badge.textContent = doc.status;
      statusCell.appendChild(badge);
      row.appendChild(statusCell);

      const actionsCell = document.createElement("td");
      const reindexLabel = document.createElement("label");
      reindexLabel.className = "zbtn zbtn-ghost";
      reindexLabel.style.marginRight = "6px";
      reindexLabel.textContent = "Reindexar";
      const reindexInput = document.createElement("input");
      reindexInput.type = "file";
      reindexInput.hidden = true;
      reindexInput.addEventListener("change", async () => {
        if (!reindexInput.files[0]) return;
        const formData = new FormData();
        formData.append("file", reindexInput.files[0]);
        try {
          await window.ZeloApi.upload(`/documents/${doc.id}/reindex`, formData);
          await refresh();
        } catch (err) {
          window.ZeloApp.showBanner(container, err.message);
        }
      });
      reindexLabel.appendChild(reindexInput);
      actionsCell.appendChild(reindexLabel);

      const deleteButton = document.createElement("button");
      deleteButton.className = "zbtn zbtn-danger";
      deleteButton.textContent = "Remover";
      deleteButton.addEventListener("click", async () => {
        try {
          await window.ZeloApi.del(`/documents/${doc.id}`);
          await refresh();
        } catch (err) {
          window.ZeloApp.showBanner(container, err.message);
        }
      });
      actionsCell.appendChild(deleteButton);

      row.appendChild(actionsCell);
      listBody.appendChild(row);
    }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const file = fileInput.files[0];
    if (!file) return;
    const formData = new FormData();
    formData.append("file", file);
    try {
      await window.ZeloApi.upload("/documents", formData);
      fileInput.value = "";
      await refresh();
    } catch (err) {
      window.ZeloApp.showBanner(container, err.message);
    }
  });

  refresh();
};
```

- [ ] **Step 2: Manually verify**

Reload `http://localhost:8000/static/admin/index.html`, log in, stay on "Documentos" (the default section). Upload a small `.txt` file — confirm it appears in the list with status `ready`. Click "Remover" — confirm it disappears and the list stays consistent after a manual page reload (proves the state lives server-side, not just in the DOM). If the tenant has a non-empty `bot_scope` (set one via the Config section once Task 4 exists, or via `requests/zelo.http`'s `PATCH /tenants/me`), upload a file clearly unrelated to that scope and confirm the red banner shows the rejection reason instead of the file silently failing.

- [ ] **Step 3: Commit**

```bash
git add backend/app/static/admin/documents.js
git commit -m "feat: add Documentos section to the admin panel"
```

---

## Task 4: Admin panel — Configurações do bot section (incl. theme toggle)

**Files:**
- Create: `backend/app/static/admin/config.js`

**Interfaces:**
- Consumes: `window.ZeloApi`, `window.ZeloApp.showBanner`, `window.ZeloTheme` (Task 1). `GET /tenants/me` → `TenantConfigResponse` (`id, name, system_prompt, assistant_name, llm_model, temperature, top_k, chunk_size, chunk_overlap, min_score, fallback_message, bot_scope`). `PATCH /tenants/me` (any subset of those fields except `id`/`name`) → same response shape.
- Produces: `window.ZeloSections.config(containerEl)`.

- [ ] **Step 1: Write `config.js`**

```js
window.ZeloSections = window.ZeloSections || {};

window.ZeloSections.config = function (container) {
  container.innerHTML = `
    <h2>Configurações do bot</h2>
    <p>Empresa: <strong id="cfg-tenant-name"></strong></p>

    <div class="zcard" style="margin-bottom:14px">
      <h3>Identidade</h3>
      <div class="zfield">
        <label for="cfg-assistant-name">Nome do assistente</label>
        <input class="zinput" id="cfg-assistant-name" />
      </div>
      <div class="zfield">
        <label for="cfg-system-prompt">Prompt de sistema</label>
        <textarea class="zinput" id="cfg-system-prompt" rows="4"></textarea>
      </div>
      <div class="zfield">
        <label for="cfg-bot-scope">Escopo do bot (assuntos permitidos)</label>
        <textarea class="zinput" id="cfg-bot-scope" rows="3" placeholder="Ex: Suporte sobre Pix — como funciona, limites, golpes e segurança."></textarea>
      </div>
    </div>

    <div class="zcard" style="margin-bottom:14px">
      <h3>Modelo</h3>
      <div class="zfield">
        <label for="cfg-model-preset">Modelo</label>
        <select class="zinput" id="cfg-model-preset">
          <option value="llama3.1:8b">llama3.1:8b — Padrão (recomendado com GPU)</option>
          <option value="llama3.2:3b">llama3.2:3b — Leve (recomendado sem GPU/CPU)</option>
          <option value="__custom__">Outro (avançado)</option>
        </select>
      </div>
      <div class="zfield" id="cfg-model-custom-field" hidden>
        <label for="cfg-model-custom">Nome do modelo</label>
        <input class="zinput" id="cfg-model-custom" placeholder="ex: mistral:7b" />
      </div>
      <div class="zfield">
        <label for="cfg-temperature">Temperatura (0 a 2)</label>
        <input class="zinput" id="cfg-temperature" type="number" min="0" max="2" step="0.1" />
      </div>
    </div>

    <details class="zadvanced zcard" style="margin-bottom:14px">
      <summary>Recuperação (avançado)</summary>
      <div class="zfield">
        <label for="cfg-top-k">Trechos buscados por pergunta (top_k)</label>
        <input class="zinput" id="cfg-top-k" type="number" min="1" max="20" />
      </div>
      <div class="zfield">
        <label for="cfg-chunk-size">Tamanho do trecho (caracteres)</label>
        <input class="zinput" id="cfg-chunk-size" type="number" min="100" max="4000" />
      </div>
      <div class="zfield">
        <label for="cfg-chunk-overlap">Sobreposição entre trechos</label>
        <input class="zinput" id="cfg-chunk-overlap" type="number" min="0" max="1000" />
      </div>
      <div class="zfield">
        <label for="cfg-min-score">Limiar mínimo de similaridade (0 a 1)</label>
        <input class="zinput" id="cfg-min-score" type="number" min="0" max="1" step="0.01" />
      </div>
      <div class="zfield">
        <label for="cfg-fallback-message">Mensagem de fallback</label>
        <textarea class="zinput" id="cfg-fallback-message" rows="2"></textarea>
      </div>
    </details>

    <div class="zcard" style="margin-bottom:14px">
      <h3>Tema</h3>
      <button class="zbtn zbtn-ghost" id="cfg-theme-toggle" type="button"></button>
    </div>

    <button class="zbtn zbtn-primary" id="cfg-save">Salvar configurações</button>
    <span id="cfg-saved-msg" style="margin-left:10px;color:var(--zelo-success);font-size:13px"></span>
  `;

  const fields = {
    assistant_name: container.querySelector("#cfg-assistant-name"),
    system_prompt: container.querySelector("#cfg-system-prompt"),
    bot_scope: container.querySelector("#cfg-bot-scope"),
    temperature: container.querySelector("#cfg-temperature"),
    top_k: container.querySelector("#cfg-top-k"),
    chunk_size: container.querySelector("#cfg-chunk-size"),
    chunk_overlap: container.querySelector("#cfg-chunk-overlap"),
    min_score: container.querySelector("#cfg-min-score"),
    fallback_message: container.querySelector("#cfg-fallback-message"),
  };
  const tenantNameEl = container.querySelector("#cfg-tenant-name");
  const modelPreset = container.querySelector("#cfg-model-preset");
  const modelCustomField = container.querySelector("#cfg-model-custom-field");
  const modelCustom = container.querySelector("#cfg-model-custom");
  const themeToggle = container.querySelector("#cfg-theme-toggle");
  const saveButton = container.querySelector("#cfg-save");
  const savedMsg = container.querySelector("#cfg-saved-msg");

  const KNOWN_MODELS = new Set(["llama3.1:8b", "llama3.2:3b"]);

  function setModelField(llmModel) {
    if (KNOWN_MODELS.has(llmModel)) {
      modelPreset.value = llmModel;
      modelCustomField.hidden = true;
    } else {
      modelPreset.value = "__custom__";
      modelCustomField.hidden = false;
      modelCustom.value = llmModel;
    }
  }

  function getModelValue() {
    return modelPreset.value === "__custom__" ? modelCustom.value : modelPreset.value;
  }

  modelPreset.addEventListener("change", () => {
    modelCustomField.hidden = modelPreset.value !== "__custom__";
  });

  function updateThemeButtonLabel() {
    themeToggle.textContent =
      window.ZeloTheme.current() === "dark" ? "☀️ Usar tema claro" : "🌙 Usar tema escuro";
  }
  themeToggle.addEventListener("click", () => {
    window.ZeloTheme.toggle();
    updateThemeButtonLabel();
  });
  updateThemeButtonLabel();

  async function load() {
    const config = await window.ZeloApi.get("/tenants/me");
    tenantNameEl.textContent = config.name;
    fields.assistant_name.value = config.assistant_name;
    fields.system_prompt.value = config.system_prompt;
    fields.bot_scope.value = config.bot_scope;
    fields.temperature.value = config.temperature;
    fields.top_k.value = config.top_k;
    fields.chunk_size.value = config.chunk_size;
    fields.chunk_overlap.value = config.chunk_overlap;
    fields.min_score.value = config.min_score;
    fields.fallback_message.value = config.fallback_message;
    setModelField(config.llm_model);
  }

  saveButton.addEventListener("click", async () => {
    savedMsg.textContent = "";
    const payload = {
      assistant_name: fields.assistant_name.value,
      system_prompt: fields.system_prompt.value,
      bot_scope: fields.bot_scope.value,
      llm_model: getModelValue(),
      temperature: Number(fields.temperature.value),
      top_k: Number(fields.top_k.value),
      chunk_size: Number(fields.chunk_size.value),
      chunk_overlap: Number(fields.chunk_overlap.value),
      min_score: Number(fields.min_score.value),
      fallback_message: fields.fallback_message.value,
    };
    try {
      await window.ZeloApi.patch("/tenants/me", payload);
      savedMsg.textContent = "Salvo!";
      setTimeout(() => { savedMsg.textContent = ""; }, 2000);
    } catch (err) {
      window.ZeloApp.showBanner(container, err.message);
    }
  });

  load();
};
```

- [ ] **Step 2: Manually verify**

Click "Configurações do bot" in the sidebar. Confirm every field loads the tenant's current values (compare against `curl -b cookies.txt http://localhost:8000/tenants/me` or the equivalent request in `requests/zelo.http`). Change the assistant name and the `bot_scope` field, click "Salvar configurações", confirm the green "Salvo!" message appears, then reload the page and re-open this section — confirm the new values persisted. Click the theme button — confirm the whole panel switches to dark mode immediately, and that switching to "Documentos" and back keeps the dark theme (it's a global `<html>` attribute, not per-section state). Select "Outro (avançado)" in the model dropdown, confirm a free-text field appears.

- [ ] **Step 3: Commit**

```bash
git add backend/app/static/admin/config.js
git commit -m "feat: add Configurações do bot section, including the theme toggle"
```

---

## Task 5: Admin panel — Métricas section

**Files:**
- Create: `backend/app/static/admin/metrics.js`

**Interfaces:**
- Consumes: `window.ZeloApi`. `GET /metrics` → `{conversations, messages, fallback_rate, avg_latency_ms}`.
- Produces: `window.ZeloSections.metrics(containerEl)`.

- [ ] **Step 1: Write `metrics.js`**

```js
window.ZeloSections = window.ZeloSections || {};

window.ZeloSections.metrics = function (container) {
  container.innerHTML = `
    <h2>Métricas</h2>
    <p>Retrato do momento atual — atualize a página ou clique em "Atualizar" para os números mais recentes.</p>
    <button class="zbtn zbtn-ghost" id="metrics-refresh" style="margin-bottom:14px">Atualizar</button>
    <div class="zstat-grid">
      <div class="zstat-card">
        <div class="zstat-label">Conversas</div>
        <div class="zstat-value" id="metric-conversations">—</div>
      </div>
      <div class="zstat-card">
        <div class="zstat-label">Mensagens</div>
        <div class="zstat-value" id="metric-messages">—</div>
      </div>
      <div class="zstat-card">
        <div class="zstat-label">Taxa de fallback</div>
        <div class="zstat-value" id="metric-fallback-rate">—</div>
      </div>
      <div class="zstat-card">
        <div class="zstat-label">Latência média</div>
        <div class="zstat-value" id="metric-latency">—</div>
      </div>
    </div>
  `;

  const conversationsEl = container.querySelector("#metric-conversations");
  const messagesEl = container.querySelector("#metric-messages");
  const fallbackRateEl = container.querySelector("#metric-fallback-rate");
  const latencyEl = container.querySelector("#metric-latency");

  async function refresh() {
    const metrics = await window.ZeloApi.get("/metrics");
    conversationsEl.textContent = metrics.conversations;
    messagesEl.textContent = metrics.messages;
    fallbackRateEl.textContent = Math.round(metrics.fallback_rate * 100) + "%";
    latencyEl.textContent = Math.round(metrics.avg_latency_ms) + " ms";
  }

  container.querySelector("#metrics-refresh").addEventListener("click", refresh);
  refresh();
};
```

- [ ] **Step 2: Manually verify**

Click "Métricas". Confirm the four cards populate with numbers matching `GET /metrics` (check via `requests/zelo.http`). Send a chat message on the chat page (built in Task 7 — if that task isn't done yet, use `curl`/the widget to send one via `POST /chat`), then click "Atualizar" here and confirm the conversation/message counts increased.

- [ ] **Step 3: Commit**

```bash
git add backend/app/static/admin/metrics.js
git commit -m "feat: add Métricas section to the admin panel"
```

---

## Task 6: Admin panel — Administradores section

**Files:**
- Create: `backend/app/static/admin/admins.js`

**Interfaces:**
- Consumes: `window.ZeloApi`, `window.ZeloApp.showBanner`. `GET /admin/users` → `[{id, email, created_at}]`. `POST /admin/users` (`{email, password}`) → `AdminUserResponse` | 409. `DELETE /admin/users/{id}` → 204 | 400 (last admin). `POST /admin/users/{id}/reset-password` (`{new_password}`) → `AdminUserResponse` | 404.
- Produces: `window.ZeloSections.admins(containerEl)`.

- [ ] **Step 1: Write `admins.js`**

```js
window.ZeloSections = window.ZeloSections || {};

window.ZeloSections.admins = function (container) {
  container.innerHTML = `
    <h2>Administradores</h2>
    <p>Qualquer administrador pode criar, remover ou redefinir a senha de outro admin da sua empresa.</p>
    <div class="zcard" style="margin-bottom:18px">
      <form id="admin-create-form">
        <div class="zfield">
          <label for="admin-new-email">E-mail do novo admin</label>
          <input class="zinput" id="admin-new-email" type="email" required />
        </div>
        <div class="zfield">
          <label for="admin-new-password">Senha inicial (mín. 8 caracteres)</label>
          <input class="zinput" id="admin-new-password" type="password" minlength="8" required />
        </div>
        <button class="zbtn zbtn-primary" type="submit">Adicionar admin</button>
      </form>
    </div>
    <div class="zcard">
      <table class="zlist">
        <thead><tr><th>E-mail</th><th></th></tr></thead>
        <tbody id="admin-list-body"></tbody>
      </table>
    </div>
  `;

  const form = container.querySelector("#admin-create-form");
  const emailInput = container.querySelector("#admin-new-email");
  const passwordInput = container.querySelector("#admin-new-password");
  const listBody = container.querySelector("#admin-list-body");

  function openResetModal(admin) {
    const backdrop = document.createElement("div");
    backdrop.className = "zmodal-backdrop";
    backdrop.innerHTML = `
      <div class="zcard zmodal">
        <h3>Redefinir senha</h3>
        <p></p>
        <div class="zfield">
          <label>Nova senha (mín. 8 caracteres)</label>
          <input class="zinput" type="password" minlength="8" />
        </div>
        <div id="reset-modal-error"></div>
        <div style="display:flex;gap:8px;justify-content:flex-end">
          <button class="zbtn zbtn-ghost" data-action="cancel">Cancelar</button>
          <button class="zbtn zbtn-primary" data-action="confirm">Redefinir</button>
        </div>
      </div>
    `;
    backdrop.querySelector("p").textContent = `Definir uma nova senha para ${admin.email}.`;
    const passwordField = backdrop.querySelector("input");
    const errorEl = backdrop.querySelector("#reset-modal-error");
    backdrop.querySelector('[data-action="cancel"]').addEventListener("click", () => backdrop.remove());
    backdrop.querySelector('[data-action="confirm"]').addEventListener("click", async () => {
      try {
        await window.ZeloApi.post(`/admin/users/${admin.id}/reset-password`, {
          new_password: passwordField.value,
        });
        backdrop.remove();
      } catch (err) {
        errorEl.textContent = err.message;
      }
    });
    document.body.appendChild(backdrop);
  }

  async function refresh() {
    const admins = await window.ZeloApi.get("/admin/users");
    listBody.innerHTML = "";
    for (const admin of admins) {
      const row = document.createElement("tr");

      const emailCell = document.createElement("td");
      emailCell.textContent = admin.email;
      row.appendChild(emailCell);

      const actionsCell = document.createElement("td");
      const resetButton = document.createElement("button");
      resetButton.className = "zbtn zbtn-ghost";
      resetButton.textContent = "Redefinir senha";
      resetButton.style.marginRight = "6px";
      resetButton.addEventListener("click", () => openResetModal(admin));
      actionsCell.appendChild(resetButton);

      const deleteButton = document.createElement("button");
      deleteButton.className = "zbtn zbtn-danger";
      deleteButton.textContent = "Remover";
      deleteButton.addEventListener("click", async () => {
        try {
          await window.ZeloApi.del(`/admin/users/${admin.id}`);
          await refresh();
        } catch (err) {
          window.ZeloApp.showBanner(container, err.message);
        }
      });
      actionsCell.appendChild(deleteButton);

      row.appendChild(actionsCell);
      listBody.appendChild(row);
    }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await window.ZeloApi.post("/admin/users", {
        email: emailInput.value,
        password: passwordInput.value,
      });
      emailInput.value = "";
      passwordInput.value = "";
      await refresh();
    } catch (err) {
      window.ZeloApp.showBanner(container, err.message);
    }
  });

  refresh();
};
```

- [ ] **Step 2: Manually verify**

Click "Administradores". Confirm the current admin is listed. Create a second admin with a throwaway e-mail/password, confirm it appears in the list. Click "Redefinir senha" on it, set a new password in the modal, confirm the modal closes with no error. Log out, log back in as that second admin with the new password (proves the reset actually worked server-side). Log back in as the original admin, click "Remover" on the second admin, confirm it disappears. Try removing the *last* remaining admin and confirm the red banner shows the "não é possível remover o último admin" error instead of silently failing.

- [ ] **Step 3: Commit**

```bash
git add backend/app/static/admin/admins.js
git commit -m "feat: add Administradores section to the admin panel"
```

---

## Task 7: Standalone chat page

**Files:**
- Create: `backend/app/static/chat/index.html`
- Create: `backend/app/static/chat/chat.js`

**Interfaces:**
- Consumes: `window.ZeloTheme` (Task 1, `shared.css`/`theme.js`), the same SSE parsing approach already proven in `widget.js` (`event: message` deltas, `event: sources` JSON array, `event: done` conversation id). `POST /chat` with header `x-api-key: <public_key>`, body `{message, conversation_id}`.
- Reads two query-string parameters: `key` (the tenant's `public_key`, **required** — without it the page shows a setup message instead of a chat box) and `name` (the assistant's display name for the welcome message and header, optional, defaults to `"Assistente"`). Example: `chat/index.html?key=pub_xxx&name=Assistente%20da%20Acme`.

- [ ] **Step 1: Write `chat/index.html`**

```html
<!doctype html>
<html lang="pt-BR">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Zelo — Chat</title>
    <link rel="icon" href="/static/logo.svg" />
    <script src="/static/theme.js"></script>
    <link rel="stylesheet" href="/static/shared.css" />
    <style>
      body { display: flex; align-items: center; justify-content: center; min-height: 100vh; background: var(--zelo-grad-bg); }
      .zchat { width: 420px; max-width: 92vw; background: var(--zelo-surface); border-radius: var(--zelo-radius-lg); box-shadow: var(--zelo-shadow-lg); overflow: hidden; display: flex; flex-direction: column; height: 600px; }
      .zchat-header { display: flex; align-items: center; gap: 10px; padding: 14px 16px; border-bottom: 1px solid var(--zelo-border); }
      .zchat-header img { width: 32px; height: 32px; }
      .zchat-header .zchat-title { font-weight: 700; font-size: 14px; }
      .zchat-header .zchat-subtitle { font-size: 11px; color: var(--zelo-text-muted); }
      .zchat-body { flex: 1; overflow-y: auto; padding: 16px; display: flex; flex-direction: column; gap: 10px; }
      .zbubble { max-width: 82%; padding: 10px 14px; border-radius: 16px; font-size: 13px; line-height: 1.5; white-space: pre-wrap; }
      .zbubble.bot { background: var(--zelo-bg); align-self: flex-start; border-bottom-left-radius: 4px; }
      .zbubble.user { background: var(--zelo-grad); color: #fff; align-self: flex-end; border-bottom-right-radius: 4px; }
      .zsources { font-size: 11px; color: var(--zelo-text-muted); margin-top: 4px; }
      .zchat-input-row { display: flex; gap: 8px; padding: 12px; border-top: 1px solid var(--zelo-border); }
      .zchat-input-row input { flex: 1; }
      .zchat-input-row button { border-radius: 50%; width: 36px; height: 36px; padding: 0; }
      .zsetup-message { max-width: 420px; text-align: center; }
    </style>
  </head>
  <body>
    <div id="setup-message" class="zcard zsetup-message" hidden>
      <h2>Chave pública não informada</h2>
      <p>Adicione <code>?key=pub_...</code> à URL desta página com a chave pública do tenant que você quer testar.</p>
    </div>

    <div id="chat-app" class="zchat" hidden>
      <div class="zchat-header">
        <img src="/static/logo.svg" alt="" />
        <div>
          <div class="zchat-title" id="chat-title"></div>
          <div class="zchat-subtitle">Powered by Zelo</div>
        </div>
      </div>
      <div class="zchat-body" id="chat-body"></div>
      <form class="zchat-input-row" id="chat-form">
        <input class="zinput" id="chat-input" placeholder="Digite sua pergunta..." autocomplete="off" />
        <button class="zbtn zbtn-primary" type="submit">➤</button>
      </form>
    </div>

    <script src="/static/chat/chat.js"></script>
  </body>
</html>
```

- [ ] **Step 2: Write `chat/chat.js`**

Reuses the exact SSE parsing helpers already proven correct in `widget.js` (CRLF/LF/CR-tolerant line and event-boundary splitting, single-leading-space stripping on `data:`), since the wire format is the same endpoint.

```js
(function () {
  const SSE_LINE = /\r\n|\n|\r/;
  const SSE_EVENT_BOUNDARY = /\r\n\r\n|\n\n|\r\r/;

  function splitSseBuffer(buffer) {
    const blocks = buffer.split(SSE_EVENT_BOUNDARY);
    const rest = blocks.pop();
    return { blocks, rest };
  }

  function parseSseEvent(block) {
    const lines = block.split(SSE_LINE).filter((line) => line !== "" && !line.startsWith(":"));
    if (lines.length === 0) return null;
    let event = "message";
    const dataLines = [];
    for (const line of lines) {
      if (line.startsWith("event:")) {
        event = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).replace(/^ /, ""));
      }
    }
    return { event, data: dataLines.join("\n") };
  }

  const params = new URLSearchParams(window.location.search);
  const publicKey = params.get("key");
  const assistantName = params.get("name") || "Assistente";

  if (!publicKey) {
    document.getElementById("setup-message").hidden = false;
    return;
  }

  document.getElementById("chat-app").hidden = false;
  document.getElementById("chat-title").textContent = assistantName;

  const body = document.getElementById("chat-body");
  const form = document.getElementById("chat-form");
  const input = document.getElementById("chat-input");
  let conversationId = null;

  function addBubble(role, text) {
    const bubble = document.createElement("div");
    bubble.className = "zbubble " + (role === "user" ? "user" : "bot");
    bubble.textContent = text;
    body.appendChild(bubble);
    body.scrollTop = body.scrollHeight;
    return bubble;
  }

  function addThinkingBubble() {
    const bubble = document.createElement("div");
    bubble.className = "zbubble bot";
    bubble.innerHTML = '<div class="zdots"><span></span><span></span><span></span></div>';
    body.appendChild(bubble);
    body.scrollTop = body.scrollHeight;
    return bubble;
  }

  addBubble("bot", `Olá! Eu sou o ${assistantName}. Estou aqui pra tirar suas dúvidas!`);

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message) return;
    input.value = "";
    addBubble("user", message);

    const thinkingBubble = addThinkingBubble();
    let answerBubble = null;
    let answerText = "";

    const response = await fetch("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-api-key": publicKey },
      body: JSON.stringify({ message, conversation_id: conversationId }),
    });

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const { blocks, rest } = splitSseBuffer(buffer);
      buffer = rest;
      for (const block of blocks) {
        const parsed = parseSseEvent(block);
        if (parsed === null) continue;

        if (parsed.event === "message") {
          if (!answerBubble) {
            thinkingBubble.remove();
            answerBubble = addBubble("bot", "");
          }
          answerText += parsed.data;
          answerBubble.textContent = answerText;
          body.scrollTop = body.scrollHeight;
        } else if (parsed.event === "sources" && answerBubble) {
          const sources = JSON.parse(parsed.data);
          if (sources.length > 0) {
            const sourcesLine = document.createElement("div");
            sourcesLine.className = "zsources";
            sourcesLine.textContent = "Fontes: " + sources.map((s) => s.title).join(", ");
            answerBubble.after(sourcesLine);
          }
        } else if (parsed.event === "done") {
          conversationId = parsed.data;
        }
      }
    }
  });
})();
```

- [ ] **Step 3: Manually verify**

Open `http://localhost:8000/static/chat/index.html` with no query string — confirm the "chave pública não informada" message shows (not a broken/blank page). Get a real tenant's `public_key` (from `POST /platform/tenants`'s response, or from the seed script's stdout) and open `http://localhost:8000/static/chat/index.html?key=pub_XXXX&name=Assistente%20da%20Acme` — confirm the welcome message shows immediately on load with that name, the header shows the logo + name, and typing a question shows the 3 animated dots (confirm they visibly pulse, not just appear as static dots) before the real answer streams in and replaces them. If the tenant's knowledge base has no relevant match, confirm the configured fallback message displays the same way a normal answer would (no crash, no stuck thinking indicator). Toggle dark mode from the admin panel's Config section, then reload this chat page (same-origin `localStorage`) — confirm it also renders in dark mode.

- [ ] **Step 4: Commit**

```bash
git add backend/app/static/chat/index.html backend/app/static/chat/chat.js
git commit -m "feat: add standalone chat page with welcome message and thinking indicator"
```

---

## Task 8: Widget branding — add the Zelo logo avatar to widget.js

**Files:**
- Modify: `backend/app/static/widget.js`

**Interfaces:**
- Consumes: nothing new — `widget.js` stays a fully self-contained embeddable script (it must keep working when dropped into a third-party page that never loads `shared.css`/`theme.js`/`logo.svg`), so the logo is inlined as an SVG data URI rather than referencing `/static/logo.svg` by relative path (a third-party page's base URL isn't `/static/`).
- Behavior is otherwise **unchanged** — same `createWidget({apiBaseUrl, publicKey})` signature, same SSE handling. This task only adds a small header bar with the logo above the existing log/input, and light styling so the widget doesn't look completely bare — it does not redesign the widget's interaction model.

- [ ] **Step 1: Modify `widget.js`**

Change the `container.innerHTML` assignment inside `createWidget` (currently building `#zelo-log` and `#zelo-form` with no header) to prepend a small branded header:

```js
    container.innerHTML = `
      <div style="display:flex;align-items:center;gap:8px;padding:8px;border-bottom:1px solid #ece8fb;font-family:sans-serif">
        <img src="data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA2NCA2NCI+PGRlZnM+PGxpbmVhckdyYWRpZW50IGlkPSJnIiB4MT0iMCIgeTE9IjAiIHgyPSIxIiB5Mj0iMSI+PHN0b3Agb2Zmc2V0PSIwIiBzdG9wLWNvbG9yPSIjN2M1Y2ZmIi8+PHN0b3Agb2Zmc2V0PSIxIiBzdG9wLWNvbG9yPSIjNWEzY2RjIi8+PC9saW5lYXJHcmFkaWVudD48L2RlZnM+PHJlY3Qgd2lkdGg9IjY0IiBoZWlnaHQ9IjY0IiByeD0iMTYiIGZpbGw9InVybCgjZykiLz48Y2lyY2xlIGN4PSIyNiIgY3k9IjMwIiByPSIxNCIgZmlsbD0iI2ZmZmZmZiIgZmlsbC1vcGFjaXR5PSIwLjU1Ii8+PGNpcmNsZSBjeD0iMzgiIGN5PSIzNiIgcj0iMTQiIGZpbGw9IiNmZmZmZmYiLz48L3N2Zz4=" width="20" height="20" alt="" />
        <strong style="font-size:13px;color:#2a2140">Assistente</strong>
      </div>
      <div id="zelo-log" style="height:300px;overflow-y:auto;border:1px solid #ccc;border-top:none;padding:8px;font-family:sans-serif"></div>
      <form id="zelo-form">
        <input id="zelo-input" type="text" placeholder="Digite sua pergunta..." style="width:80%;" />
        <button type="submit">Enviar</button>
      </form>
    `;
```

The base64 payload is the exact same "Diálogo" SVG from `backend/app/static/logo.svg` (Task 1) — regenerate it yourself from that file's contents (`base64 -w0 backend/app/static/logo.svg` or equivalent) rather than retyping the string by hand, to guarantee it's byte-identical to the real logo and not a typo'd one.

- [ ] **Step 2: Manually verify**

Open the existing widget test flow: create a small HTML page (or reuse `backend/app/static/_theme_check.html`'s pattern, temporarily) that calls `Zelo.createWidget({apiBaseUrl: "http://localhost:8000", publicKey: "<a real pub_ key>"})`. Confirm the widget now shows a small header bar with the Zelo logo and "Assistente" label above the chat log, and that sending a message still works exactly as before (same log/input behavior — this task must not change that).

- [ ] **Step 3: Commit**

```bash
git add backend/app/static/widget.js
git commit -m "feat: add Zelo logo branding to the embeddable widget header"
```

---

## Task 9: Full manual end-to-end walkthrough (spec's own test flow) + fixes

This task has no new files of its own — it's the spec's "Teste manual" checklist, run for real against the live stack, with any bug found fixed on the spot.

**Files:** whichever files from Tasks 1–8 need a fix, if the walkthrough finds one.

- [ ] **Step 1: Run the stack**

```bash
docker compose up --build -d
```

- [ ] **Step 2: Walk through the spec's exact manual test flow**

Using a real browser (Chrome or equivalent): create an admin (via `POST /platform/tenants` or `scripts/create_admin.py` for an existing tenant) → log in at `/static/admin/index.html` → set a `bot_scope` in Configurações do bot → upload a document inside that scope (confirm it's accepted) → upload a document clearly outside that scope (confirm rejection with a visible reason, not a silent failure or a raw error page) → open `/static/chat/index.html?key=...&name=...` and have a conversation (confirm the welcome message and the animated thinking indicator both appear) → toggle light/dark theme from the admin panel and confirm the chat page picks it up too → create a second admin → log in as that second admin and confirm they land on a working dashboard for the same tenant → redefine that second admin's password (as the first admin) and confirm the new password works and the old one doesn't → remove that second admin → confirm removing the last remaining admin is blocked with a visible error.

- [ ] **Step 3: Fix anything the walkthrough finds**

If any step fails or looks wrong, fix it in the relevant file from Tasks 1–8, re-run that one step to confirm the fix, and commit the fix separately (don't silently amend an earlier task's commit).

- [ ] **Step 4: Final commit**

```bash
git add -A
git commit -m "fix: address issues found in the full manual walkthrough" --allow-empty
```

(Use `--allow-empty` only if the walkthrough found nothing to fix — otherwise this commit should contain real changes.)
