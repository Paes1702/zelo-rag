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

  // Once a key is opened via ?key=, remember it — so returning to /chat
  // later (bookmark, browser history) doesn't require pasting it in again.
  // A ?key= present in the URL always wins and updates what's remembered.
  const LAST_KEY_STORAGE = "zelo-last-chat-key";
  const LAST_NAME_STORAGE = "zelo-last-chat-name";
  const params = new URLSearchParams(window.location.search);
  let publicKey = params.get("key");
  let assistantName = params.get("name");

  if (publicKey) {
    localStorage.setItem(LAST_KEY_STORAGE, publicKey);
    if (assistantName) localStorage.setItem(LAST_NAME_STORAGE, assistantName);
    else localStorage.removeItem(LAST_NAME_STORAGE);
  } else {
    publicKey = localStorage.getItem(LAST_KEY_STORAGE);
    assistantName = localStorage.getItem(LAST_NAME_STORAGE);
  }
  assistantName = assistantName || "Assistente";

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

    try {
      const response = await fetch("/chat", {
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
})();
