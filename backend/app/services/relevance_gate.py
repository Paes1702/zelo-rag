from app.providers.llm.base import LLMProvider

# Só o início do documento é enviado ao LLM — suficiente para julgar o
# assunto geral, e mantém o upload rápido mesmo para documentos grandes.
EXCERPT_CHARS = 2000

_SYSTEM_PROMPT = (
    "Você avalia se um documento é relevante para a base de conhecimento de "
    "um assistente de suporte. Responda SEMPRE começando pela palavra "
    "RELEVANTE ou IRRELEVANTE, seguida de um motivo breve."
)


class RelevanceGate:
    def __init__(self, llm: LLMProvider):
        self._llm = llm

    async def check(self, bot_scope: str, document_excerpt: str, model: str) -> bool:
        if not bot_scope.strip():
            return True

        excerpt = document_excerpt[:EXCERPT_CHARS]
        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Escopo do assistente: {bot_scope}\n\nDocumento:\n{excerpt}",
            },
        ]

        reply = ""
        async for delta in self._llm.stream_chat(messages, model, temperature=0.0):
            reply += delta

        normalized = reply.strip().upper()
        if normalized.startswith("IRRELEVANTE"):
            return False
        # Qualquer resposta que não comece claramente com IRRELEVANTE passa —
        # inclusive RELEVANTE e qualquer formatação inesperada da IA. Um falso
        # negativo (bloquear um documento legítimo) é pior que um falso
        # positivo aqui.
        return True
