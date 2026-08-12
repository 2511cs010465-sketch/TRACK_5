from PIL import Image, ImageDraw, ImageFont

# Create a sample prescription image
img = Image.new('RGB', (800, 400), color=(255, 255, 255))
d = ImageDraw.Draw(img)

# Try to use a basic font
try:
    font = ImageFont.truetype("arial.ttf", 36)
except:
    font = ImageFont.load_default()

text = """Rx: 
Patient: John Doe
Date: 2026-02-25

1. Amoxicillin 500mg
Take 1 capsule by mouth three times daily for 10 days.

2. Ibuprofen 400mg
Take 1 tablet every 6 hours as needed for pain.

Doctor: Dr. Smith"""

d.text((50, 50), text, fill=(0, 0, 0), font=font)
img.save('test_rx.jpg')
print("test_rx.jpg created.")
