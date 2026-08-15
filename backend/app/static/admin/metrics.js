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
