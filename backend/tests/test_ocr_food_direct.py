"""Direct OCR test with local food order image."""
import asyncio
import os
import sys
import http.server
import threading

sys.path.insert(0, ".")


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


async def main():
    # Serve the previously generated image
    img_dir = os.path.join(os.path.dirname(__file__), "test_images")
    img_path = os.path.join(img_dir, "food_order.png")

    if not os.path.exists(img_path):
        print("Image not found, creating...")
        from test_ocr_food import create_food_order_image
        os.makedirs(img_dir, exist_ok=True)
        create_food_order_image(img_path)

    # Start local server
    original_dir = os.getcwd()
    os.chdir(img_dir)
    server = http.server.HTTPServer(("0.0.0.0", 9998), QuietHandler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    os.chdir(original_dir)

    url = "http://127.0.0.1:9998/food_order.png"
    print(f"Image URL: {url}")

    from app.services.ocr_service import get_ocr_provider
    provider = get_ocr_provider()
    print(f"Provider: {type(provider).__name__}")

    try:
        text = await provider.extract_text(url)
        print(f"\nOCR Result ({len(text)} chars):")
        print(text)
    except Exception as e:
        import traceback
        print(f"\nERROR: {type(e).__name__}: {e}")
        traceback.print_exc()

    server.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
