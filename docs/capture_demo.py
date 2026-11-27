"""Capture the synthetic rating UI for documentation."""
from pathlib import Path
from urllib.request import Request, urlopen
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8000"
def post(path):
    with urlopen(Request(BASE + path, data=b"", method="POST"), timeout=8):
        pass

post("/reset")
post("/acquire")
try:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1200, "height": 900}, device_scale_factor=1)
        page.goto(BASE + "/task/DEMO-001")
        output = Path(__file__).with_name("demo.png")
        page.screenshot(path=str(output), full_page=True)
        print("Saved screenshot:", output)
        browser.close()
finally:
    post("/reset")
