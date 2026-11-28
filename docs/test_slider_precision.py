import asyncio
from playwright.async_api import async_playwright
from agent.runner import fill_and_verify

async def main():
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        page = await browser.new_page()
        await page.goto("http://127.0.0.1:8000/task/BENCH-005")
        await fill_and_verify(page, (4.0, 3.5, "This synthetic result and inspected page supply grounded supporting information."))
        assert await page.get_by_role("slider", name="Needs Met").input_value() == "4"
        assert await page.get_by_role("slider", name="Page Quality").input_value() == "3.5"
        print("PASS numeric slider validation: Needs Met 4.0 -> 4; Page Quality 3.5 -> 3.5")
        await browser.close()

if __name__ == "__main__":
    asyncio.run(main())
