import pytest

import social_publish


class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = str(self._payload)

    def json(self):
        return self._payload


@pytest.fixture
def image_file(tmp_path):
    path = tmp_path / "post.jpg"
    path.write_bytes(b"fake-jpeg-bytes")
    return path


def test_caption_defaults_without_record():
    assert social_publish.generate_social_caption(None) == social_publish.DEFAULT_CAPTION


def test_caption_defaults_without_api_key(monkeypatch):
    monkeypatch.setattr(social_publish, "GEMINI_API_KEY", "")
    caption = social_publish.generate_social_caption({"Model": "Golf"})
    assert caption == social_publish.DEFAULT_CAPTION


def test_extract_json_block():
    assert social_publish._extract_json_block('x {"a": 1} y') == '{"a": 1}'
    assert social_publish._extract_json_block("") is None


def test_upload_to_facebook_success(image_file, monkeypatch):
    monkeypatch.setattr(social_publish, "FACEBOOK_PAGE_ID", "12345")
    monkeypatch.setattr(social_publish, "FACEBOOK_ACCESS_TOKEN", "test-token")
    monkeypatch.setattr(
        social_publish, "generate_social_caption", lambda record: "Test caption"
    )
    captured = {}

    def fake_post(url, data=None, files=None, params=None, timeout=None):
        captured.update(url=url, data=data, params=params, timeout=timeout)
        assert files["source"].read() == b"fake-jpeg-bytes"
        return FakeResponse(200, {"id": "photo1", "post_id": "12345_post1"})

    monkeypatch.setattr(social_publish.requests, "post", fake_post)
    result = social_publish.upload_to_facebook(image_file, {"Model": "Golf"})
    assert result["caption"] == "Test caption"
    assert result["response"]["post_id"] == "12345_post1"
    assert captured["url"].endswith("/12345/photos")
    assert captured["data"] == {"message": "Test caption", "published": "true"}
    assert captured["params"] == {"access_token": "test-token"}


def test_upload_to_facebook_api_error_raises(image_file, monkeypatch):
    monkeypatch.setattr(social_publish, "FACEBOOK_PAGE_ID", "12345")
    monkeypatch.setattr(social_publish, "FACEBOOK_ACCESS_TOKEN", "test-token")
    monkeypatch.setattr(
        social_publish, "generate_social_caption", lambda record: "Test caption"
    )
    monkeypatch.setattr(
        social_publish.requests,
        "post",
        lambda *a, **k: FakeResponse(400, {"error": {"message": "bad token"}}),
    )
    with pytest.raises(RuntimeError, match="Facebook Upload"):
        social_publish.upload_to_facebook(image_file)


def test_upload_to_instagram_missing_config_raises(monkeypatch):
    monkeypatch.setattr(social_publish, "INSTAGRAM_BUSINESS_ID", "")
    monkeypatch.setattr(social_publish, "INSTAGRAM_ACCESS_TOKEN", "")
    with pytest.raises(RuntimeError, match="INSTAGRAM_BUSINESS_ID"):
        social_publish.upload_to_instagram("https://example.com/car.jpg")


def test_upload_to_instagram_localhost_url_rejected(monkeypatch):
    monkeypatch.setattr(social_publish, "INSTAGRAM_BUSINESS_ID", "67890")
    monkeypatch.setattr(social_publish, "INSTAGRAM_ACCESS_TOKEN", "test-token")
    with pytest.raises(RuntimeError, match="localhost"):
        social_publish.upload_to_instagram("http://localhost:5000/car.jpg")


def test_upload_to_instagram_success(monkeypatch):
    monkeypatch.setattr(social_publish, "INSTAGRAM_BUSINESS_ID", "67890")
    monkeypatch.setattr(social_publish, "INSTAGRAM_ACCESS_TOKEN", "test-token")
    monkeypatch.setattr(
        social_publish, "generate_social_caption", lambda record: "IG caption"
    )
    calls = []

    def fake_post(url, data=None, params=None, timeout=None):
        calls.append((url, data))
        if url.endswith("/media"):
            return FakeResponse(200, {"id": "creation1"})
        return FakeResponse(200, {"id": "media1"})

    monkeypatch.setattr(social_publish.requests, "post", fake_post)
    result = social_publish.upload_to_instagram("https://example.com/car.jpg")
    assert result["caption"] == "IG caption"
    assert result["publish_response"]["id"] == "media1"
    assert calls[0][1] == {
        "image_url": "https://example.com/car.jpg",
        "caption": "IG caption",
    }
    assert calls[1][1] == {"creation_id": "creation1"}
