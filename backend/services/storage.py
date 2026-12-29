"""Stockage permanent : les liens des fournisseurs d'IA sont temporaires."""
import cloudinary.uploader
import httpx
from fastapi.concurrency import run_in_threadpool

from .ai.base import AIError


async def upload(data: bytes, resource_type: str) -> str:
    """resource_type : "image", ou "video" (Cloudinary range l'audio là)."""
    try:
        result = await run_in_threadpool(
            cloudinary.uploader.upload, data,
            resource_type=resource_type, folder="immerswrite/ia",
        )
        return result["secure_url"]
    except Exception:
        raise AIError("Impossible d'enregistrer le fichier généré.")


async def download(url: str) -> bytes:
    try:
        async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
            res = await client.get(url)
        res.raise_for_status()
        return res.content
    except httpx.HTTPError:
        raise AIError("Impossible de récupérer le fichier généré.")
