import re

from app.providers.llm.base import LLMProvider

# Matches whatever punctuation/whitespace the model tacks on right after the
# IRRELEVANTE keyword before its actual reason starts -- observed in practice
# as ",", "-", ".", ":" or combinations thereof, and the set isn't
# guaranteed closed (this is free-text model output, not a fixed format).
_LEADING_PUNCTUATION = re.compile(r"^[\s\-:,.–—]+")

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

    async def check(self, bot_scope: str, document_excerpt: str, model: str) -> tuple[bool, str]:
        if not bot_scope.strip():
            return True, ""

        excerpt = document_excerpt[:EXCERPT_CHARS]
        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Escopo do assistente: {bot_scope}\n\nDocumento:\n{excerpt}",
            },
        ]

        try:
            reply = ""
            async for delta in self._llm.stream_chat(messages, model, temperature=0.0):
                reply += delta
        except Exception:
            # Fail open: if Ollama is down/restarting/times out, the exception
            # would otherwise propagate as an unhandled 500 out of
            # upload_document/reindex_document, before any document row even
            # exists. Same "a false negative (blocking a legitimate upload) is
            # worse than a false positive" philosophy as the ambiguous-reply
            # and extraction-error fail-open paths below/in documents.py.
            return True, ""

        normalized = reply.strip().upper()
        if normalized.startswith("IRRELEVANTE"):
            reason = _LEADING_PUNCTUATION.sub("", reply.strip()[len("IRRELEVANTE"):]).strip()
            return False, reason or reply.strip()
        # Qualquer resposta que não comece claramente com IRRELEVANTE passa —
        # inclusive RELEVANTE e qualquer formatação inesperada da IA. Um falso
        # negativo (bloquear um documento legítimo) é pior que um falso
        # positivo aqui.
        return True, ""
