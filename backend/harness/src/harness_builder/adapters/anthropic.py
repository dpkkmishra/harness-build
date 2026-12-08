"""Translate harness conversations to the Claude Messages API."""

import logging
from contextvars import ContextVar
from typing import Literal, TypedDict, cast

from pydantic import JsonValue

try:
    import anthropic
    from anthropic import AsyncAnthropic
    from anthropic.types import (
        CacheControlEphemeralParam,
        ContentBlockParam,
        MessageParam,
        OutputConfigParam,
        ThinkingConfigParam,
        ToolParam,
        ToolResultBlockParam,
    )
except ImportError as exc:
    raise ImportError("To use the Claude adapter, install harness-builder[anthropic].") from exc

from ..messages import (
    Message,
    ModelResponse,
    ProviderBlock,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    Usage,
)
from ..models import ModelError, ModelRequest

__all__ = ["AnthropicModel"]

type _Effort = Literal["low", "medium", "high", "xhigh", "max"]
_INVALID = "The conversation cannot be sent to the model."
_UNSUPPORTED = "The model stopped in a way this harness does not support."
_SERVICE_ERROR = "The model service had a problem."


# SDK debug records can contain the whole request and response headers.
# Filter only this adapter's calls, including concurrent calls from other tasks.
_in_model_call = ContextVar("harness_builder_anthropic_call", default=False)


def _allow_log(record: logging.LogRecord) -> bool:
    return record.levelno > logging.DEBUG or not _in_model_call.get()


for _logger in ("anthropic._base_client", "anthropic._response"):
    logging.getLogger(_logger).addFilter(_allow_log)


class _Options(TypedDict, total=False):
    cache_control: CacheControlEphemeralParam
    system: str
    tools: list[ToolParam]
    output_config: OutputConfigParam


def _message(message: Message) -> MessageParam:
    blocks: list[ContentBlockParam] = []
    for block in message.content:
        if isinstance(block, TextBlock):
            # The service refuses a text block with nothing but white space in it.
            if block.text.strip():
                blocks.append({"type": "text", "text": block.text})
        elif isinstance(block, ToolUseBlock):
            blocks.append(
                {"type": "tool_use", "id": block.id, "name": block.name, "input": dict(block.input)}
            )
        elif isinstance(block, ToolResultBlock):
            result: ToolResultBlockParam = {
                "type": "tool_result",
                "tool_use_id": block.tool_use_id,
                "content": block.content,
            }
            if block.is_error:
                result["is_error"] = True
            blocks.append(result)
        elif block.provider == "anthropic":
            blocks.append(cast(ContentBlockParam, block.data))
    if not blocks:
        raise ModelError(_INVALID)
    return cast(MessageParam, {"role": message.role, "content": blocks})


def _response(message: anthropic.types.Message) -> ModelResponse:
    reason = message.stop_reason
    if reason == "stop_sequence":
        reason = "end_turn"
    if reason not in ("end_turn", "tool_use", "max_tokens", "refusal"):
        raise ModelError(_UNSUPPORTED)
    content: list[TextBlock | ToolUseBlock | ProviderBlock] = []
    for block in message.content:
        if block.type == "text":
            content.append(TextBlock(text=block.text))
        elif block.type == "tool_use":
            if reason == "tool_use":
                content.append(
                    ToolUseBlock(
                        id=block.id, name=block.name, input=cast(dict[str, JsonValue], block.input)
                    )
                )
            elif reason == "end_turn":
                raise ModelError(_UNSUPPORTED)
        else:
            content.append(
                ProviderBlock(
                    provider="anthropic",
                    data=cast(dict[str, JsonValue], block.to_dict(mode="json", warnings=False)),
                )
            )
    if reason == "tool_use" and not any(isinstance(block, ToolUseBlock) for block in content):
        raise ModelError(_UNSUPPORTED)
    usage = message.usage
    return ModelResponse(
        content=content,
        stop_reason=reason,
        usage=Usage(
            input_tokens=getattr(usage, "input_tokens", None) or 0,
            output_tokens=getattr(usage, "output_tokens", None) or 0,
            cache_creation_input_tokens=usage.cache_creation_input_tokens or 0,
            cache_read_input_tokens=usage.cache_read_input_tokens or 0,
        ),
    )


class AnthropicModel:
    """Complete one harness turn with a non-streaming Claude Messages request."""

    def __init__(
        self,
        *,
        model: str,
        client: AsyncAnthropic | None = None,
        effort: _Effort | None = None,
        thinking: Literal["adaptive", "disabled"] = "adaptive",
    ) -> None:
        if thinking == "disabled" and effort in ("xhigh", "max"):
            raise ValueError("Disabled thinking requires an effort of high or lower.")
        self.name = model
        self._client = AsyncAnthropic() if client is None else client
        self._effort = effort
        self._thinking: ThinkingConfigParam = (
            {"type": "adaptive"} if thinking == "adaptive" else {"type": "disabled"}
        )

    async def complete(self, request: ModelRequest) -> ModelResponse:
        """Send one request and translate the reply or raise a visitor-safe error."""
        if not request.messages or request.messages[-1].role != "user":
            raise ModelError(_INVALID)
        messages = [_message(message) for message in request.messages]
        options: _Options = {}
        if request.cache_prompt:
            options["cache_control"] = {"type": "ephemeral"}
        if request.system:
            options["system"] = request.system
        if request.tools:
            options["tools"] = [
                {
                    "name": spec.name,
                    "description": spec.description,
                    "input_schema": dict(spec.input_schema),
                }
                for spec in request.tools
            ]
        if self._effort is not None:
            options["output_config"] = {"effort": self._effort}
        token = _in_model_call.set(True)
        try:
            message = await self._client.messages.create(
                model=self.name,
                max_tokens=request.max_output_tokens,
                messages=messages,
                thinking=self._thinking,
                **options,
            )
            return _response(message)
        except (anthropic.RateLimitError, anthropic.OverloadedError) as exc:
            raise ModelError("The model is busy. Try again in a moment.") from exc
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
            raise ModelError("The server's model key was not accepted.") from exc
        except anthropic.BadRequestError as exc:
            raise ModelError("The model rejected the request.") from exc
        except anthropic.APIStatusError as exc:
            if 400 <= exc.status_code < 500:
                raise ModelError("The model rejected the request.") from exc
            raise ModelError(_SERVICE_ERROR) from exc
        except anthropic.APITimeoutError as exc:
            raise ModelError("The model took too long to answer.") from exc
        except anthropic.APIConnectionError as exc:
            raise ModelError("The model could not be reached.") from exc
        except ModelError:
            raise
        except Exception as exc:
            # SDK and response validation errors can include private message content.
            raise ModelError(_SERVICE_ERROR) from exc
        finally:
            _in_model_call.reset(token)
