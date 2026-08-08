"""The widget's SSE parser is the last hop of the chat pipeline — a bug there
corrupts every answer regardless of how correct the backend is.

These tests run the real `app/static/widget.js` under Node (skipped when Node is
unavailable) and feed it the actual bytes `sse-starlette` puts on the wire.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.deps import get_rag_service
from app.main import app
from app.models.tenant import build_tenant
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key

HARNESS = Path(__file__).parent / "widget_sse_harness.js"
NODE = shutil.which("node")

requires_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


def _run_harness(mode: str, stdin: str | None = None) -> str:
    # Bytes, not text=True: Python's text-mode stdin translates "\n" to os.linesep,
    # which on Windows would rewrite the stream's CRLF line endings into CR-CRLF
    # and destroy the very thing under test.
    result = subprocess.run(
        [NODE, str(HARNESS), mode],
        input=None if stdin is None else stdin.encode("utf-8"),
        capture_output=True,
        cwd=HARNESS.parent,
    )
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
    return result.stdout.decode("utf-8")


@requires_node
def test_widget_sse_parser_selftest():
    assert _run_harness("--selftest").strip() == "OK"


class FakeSpacedRAGService:
    """Deltas that begin with a space — exactly how a token-streaming LLM emits."""

    async def answer_stream(self, tenant, question, history):
        for token in ["Reinicie", " o", " roteador", " e", " aguarde", " 30", " segundos."]:
            yield {"type": "delta", "text": token}


class FakeMultilineRAGService:
    async def answer_stream(self, tenant, question, history):
        yield {"type": "fallback", "text": "Não encontrei essa informação.\nPosso te encaminhar a um atendente."}


async def _stream_text(client, db_session, fake_service) -> str:
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    await TenantRepository(db_session).create(build_tenant("Acme", public_key, admin_key))
    app.dependency_overrides[get_rag_service] = lambda: fake_service
    try:
        response = await client.post("/chat", headers={"x-api-key": public_key}, json={"message": "oi"})
        assert response.status_code == 200
        return response.text
    finally:
        app.dependency_overrides.pop(get_rag_service, None)


@requires_node
async def test_widget_reassembles_spaced_deltas_from_real_stream(client, db_session):
    stream = await _stream_text(client, db_session, FakeSpacedRAGService())

    parsed = json.loads(_run_harness("--replay", stream))

    # The old parser's `.trim()` collapsed this to "Reinicieoroteadoreaguarde30segundos."
    assert parsed["answer"] == "Reinicie o roteador e aguarde 30 segundos."
    assert parsed["conversationId"] is not None


@requires_node
async def test_widget_keeps_all_lines_of_a_multiline_payload(client, db_session):
    stream = await _stream_text(client, db_session, FakeMultilineRAGService())

    # sse-starlette really does emit one `data:` line per payload line.
    assert stream.count("data:") > stream.count("event:") - 1
    parsed = json.loads(_run_harness("--replay", stream))

    # The old parser kept only the first `data:` line and dropped the rest.
    assert parsed["answer"] == "Não encontrei essa informação.\nPosso te encaminhar a um atendente."
