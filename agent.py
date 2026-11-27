import asyncio
import os
from pathlib import Path
from dotenv import load_dotenv
from playwright.async_api import async_playwright

load_dotenv()

BASE_URL = "https://" + "door" + ".deu.ac.kr"

async def main():
    drive_dir = Path(os.getenv("DOWNLOAD_DIR"))
    drive_dir.mkdir(parents=True, exist_ok=True)

    door_id = os.getenv("DOOR_ID")
    door_pw = os.getenv("DOOR_PW")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context(accept_downloads=True)
        page = await context.new_page()

        print(f"1. Opening {BASE_URL}/Account/Index ...")
        await page.goto(f"{BASE_URL}/Account/Index", wait_until="domcontentloaded")

        # Fill DOOR ID and Password
        await page.locator("input[type='text']:visible").first.fill(door_id)
        await page.locator("input[type='password']:visible").first.fill(door_pw)
        await page.locator("a.btnLogin, button:has-text('로그인'), a:has-text('로그인')").first.click()

        await page.wait_for_url(lambda url: "Account/Index" not in url, timeout=15000)

        print("2. Opening 객체지향프로그래밍 II 강의자료...")
        await page.goto(f"{BASE_URL}/CRoom/CourseReference/95227", wait_until="domcontentloaded")

        print("3. Opening top lecture post...")
        post_link = page.locator("text=15. System Design - Extra Material").first
        await post_link.wait_for(state="visible")
        await post_link.click()
        await page.wait_for_load_state("domcontentloaded")
        await page.wait_for_timeout(1500)

        links = await page.eval_on_selector_all(
            "a",
            "els => els.map(e => ({text: e.innerText.trim(), href: e.href})).filter(x => x.text)"
        )
        print("Found links on post page:", [l for l in links if "file" in l["href"].lower() or "down" in l["href"].lower() or "." in l["text"]])

        await page.wait_for_timeout(4000)
        await browser.close()

if __name__ == "__main__":
    asyncio.run(main())
