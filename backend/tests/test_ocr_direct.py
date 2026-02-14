"""Direct test of OCR service — bypass webhook, test OCR provider directly."""
import asyncio
import sys
sys.path.insert(0, ".")

from app.services.ocr_service import get_ocr_provider


# Test images: publicly accessible images with text
TEST_IMAGES = [
    # GitHub hosted sample with Chinese text
    "https://raw.githubusercontent.com/PaddlePaddle/PaddleOCR/release/2.7/doc/imgs/11.jpg",
    # Public test images from PaddleOCR
    "https://raw.githubusercontent.com/PaddlePaddle/PaddleOCR/release/2.7/doc/imgs/12.jpg",
    # Public test image from Tesseract wiki
    "https://raw.githubusercontent.com/tesseract-ocr/tessdata/main/configs/pdf",
]

async def main():
    provider = get_ocr_provider()
    print(f"OCR Provider: {type(provider).__name__}")
    print()

    for url in TEST_IMAGES:
        short = url.split("/")[-1]
        print(f"=== Testing: {short} ===")

        # Check if URL is accessible first
        import httpx
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                head = await client.head(url)
                print(f"  HTTP {head.status_code}, {head.headers.get('content-type', '?')}")
                if head.status_code >= 400:
                    print("  Skipping (not accessible)")
                    continue
        except Exception as e:
            print(f"  Skipping ({e})")
            continue

        try:
            text = await provider.extract_text(url)
            if text:
                print(f"  Extracted {len(text)} chars:")
                for line in text.split("\n")[:5]:
                    print(f"    {line}")
            else:
                print("  (empty result)")
        except Exception as e:
            print(f"  ERROR: {type(e).__name__}: {e}")
        print()


if __name__ == "__main__":
    asyncio.run(main())
