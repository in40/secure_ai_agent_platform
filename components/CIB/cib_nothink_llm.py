"""CIBNoThinkLLM — vLLM через Tyk/EPA с принудительным enable_thinking=False (backend + UI)."""

from __future__ import annotations

from _vllm_tyk_lib import vllm_call
from _vllm_tyk_lib.epa import chat_openai_epa_kwargs, fetch_vllm_epa_access_token_sync, vllm_uses_epa_auth
from _vllm_tyk_lib.rate_limit import create_rate_limit_http_async_client, create_rate_limit_http_client
from _vllm_tyk_lib.tyk_settings import VllmTykSettings, get_vllm_tyk_settings
from langchain_openai import ChatOpenAI
from langflow.base.models import LCModelComponent
from langflow.field_typing import LanguageModel
from langflow.field_typing.range_spec import RangeSpec
from langflow.inputs.inputs import IntInput, SliderInput, StrInput
from langflow.logging.logger import logger
from langflow.schema.message import Message


class CIBNoThinkLLMComponent(LCModelComponent):
    """OpenAI-совместимая модель через Tyk/EPA с отключённым reasoning (Qwen3 /no_think)."""

    display_name = "CIB NoThink LLM (Tyk)"
    description = "Запрос к vLLM через Tyk/EPA с отключённым thinking (VLLM_*, EPA__* из окружения)."
    icon = "Brain"
    name = "CIBNoThinkLLM"

    inputs = [
        *LCModelComponent.get_base_inputs(),
        StrInput(name="model_name", display_name="Model Name", value="", advanced=True),
        SliderInput(
            name="temperature",
            display_name="Temperature",
            value=0.1,
            range_spec=RangeSpec(min=0.0, max=2.0, step=0.01),
        ),
        IntInput(
            name="max_tokens",
            display_name="Max Tokens",
            advanced=True,
            range_spec=RangeSpec(min=0, max=128000),
        ),
    ]

    def _node_id(self) -> str:
        """Id вершины компонента (для логов)."""
        return str(getattr(self, "_id", "") or getattr(self, "id", "") or "").strip()

    def _resolved_model_name(self, settings: VllmTykSettings) -> str:
        """Модель: VLLM_MODEL_NAME из окружения, иначе из настроек узла."""
        if settings.vllm_model_name:
            return settings.vllm_model_name
        if self.model_name:
            return self.model_name
        msg = "VLLM_MODEL_NAME не задан и model_name в узле пуст"
        raise ValueError(msg)

    async def text_response(self) -> Message:
        """Вызов vLLM через Tyk с очисткой reasoning-блоков."""
        settings = get_vllm_tyk_settings()
        model_name = self._resolved_model_name(settings)
        node_id = self._node_id()
        input_text = vllm_call.apply_no_think_prompt(str(self.input_value or "").strip())
        system_text = str(self.system_message or "").strip()
        configured_max_tokens = int(self.max_tokens or 16000)
        logger.info(
            "CIBNoThinkLLM: отправляем запрос в vLLM через Tyk",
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
                enable_thinking=False,
            ),
        )
        result = Message(text=cleaned)
        logger.info(
            "CIBNoThinkLLM: ответ получен",
            node_id=node_id,
            model=model_name,
            output_chars=len(cleaned),
        )
        self.status = result
        return result

    def build_model(self) -> LanguageModel:
        """ChatOpenAI для Tyk-контура с enable_thinking=False."""
        settings = get_vllm_tyk_settings()
        model_name = self._resolved_model_name(settings)
        node_id = self._node_id()
        logger.info(
            "CIBNoThinkLLM: сборка ChatOpenAI",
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
            "extra_body": {"chat_template_kwargs": {"enable_thinking": False}},
        }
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
