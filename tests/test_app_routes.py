import io

import pytest

import app as app_module


@pytest.fixture
def client():
    app_module.app.config["TESTING"] = True
    with app_module.app.test_client() as test_client:
        yield test_client


def test_index_page_loads(client):
    response = client.get("/")
    assert response.status_code == 200


def test_allowed_file_only_pdf():
    assert app_module.allowed_file("vehicle.pdf") is True
    assert app_module.allowed_file("vehicle.PDF") is True
    assert app_module.allowed_file("vehicle.txt") is False
    assert app_module.allowed_file("vehicle") is False


def test_upload_without_file_redirects(client):
    response = client.post("/", data={}, follow_redirects=False)
    assert response.status_code == 302


def test_upload_non_pdf_redirects_without_processing(client, monkeypatch):
    called = []
    monkeypatch.setattr(
        app_module, "process_pdf_file", lambda *a, **k: called.append(True)
    )
    response = client.post(
        "/",
        data={"pdf": (io.BytesIO(b"not a pdf"), "notes.txt")},
        content_type="multipart/form-data",
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert called == []


def test_share_missing_fields_redirects(client):
    response = client.post("/share/facebook", data={}, follow_redirects=False)
    assert response.status_code == 302


def test_share_missing_image_redirects(client):
    response = client.post(
        "/share/facebook",
        data={"run_folder": "no-such-run", "image_name": "nope.jpg"},
        follow_redirects=False,
    )
    assert response.status_code == 302
