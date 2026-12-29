"""Le « contrat » : le reste de l'application ne connaît que ce fichier."""
from dataclasses import dataclass
from typing import Protocol


class AIError(Exception):
    """Erreur lisible par l'autrice, quel que soit le fournisseur."""

    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass
class AudioStatus:
    state: str                    # "pending" | "done" | "failed"
    audio_url: str | None = None  # rempli quand state == "done"


class ImageProvider(Protocol):
    async def generate(self, prompt: str) -> bytes: ...          # octets PNG


class AudioProvider(Protocol):
    async def start(self, prompt: str) -> str: ...               # id de tâche
    async def status(self, task_id: str) -> AudioStatus: ...
