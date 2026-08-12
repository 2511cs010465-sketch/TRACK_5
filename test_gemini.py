import os
import json
import google.generativeai as genai
from PIL import Image

genai.configure(api_key='AIzaSyB8gyW-FCTo4EyHKdFMdw7Vvgvtc_TmBj0')

try:
    model  = genai.GenerativeModel('gemini-2.5-flash')
    img    = Image.open('sample_prescription.jpg')
    prompt = """You are a medical prescription reader. Analyze this prescription image and extract all medications exactly as they appear.
Return a valid JSON array of objects with the exact keys "name", "dosage", and "time".
Rules:
- time must be 24-hour format: morning=08:00, noon=13:00, evening=18:00, bedtime=22:00.
- If multiple doses per day, create a separate entry for each time.
- dosage should be clear, containing the strength, form, and frequency e.g. "500mg twice daily with food".
- Ensure you extract the exact medicine names and dosages from the prescription image.
- Do not make up medicines. If no medicines are found, return an empty array []."""

    response  = model.generate_content(
        [prompt, img],
        generation_config={"response_mime_type": "application/json"}
    )
    raw_text = response.text.strip()
    with open('error_log.txt', 'w', encoding='utf-8') as f:
        f.write("RAW TEXT:\n" + raw_text)
except Exception as e:
    import traceback
    with open('error_log.txt', 'w', encoding='utf-8') as f:
        f.write(traceback.format_exc())
