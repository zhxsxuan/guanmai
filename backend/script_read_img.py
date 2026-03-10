import google.generativeai as genai
import sys
import os
from PIL import Image

genai.configure(api_key=os.environ.get('LLM_API_KEY') or os.environ.get('GEMINI_API_KEY'))

model = genai.GenerativeModel('gemini-2.5-pro')

img_path = r'C:/Users/space/.gemini/antigravity/brain/115a3458-7881-4679-baeb-340f17c93dcf/yjy_help_page_1772983368558.webp'
try:
    img = Image.open(img_path)
    response = model.generate_content([
        'Read this API documentation screenshot. List all API endpoints related to downloading messages, images, files, or attachments. What is the URL for downloading an image or media received from a WeChat message? Include the required parameters.',
        img
    ])
    print(response.text)
except Exception as e:
    print('Error:', e)
