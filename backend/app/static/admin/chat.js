window.ZeloSections = window.ZeloSections || {};

window.ZeloSections.chat = function (container) {
  // Same SSE parsing as chat/chat.js and widget.js — each chat surface
  // keeps its own copy rather than sharing a module, matching how this
  // no-build-step app already handles the other two.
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

  container.innerHTML = `
    <h2>Chat</h2>
    <p>Teste o assistente da sua empresa em tempo real, com os documentos e configurações atuais.</p>
    <div class="zcard" style="display:flex;flex-direction:column;height:520px">
      <div class="zchat-body" id="admin-chat-body"></div>
      <form id="admin-chat-form" class="zchat-input-row" style="border-top:1px solid var(--zelo-border);padding-top:12px;margin-top:8px">
        <input class="zinput" id="admin-chat-input" placeholder="Digite sua pergunta..." autocomplete="off" />
        <button class="zbtn zbtn-primary" type="submit">➤</button>
      </form>
    </div>
  `;

  const body = container.querySelector("#admin-chat-body");
  const form = container.querySelector("#admin-chat-form");
  const input = container.querySelector("#admin-chat-input");
  let conversationId = null;
  let welcomed = false;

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

  async function showWelcome() {
    if (welcomed) return;
    welcomed = true;
    try {
      const config = await window.ZeloApi.get("/tenants/me");
      addBubble("bot", `Olá! Eu sou o ${config.assistant_name}. Estou aqui pra tirar suas dúvidas!`);
    } catch (err) {
      addBubble("bot", "Olá! Estou aqui pra tirar suas dúvidas!");
    }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message) return;
    input.value = "";
    addBubble("user", message);

    const thinkingBubble = addThinkingBubble();
    let answerBubble = null;
    let answerText = "";

    try {
      const response = await fetch("/admin/chat", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message, conversation_id: conversationId }),
      });

      if (response.status === 401) {
        window.ZeloApp.showLogin();
        return;
      }

      if (!response.ok) {
        let detail = null;
        try {
          const errBody = await response.json();
          detail = errBody && errBody.detail;
        } catch (err) {
          detail = null;
        }
        thinkingBubble.remove();
        addBubble("bot", typeof detail === "string" ? detail : "Ocorreu um erro ao processar sua mensagem. Tente novamente.");
        return;
      }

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
    } catch (err) {
      addBubble("bot", "Não foi possível conectar ao servidor. Verifique sua conexão e tente novamente.");
    } finally {
      if (!answerBubble && thinkingBubble.isConnected) {
        thinkingBubble.remove();
      }
    }
  });

  showWelcome();
};
