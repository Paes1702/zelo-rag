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
      <h3>Chave pública do widget</h3>
      <p>Use esta chave para publicar o widget de chat no site da empresa (veja o snippet de instalação). Não é necessária para testar o bot — use a aba Chat para isso. Por segurança, ela só é mostrada uma vez — se for perdida, gere uma nova (a antiga para de funcionar).</p>
      <div id="cfg-key-empty">
        <button class="zbtn" id="cfg-key-generate" type="button">Gerar chave pública</button>
      </div>
      <div id="cfg-key-reveal" hidden>
        <div class="zfield">
          <label>Chave pública (copie agora)</label>
          <div class="zfile-picker">
            <input class="zinput" id="cfg-key-value" readonly style="background:transparent;border:none" />
            <button class="zbtn" id="cfg-key-copy" type="button">Copiar</button>
          </div>
        </div>
        <button class="zbtn zbtn-ghost" id="cfg-key-regenerate" type="button">Gerar outra</button>
      </div>
      <span id="cfg-key-msg" style="display:block;margin-top:8px;color:var(--zelo-success);font-size:13px"></span>
    </div>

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

  const keyEmpty = container.querySelector("#cfg-key-empty");
  const keyReveal = container.querySelector("#cfg-key-reveal");
  const keyGenerateButton = container.querySelector("#cfg-key-generate");
  const keyRegenerateButton = container.querySelector("#cfg-key-regenerate");
  const keyValueInput = container.querySelector("#cfg-key-value");
  const keyCopyButton = container.querySelector("#cfg-key-copy");
  const keyMsg = container.querySelector("#cfg-key-msg");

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

  async function generatePublicKey() {
    keyMsg.textContent = "";
    window.ZeloApp.clearBanner(container);
    try {
      const { public_key } = await window.ZeloApi.post("/tenants/me/rotate-public-key");
      keyValueInput.value = public_key;
      keyEmpty.hidden = true;
      keyReveal.hidden = false;
      keyMsg.textContent = "Chave gerada — copie agora, ela não será mostrada de novo.";
    } catch (err) {
      window.ZeloApp.showBanner(container, err.message);
    }
  }
  keyGenerateButton.addEventListener("click", generatePublicKey);
  keyRegenerateButton.addEventListener("click", () => {
    if (confirm("Gerar uma nova chave pública invalida a chave atual imediatamente — qualquer widget já publicado com a chave antiga para de funcionar. Continuar?")) {
      generatePublicKey();
    }
  });
  keyCopyButton.addEventListener("click", async () => {
    await navigator.clipboard.writeText(keyValueInput.value);
    keyMsg.textContent = "Copiado!";
    setTimeout(() => { keyMsg.textContent = ""; }, 2000);
  });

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
