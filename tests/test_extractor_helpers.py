import json

import pytest

import extractor


def test_env_flag_parsing(monkeypatch):
    monkeypatch.setenv("SOME_FLAG", "true")
    assert extractor._env_flag("SOME_FLAG") is True
    monkeypatch.setenv("SOME_FLAG", "0")
    assert extractor._env_flag("SOME_FLAG") is False
    monkeypatch.delenv("SOME_FLAG")
    assert extractor._env_flag("SOME_FLAG", "1") is True
    assert extractor._env_flag("SOME_FLAG") is False


def test_extract_json_block_plain():
    assert extractor._extract_json_block('{"Model": "Golf"}') == '{"Model": "Golf"}'


def test_extract_json_block_embedded_in_text():
    text = 'Here is the result: {"Model": "Golf", "Price": "10.000"} done'
    assert extractor._extract_json_block(text) == '{"Model": "Golf", "Price": "10.000"}'


def test_extract_json_block_empty_and_missing():
    assert extractor._extract_json_block("") is None
    assert extractor._extract_json_block("no json here") is None


def test_sanitize_record_fills_missing_and_strips():
    record = extractor.sanitize_record({"Model": "  Golf GTI ", "Price": None})
    assert record["Model"] == "Golf GTI"
    assert record["Price"] == ""
    assert record["Mileage"] == ""
    assert set(record) == {
        "Model",
        "Price",
        "Mileage",
        "First Registration",
        "Equipment",
        "Salesperson",
    }


def test_wrap_text_respects_max_chars():
    lines = extractor.wrap_text("one two three four five six", max_chars=10)
    assert lines
    assert all(len(line) <= 10 for line in lines)
    assert " ".join(lines) == "one two three four five six"


def test_hex_to_rgb_valid_and_fallback():
    assert extractor._hex_to_rgb("#1B1F2A", (0, 0, 0)) == (27, 31, 42)
    assert extractor._hex_to_rgb("fff", (0, 0, 0)) == (255, 255, 255)
    assert extractor._hex_to_rgb("not-a-color", (1, 2, 3)) == (1, 2, 3)
    assert extractor._hex_to_rgb("", (1, 2, 3)) == (1, 2, 3)


def test_rgb_float_conversion():
    assert extractor._rgb((255, 0, 128)) == (1.0, 0.0, 128 / 255)


def test_aspect_ratio_from_size():
    assert extractor.aspect_ratio_from_size((1080, 1080)) == "1:1"
    assert extractor.aspect_ratio_from_size((1200, 628)) == "16:9"
    assert extractor.aspect_ratio_from_size((628, 1200)) == "9:16"
    assert extractor.aspect_ratio_from_size((100, 0)) == "1:1"


def test_build_api_prompt_includes_record_fields():
    record = extractor.sanitize_record({"Model": "Golf", "Price": "10.000 EUR"})
    prompt = extractor.build_api_prompt(record, "facebook")
    assert "Vehicle model: Golf" in prompt
    assert "Headline price: 10.000 EUR" in prompt
    assert "Channel: facebook" in prompt


def test_request_options_default_and_override():
    assert extractor._request_options() == {"timeout": extractor.TEXT_MODEL_TIMEOUT}
    assert extractor._request_options(5) == {"timeout": 5}


def test_require_api_key_missing_raises(monkeypatch):
    monkeypatch.setattr(extractor, "GEMINI_API_KEY", "")
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY is not set"):
        extractor._require_api_key()


def test_require_api_key_present(monkeypatch):
    monkeypatch.setattr(extractor, "GEMINI_API_KEY", "test-key")
    assert extractor._require_api_key() == "test-key"


def test_ensure_directories_creates_paths(tmp_path):
    target = tmp_path / "a" / "b"
    extractor.ensure_directories(target)
    assert target.is_dir()


def test_persist_structured_data_writes_json(tmp_path, monkeypatch):
    monkeypatch.setattr(extractor, "WRITE_XLSX_EXPORT", False)
    record = extractor.sanitize_record({"Model": "Golf"})
    extractor.persist_structured_data(record, tmp_path)
    data = json.loads((tmp_path / "vehicle_info.json").read_text(encoding="utf-8"))
    assert data["Model"] == "Golf"
    assert not (tmp_path / "vehicle_info.xlsx").exists()
