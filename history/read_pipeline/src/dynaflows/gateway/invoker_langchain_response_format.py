# Fragment of gateway/invoker.py, used only by the archived `diagnose` command.

def langchain_response_format(schema: Any) -> dict[str, Any]:
    """The response_format block that actually reaches OpenRouter.

    Not a reconstruction. There are two converters in this path and only the
    second one matters: LangChain's `_convert_to_openai_response_format`
    returns a pydantic CLASS unchanged when given one, and hands it to the
    openai SDK, which converts it with `type_to_response_format_param` and puts
    THAT on the wire. A diagnostic built on LangChain's converter would send a
    pydantic class as JSON and prove nothing.

    Both are private imports. That is the cost of reproducing a call exactly;
    re-deriving the conversion here would be the AP-11 shape -- a second
    implementation that drifts from the real one silently, because a
    reproduction that disagrees with production still looks like a
    reproduction.
    """
    from langchain_core.utils.pydantic import is_basemodel_subclass  # noqa: PLC0415
    from openai.lib._parsing._completions import (  # noqa: PLC0415
        type_to_response_format_param,
    )

    converted: Any
    if isinstance(schema, type) and is_basemodel_subclass(schema):
        converted = type_to_response_format_param(schema)
    else:
        from langchain_openai.chat_models.base import (  # noqa: PLC0415
            _convert_to_openai_response_format,
        )

        converted = _convert_to_openai_response_format(schema, strict=None)

    if not isinstance(converted, dict):
        raise DynaflowsError.of(
            ErrorCode.SCHEMA_INVALID,
            f"conversion returned {type(converted).__name__}, not a response_format block",
        )
    return dict(converted)


