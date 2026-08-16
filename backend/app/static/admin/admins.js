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
        window.ZeloApp.clearBanner(container);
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
    window.ZeloApp.clearBanner(container);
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
