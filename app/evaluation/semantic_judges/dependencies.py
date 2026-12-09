from app.core.config import Settings, settings
from app.evaluation.semantic_judges.openai import OpenAISemanticJudge


class SemanticJudgeNotConfiguredError(RuntimeError):
    """Raised when semantic evaluation is requested without an API key."""


def create_semantic_judge(
    config: Settings = settings,
) -> OpenAISemanticJudge:
    """Create the configured OpenAI semantic judge for offline evaluation."""

    if config.openai_api_key is None:
        raise SemanticJudgeNotConfiguredError(
            "Semantic evaluation requires KIP_OPENAI_API_KEY."
        )

    return OpenAISemanticJudge(
        api_key=config.openai_api_key.get_secret_value(),
        model=config.evaluation_model or config.openai_model,
        timeout=config.evaluation_timeout_seconds,
        max_retries=config.evaluation_max_retries,
    )


async def close_semantic_judge(
    judge: OpenAISemanticJudge,
) -> None:
    """Close the semantic judge's asynchronous client."""

    await judge.close()
