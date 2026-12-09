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

  function clearBanner(sectionEl) {
    const banner = sectionEl.querySelector(":scope > .zbanner-error");
    if (banner) banner.remove();
  }

  const loginScreen = document.getElementById("login-screen");
  const appScreen = document.getElementById("app-screen");
  const loginForm = document.getElementById("login-form");
  const loginError = document.getElementById("login-error");
  const whoamiEmail = document.getElementById("whoami-email");
  const logoutButton = document.getElementById("logout-button");

  const SECTIONS = ["documents", "chat", "config", "metrics", "admins"];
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
    window.ZeloSections.chat(document.getElementById("section-chat"));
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
    sectionsRendered = false;
    for (const section of SECTIONS) {
      document.getElementById(`section-${section}`).innerHTML = "";
    }
  }

  for (const item of document.querySelectorAll(".zsidebar-item")) {
    item.addEventListener("click", () => activateSection(item.dataset.section));
  }

  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    loginError.textContent = "";
    loginError.className = "";
    const submitButton = loginForm.querySelector('button[type="submit"]');
    const originalLabel = submitButton.textContent;
    submitButton.disabled = true;
    submitButton.textContent = "Entrando...";
    const email = document.getElementById("login-email").value;
    const password = document.getElementById("login-password").value;
    try {
      const result = await window.ZeloApi.post("/admin/login", { email, password });
      showApp(result.email);
    } catch (err) {
      loginError.textContent = err.message;
      loginError.className = "zbanner-error";
    } finally {
      submitButton.disabled = false;
      submitButton.textContent = originalLabel;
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

  return { showBanner, clearBanner, showLogin };
})();
