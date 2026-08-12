from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    page.goto("https://www.pythonanywhere.com/login/")
    page.fill('input[name="auth-username"]', "karthikreddy77990")
    page.fill('input[name="auth-password"]', "karthikreddy@77990")
    page.click('button[id="id_next"]')
    page.wait_for_load_state('networkidle')
    
    page.goto("https://www.pythonanywhere.com/user/karthikreddy77990/files/home/karthikreddy77990/")
    page.wait_for_load_state('networkidle')
    html = page.content()
    import re
    # extract the form or inputs for upload
    matches = re.findall(r'<input[^>]*>', html)
    for m in matches:
        if 'file' in m.lower() or 'upload' in m.lower():
            print("Found input:", m)
    
    matches2 = re.findall(r'<button[^>]*>.*?</button>', html)
    for m in matches2:
        if 'upload' in m.lower() or 'upload' in m.lower():
            print("Found button:", m)
    
    browser.close()
