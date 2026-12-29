"""Pour changer d'IA : écrire un fichier, l'ajouter ici, modifier le .env."""
import os

from .audio_musicgpt import MusicGPTProvider
from .base import AIError, AudioProvider, ImageProvider
from .image_mai import MaiImageProvider

IMAGE_PROVIDERS = {"mai": MaiImageProvider}
AUDIO_PROVIDERS = {"musicgpt": MusicGPTProvider}


def _pick(registry: dict, variable: str, default: str):
    name = os.getenv(variable, default)
    if name not in registry:  # ex. IMAGE_PROVIDER=off pour couper la fonction
        raise AIError("Cette génération est désactivée pour le moment.")
    return registry[name]()


def get_image_provider() -> ImageProvider:
    return _pick(IMAGE_PROVIDERS, "IMAGE_PROVIDER", "mai")


def get_audio_provider() -> AudioProvider:
    return _pick(AUDIO_PROVIDERS, "AUDIO_PROVIDER", "musicgpt")
