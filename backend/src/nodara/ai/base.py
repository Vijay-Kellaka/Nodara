"""Provider-independent abstraction for evidence-grounded AI generation."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from nodara.schemas.investigations import AIUsageMetrics


@dataclass(frozen=True)
class AIProviderRequest:
    """Bounded, structured prompt payload sent to an AIProvider."""

    system_instruction: str
    user_prompt: str
    max_output_tokens: int
    temperature: float = 0.1
    response_mime_type: str = "application/json"


@dataclass(frozen=True)
class AIProviderResponse:
    """Normalized text and token usage returned by an AIProvider."""

    text: str
    provider: str
    model: str
    usage: AIUsageMetrics = field(default_factory=AIUsageMetrics)


class AIProvider(ABC):
    """Abstract interface decoupling investigation AI logic from a specific vendor."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Stable identifier for the AI provider implementation."""

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Configured model identifier used for generation requests."""

    @property
    @abstractmethod
    def is_configured(self) -> bool:
        """Return True when required backend credentials are present."""

    @abstractmethod
    async def generate(self, request: AIProviderRequest) -> AIProviderResponse:
        """Execute a bounded text generation request and return normalized output + usage."""

    @abstractmethod
    async def close(self) -> None:
        """Close underlying network connections cleanly."""
