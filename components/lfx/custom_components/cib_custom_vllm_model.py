"""CIBCustomvLLMModel — vLLM через Tyk/EPA для lfx (переменные окружения VLLM_* и EPA__*)."""

from __future__ import annotations

from _vllm_tyk_lib import vllm_call
from _vllm_tyk_lib.epa import (
    chat_openai_epa_kwargs,
    epa_bearer_headers,
    fetch_vllm_epa_access_token_sync,
    mask_sensitive_value,
    vllm_uses_epa_auth,
)
from _vllm_tyk_lib.rate_limit import create_rate_limit_http_async_client, create_rate_limit_http_client
from _vllm_tyk_lib.tyk_settings import VllmTykSettings, get_vllm_tyk_settings
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from lfx.base.models.model import LCModelComponent
from lfx.field_typing import LanguageModel
from lfx.field_typing.range_spec import RangeSpec
from lfx.io import DropdownInput, IntInput, MessageInput, MultilineInput, SliderInput
from lfx.log.logger import logger
from lfx.schema.message import Message

_NO_THINK_MODEL_ID = "Qwen3"
_THINKING_MODELS = (_NO_THINK_MODEL_ID,)


def _model_needs_no_think(model_name: str) -> bool:
    """Qwen3-модели возвращают reasoning-блоки — thinking отключаем."""
    return any(marker in model_name for marker in _THINKING_MODELS)


def _node_vertex_id(self: object) -> str:
    """Id вершины компонента (для логов)."""
    return str(getattr(self, "_id", "") or getattr(self, "id", "") or "").strip()


class CIBCustomvLLMModelComponent(LCModelComponent):
    """vLLM через Tyk/EPA: EPA access_token, RPS-лимит, retry, прямые HTTP-вызовы."""

    display_name = "CIB Custom vLLM (Tyk)"
    description = "Запрос к vLLM через Tyk-шлюз с EPA-аутентификацией (VLLM_*, EPA__* из окружения)."
    icon = "vLLM"
    name = "CIBCustomvLLMModel"

    inputs = [
        DropdownInput(
            name="model_name",
            display_name="Model Name",
            options=["Click to fetch models..."],
            advanced=False,
            refresh_button=True,
            real_time_refresh=True,
            info="Имя модели (или задаётся VLLM_MODEL_NAME в окружении).",
        ),
        MessageInput(
            name="input_value",
            display_name="Input",
            info="Текст, передаваемый модели.",
        ),
        MultilineInput(
            name="system_message",
            display_name="System Message",
            info="Системное сообщение, задающее поведение ассистента.",
            advanced=False,
        ),
        SliderInput(
            name="temperature",
            display_name="Temperature",
            value=0.1,
            info="Случайность ответа",
            range_spec=RangeSpec(min=0, max=2, step=0.01),
            advanced=True,
        ),
        IntInput(
            name="max_tokens",
            display_name="Max tokens",
            value=4000,
            advanced=True,
            real_time_refresh=True,
        ),
    ]

    def _resolved_model_name(self, settings: VllmTykSettings) -> str:
        """Модель: VLLM_MODEL_NAME из окружения, иначе из настроек узла."""
        if settings.vllm_model_name:
            return settings.vllm_model_name
        node_model = str(self.model_name or "").strip()
        if node_model:
            return node_model
        msg = "VLLM_MODEL_NAME не задан и model_name в узле пуст"
        raise ValueError(msg)

    def _fetch_models_from_api(self, api_url: str) -> list[str]:
        """Запрашивает список моделей у OpenAI-совместимого endpoint /models."""
        import requests

        settings = get_vllm_tyk_settings()
        base = api_url.rstrip("/")
        headers: dict[str, str] = {}
        if vllm_uses_epa_auth(settings):
            token = fetch_vllm_epa_access_token_sync(settings)
            headers = epa_bearer_headers(token)
        else:
            api_key = settings.vllm_api_key.get_secret_value()
            if api_key:
                headers = {"Authorization": f"Bearer {api_key}"}
        try:
            models_url = f"{base}/models"
            resp = requests.get(models_url, headers=headers, timeout=5, verify=settings.vllm_ssl_verify)
            logger.info(
                "CIBCustomvLLMModel: запрошен список моделей",
                models_url=models_url,
                http_status=resp.status_code,
                authorization=mask_sensitive_value(headers.get("Authorization", "")),
            )
            resp.raise_for_status()
            models = [m["id"] for m in resp.json().get("data", [])]
            logger.info("CIBCustomvLLMModel: список моделей получен", model_count=len(models), model_names=models)
            return models
        except Exception as exc:
            logger.warning(
                "Не удалось получить список моделей с {base}/models",
                base=base,
                error_type=type(exc).__name__,
                error=str(exc),
            )
            return []

    def update_build_config(self, build_config: dict, field_value: str, field_name: str | None = None) -> dict:
        """Подгружает список моделей в dropdown при открытии карточки узла."""
        del field_value
        if field_name in ("model_name", None):
            settings = get_vllm_tyk_settings()
            api_url = settings.vllm_api_base.rstrip("/")
            if not api_url:
                return build_config
            models = self._fetch_models_from_api(api_url)
            if not models:
                return build_config
            try:
                build_config["model_name"]["options"] = models
            except (KeyError, IndexError) as exc:
                logger.warning(
                    "Не удалось обновить build_config списка моделей",
                    field_name=field_name,
                    error_type=type(exc).__name__,
                    error=str(exc),
                )
        return build_config

    async def text_response(self) -> Message:
        """Ответ модели: прямой HTTP-вызов vLLM через Tyk (обход потери content в LangChain)."""
        settings = get_vllm_tyk_settings()
        model_name = self._resolved_model_name(settings)
        node_id = _node_vertex_id(self)
        input_text = vllm_call.apply_no_think_prompt(str(self.input_value or "").strip())
        system_text = str(self.system_message or "").strip()
        configured_max_tokens = int(self.max_tokens or 4000)

        llm_messages: list[SystemMessage | HumanMessage] = []
        if system_text:
            llm_messages.append(SystemMessage(content=system_text))
        llm_messages.append(HumanMessage(content=input_text))
        logger.info(
            "CIBCustomvLLMModel: отправляем запрос в vLLM через Tyk",
            node_id=node_id,
            model=model_name,
            api_base=settings.vllm_api_base,
            auth_mode="epa" if vllm_uses_epa_auth(settings) else "api_key",
            input_chars=len(input_text),
            system_chars=len(system_text),
            max_tokens=configured_max_tokens,
        )
        cleaned = await vllm_call.ainvoke_vllm_chat_http(
            settings,
            vllm_call.VllmTykChatRequest(
                user_message=input_text,
                system_message=system_text,
                max_tokens=configured_max_tokens,
                temperature=self.temperature if self.temperature is not None else 0.1,
                enable_thinking=_model_needs_no_think(model_name),
            ),
        )
        result = Message(text=cleaned)
        logger.info(
            "CIBCustomvLLMModel: ответ получен",
            node_id=node_id,
            model=model_name,
            output_chars=len(cleaned),
        )
        self.status = result
        return result

    def build_model(self) -> LanguageModel:
        """ChatOpenAI для Tyk-контура: EPA api_key, RPS-лимит в http-клиентах."""
        settings = get_vllm_tyk_settings()
        model_name = self._resolved_model_name(settings)
        node_id = _node_vertex_id(self)
        logger.info(
            "CIBCustomvLLMModel: сборка ChatOpenAI",
            node_id=node_id,
            model=model_name,
            api_base=settings.vllm_api_base,
            auth_mode="epa" if vllm_uses_epa_auth(settings) else "api_key",
        )
        openai_kwargs: dict[str, object] = {
            "model_name": model_name,
            "base_url": settings.vllm_api_base.rstrip("/"),
            "temperature": self.temperature if self.temperature is not None else 0.1,
            "max_tokens": self.max_tokens or None,
            "max_retries": settings.vllm_llm_retry_attempts,
        }
        if _model_needs_no_think(model_name):
            openai_kwargs["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
        if vllm_uses_epa_auth(settings):
            token = fetch_vllm_epa_access_token_sync(settings)
            openai_kwargs.update(chat_openai_epa_kwargs(settings, token))
        else:
            api_key = settings.vllm_api_key.get_secret_value()
            if api_key:
                openai_kwargs["api_key"] = api_key
        openai_kwargs["http_client"] = create_rate_limit_http_client(settings, settings.vllm_ssl_verify)
        openai_kwargs["http_async_client"] = create_rate_limit_http_async_client(settings, settings.vllm_ssl_verify)
        return ChatOpenAI(**openai_kwargs)

    def _get_exception_message(self, e: Exception) -> str | None:
        """Достаёт message из BadRequestError OpenAI-SDK."""
        try:
            from openai import BadRequestError
        except ImportError:
            return None
        if isinstance(e, BadRequestError):
            message = e.body.get("message")
            if isinstance(message, str) and message:
                return message
        return None
