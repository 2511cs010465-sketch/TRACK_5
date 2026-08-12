import google.generativeai as genai

genai.configure(api_key='AIzaSyB8gyW-FCTo4EyHKdFMdw7Vvgvtc_TmBj0')

with open('models.txt', 'w', encoding='utf-8') as f:
    for m in genai.list_models():
        if 'generateContent' in m.supported_generation_methods:
            f.write(m.name + '\n')
