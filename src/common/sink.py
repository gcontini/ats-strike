"""What a pipeline hands a server: things to store, and what runs now.

Every pipeline reports through the same two calls, so the server needs one
kind of :class:`Sink` for any of them.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Union


@dataclass(frozen=True)
class Output:
    """One thing to store: a step's result, a store file, or the CV."""

    location: str  # "CV" | "CACHE"
    type: str  # "step" | "cv"
    name: str
    content: Union[str, bytes]


class Sink(ABC):
    """Where a long call reports: what runs now, and each output as it is ready."""

    @abstractmethod
    def status(self, status: str, detail: str = "") -> None:
        """What runs now, and one line about what just finished."""

    @abstractmethod
    def store(self, output: Output) -> None:
        """One output, as soon as it is ready."""


__all__ = ["Output", "Sink"]
