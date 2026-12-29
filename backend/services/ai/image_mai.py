"""MAI-Image via Microsoft Foundry (Bing Image Creator n'a pas d'API)."""
import base64
import os

import httpx

from .base import AIError


class MaiImageProvider:
    async def generate(self, prompt: str) -> bytes:
        endpoint = os.getenv("MAI_ENDPOINT", "").rstrip("/")
        api_key = os.getenv("MAI_API_KEY")
        deployment = os.getenv("MAI_DEPLOYMENT")
        if not (endpoint and api_key and deployment):
            raise AIError("La génération d'image n'est pas configurée.")

        try:
            async with httpx.AsyncClient(timeout=120) as client:
                res = await client.post(
                    f"{endpoint}/mai/v1/images/generations",
                    headers={"api-key": api_key},
                    json={"model": deployment, "prompt": prompt,
                          "width": 1024, "height": 1024},
                )
        except httpx.HTTPError:
            raise AIError("Le service d'image ne répond pas. Tu peux importer une image.")

        if res.status_code == 400:
            raise AIError("Description refusée par le service. Reformule-la.", 400)
        if res.status_code == 429:
            # 503 et non 429 : le 429 signifie « ton quota est épuisé » côté front
            raise AIError("Service d'image très sollicité. Réessaie dans une minute.")
        if res.is_error:
            raise AIError("Génération d'image indisponible. Tu peux importer une image.")

        try:
            return base64.b64decode(res.json()["data"][0]["b64_json"])
        except (KeyError, IndexError, ValueError):
            raise AIError("Réponse inattendue du service d'image.", 502)
