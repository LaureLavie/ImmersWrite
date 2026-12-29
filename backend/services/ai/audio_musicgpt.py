"""MusicGPT : génération asynchrone (on lance, puis on demande l'avancement)."""
import os

import httpx

from .base import AIError, AudioStatus

BASE = "https://api.musicgpt.com/api/public/v1"


class MusicGPTProvider:
    def __init__(self):
        # "sound" = ambiances et bruitages ; "music" = musique instrumentale
        self.mode = os.getenv("MUSICGPT_MODE", "sound")

    async def _call(self, method: str, path: str, **kwargs) -> dict:
        api_key = os.getenv("MUSICGPT_API_KEY")
        if not api_key:
            raise AIError("La génération audio n'est pas configurée.")
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                res = await client.request(
                    method, f"{BASE}/{path}",
                    headers={"Authorization": api_key}, **kwargs,
                )
            res.raise_for_status()
            return res.json()
        except (httpx.HTTPError, ValueError):
            raise AIError("Le service audio ne répond pas. Tu peux importer un son.")

    async def start(self, prompt: str) -> str:
        if self.mode == "music":
            data = await self._call("POST", "MusicAI",
                                    json={"prompt": prompt, "make_instrumental": True})
        else:
            # cet endpoint attend un formulaire, pas du JSON
            data = await self._call("POST", "sound_generator", data={"prompt": prompt})
        if not data.get("task_id"):
            raise AIError("Le service audio a refusé la demande.", 502)
        return data["task_id"]

    async def status(self, task_id: str) -> AudioStatus:
        kind = "MUSIC_AI" if self.mode == "music" else "SOUND_GENERATOR"
        data = await self._call("GET", "byId",
                                params={"conversionType": kind, "task_id": task_id})
        conv = data.get("conversion") or {}
        state = str(conv.get("status", "")).upper()
        if state in ("ERROR", "FAILED"):
            return AudioStatus("failed")
        if state == "COMPLETED":
            # le nom du champ varie selon la documentation : on les essaie tous
            url = (conv.get("audio_url") or conv.get("conversion_path_1")
                   or conv.get("conversion_path"))
            return AudioStatus("done", url) if url else AudioStatus("failed")
        return AudioStatus("pending")
