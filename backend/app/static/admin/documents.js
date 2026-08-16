window.ZeloSections = window.ZeloSections || {};

window.ZeloSections.documents = function (container) {
  container.innerHTML = `
    <h2>Documentos</h2>
    <p>Envie os arquivos que o assistente vai usar para responder.</p>
    <div class="zcard" style="margin-bottom:18px">
      <form id="doc-upload-form">
        <div class="zfield">
          <label>Novo documento</label>
          <div class="zfile-picker">
            <button type="button" class="zbtn zbtn-primary" id="doc-file-trigger">Escolher arquivo</button>
            <input id="doc-file-input" type="file" required hidden />
            <span id="doc-file-name" class="zfile-name">Nenhum arquivo selecionado</span>
          </div>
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
  const fileTrigger = container.querySelector("#doc-file-trigger");
  const fileNameLabel = container.querySelector("#doc-file-name");
  const listBody = container.querySelector("#doc-list-body");
  const emptyMessage = container.querySelector("#doc-empty");

  const DEFAULT_FILE_LABEL = "Nenhum arquivo selecionado";
  fileTrigger.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", () => {
    fileNameLabel.textContent = fileInput.files[0] ? fileInput.files[0].name : DEFAULT_FILE_LABEL;
  });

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
      const actionsRow = document.createElement("div");
      actionsRow.className = "zrow-actions";

      const reindexLabel = document.createElement("label");
      reindexLabel.className = "zbtn zbtn-ghost";
      reindexLabel.textContent = "Reindexar";
      const reindexInput = document.createElement("input");
      reindexInput.type = "file";
      reindexInput.hidden = true;
      reindexInput.addEventListener("change", async () => {
        if (!reindexInput.files[0]) return;
        const formData = new FormData();
        formData.append("file", reindexInput.files[0]);
        window.ZeloApp.clearBanner(container);
        try {
          await window.ZeloApi.upload(`/documents/${doc.id}/reindex`, formData);
          await refresh();
        } catch (err) {
          window.ZeloApp.showBanner(container, err.message);
        }
      });
      reindexLabel.appendChild(reindexInput);
      actionsRow.appendChild(reindexLabel);

      const deleteButton = document.createElement("button");
      deleteButton.className = "zbtn zbtn-danger";
      deleteButton.textContent = "Remover";
      deleteButton.addEventListener("click", async () => {
        window.ZeloApp.clearBanner(container);
        try {
          await window.ZeloApi.del(`/documents/${doc.id}`);
          await refresh();
        } catch (err) {
          window.ZeloApp.showBanner(container, err.message);
        }
      });
      actionsRow.appendChild(deleteButton);

      actionsCell.appendChild(actionsRow);
      row.appendChild(actionsCell);
      listBody.appendChild(row);
    }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    window.ZeloApp.clearBanner(container);
    const file = fileInput.files[0];
    if (!file) {
      window.ZeloApp.showBanner(container, "Escolha um arquivo antes de enviar.");
      return;
    }
    const formData = new FormData();
    formData.append("file", file);
    try {
      await window.ZeloApi.upload("/documents", formData);
      fileInput.value = "";
      fileNameLabel.textContent = DEFAULT_FILE_LABEL;
      await refresh();
    } catch (err) {
      window.ZeloApp.showBanner(container, err.message);
    }
  });

  refresh();
};
