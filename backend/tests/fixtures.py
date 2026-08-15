"""In-memory document fixtures.

Built at test time rather than checked in as binary blobs, so the tests stay
readable and there is nothing to keep in sync with the extraction code.
"""

import io

from docx import Document as DocxDocument

PDF_CONTENT_TYPE = "application/pdf"
DOCX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def make_pdf(text: str) -> bytes:
    """A minimal but genuinely valid single-page PDF containing `text`.

    Handwritten because pypdf can read PDFs but cannot draw text into one, and
    pulling in reportlab just to build a fixture is not worth it. The structure
    is a normal catalog/pages/page/content-stream/font object graph with a real
    xref table, so pypdf parses it exactly as it would a PDF from Word.
    """
    stream = f"BT /F1 24 Tf 72 700 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"

    xref_offset = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n".encode()
    out += f"startxref\n{xref_offset}\n%%EOF\n".encode()
    return bytes(out)


def make_docx(*paragraphs: str) -> bytes:
    """A real .docx (an OOXML zip) built by python-docx itself."""
    buffer = io.BytesIO()
    document = DocxDocument()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    document.save(buffer)
    return buffer.getvalue()


from app.models.admin_user import AdminUser
from app.models.tenant import Tenant, build_tenant
from app.repositories.admin_user_repo import AdminUserRepository
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key, hash_key


async def create_logged_in_tenant(
    client, db_session, name: str = "Acme", email: str = "dono@acme.com", password: str = "senha1234"
) -> tuple[Tenant, AdminUser]:
    """Create a tenant + its first admin, and log `client` in as that admin.

    After this call, `client` carries a valid `zelo_session` cookie (httpx's
    AsyncClient keeps a cookiejar automatically) — callers just make requests
    against admin-protected endpoints with no extra headers, the same way a
    logged-in browser would.
    """
    tenant = await TenantRepository(db_session).create(
        build_tenant(name, generate_api_key("pub"), generate_api_key("adm"))
    )
    admin_user = await AdminUserRepository(db_session).create(
        AdminUser(tenant_id=tenant.id, email=email, password_hash=hash_key(password))
    )
    login_response = await client.post("/admin/login", json={"email": email, "password": password})
    assert login_response.status_code == 200, login_response.text
    return tenant, admin_user
