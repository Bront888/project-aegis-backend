from datetime import date
import httpx
import pytest

from app import config
from app.models import CourierProfile, ProfessionalVerificationAudit, User
from app.routers import uploads as uploads_module
from app.security import create_access_token, hash_password
from app.storage import SupabaseStorage

PDF = b"%PDF-1.4\n%test\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


@pytest.fixture(autouse=True)
def _isolated_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "STORAGE_BACKEND", "local")
    monkeypatch.setattr(config, "UPLOAD_DIR", str(tmp_path))
    uploads_module._hits.clear()


def _auth(db, role, email):
    user = User(
        full_name=role, email=email, phone_number=email, hashed_password=hash_password("x"), role=role
    )
    db.add(user)
    db.commit()
    token = create_access_token({"sub": email, "role": role})
    return user, {"Authorization": f"Bearer {token}"}


def _upload(client, content=PDF, name="id.pdf", purpose="document"):
    return client.post(
        "/uploads", files={"file": (name, content)}, data={"purpose": purpose}
    )


def test_public_upload_accepts_pdf_without_login(client):
    response = _upload(client)
    assert response.status_code == 201
    body = response.json()
    assert body["reference"].startswith("docs/") and body["reference"].endswith(".pdf")
    assert body["content_type"] == "application/pdf"


def test_rejects_disguised_file(client):
    response = _upload(client, content=b"<script>alert(1)</script>", name="id.pdf")
    assert response.status_code == 415


def test_rejects_oversized_file(client, monkeypatch):
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 10)
    assert _upload(client).status_code == 413


def test_rejects_empty_file(client):
    assert _upload(client, content=b"").status_code == 422


def test_profile_picture_must_be_image(client):
    assert _upload(client, purpose="profile_picture").status_code == 415
    assert _upload(client, content=PNG, name="a.png", purpose="profile_picture").status_code == 201


def test_client_filename_never_used_in_key(client):
    ref = _upload(client, name="../../etc/passwd.pdf").json()["reference"]
    assert ".." not in ref and "passwd" not in ref


def test_upload_throttled(client, monkeypatch):
    monkeypatch.setattr(uploads_module, "_MAX_PER_WINDOW", 2)
    assert _upload(client).status_code == 201
    assert _upload(client).status_code == 201
    assert _upload(client).status_code == 429


def test_documents_downloadable_by_admin_only(client, db):
    ref = _upload(client).json()["reference"]
    _, admin = _auth(db, "admin", "admin@example.com")
    _, patient = _auth(db, "patient", "p@example.com")

    assert client.get(f"/uploads/{ref}").status_code == 401
    assert client.get(f"/uploads/{ref}", headers=patient).status_code == 403
    ok = client.get(f"/uploads/{ref}", headers=admin)
    assert ok.status_code == 200 and ok.content == PDF
    assert ok.headers["cache-control"] == "private, no-store"


def test_avatar_downloadable_by_any_signed_in_user(client, db):
    ref = _upload(client, content=PNG, name="a.png", purpose="profile_picture").json()["reference"]
    _, patient = _auth(db, "patient", "p@example.com")
    assert client.get(f"/uploads/{ref}", headers=patient).status_code == 200


def test_download_rejects_path_traversal_and_unknown(client, db):
    _, admin = _auth(db, "admin", "admin@example.com")
    assert client.get("/uploads/docs/..%2F..%2Fetc%2Fpasswd", headers=admin).status_code == 404
    assert client.get(f"/uploads/docs/{'0' * 32}.pdf", headers=admin).status_code == 404


def test_supabase_backend_request_shape():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"], seen["auth"] = str(request.url), request.headers["authorization"]
        return httpx.Response(200, json={})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    SupabaseStorage("https://x.supabase.co", "svc-key", "bucket", client).save(
        "docs/a.pdf", PDF, "application/pdf"
    )
    assert seen["url"] == "https://x.supabase.co/storage/v1/object/bucket/docs/a.pdf"
    assert seen["auth"] == "Bearer svc-key"


def test_me_exposes_pending_status_for_courier(client, db):
    user, headers = _auth(db, "courier", "c@example.com")
    db.add(CourierProfile(
        user_id=user.id, government_id_type="NIN", government_id_number="1",
        government_id_document="d", profile_document="d", vehicle_type="bike",
        vehicle_registration_number="v", driver_license_number="l",
        driver_license_expiry_date=date(2030, 1, 1), driver_license_document="d",
        delivery_coverage_area="Lagos", emergency_contact_name="e",
        emergency_contact_relationship="r", emergency_contact_phone="p",
    ))
    db.commit()
    body = client.get("/users/me", headers=headers).json()
    assert body["verification_status"] == "pending"


def test_me_exposes_rejection_reason(client, db):
    admin, _ = _auth(db, "admin", "admin@example.com")
    user, headers = _auth(db, "courier", "c@example.com")
    db.add(CourierProfile(
        user_id=user.id, government_id_type="NIN", government_id_number="1",
        government_id_document="d", profile_document="d", vehicle_type="bike",
        vehicle_registration_number="v", driver_license_number="l",
        driver_license_expiry_date=date(2030, 1, 1), driver_license_document="d",
        delivery_coverage_area="Lagos", emergency_contact_name="e",
        emergency_contact_relationship="r", emergency_contact_phone="p",
        verification_status="rejected",
    ))
    db.add(ProfessionalVerificationAudit(
        professional_user_id=user.id, professional_role="courier",
        previous_status="pending", new_status="rejected",
        performed_by=admin.id, rejection_reason="Licence photo is blurry",
    ))
    db.commit()
    body = client.get("/users/me", headers=headers).json()
    assert body["verification_status"] == "rejected"
    assert body["rejection_reason"] == "Licence photo is blurry"


def test_me_has_no_verification_status_for_patient(client, db):
    _, headers = _auth(db, "patient", "p@example.com")
    assert client.get("/users/me", headers=headers).json()["verification_status"] is None
