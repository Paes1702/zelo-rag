from abc import ABC, abstractmethod
from collections.abc import AsyncIterator


class LLMProvider(ABC):
    @abstractmethod
    def stream_chat(
        self, messages: list[dict[str, str]], model: str, temperature: float
    ) -> AsyncIterator[str]:
        """Yields response text deltas as they're generated."""
        raise NotImplementedError
