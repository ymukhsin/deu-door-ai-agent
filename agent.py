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

def load_seen_files() -> set:
    if STATE_FILE.exists():
        return set(json.loads(STATE_FILE.read_text(encoding="utf-8")))
    return set()

def save_seen_files(seen: set):
    STATE_FILE.write_text(json.dumps(sorted(seen), indent=2), encoding="utf-8")

def safe_folder_name(name: str) -> str:
    return re.sub(r'[\\/*?:"<>|]', "_", name).strip()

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
        await page.wait_for_timeout(1500)

        # Grab ALL courses in the left sidebar (both 정규 and 일반) with their real titles
        raw_courses = await page.eval_on_selector_all(
            "a[href*='/CRoom/index/']",
            """els => els.map(e => {
                const href = e.getAttribute('href') || '';
                const parts = href.split('/CRoom/index/');
                const courseId = parts.length > 1 ? parts[1].replace(/\\D/g, '') : '';
                if (!courseId) return null;

                const row = e.closest('li, tr, div');
                const lines = (row ? row.innerText : e.innerText)
                    .split('\\n')
                    .map(s => s.trim())
                    .filter(s => s && s !== '정규' && s !== '일반' && !s.startsWith('운영기간'));

                return {
                    id: courseId,
                    name: lines.length > 0 ? lines[0] : ('Course_' + courseId)
                };
            }).filter(Boolean)"""
        )

        # Deduplicate by course ID while keeping every course in the sidebar
        courses = {}
        for c in raw_courses:
            if c["id"] not in courses:
                courses[c["id"]] = safe_folder_name(c["name"])

        print(f"2. Found {len(courses)} total courses: {list(courses.values())}")

        for course_id, course_name in courses.items():
            print(f"\n--- Checking [{course_name}] ---")
            course_folder = drive_dir / course_name
            course_folder.mkdir(parents=True, exist_ok=True)

            ref_url = f"{BASE_URL}/CRoom/CourseReference/{course_id}"
            await page.goto(ref_url, wait_until="domcontentloaded")
            await page.wait_for_timeout(1200)

            posts = await page.eval_on_selector_all(
                "a[href*='movedetail'], a[onclick*='movedetail']",
                """els => els.map(a => ({
                    title: a.innerText.trim(),
                    href: a.getAttribute('href') || '',
                    onclick: a.getAttribute('onclick') || ''
                })).filter(x => x.title)"""
            )

            top_posts = posts[:3]
            if not top_posts:
                print("   No posts in 강의자료.")
                continue

            for post in top_posts:
                try:
                    await page.goto(ref_url, wait_until="domcontentloaded")
                except Exception:
                    await page.wait_for_load_state("domcontentloaded")
                await page.wait_for_timeout(800)

                js_source = post["onclick"] or post["href"]
                m = re.search(r"movedetail\([^)]+\)", js_source)
                async with page.expect_navigation(wait_until="domcontentloaded"):
                    if m:
                        await page.evaluate(m.group(0))
                    else:
                        await page.locator(f"a:has-text({json.dumps(post['title'])})").first.click()
                await page.wait_for_timeout(1000)


                await page.wait_for_load_state("domcontentloaded")
                await page.wait_for_timeout(1000)

                file_links = page.locator("a[href*='downfile']")
                file_count = await file_links.count()

                for f_idx in range(file_count):
                    f_link = file_links.nth(f_idx)
                    href = await f_link.get_attribute("href") or ""
                    match = re.search(r"fno=(\d+)", href)
                    fno = match.group(1) if match else href

                    if fno in seen_fnos:
                        print(f"   [Skip] Already synced: {post['title']}")
                        continue

                    raw_name = safe_folder_name(await f_link.inner_text())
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
        print("\nAll courses synced!")

if __name__ == "__main__":
    asyncio.run(main())
