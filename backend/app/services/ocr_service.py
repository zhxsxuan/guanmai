"""Pluggable OCR service with strategy pattern.

Architecture:
    Image → OCRProvider.extract_text() → plain text → LLM parsing

Supported providers (configured via OCR_PROVIDER env var):
    - vision_llm : Use any OpenAI-compatible vision LLM (Grok, GPT-4o, DeepSeek-VL)
    - paddleocr  : Use PaddleOCR locally (free, best for Chinese)
    - tencent    : Use Tencent Cloud OCR API
    - baidu      : Use Baidu Cloud OCR API
"""

import base64
import logging
from abc import ABC, abstractmethod

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


# ── Abstract Base Class ──────────────────────────────────────────────


class OCRProvider(ABC):
    """Base class for OCR providers. All providers implement extract_text()."""

    @abstractmethod
    async def extract_text(self, image_url: str) -> str:
        """Extract text from an image.

        Args:
            image_url: URL of the image to process.

        Returns:
            Extracted text content. Empty string if extraction fails.
        """
        ...

    async def _download_as_base64(self, image_url: str) -> tuple[str, str]:
        """Download image and return (base64_data, media_type).

        This allows OCR to work with any URL including private/internal ones.
        Retries up to 3 times on transient server errors.
        """
        import asyncio as _asyncio

        last_error = None
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(
                    timeout=30.0, follow_redirects=True, trust_env=False,
                ) as client:
                    resp = await client.get(image_url)
                    resp.raise_for_status()

                content_type = resp.headers.get("content-type", "image/jpeg")
                if "png" in content_type:
                    media_type = "image/png"
                elif "gif" in content_type:
                    media_type = "image/gif"
                elif "webp" in content_type:
                    media_type = "image/webp"
                else:
                    media_type = "image/jpeg"

                b64 = base64.b64encode(resp.content).decode()
                logger.info("Downloaded image: %d bytes, %s", len(resp.content), media_type)
                return b64, media_type

            except httpx.HTTPStatusError as e:
                last_error = e
                logger.error("Image download failed (HTTP %d): %s",
                             e.response.status_code, e.response.text[:500])
                if e.response.status_code >= 500 and attempt < 2:
                    logger.warning("Image download attempt %d failed (HTTP %d), retrying...",
                                   attempt + 1, e.response.status_code)
                    await _asyncio.sleep(2)
                    continue
                raise
            except (httpx.ConnectError, httpx.TimeoutException) as e:
                last_error = e
                if attempt < 2:
                    logger.warning("Image download attempt %d failed (%s), retrying...",
                                   attempt + 1, type(e).__name__)
                    await _asyncio.sleep(2)
                    continue
                raise

        raise last_error  # type: ignore[misc]


# ── Standalone download helper (used by ai_service for image save) ──


async def _download_image_bytes(image_url: str) -> tuple[bytes, str]:
    """Download image and return (raw_bytes, media_type).

    Standalone function so ai_service can save the image locally
    without going through an OCR provider instance.
    """
    import asyncio as _asyncio

    last_error = None
    for attempt in range(3):
        try:
            async with httpx.AsyncClient(
                timeout=30.0, follow_redirects=True, trust_env=False,
            ) as client:
                resp = await client.get(image_url)
                resp.raise_for_status()

            content_type = resp.headers.get("content-type", "image/jpeg")
            if "png" in content_type:
                media_type = "image/png"
            elif "gif" in content_type:
                media_type = "image/gif"
            elif "webp" in content_type:
                media_type = "image/webp"
            else:
                media_type = "image/jpeg"

            logger.info("Downloaded image: %d bytes, %s", len(resp.content), media_type)
            return resp.content, media_type

        except httpx.HTTPStatusError as e:
            last_error = e
            if e.response.status_code >= 500 and attempt < 2:
                await _asyncio.sleep(2)
                continue
            raise
        except (httpx.ConnectError, httpx.TimeoutException) as e:
            last_error = e
            if attempt < 2:
                await _asyncio.sleep(2)
                continue
            raise

    raise last_error  # type: ignore[misc]


# ── Vision LLM Provider ─────────────────────────────────────────────


class VisionLLMOCR(OCRProvider):
    """Use an OpenAI-compatible vision LLM for OCR.

    Works with: Grok (xAI), GPT-4o (OpenAI), DeepSeek-VL, Qwen-VL, etc.
    Downloads image and sends as base64 to work with any URL source.
    """

    PROMPT = (
        "请提取这张图片中的全部文字内容。"
        "只输出识别到的原始文字，不要添加任何解释或格式化。"
        "如果图片中没有文字，输出空字符串。"
    )

    async def extract_text(self, image_url: str) -> str:
        api_key = settings.ocr_api_key or settings.llm_api_key
        api_base = settings.ocr_api_base_url or settings.llm_api_base_url
        model = settings.ocr_model or settings.llm_model

        if not api_key:
            logger.warning("OCR Vision LLM API key not configured")
            return ""

        # Download image and convert to base64 data URI
        b64_data, media_type = await self._download_as_base64(image_url)
        data_uri = f"data:{media_type};base64,{b64_data}"

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }

        payload = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": self.PROMPT},
                        {"type": "image_url", "image_url": {"url": data_uri}},
                    ],
                }
            ],
            "temperature": 0.1,
            "max_tokens": 4000,
        }

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{api_base}/chat/completions",
                headers=headers,
                json=payload,
            )
            response.raise_for_status()
            result = response.json()

        text = result["choices"][0]["message"]["content"].strip()
        logger.info("VisionLLM OCR extracted %d chars", len(text))
        return text

    async def extract_text_from_bytes(self, img_bytes: bytes, media_type: str) -> str:
        """Extract text from already-downloaded image bytes (avoids re-download)."""
        api_key = settings.ocr_api_key or settings.llm_api_key
        api_base = settings.ocr_api_base_url or settings.llm_api_base_url
        model = settings.ocr_model or settings.llm_model

        if not api_key:
            logger.warning("OCR Vision LLM API key not configured")
            return ""

        b64_data = base64.b64encode(img_bytes).decode()
        data_uri = f"data:{media_type};base64,{b64_data}"

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }

        payload = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": self.PROMPT},
                        {"type": "image_url", "image_url": {"url": data_uri}},
                    ],
                }
            ],
            "temperature": 0.1,
            "max_tokens": 4000,
        }

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{api_base}/chat/completions",
                headers=headers,
                json=payload,
            )
            response.raise_for_status()
            result = response.json()

        text = result["choices"][0]["message"]["content"].strip()
        logger.info("VisionLLM OCR (from bytes) extracted %d chars", len(text))
        return text


# ── PaddleOCR Provider ───────────────────────────────────────────────


# Singleton: initialized once, reused across requests
_paddle_ocr_instance = None


def _get_paddle_ocr():
    """Lazy-load PaddleOCR model (singleton)."""
    global _paddle_ocr_instance
    if _paddle_ocr_instance is None:
        import os
        os.environ["PADDLE_DISABLE_PIR"] = "1"
        os.environ["FLAGS_use_mkldnn"] = "0"
        
        from paddleocr import PaddleOCR  # type: ignore[import-untyped]
        _paddle_ocr_instance = PaddleOCR(
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
        )
        logger.info("PaddleOCR model loaded (singleton)")
    return _paddle_ocr_instance


def _paddle_ocr_from_path(tmp_path: str) -> tuple[str, float]:
    """Run PaddleOCR on a file path (synchronous).

    Returns (extracted_text, avg_confidence).
    """
    ocr = _get_paddle_ocr()
    result = ocr.predict(input=tmp_path)

    lines: list[str] = []
    scores: list[float] = []
    for res in result:
        # PaddleOCR 3.x: result object has rec_texts and rec_scores
        rec_texts = getattr(res, "rec_texts", None)
        rec_scores = getattr(res, "rec_scores", None)

        if rec_texts and rec_scores:
            for text, score in zip(rec_texts, rec_scores):
                if text.strip():
                    lines.append(text.strip())
                    scores.append(float(score))
        else:
            # Fallback: try to access via dict-like interface or json
            try:
                json_data = res.json if hasattr(res, "json") else {}
                if isinstance(json_data, dict):
                    for text, score in zip(
                        json_data.get("rec_texts", []),
                        json_data.get("rec_scores", []),
                    ):
                        if text.strip():
                            lines.append(text.strip())
                            scores.append(float(score))
            except Exception:
                logger.warning("Could not parse PaddleOCR result entry")

    extracted = "\n".join(lines)
    avg_conf = sum(scores) / len(scores) if scores else 0.0
    return extracted, avg_conf


class PaddleOCRProvider(OCRProvider):
    """Use PaddleOCR 3.x for local Chinese text extraction.

    Requires: pip install paddleocr
    First run will download models (~150MB).
    """

    async def extract_text(self, image_url: str) -> str:
        try:
            import tempfile
            import asyncio

            # Download image
            async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
                resp = await client.get(image_url)
                resp.raise_for_status()

            with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as f:
                f.write(resp.content)
                tmp_path = f.name

            # PaddleOCR is sync — run in thread pool to avoid blocking event loop
            loop = asyncio.get_event_loop()
            extracted, avg_conf = await loop.run_in_executor(
                None, _paddle_ocr_from_path, tmp_path
            )

            # Clean up
            import os
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

            logger.info(
                "PaddleOCR extracted %d chars from image (avg confidence: %.2f)",
                len(extracted), avg_conf,
            )
            return extracted

        except Exception as e:
            logger.exception("PaddleOCR extraction failed")
            raise e

    async def extract_text_from_bytes(
        self, img_bytes: bytes, media_type: str
    ) -> tuple[str, float]:
        """Extract text from in-memory image bytes.

        Returns (extracted_text, avg_confidence).
        Avoids re-downloading the image when bytes are already available.
        """
        import asyncio
        import os
        import tempfile

        ext = {
            "image/png": ".png",
            "image/gif": ".gif",
            "image/webp": ".webp",
        }.get(media_type, ".jpg")

        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as f:
            f.write(img_bytes)
            tmp_path = f.name

        try:
            loop = asyncio.get_event_loop()
            extracted, avg_conf = await loop.run_in_executor(
                None, _paddle_ocr_from_path, tmp_path
            )
            logger.info(
                "PaddleOCR (from bytes) extracted %d chars (avg confidence: %.2f)",
                len(extracted), avg_conf,
            )
            return extracted, avg_conf
        except Exception as e:
            logger.exception("PaddleOCR extraction from bytes failed")
            raise e
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


# ── Tencent Cloud OCR Provider (stub) ────────────────────────────────


class TencentCloudOCR(OCRProvider):
    """Use Tencent Cloud OCR API.

    Requires: TENCENT_SECRET_ID and TENCENT_SECRET_KEY in config.
    Free tier: 1000 calls/month.
    """

    async def extract_text(self, image_url: str) -> str:
        # TODO: Implement Tencent Cloud OCR API
        # https://cloud.tencent.com/document/product/866/33526
        logger.warning("Tencent Cloud OCR not yet implemented")
        return ""


# ── Baidu Cloud OCR Provider (stub) ──────────────────────────────────


class BaiduCloudOCR(OCRProvider):
    """Use Baidu Cloud OCR API.

    Requires: BAIDU_OCR_API_KEY and BAIDU_OCR_SECRET_KEY in config.
    Free tier: 1000 calls/month.
    """

    async def extract_text(self, image_url: str) -> str:
        # TODO: Implement Baidu Cloud OCR API
        # https://ai.baidu.com/tech/ocr/general
        logger.warning("Baidu Cloud OCR not yet implemented")
        return ""


# ── Factory ──────────────────────────────────────────────────────────

_PROVIDERS: dict[str, type[OCRProvider]] = {
    "vision_llm": VisionLLMOCR,
    "paddleocr": PaddleOCRProvider,
    "tencent": TencentCloudOCR,
    "baidu": BaiduCloudOCR,
}


def get_ocr_provider() -> OCRProvider:
    """Get the configured OCR provider instance.

    Reads OCR_PROVIDER from config. Defaults to vision_llm.
    """
    provider_name = settings.ocr_provider
    provider_class = _PROVIDERS.get(provider_name)
    if provider_class is None:
        logger.warning(
            "Unknown OCR provider '%s', falling back to vision_llm. Available: %s",
            provider_name,
            list(_PROVIDERS.keys()),
        )
        provider_class = VisionLLMOCR
    return provider_class()
