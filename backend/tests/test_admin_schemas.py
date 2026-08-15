import pytest
from pydantic import ValidationError

from app.schemas.admin import AdminCreateRequest, AdminLoginRequest


def test_password_shorter_than_8_chars_is_rejected():
    with pytest.raises(ValidationError):
        AdminCreateRequest(email="a@acme.com", password="curta12")


def test_malformed_email_is_rejected():
    with pytest.raises(ValidationError):
        AdminCreateRequest(email="nao-e-email", password="senha1234")


def test_valid_login_request_is_accepted():
    request = AdminLoginRequest(email="a@acme.com", password="senha1234")
    assert request.email == "a@acme.com"


def test_login_email_is_normalized_to_lowercase_and_stripped():
    request = AdminLoginRequest(email="  Dono@Acme.com  ", password="senha1234")
    assert request.email == "dono@acme.com"


def test_create_email_is_normalized_to_lowercase_and_stripped():
    request = AdminCreateRequest(email="  Colega@Acme.COM  ", password="senha1234")
    assert request.email == "colega@acme.com"
