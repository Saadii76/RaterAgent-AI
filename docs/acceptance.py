"""End-to-end acceptance test for the local operator dashboard (requires running server)."""
import asyncio
import json
from urllib.request import Request, urlopen
from playwright.async_api import async_playwright

BASE = "http://127.0.0.1:8000"

def post(path):
    with urlopen(Request(BASE + path, data=b"", method="POST"), timeout=6):
        pass

async def main():
    post("/reset")
    errors=[]
    async with async_playwright() as p:
        browser=await p.chromium.launch(headless=True)
        page=await browser.new_page()
        page.on("pageerror",lambda error:errors.append(str(error)))
        await page.goto(BASE + "/dashboard")
        await page.get_by_text("Session controls").wait_for()
        await page.wait_for_timeout(1000)
        assert not errors, "Dashboard JS errors: "+str(errors)
        await page.locator("#evaluator").select_option("fixture")
        await page.locator("#monitoring").uncheck()
        await page.locator("#interval").fill("10")
        await page.get_by_role("button", name="Start agent").click()
        await page.wait_for_function("""() => document.querySelector('#running').textContent==='RUNNING'
                            || document.querySelector('#complete').textContent==='2'""", timeout=15000)
        await page.wait_for_function("() => document.querySelector('#complete').textContent==='2'", timeout=25000)
        await page.wait_for_function("() => document.querySelector('#running').textContent==='STOPPED'", timeout=12000)
        assert await page.locator("#remaining").inner_text()=="0"
        assert await page.locator("#timer").inner_text()=="Off"
        await page.screenshot(path="docs/dashboard.png", full_page=True)
        await page.get_by_role("button", name="Load 20 benchmark tasks").click()
        await page.wait_for_function("() => document.querySelector('#remaining').textContent==='20'", timeout=12000)
        await page.get_by_role("button", name="Start agent").click()
        await page.wait_for_function("() => document.querySelector('#complete').textContent==='20'", timeout=60000)
        await page.wait_for_function("() => document.querySelector('#running').textContent==='STOPPED'", timeout=12000)
        assert await page.locator("#remaining").inner_text()=="0"
        assert await page.locator("#timer").inner_text()=="Off"
        await page.screenshot(path="docs/dashboard_benchmark.png", full_page=True)
        assert not errors, "Dashboard JavaScript errors: "+str(errors)
        await browser.close()
    print("PASS: visible dashboard controls, 2 demo submissions, 20 benchmark submissions, empty queue, timer off")

if __name__=="__main__":
    asyncio.run(main())
