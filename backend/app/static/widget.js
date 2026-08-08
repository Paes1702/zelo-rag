(function () {
  function createWidget({ apiBaseUrl, publicKey }) {
    const container = document.createElement("div");
    container.id = "zelo-widget";
    container.innerHTML = `
      <div id="zelo-log" style="height:300px;overflow-y:auto;border:1px solid #ccc;padding:8px;"></div>
      <form id="zelo-form">
        <input id="zelo-input" type="text" placeholder="Digite sua pergunta..." style="width:80%;" />
        <button type="submit">Enviar</button>
      </form>
    `;
    document.body.appendChild(container);

    const log = container.querySelector("#zelo-log");
    const form = container.querySelector("#zelo-form");
    const input = container.querySelector("#zelo-input");
    let conversationId = null;

    function appendLine(text) {
      const line = document.createElement("div");
      line.textContent = text;
      log.appendChild(line);
      log.scrollTop = log.scrollHeight;
    }

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const message = input.value.trim();
      if (!message) return;
      input.value = "";
      appendLine("Você: " + message);

      const response = await fetch(apiBaseUrl + "/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", "x-api-key": publicKey },
        body: JSON.stringify({ message, conversation_id: conversationId }),
      });

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let answer = "";
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split("\n\n");
        buffer = events.pop();
        for (const raw of events) {
          const lines = raw.split("\n");
          const eventType = (lines.find((l) => l.startsWith("event:")) || "event: message").slice(7).trim();
          const data = (lines.find((l) => l.startsWith("data:")) || "").slice(5).trim();
          if (eventType === "message") answer += data;
          if (eventType === "done") conversationId = data;
        }
      }
      appendLine("Assistente: " + answer);
    });
  }

  window.Zelo = { createWidget };
})();
