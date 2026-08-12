from playwright.sync_api import sync_playwright
import time

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()
    page.goto("https://www.pythonanywhere.com/login/")
    page.fill('input[name="auth-username"]', "karthikreddy77990")
    page.fill('input[name="auth-password"]', "karthikreddy@77990")
    page.click('button[id="id_next"]')
    page.wait_for_load_state('networkidle')
    print("Logged in!")
    
    print("1. Uploading zip...")
    page.goto("https://www.pythonanywhere.com/user/karthikreddy77990/files/home/karthikreddy77990/")
    page.wait_for_load_state('networkidle')
    page.locator('input[type="file"]').first.set_input_files("c:\\Users\\patlo\\OneDrive\\Desktop\\Antigravity\\medtrack_deploy.zip")
    time.sleep(15)
    
    print("2. Creating web app...")
    page.goto("https://www.pythonanywhere.com/user/karthikreddy77990/webapps/")
    page.wait_for_load_state('networkidle')
    
    # Check if web app exists by seeing if there is a WSGI link
    wsgi_links = page.locator("//a[contains(@href, '/files/var/www/')]").count()
    if wsgi_links == 0:
        page.locator('a[id="id_new_webapp_link"]').click()
        time.sleep(2)
        
        page.locator('button.next >> visible=true').click()
        time.sleep(2)
        
        page.locator('a:has-text("Flask") >> visible=true').click()
        time.sleep(2)
        
        page.locator('a:has-text("Python 3.10") >> visible=true').click()
        time.sleep(2)
        
        page.locator('input[name="project_path"] >> visible=true').fill("/home/karthikreddy77990/app.py")
        time.sleep(1)
        page.locator('button.next >> visible=true').click()
        
        time.sleep(15)
        print("Web app created!")
    else:
        print("Web app already exists.")
    
    print("3. Editing WSGI...")
    page.goto("https://www.pythonanywhere.com/user/karthikreddy77990/webapps/")
    page.wait_for_load_state('networkidle')
    wsgi_url = page.locator("//a[contains(@href, '/files/var/www/')]").first.get_attribute("href")
    page.goto("https://www.pythonanywhere.com" + wsgi_url)
    page.wait_for_selector(".ace_text-input")
    
    wsgi_code = """import sys
import os
import zipfile
import subprocess

path = '/home/karthikreddy77990'
zip_path = '/home/karthikreddy77990/medtrack_deploy.zip'

if not os.path.exists(os.path.join(path, "app.py")) and os.path.exists(zip_path):
    with zipfile.ZipFile(zip_path, 'r') as zip_ref:
        zip_ref.extractall(path)
    subprocess.call([sys.executable, "-m", "pip", "install", "--user", "-r", os.path.join(path, "requirements.txt")])
    os.remove(zip_path)
    try:
        from app import app, db
        app.app_context().push()
        db.create_all()
    except Exception as e:
        print("DB ERROR:", e)

if path not in sys.path:
    sys.path.insert(0, path)

from app import app as application
"""
    page.evaluate(f"ace.edit('id_editor').setValue(`{wsgi_code}`)")
    page.click("button[id='id_save']")
    time.sleep(2)
    print("WSGI edited!")
    
    print("4. Reloading web app...")
    page.goto("https://www.pythonanywhere.com/user/karthikreddy77990/webapps/")
    page.wait_for_load_state('networkidle')
    page.evaluate("document.querySelectorAll('form[action*=\"reload\"]').forEach(f => f.submit())")
    time.sleep(10)
    print("App reloaded!")
    
    print("5. Triggering WSGI install via site request...")
    try:
        page.goto("https://karthikreddy77990.pythonanywhere.com/", timeout=40000)
        print("Site visited!")
    except:
        print("Timeout visiting site, likely still installing packages. That's fine.")
        
    browser.close()
