(function () {
  // SSE lines may be terminated by CRLF, LF or CR. sse-starlette emits CRLF,
  // so splitting the stream on a bare "\n\n" never finds an event boundary.
  const SSE_LINE = /\r\n|\n|\r/;
  const SSE_EVENT_BOUNDARY = /\r\n\r\n|\n\n|\r\r/;

  /**
   * Split a read buffer into complete event blocks plus the trailing partial
   * block, which stays buffered until the rest of it arrives.
   */
  function splitSseBuffer(buffer) {
    const blocks = buffer.split(SSE_EVENT_BOUNDARY);
    const rest = blocks.pop();
    return { blocks, rest };
  }

  /**
   * Parse one SSE event block into `{ event, data }`, per the SSE wire format.
   *
   * Two details matter and were both wrong before:
   *  - Only ONE optional leading space is stripped after `data:`. Trimming the
   *    whole field destroys the leading space of every LLM delta (" o",
   *    " roteador"), turning "Reinicie o roteador" into "Reinicieoroteador".
   *  - An event block may contain SEVERAL `data:` lines; sse-starlette emits one
   *    per line of a multi-line payload. They are joined back with "\n", not
   *    silently dropped after the first.
   */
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

  function createWidget({ apiBaseUrl, publicKey }) {
    const container = document.createElement("div");
    container.id = "zelo-widget";
    container.innerHTML = `
      <div style="display:flex;align-items:center;gap:8px;padding:8px;border-bottom:1px solid #ece8fb;font-family:sans-serif">
        <img src="data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA2NCA2NCI+CiAgPGRlZnM+CiAgICA8bGluZWFyR3JhZGllbnQgaWQ9InplbG9HcmFkIiB4MT0iMCIgeTE9IjAiIHgyPSIxIiB5Mj0iMSI+CiAgICAgIDxzdG9wIG9mZnNldD0iMCIgc3RvcC1jb2xvcj0iIzdjNWNmZiIvPgogICAgICA8c3RvcCBvZmZzZXQ9IjEiIHN0b3AtY29sb3I9IiM1YTNjZGMiLz4KICAgIDwvbGluZWFyR3JhZGllbnQ+CiAgPC9kZWZzPgogIDxyZWN0IHdpZHRoPSI2NCIgaGVpZ2h0PSI2NCIgcng9IjE2IiBmaWxsPSJ1cmwoI3plbG9HcmFkKSIvPgogIDxjaXJjbGUgY3g9IjI2IiBjeT0iMzAiIHI9IjE0IiBmaWxsPSIjZmZmZmZmIiBmaWxsLW9wYWNpdHk9IjAuNTUiLz4KICA8Y2lyY2xlIGN4PSIzOCIgY3k9IjM2IiByPSIxNCIgZmlsbD0iI2ZmZmZmZiIvPgo8L3N2Zz4=" width="20" height="20" alt="" />
        <strong style="font-size:13px;color:#2a2140">Assistente</strong>
      </div>
      <div id="zelo-log" style="height:300px;overflow-y:auto;border:1px solid #ccc;border-top:none;padding:8px;font-family:sans-serif"></div>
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

      try {
        const response = await fetch(apiBaseUrl + "/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json", "x-api-key": publicKey },
          body: JSON.stringify({ message, conversation_id: conversationId }),
        });

        if (!response.ok) {
          let detail = null;
          try {
            const body = await response.json();
            detail = body && body.detail;
          } catch (err) {
            detail = null;
          }
          appendLine("Assistente: " + (typeof detail === "string" ? detail : "Ocorreu um erro ao processar sua mensagem."));
          return;
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let answer = "";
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
            if (parsed.event === "message") answer += parsed.data;
            if (parsed.event === "done") conversationId = parsed.data;
          }
        }
        appendLine("Assistente: " + answer);
      } catch (err) {
        appendLine("Assistente: Não foi possível conectar ao servidor. Verifique sua conexão e tente novamente.");
      }
    });
  }

  window.Zelo = { createWidget, parseSseEvent, splitSseBuffer };
})();
