"""AI situation images for 'scene' beats (Vertex AI Imagen).

Uses the same Google Cloud service account as TTS (GCP_TTS_CREDENTIALS_JSON); the project
needs the Vertex AI API enabled and the account needs the "Vertex AI User" role.
"""
import json
import os
from pathlib import Path
from typing import Protocol

from PIL import Image, ImageDraw

# Appended to every prompt: the reel draws its own Korean text, and no generated person
# should look like a real user of the app.
SAFE_SUFFIX = (
    " Vertical 9:16 photograph, natural light, realistic, calm colors."
    " No text, no letters, no signs, no logos, no watermark."
    " No visible faces: show hands, backs, silhouettes or objects only."
)


class ImageGen(Protocol):
    def generate(self, prompt: str, out: Path) -> Path: ...


class ImagenGen:
    def __init__(self, model: str, location: str, credentials_json: str | None = None):
        from google import genai
        from google.oauth2 import service_account

        info = json.loads(credentials_json or os.environ["GCP_TTS_CREDENTIALS_JSON"])
        creds = service_account.Credentials.from_service_account_info(
            info, scopes=["https://www.googleapis.com/auth/cloud-platform"])
        self.model = model
        self.client = genai.Client(vertexai=True, project=info["project_id"], location=location,
                                   credentials=creds)

    def generate(self, prompt: str, out: Path) -> Path:
        from google.genai import types

        resp = self.client.models.generate_images(
            model=self.model,
            prompt=prompt.strip() + SAFE_SUFFIX,
            config=types.GenerateImagesConfig(number_of_images=1, aspect_ratio="9:16"),
        )
        images = resp.generated_images or []
        if not images or not images[0].image or not images[0].image.image_bytes:
            reason = images[0].rai_filtered_reason if images else "no image returned"
            raise RuntimeError(f"이미지가 만들어지지 않았습니다: {reason}")
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(images[0].image.image_bytes)
        return out


class FakeImageGen:
    """Offline stand-in: a soft gradient, so tests and dry runs need no API."""

    def __init__(self):
        self.prompts: list[str] = []

    def generate(self, prompt: str, out: Path) -> Path:
        self.prompts.append(prompt)
        img = Image.new("RGB", (768, 1408), (90, 110, 140))
        draw = ImageDraw.Draw(img)
        for y in range(img.height):
            t = y / img.height
            draw.line([(0, y), (img.width, y)], fill=(int(90 + 120 * t), int(110 + 60 * t), 140))
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        img.save(out)
        return out
