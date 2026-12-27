"""Services and providers for tests, without network or keys."""

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import TracebackType
from typing import Self

from .base import LLMImage, LLMModel, LLMProvider
from .usage import report_attempt, report_usage

type Answer = Callable[[str, str], str]
"""Returns the answer for a system prompt and a user prompt"""


def _echo(system_prompt: str, user_prompt: str) -> str:
    return user_prompt


def _count(text: str) -> int:
    return len(re.findall(r"\S+", text))


def fake_model(id: str = "fake-model", *, free: bool = True, vision: bool = False) -> LLMModel:
    """A model for `FakeProvider`."""
    return LLMModel(id=id, label=id, capabilities=frozenset({"chat", "vision"} if vision else {"chat"}), status=None, free=free)


class FakeProvider(LLMProvider):
    """A provider that answers from memory. It reports the number of words as tokens."""

    def __init__(
        self,
        id: str = "fake",
        label: str = "Fake",
        answer: Answer = _echo,
        models: Sequence[LLMModel] = (),
        *,
        secret_service: str | None = None,
        shared_key: Callable[[], str | None] = lambda: "shared",
        reads_pdf: bool = False,
    ):
        self.id = id
        self.label = label
        self.secret_service = secret_service
        self.key: str | None = None
        self._answer = answer
        self._models = list(models) or [fake_model()]
        self._shared_key = shared_key
        self._reads_pdf = reads_pdf

    def has_shared_key(self) -> bool:
        return self.secret_service is None or bool(self.key or self._shared_key())

    def with_api_key(self, api_key: str) -> "FakeProvider":
        copy = FakeProvider(
            self.id,
            self.label,
            self._answer,
            self._models,
            secret_service=self.secret_service,
            shared_key=self._shared_key,
            reads_pdf=self._reads_pdf,
        )
        copy.key = api_key
        return copy

    def list_models(self) -> list[LLMModel]:
        return list(self._models)

    def supports_pdf_input(self, model_id: str) -> bool:
        return self._reads_pdf

    async def chat_completion(self, model_id: str, system_prompt: str, user_prompt: str, temperature: float = 0.2) -> str:
        report_attempt()
        text = self._answer(system_prompt, user_prompt)
        report_usage(_count(system_prompt) + _count(user_prompt), _count(text))
        return text

    async def chat_completion_with_pdf(self, model_id: str, system_prompt: str, user_prompt: str, pdf_path: str, temperature: float = 0.2) -> str:
        return await self.chat_completion(model_id, system_prompt, user_prompt, temperature)

    async def chat_completion_with_images(
        self, model_id: str, system_prompt: str, user_prompt: str, images: list[LLMImage], temperature: float = 0.2
    ) -> str:
        return await self.chat_completion(model_id, system_prompt, user_prompt, temperature)


@dataclass(frozen=True)
class Request:
    """A request that a `FakeService` received. Names of headers are in lower case."""

    method: str
    path: str
    headers: Mapping[str, str]
    body: Mapping[str, object]


@dataclass
class FakeService:
    """
    A server on this computer that answers like Anthropic (`/messages`) or OpenAI (`/chat/completions`).

        with FakeService(answer="Hello") as service:
            provider = OpenAICompatibleProvider("id", "Label", service.address, "key")

    `refusals` are answered first, one for each request, as (status, headers, body).
    """

    answer: str = "answer"
    models: Sequence[str] = ("fake-model",)
    refusals: list[tuple[int, Mapping[str, str], Mapping[str, object]]] = field(default_factory=list)
    requests: list[Request] = field(default_factory=list)

    def _reply(self, request: Request) -> tuple[int, Mapping[str, str], Mapping[str, object]]:
        self.requests.append(request)
        if self.refusals:
            return self.refusals.pop(0)
        if request.path.endswith("/models"):
            return 200, {}, {"data": [{"id": id, "display_name": id.title()} for id in self.models]}
        if request.path.endswith("/messages"):
            return 200, {}, {"content": [{"type": "text", "text": self.answer}], "usage": {"input_tokens": 12, "output_tokens": 3}}
        if request.path.endswith("/chat/completions"):
            usage = {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15}
            return 200, {}, {"choices": [{"message": {"content": self.answer}}], "usage": usage}
        return 404, {}, {"error": {"message": "not found"}}

    @property
    def address(self) -> str:
        """The base address for providers."""
        return f"http://127.0.0.1:{self._server.server_port}/v1"

    def __enter__(self) -> Self:
        service = self

        class Handler(BaseHTTPRequestHandler):
            def _handle(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else {}
                headers = {name.lower(): value for name, value in self.headers.items()}
                status, extra, answer = service._reply(Request(self.command, self.path, headers, body))
                content = json.dumps(answer).encode()
                self.send_response(status)
                for name, value in extra.items():
                    self.send_header(name, value)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            do_GET = _handle
            do_POST = _handle

            def log_message(self, format: str, *args: object) -> None:
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None) -> None:
        self._server.shutdown()
        self._server.server_close()
