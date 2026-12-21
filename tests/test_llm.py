"""Chọn hãng AI (Claude / Gemini / DeepSeek) và đọc kết quả của từng hãng (không gọi mạng)."""

import pytest

from nganhangde import aigen, llm


@pytest.fixture
def keys(monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GEMINI_API_KEY", "GOOGLE_API_KEY", "DEEPSEEK_API_KEY",
              "NHD_MODEL", "NHD_GEMINI_MODELS", "NHD_DEEPSEEK_MODELS", "NHD_CLAUDE_MODELS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(llm, "CONFIG", {})
    return monkeypatch


def test_provider_and_available(keys):
    assert llm.provider_of("gemini-3.6-flash") == "gemini"
    assert llm.provider_of("deepseek-v4-pro") == "deepseek"
    assert llm.provider_of("claude-opus-5-5") == "claude"
    assert llm.available_models() == []
    keys.setenv("DEEPSEEK_API_KEY", "x")
    keys.setenv("NHD_DEEPSEEK_MODELS", "deepseek-a, deepseek-b")
    assert [m.id for m in llm.available_models()] == ["deepseek-a", "deepseek-b"]
    # NHD_MODEL là Claude nhưng không có khoá Claude: mặc định chuyển sang hãng có khoá
    assert llm.default_model() == "deepseek-a"
    assert aigen.model_name() == "deepseek-a"
    with aigen.using_model("deepseek-b"):
        assert aigen.model_name() == "deepseek-b"
    with pytest.raises(aigen.GenError):
        with aigen.using_model("gemini-3.6-flash"):  # có trong danh sách nhưng chưa có khoá
            pass
    with pytest.raises(aigen.GenError):
        with aigen.using_model("khong-co"):
            pass


def test_gemini_and_deepseek_parse(keys):
    keys.setenv("GEMINI_API_KEY", "g")
    keys.setenv("DEEPSEEK_API_KEY", "d")
    seen = []

    def fake_post(url, body, headers, name):
        seen.append((url, body, headers))
        if name == "Gemini":
            return {"candidates": [{"content": {"parts": [{"text": "nghĩ", "thought": True}, {"text": "KẾT QUẢ"}]},
                                    "finishReason": "STOP"}],
                    "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5, "thoughtsTokenCount": 2},
                    "modelVersion": "gemini-3.6-flash"}
        return {"choices": [{"message": {"content": "XONG"}, "finish_reason": "length"}],
                "usage": {"prompt_tokens": 7, "completion_tokens": 3}, "model": "deepseek-v4-pro"}

    keys.setattr(llm, "_post", fake_post)
    text, usage = aigen.call_model("HỆ THỐNG", "YÊU CẦU", "gemini-3.6-flash")
    assert text == "KẾT QUẢ" and usage["output_tokens"] == 7 and usage["stop_reason"] == "STOP"
    assert "gemini-3.6-flash:generateContent" in seen[0][0] and seen[0][2]["x-goog-api-key"] == "g"
    assert seen[0][1]["systemInstruction"]["parts"][0]["text"] == "HỆ THỐNG"
    text, usage = aigen.call_model("HỆ THỐNG", "YÊU CẦU", "deepseek-v4-pro")
    assert text == "XONG" and usage["stop_reason"] == "max_tokens"
    assert seen[1][1]["messages"][0] == {"role": "system", "content": "HỆ THỐNG"}
    assert seen[1][2]["Authorization"] == "Bearer d"

    def broken(url, body, headers, name):
        raise llm.LLMError(f"{name} hỏng")

    keys.setattr(llm, "_post", broken)
    with pytest.raises(aigen.GenError, match="DeepSeek hỏng"):
        aigen.call_model("s", "u", "deepseek-v4-pro")


def test_keys_from_web(keys, db_url, tmp_path):
    from fastapi.testclient import TestClient

    from nganhangde.api import create_app

    keys.setenv("NHD_FILES", str(tmp_path / "files"))
    keys.setenv("DEEPSEEK_API_KEY", "khoa-tu-env-1234")
    c = TestClient(create_app(db_url))
    c.post("/api/auth/setup", json={"username": "admin", "password": "matkhau-admin"})
    r = c.get("/api/settings/ai").json()
    ds = next(p for p in r["providers"] if p["id"] == "deepseek")
    assert ds["source"] == "env" and ds["hint"] == "…1234"
    assert "khoa-tu-env" not in str(r)  # không lộ khoá
    r = c.put("/api/settings/ai", json={"provider": "gemini", "key": "AIza-khoa-web-9876", "models": "gemini-x, gemini-y"})
    assert r.status_code == 200, r.text
    g = next(p for p in r.json()["providers"] if p["id"] == "gemini")
    assert g["source"] == "web" and g["hint"] == "…9876" and g["models"] == ["gemini-x", "gemini-y"]
    assert llm.api_key("gemini") == "AIza-khoa-web-9876"
    assert {m["id"] for m in r.json()["available"]} >= {"gemini-x", "deepseek-flash"}
    assert c.put("/api/settings/ai", json={"provider": "gemini", "models": "deepseek-z"}).status_code == 422
    assert c.put("/api/settings/ai", json={"provider": "gemini", "key": "a b"}).status_code == 422
    r = c.put("/api/settings/ai", json={"default": "gemini-y"}).json()
    assert r["effective"] == "gemini-y" and aigen.model_name() == "gemini-y"
    # tải lại ứng dụng (khởi động lại máy chủ) vẫn còn khoá; sao lưu không có bảng ai_config
    llm.CONFIG.clear()
    c2 = TestClient(create_app(db_url))
    c2.post("/api/auth/login", json={"username": "admin", "password": "matkhau-admin"})
    assert llm.api_key("gemini") == "AIza-khoa-web-9876"
    from nganhangde import backup
    assert "ai_config" not in [t.name for t in backup.tables()]
    # xoá khoá web: về biến môi trường (không có thì hết)
    r = c2.put("/api/settings/ai", json={"provider": "gemini", "key": ""}).json()
    assert next(p for p in r["providers"] if p["id"] == "gemini")["source"] is None


def test_hidden_chars_and_errors(keys, db_url, tmp_path):
    from fastapi.testclient import TestClient

    from nganhangde.api import create_app

    keys.setenv("NHD_FILES", str(tmp_path / "files"))
    c = TestClient(create_app(db_url))
    c.post("/api/auth/setup", json={"username": "admin", "password": "matkhau-admin"})
    r = c.put("/api/settings/ai", json={"provider": "gemini", "key": "\ufeffAIza-khoa\u200b-web-9876 \n"})
    assert r.status_code == 200, r.text
    assert llm.api_key("gemini") == "AIza-khoa-web-9876"

    def boom(url, body, headers, name):
        raise RuntimeError("đứt kết nối")

    keys.setattr(llm, "urllib", type("U", (), {"request": type("R", (), {"Request": lambda *a, **k: None,
                                                                         "urlopen": lambda *a, **k: boom(1, 2, 3, 4)}),
                                               "error": llm.urllib.error}))
    r = c.post("/api/settings/ai/test", json={"provider": "gemini"})
    assert r.status_code == 422 and "RuntimeError" in r.json()["detail"]
