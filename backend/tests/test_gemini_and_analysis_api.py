"""Tests for GeminiLLMProvider (mocked SDK) and FastAPI analysis endpoints."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.api.v1.analysis import get_analysis_service
from app.core.config import Settings, get_settings
from app.main import app
from app.services.ai.factory import get_llm_provider
from app.services.ai.gemini import (
    AIConfigurationError,
    AIProviderError,
    GeminiLLMProvider,
)
from app.services.analysis.analyzer import PolicyAnalysisService

client = TestClient(app)


# ── Mock Google GenAI SDK client ──────────────────────────────────────────────


class _FakeAsyncModels:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.calls: list[dict[str, Any]] = []

    async def generate_content(self, *, model: str, contents: str, config: Any) -> Any:
        self.calls.append({"model": model, "contents": contents, "config": config})
        result = self._handler(model=model, contents=contents, config=config)
        if asyncio.iscoroutine(result):
            return await result
        return result


class _FakeGenAIClient:
    def __init__(self, handler) -> None:
        self.models_mock = _FakeAsyncModels(handler)
        self.aio = SimpleNamespace(models=self.models_mock)


def _make_pdf_bytes(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 100), text, fontsize=11)
    return doc.tobytes()


# ── GeminiLLMProvider unit tests (mocked SDK) ─────────────────────────────────


class TestGeminiProvider:
    def test_missing_api_key_raises_configuration_error(self):
        with pytest.raises(AIConfigurationError, match="API key"):
            GeminiLLMProvider(api_key="   ", model="gemini-2.5-flash")

    def test_model_name_prefix_normalisation(self):
        """GeminiLLMProvider must add 'models/' prefix when missing."""
        provider_no_prefix = GeminiLLMProvider(
            api_key="k", model="gemini-3.5-flash", client=object()
        )
        assert provider_no_prefix.model == "models/gemini-3.5-flash"

        provider_with_prefix = GeminiLLMProvider(
            api_key="k", model="models/gemini-3.5-flash", client=object()
        )
        assert provider_with_prefix.model == "models/gemini-3.5-flash"

    def test_factory_raises_when_provider_disabled_or_key_missing(self):
        disabled = Settings(ai_provider="none")
        with pytest.raises(AIConfigurationError, match="No AI provider"):
            get_llm_provider(disabled)

        missing_key = Settings(ai_provider="gemini", gemini_api_key="", ai_api_key="")
        with pytest.raises(AIConfigurationError, match="API key"):
            get_llm_provider(missing_key)

    async def test_generate_structured_parses_json_response(self):
        expected = {
            "summary": "Collects email.",
            "findings": [],
            "missing_disclosures": [],
            "warnings": [],
        }
        fake_client = _FakeGenAIClient(
            lambda **_: SimpleNamespace(text=json.dumps(expected), parsed=None)
        )
        provider = GeminiLLMProvider(
            api_key="test-key",
            model="gemini-2.5-flash",
            client=fake_client,
        )

        out = await provider.generate_structured(
            system_prompt="Be grounded.",
            user_prompt="Policy text",
            response_schema={"type": "object"},
        )

        assert out == expected
        call = fake_client.models_mock.calls[0]
        assert call["model"] == "models/gemini-2.5-flash"
        assert call["config"].response_mime_type == "application/json"
        assert call["config"].temperature == 0.0

    async def test_generate_text_returns_stripped_text(self):
        fake_client = _FakeGenAIClient(
            lambda **_: SimpleNamespace(text="  Grounded answer.  ")
        )
        provider = GeminiLLMProvider(
            api_key="test-key",
            model="gemini-2.5-flash",
            client=fake_client,
        )

        text = await provider.generate_text(
            system_prompt="Summarize.",
            user_prompt="Policy text",
        )
        assert text == "Grounded answer."

    async def test_malformed_json_and_empty_response_raise_provider_error(self):
        bad_json = _FakeGenAIClient(lambda **_: SimpleNamespace(text="{not json", parsed=None))
        provider_bad = GeminiLLMProvider(api_key="k", client=bad_json)
        with pytest.raises(AIProviderError, match="malformed JSON"):
            await provider_bad.generate_structured(
                system_prompt="s",
                user_prompt="u",
                response_schema={},
            )

        empty_resp = _FakeGenAIClient(lambda **_: SimpleNamespace(text="   ", parsed=None))
        provider_empty = GeminiLLMProvider(api_key="k", client=empty_resp)
        with pytest.raises(AIProviderError, match="empty"):
            await provider_empty.generate_text(system_prompt="s", user_prompt="u")

    async def test_timeout_and_sdk_exception_raise_provider_error_without_leaking_key(self):
        async def slow_handler(**_):
            await asyncio.sleep(0.2)
            return SimpleNamespace(text="late")

        slow_client = _FakeGenAIClient(slow_handler)
        provider = GeminiLLMProvider(
            api_key="super-secret-key",
            timeout_seconds=0.02,
            client=slow_client,
        )
        with pytest.raises(AIProviderError, match="timed out") as exc_info:
            await provider.generate_text(system_prompt="s", user_prompt="u")
        assert "super-secret-key" not in str(exc_info.value)

        def boom_handler(**_):
            raise RuntimeError("secret-boom")

        boom_client = _FakeGenAIClient(boom_handler)
        provider_boom = GeminiLLMProvider(api_key="super-secret-key", client=boom_client)
        with pytest.raises(AIProviderError) as exc_info2:
            await provider_boom.generate_text(system_prompt="s", user_prompt="u")
        assert "super-secret-key" not in str(exc_info2.value)

    async def test_api_error_503_surfaces_status_code_without_leaking_key(self):
        from google.genai import errors as genai_errors

        def unavailable_handler(**_):
            raise genai_errors.ServerError(
                503,
                {"error": {"code": 503, "message": "Model overloaded", "status": "UNAVAILABLE"}},
                None,
            )

        client_503 = _FakeGenAIClient(unavailable_handler)
        provider = GeminiLLMProvider(
            api_key="super-secret-key",
            model="gemini-3.5-flash",
            client=client_503,
        )
        with pytest.raises(AIProviderError, match="status 503") as exc_info:
            await provider.generate_structured(
                system_prompt="s",
                user_prompt="u",
                response_schema={"type": "object"},
            )
        assert "super-secret-key" not in str(exc_info.value)


# ── FastAPI analysis endpoint tests ───────────────────────────────────────────


class TestAnalysisApiEndpoints:
    def _override_with_sdk_payload(
        self,
        payload: dict[str, Any] | str,
        *,
        max_input_chars: int = 200_000,
        raise_error: Exception | None = None,
    ) -> None:
        def handler(**_):
            if raise_error is not None:
                raise raise_error
            if isinstance(payload, str):
                return SimpleNamespace(text=payload, parsed=None)
            return SimpleNamespace(text=json.dumps(payload), parsed=None)

        fake_client = _FakeGenAIClient(handler)
        provider = GeminiLLMProvider(
            api_key="test-key",
            model="gemini-2.5-flash",
            client=fake_client,
        )
        service = PolicyAnalysisService(provider, max_input_chars=max_input_chars)
        app.dependency_overrides[get_analysis_service] = lambda: service

    def teardown_method(self):
        app.dependency_overrides.clear()

    def test_paste_and_analyze_returns_verified_offsets_and_rejects_fabricated_quote(self):
        policy_text = (
            "# Data Collection\n\n"
            "We collect your email address and usage logs when you register."
        )
        self._override_with_sdk_payload(
            {
                "summary": "Collects email and usage logs.",
                "findings": [
                    {
                        "category": "data_collection",
                        "title": "Email and logs collected",
                        "summary": "Collects email address and usage logs.",
                        "disclosure_status": "disclosed",
                        "evidence": [
                            {"quote": "We collect your email address and usage logs when you register."}
                        ],
                    },
                    {
                        "category": "security",
                        "title": "Fabricated security claim",
                        "summary": "Claims SOC2 certification.",
                        "disclosure_status": "disclosed",
                        "evidence": [{"quote": "We are SOC2 Type II certified."}],
                    },
                ],
                "missing_disclosures": [
                    {
                        "category": "data_retention",
                        "topic": "Retention duration",
                        "description": "No retention timeframe is specified.",
                        "status": "not_mentioned",
                    }
                ],
                "warnings": [],
            }
        )

        resp = client.post(
            "/api/v1/analysis/paste",
            json={"text": policy_text, "title": "Test Policy"},
        )
        assert resp.status_code == 200
        body = resp.json()
        plain = body["extraction"]["plain_text"]
        analysis = body["analysis"]

        assert analysis["document_title"] == "Test Policy"
        assert len(analysis["findings"]) == 1
        ev = analysis["findings"][0]["evidence"][0]
        assert plain[ev["start_offset"] : ev["end_offset"]] == ev["quote"]
        assert ev["section_id"] == "sec-0001"
        assert ev["heading"] == "Data Collection"
        assert any("Fabricated security claim" in w for w in analysis["warnings"])

    def test_multi_section_paste_endpoint_verifies_without_section_metadata(self):
        policy_text = (
            "# 1. Data Collection\n\n"
            "We collect your email address when you sign up.\n\n"
            "# 2. Cookies\n\n"
            "We use session cookies to keep you signed in.\n\n"
            "# 3. Data Retention\n\n"
            "We delete inactive accounts after 12 months."
        )
        captured_schemas: list[Any] = []

        def handler(**kwargs):
            captured_schemas.append(kwargs["config"].response_json_schema)
            payload = {
                "summary": "Collects email, uses session cookies, and deletes inactive accounts after 12 months.",
                "findings": [
                    {
                        "category": "data_collection",
                        "title": "Email collection",
                        "summary": "Collects email at signup.",
                        "disclosure_status": "disclosed",
                        "evidence": [{"quote": "We collect your email address when you sign up."}],
                    },
                    {
                        "category": "cookies_tracking",
                        "title": "Session cookies",
                        "summary": "Uses session cookies.",
                        "disclosure_status": "disclosed",
                        "evidence": [{"quote": "We use session cookies to keep you signed in."}],
                    },
                    {
                        "category": "data_retention",
                        "title": "12-month inactivity deletion",
                        "summary": "Deletes inactive accounts after 12 months.",
                        "disclosure_status": "disclosed",
                        "evidence": [{"quote": "We delete inactive accounts after 12 months."}],
                    },
                ],
                "missing_disclosures": [],
                "warnings": [],
            }
            return SimpleNamespace(text=json.dumps(payload), parsed=None)

        fake_client = _FakeGenAIClient(handler)
        provider = GeminiLLMProvider(api_key="test-key", model="gemini-3.5-flash", client=fake_client)
        app.dependency_overrides[get_analysis_service] = lambda: PolicyAnalysisService(provider)

        resp = client.post("/api/v1/analysis/paste", json={"text": policy_text})
        assert resp.status_code == 200

        evidence_props = captured_schemas[0]["$defs"]["_ProposedEvidence"]["properties"]
        assert "preferred_section_id" not in evidence_props
        assert "occurrence_index" not in evidence_props

        analysis = resp.json()["analysis"]
        assert len(analysis["findings"]) == 3
        assert [f["evidence"][0]["section_id"] for f in analysis["findings"]] == [
            "sec-0001",
            "sec-0002",
            "sec-0003",
        ]

    def test_upload_pdf_and_analyze_preserves_page_metadata(self):
        pdf_bytes = _make_pdf_bytes(
            "We collect your email address to deliver our privacy service."
        )
        self._override_with_sdk_payload(
            {
                "summary": "Collects email address.",
                "findings": [
                    {
                        "category": "data_collection",
                        "title": "Email collected",
                        "summary": "Collects email address.",
                        "disclosure_status": "disclosed",
                        "evidence": [{"quote": "We collect your email address"}],
                    }
                ],
                "missing_disclosures": [],
                "warnings": [],
            }
        )

        resp = client.post(
            "/api/v1/analysis/upload",
            data={"title": "PDF Policy"},
            files={"file": ("policy.pdf", pdf_bytes, "application/pdf")},
        )
        assert resp.status_code == 200
        body = resp.json()
        ev = body["analysis"]["findings"][0]["evidence"][0]
        assert ev["page"] == 1
        assert (
            body["extraction"]["plain_text"][ev["start_offset"] : ev["end_offset"]]
            == ev["quote"]
        )

    def test_missing_credentials_returns_503(self, monkeypatch):
        monkeypatch.setenv("AI_PROVIDER", "gemini")
        monkeypatch.setenv("GEMINI_API_KEY", "")
        monkeypatch.setenv("AI_API_KEY", "")
        get_settings.cache_clear()
        try:
            resp = client.post(
                "/api/v1/analysis/paste",
                json={"text": "We collect your email address."},
            )
            assert resp.status_code == 503
            assert "API key" in resp.json()["detail"]
        finally:
            get_settings.cache_clear()

    def test_invalid_model_output_and_provider_error_return_502(self):
        self._override_with_sdk_payload("{invalid-json")
        resp_bad = client.post(
            "/api/v1/analysis/paste",
            json={"text": "We collect your email address."},
        )
        assert resp_bad.status_code == 502

        self._override_with_sdk_payload(
            {"summary": "Ok", "findings": [{"category": "invalid_cat", "title": "x", "summary": "y", "disclosure_status": "disclosed", "evidence": []}]}
        )
        resp_schema = client.post(
            "/api/v1/analysis/paste",
            json={"text": "We collect your email address."},
        )
        assert resp_schema.status_code == 502

    def test_upstream_timeout_during_structured_generation_returns_502(self):
        async def stalled_handler(**_):
            await asyncio.sleep(0.2)
            return SimpleNamespace(text="{}", parsed=None)

        fake_client = _FakeGenAIClient(stalled_handler)
        provider = GeminiLLMProvider(
            api_key="test-key",
            model="gemini-3.5-flash",
            timeout_seconds=0.02,
            client=fake_client,
        )
        app.dependency_overrides[get_analysis_service] = lambda: PolicyAnalysisService(provider)

        resp = client.post(
            "/api/v1/analysis/paste",
            json={"text": "We collect your email address when you register."},
        )
        assert resp.status_code == 502
        assert "timed out" in resp.json()["detail"].lower()

    def test_oversized_document_returns_413_without_truncation(self):
        self._override_with_sdk_payload({}, max_input_chars=10)
        resp = client.post(
            "/api/v1/analysis/paste",
            json={"text": "This policy text is longer than ten characters."},
        )
        assert resp.status_code == 413

    def test_scanned_pdf_returns_422_when_no_text_extracted(self):
        doc = pymupdf.open()
        doc.new_page()
        blank_pdf = doc.tobytes()
        doc.close()

        self._override_with_sdk_payload({})
        resp = client.post(
            "/api/v1/analysis/upload",
            files={"file": ("blank.pdf", blank_pdf, "application/pdf")},
        )
        assert resp.status_code == 422

    def test_fastapi_di_resolves_gemini_provider_from_any_working_directory(
        self, monkeypatch, tmp_path
    ):
        """Regression test: FastAPI Depends(get_settings) -> get_analysis_service resolves
        GeminiLLMProvider even when CWD is outside backend/ (e.g. monorepo root).
        """
        policy_text = "We collect your email address to operate our service."
        sdk_payload = {
            "summary": "Collects email address.",
            "findings": [
                {
                    "category": "data_collection",
                    "title": "Email collected",
                    "summary": "Collects email address.",
                    "disclosure_status": "disclosed",
                    "evidence": [{"quote": "We collect your email address"}],
                }
            ],
            "missing_disclosures": [],
            "warnings": [],
        }
        fake_client = _FakeGenAIClient(
            lambda **_: SimpleNamespace(text=json.dumps(sdk_payload), parsed=None)
        )

        # Mock only the SDK client constructor so full FastAPI DI + get_llm_provider runs.
        monkeypatch.setattr(
            "app.services.ai.gemini.genai.Client",
            lambda api_key: fake_client,
        )
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("AI_PROVIDER", "gemini")
        monkeypatch.setenv("GEMINI_API_KEY", "test-di-key")
        monkeypatch.setenv("GEMINI_MODEL", "gemini-3.8-flash")
        get_settings.cache_clear()
        try:
            resp = client.post(
                "/api/v1/analysis/paste",
                json={"text": policy_text},
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["analysis"]["findings"][0]["title"] == "Email collected"
            assert fake_client.models_mock.calls[0]["model"] == "models/gemini-3.8-flash"
        finally:
            get_settings.cache_clear()

    def test_settings_resolves_backend_env_file_regardless_of_cwd(
        self, monkeypatch, tmp_path
    ):
        """Regression test: Settings() resolves backend/.env even when CWD is elsewhere."""
        from app.core.config import _BACKEND_ENV_FILE

        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("AI_PROVIDER", raising=False)
        get_settings.cache_clear()
        try:
            if _BACKEND_ENV_FILE.exists():
                settings = get_settings()
                assert settings.ai_provider != ""
        finally:
            get_settings.cache_clear()
