import asyncio
import json
import os
import re
from pathlib import Path
from dotenv import load_dotenv
from playwright.async_api import async_playwright

load_dotenv()

BASE_URL = "https://" + "door" + ".deu.ac.kr"
STATE_FILE = Path("downloaded.json")

# Add any other course IDs from DOOR URLs (/CRoom/CourseReference/<ID>)
COURSES = {
    "객체지향프로그래밍_II": "95227",
}

def load_seen_files() -> set:
    if STATE_FILE.exists():
        return set(json.loads(STATE_FILE.read_text(encoding="utf-8")))
    return set()

def save_seen_files(seen: set):
    STATE_FILE.write_text(json.dumps(sorted(seen), indent=2), encoding="utf-8")

async def main():
    drive_dir = Path(os.getenv("DOWNLOAD_DIR"))
    drive_dir.mkdir(parents=True, exist_ok=True)
    seen_fnos = load_seen_files()

    door_id = os.getenv("DOOR_ID")
    door_pw = os.getenv("DOOR_PW")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(accept_downloads=True)
        page = await context.new_page()

        print("1. Logging into Dong-eui DOOR...")
        await page.goto(f"{BASE_URL}/Account/Index", wait_until="domcontentloaded")
        await page.locator("input[type='text']:visible").first.fill(door_id)
        await page.locator("input[type='password']:visible").first.fill(door_pw)
        await page.locator("a.btnLogin, button:has-text('로그인'), a:has-text('로그인')").first.click()
        await page.wait_for_url(lambda url: "Account/Index" not in url, timeout=15000)

        for course_name, course_id in COURSES.items():
            print(f"\n2. Checking [{course_name}] for new materials...")
            course_folder = drive_dir / course_name
            course_folder.mkdir(parents=True, exist_ok=True)

            ref_url = f"{BASE_URL}/CRoom/CourseReference/{course_id}"
            await page.goto(ref_url, wait_until="domcontentloaded")
            await page.wait_for_timeout(1000)

            # Check only the top 3 newest posts in 강의자료
            post_selector = "table tbody tr td a"
            count = min(await page.locator(post_selector).count(), 3)

            for i in range(count):
                await page.goto(ref_url, wait_until="domcontentloaded")
                await page.wait_for_timeout(800)

                link = page.locator(post_selector).nth(i)
                title = (await link.inner_text()).strip()
                await link.click()
                await page.wait_for_load_state("domcontentloaded")
                await page.wait_for_timeout(1000)

                file_links = page.locator("a[href*='downfile']")
                for f_idx in range(await file_links.count()):
                    f_link = file_links.nth(f_idx)
                    href = await f_link.get_attribute("href") or ""
                    match = re.search(r"fno=(\d+)", href)
                    fno = match.group(1) if match else href

                    if fno in seen_fnos:
                        print(f"   [Skip] Already downloaded: {title}")
                        continue

                    raw_name = (await f_link.inner_text()).strip()
                    dest_path = course_folder / raw_name

                    print(f"   [Downloading] {raw_name} ...")
                    async with page.expect_download() as download_info:
                        await f_link.click()
                    download = await download_info.value
                    await download.save_as(str(dest_path))

                    seen_fnos.add(fno)
                    save_seen_files(seen_fnos)
                    print(f"   [Saved!] {dest_path}")

        await browser.close()
        print("\nSync complete!")

if __name__ == "__main__":
    asyncio.run(main())
