"""LLM access behind a tiny interface, so agents can be tested with a fake."""
from typing import Protocol, TypeVar
from pydantic import ValidationError
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class StructuredRunner(Protocol):
    def run(self, schema: type[T], system_prompt: str, user_content: str) -> T: ...


class LangChainRunner:
    """OpenAI chat model with structured output. Imports langchain lazily."""

    def __init__(self, model: str, api_key: str | None, timeout: int = 30,
                 temperature: float = 0.0, base_url: str | None = None):
        self._model, self._api_key, self._base_url = model, api_key, base_url
        self._timeout, self._temperature = timeout, temperature
        self._llm = None

    def run(self, schema: type[T], system_prompt: str, user_content: str) -> T:
        if self._llm is None:
            from langchain_openai import ChatOpenAI

            self._llm = ChatOpenAI(
                model=self._model, api_key=self._api_key, base_url=self._base_url,
                temperature=self._temperature, timeout=self._timeout,
            )
        structured = self._llm.with_structured_output(schema)
        return structured.invoke([("system", system_prompt), ("human", user_content)])


def _describe(exc: Exception) -> str:
    errors = getattr(exc, "errors", None)
    if callable(errors):
        try:
            return "; ".join(f"{'.'.join(map(str, e['loc'])) or 'output'}: {e['type']}" for e in errors())
        except Exception:  # noqa: BLE001
            pass
    return type(exc).__name__



def call_with_retries(runner, schema, system_prompt, user_content, retries):
    """Returns (result, errors). Errors hold field names and error types only, never values."""
    errors: list[str] = []
    prompt = user_content
    for attempt in range(1, retries + 1):
        try:
            return runner.run(schema, system_prompt, prompt), errors
        except Exception as exc:  # noqa: BLE001
            errors.append(f"attempt {attempt}: {_describe(exc)}")
            if isinstance(exc, ValidationError):
                reason = "; ".join(e["msg"] for e in exc.errors())
            else:
                reason = _describe(exc)
            prompt = (f"{user_content}\n\nYour previous response was rejected: {reason}\n"
                      "Return a corrected response.")
    return None, errors