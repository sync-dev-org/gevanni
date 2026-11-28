"""Agent Platform generation APIs using shared jobs, storage and Google ADC."""

import asyncio
import base64
import mimetypes
import os
from typing import Any
from urllib.parse import quote

import google.auth
from google.auth.credentials import Credentials
from google.auth.transport.requests import Request
from pydantic import field_validator

from gevanni.http import RestClient
from gevanni.jobs import Job
from gevanni.media import Media
from gevanni.providers.base import Interaction
from gevanni.providers.gemini import GeminiModel, GeminiProvider, NanoBanana, OmniFlash


class VertexNanoBanana(NanoBanana):
    generation_api = "generateContent"

    @field_validator("seed")
    @classmethod
    def unsupported_seed(cls, value: int | None) -> None:
        if value is not None:
            raise ValueError("seed is not supported for gemini-nano-banana-2.1 on vertex-ai")
        return None


class VertexAIProvider(GeminiProvider):
    name = "vertex-ai"
    models = {model.app_id: model for model in (VertexNanoBanana, OmniFlash)}

    def __init__(self, client: RestClient) -> None:
        super().__init__(client)
        project = os.environ.get("GOOGLE_CLOUD_PROJECT", "").strip()
        if not project:
            raise ValueError("GOOGLE_CLOUD_PROJECT is required")
        location = os.environ.get("GOOGLE_CLOUD_LOCATION", "global").strip()
        if not location:
            raise ValueError("GOOGLE_CLOUD_LOCATION must not be empty")
        self._location_path = (
            f"v1/projects/{quote(project, safe='')}/locations/{quote(location, safe='')}"
        )
        self.interactions_path = f"{self._location_path}/interactions"
        self._credentials: Credentials | None = None

    @staticmethod
    def _generate_content_body(parameters: VertexNanoBanana) -> dict[str, Any]:
        parts = [{"text": parameters.prompt}]
        for path in (*parameters.images, *parameters.videos):
            parts.append(
                {
                    "inlineData": {
                        "mimeType": mimetypes.guess_type(path.name)[0],
                        "data": base64.b64encode(path.read_bytes()).decode("ascii"),
                    }
                }
            )
        config: dict[str, Any] = {"responseModalities": ["IMAGE"]}
        image_config = {
            key: value
            for key, value in (
                ("aspectRatio", parameters.aspect_ratio),
                ("imageSize", parameters.image_size),
            )
            if value is not None
        }
        if image_config:
            config["imageConfig"] = image_config
        return {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": config,
        }

    @staticmethod
    def _interpret_generate_content(payload: Any) -> Interaction:
        if not isinstance(payload, dict):
            raise ValueError("Agent Platform response must be a generateContent object")
        media = []
        for candidate in payload.get("candidates", []):
            for part in candidate.get("content", {}).get("parts", []):
                if "inlineData" not in part:
                    continue
                inline = part["inlineData"]
                media.append(
                    Media(
                        mime_type=inline["mimeType"],
                        data=base64.b64decode(inline["data"], validate=True),
                    )
                )
        return Interaction(request_id=None, status="completed", media=tuple(media))

    async def create(self, job: Job, parameters: GeminiModel) -> Interaction:
        if parameters.generation_api == "generateContent":
            response = await self.client.request(
                "POST",
                f"{self._location_path}/publishers/google/models/"
                f"{quote(parameters.app_id, safe='')}:generateContent",
                json=self._generate_content_body(parameters),
            )
            return self._interpret_generate_content(response.json())
        return await super().create(job, parameters)

    @classmethod
    def known_secrets(cls) -> set[str]:
        return set()

    @classmethod
    def connection(cls) -> tuple[str, dict[str, str]]:
        base_url = os.environ.get("GOOGLE_VERTEX_BASE_URL", "https://aiplatform.googleapis.com")
        return base_url.rstrip("/") + "/", {}

    def _authentication_headers(self, method: str, url: str) -> dict[str, str]:
        if self._credentials is None:
            self._credentials, _ = google.auth.default(
                scopes=["https://www.googleapis.com/auth/cloud-platform"]
            )
        credentials = self._credentials
        if credentials.token:
            self.secrets.add(credentials.token)
        headers: dict[str, str] = {}
        try:
            credentials.before_request(Request(), method, url, headers)
        finally:
            if credentials.token:
                self.secrets.add(credentials.token)
        return headers

    async def headers(self, method: str, url: str) -> dict[str, str]:
        return await asyncio.to_thread(self._authentication_headers, method, url)
