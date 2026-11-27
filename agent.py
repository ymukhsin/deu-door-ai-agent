import asyncio
import json
import os
import re
import time
from pathlib import Path
from dotenv import load_dotenv
from google import genai
import markdown
from playwright.async_api import async_playwright
from pptx import Presentation

# Ensure working directory is always the project folder (for Windows Task Scheduler)
os.chdir(Path(__file__).resolve().parent)
load_dotenv()

BASE_URL = "https://" + "door" + ".deu.ac.kr"
STATE_FILE = Path("downloaded.json")

SUMMARY_PROMPT = """You are an expert university study assistant. Create clear, structured exam-ready study notes from this lecture material in Markdown format:
1. **Core Topic & Overview** (2-3 sentences)
2. **Key Concepts & Definitions** (bullet points with bold terms)
3. **Important Formulas, Algorithms, or Code Patterns** (if applicable)
4. **Likely Exam Questions & Takeaways** (3-5 concise bullets)
Keep it clear, accurate, and easy to review before exams."""

FALLBACK_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
    "gemini-3.8-flash",
]

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{title}</title>
  <style>
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Malgun Gothic", sans-serif;
      line-height: 1.65;
      color: #1f2937;
      max-width: 820px;
      margin: 2rem auto;
      padding: 0 1.25rem;
      background: #f9fafb;
    }}
    .card {{
      background: #ffffff;
      border-radius: 12px;
      padding: 2rem 2.25rem;
      box-shadow: 0 2px 10px rgba(0, 0, 0, 0.06);
    }}
    h1 {{ font-size: 1.65rem; color: #111827; border-bottom: 2px solid #e5e7eb; padding-bottom: 0.5rem; }}
    h2 {{ font-size: 1.25rem; color: #1d4ed8; margin-top: 1.6rem; }}
    h3 {{ font-size: 1.05rem; color: #374151; margin-top: 1.2rem; }}
    ul, ol {{ padding-left: 1.4rem; }}
    li {{ margin-bottom: 0.4rem; }}
    code {{ background: #f3f4f6; padding: 0.15rem 0.4rem; border-radius: 4px; font-size: 0.9em; }}
    pre {{ background: #111827; color: #f9fafb; padding: 1rem; border-radius: 8px; overflow-x: auto; }}
    pre code {{ background: transparent; color: inherit; padding: 0; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>{title}</h1>
    {body}
  </div>
</body>
</html>
"""

def load_seen_files() -> set:
    if STATE_FILE.exists():
        return set(json.loads(STATE_FILE.read_text(encoding="utf-8")))
    return set()

def save_seen_files(seen: set):
    STATE_FILE.write_text(json.dumps(sorted(seen), indent=2), encoding="utf-8")

def safe_folder_name(name: str) -> str:
    return re.sub(r'[\\/*?:"<>|]', "_", name).strip()

def extract_pptx_text(pptx_path: Path) -> str:
    prs = Presentation(str(pptx_path))
    slides_output = []
    for idx, slide in enumerate(prs.slides, start=1):
        texts = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                t = shape.text_frame.text.strip()
                if t:
                    texts.append(t)
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                texts.append(f"[Speaker Notes]: {notes}")
        if texts:
            slides_output.append(f"--- Slide {idx} ---\n" + "\n".join(texts))
    return "\n\n".join(slides_output)

def save_as_html(md_text: str, source_name: str, summary_path: Path):
    html_body = markdown.markdown(md_text, extensions=["fenced_code", "tables"])
    full_html = HTML_TEMPLATE.format(title=source_name, body=html_body)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(full_html, encoding="utf-8")

def generate_summary(gemini_client: genai.Client, file_path: Path, summary_path: Path):
    ext = file_path.suffix.lower()
    if ext not in {".pdf", ".pptx"}:
        print(f"   [Summary Skipped] Unsupported format ({file_path.name})")
        return
    if summary_path.exists():
        print(f"   [Summary Exists] {summary_path.name}")
        return

    uploaded = None
    try:
        if ext == ".pdf":
            print(f"   [Summarizing PDF] Uploading {file_path.name} to Gemini...")
            uploaded = gemini_client.files.upload(file=str(file_path))
            prompt_contents = [uploaded, SUMMARY_PROMPT]
        else:
            print(f"   [Summarizing PPTX] Extracting slides from {file_path.name}...")
            slide_text = extract_pptx_text(file_path)
            if not slide_text.strip():
                print(f"   [Summary Skipped] No readable text in {file_path.name}")
                return
            prompt_contents = [f"{SUMMARY_PROMPT}\n\nLecture Slides Content:\n{slide_text}"]

        for model_name in FALLBACK_MODELS:
            try:
                response = gemini_client.models.generate_content(
                    model=model_name,
                    contents=prompt_contents,
                )
                save_as_html(response.text, file_path.stem, summary_path)
                print(f"   [HTML Summary Saved! ({model_name})] {summary_path}")
                time.sleep(4)
                return
            except Exception as e:
                err_str = str(e)
                if "503" in err_str or "429" in err_str or "404" in err_str:
                    print(f"   [Retrying] {model_name} busy/quota-limited, trying next model...")
                    time.sleep(2)
                    continue
                raise
        print(f"   [Summary Deferred] All models temporarily busy for {file_path.name}; will retry on next run.")
    finally:
        if uploaded is not None:
            gemini_client.files.delete(name=uploaded.name)

async def main():
    lectures_dir = Path(os.getenv("DOWNLOAD_DIR"))
    summaries_dir = lectures_dir.parent / "DEU_Summaries_Out"
    lectures_dir.mkdir(parents=True, exist_ok=True)
    summaries_dir.mkdir(parents=True, exist_ok=True)

    seen_fnos = load_seen_files()
    door_id = os.getenv("DOOR_ID")
    door_pw = os.getenv("DOOR_PW")
    gemini_key = os.getenv("GEMINI_API_KEY")
    gemini_client = genai.Client(api_key=gemini_key) if gemini_key else None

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

        courses = {}
        for c in raw_courses:
            if c["id"] not in courses:
                courses[c["id"]] = safe_folder_name(c["name"])

        print(f"2. Found {len(courses)} total courses.")

        for course_id, course_name in courses.items():
            print(f"\n--- Checking [{course_name}] ---")
            course_lecture_folder = lectures_dir / course_name
            course_summary_folder = summaries_dir / course_name
            course_lecture_folder.mkdir(parents=True, exist_ok=True)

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

                file_links = page.locator("a[href*='downfile']")
                file_count = await file_links.count()

                for f_idx in range(file_count):
                    f_link = file_links.nth(f_idx)
                    href = await f_link.get_attribute("href") or ""
                    match = re.search(r"fno=(\d+)", href)
                    fno = match.group(1) if match else href
                    raw_name = safe_folder_name(await f_link.inner_text())
                    dest_path = course_lecture_folder / raw_name
                    summary_path = course_summary_folder / f"{dest_path.stem}_Summary.html"
                    if fno in seen_fnos and dest_path.exists():
                        print(f"   [Skip] Already synced: {raw_name}")
                        if gemini_client and dest_path.suffix.lower() in {".pdf", ".pptx"} and not summary_path.exists():
                            try:
                                generate_summary(gemini_client, dest_path, summary_path)
                            except Exception as e:
                                print(f"   [Summary Error] {raw_name}: {e}")
                        continue
                    print(f"   [Downloading] {raw_name} ...")
                    async with page.expect_download() as download_info:
                        await f_link.click()
                    download = await download_info.value
                    await download.save_as(str(dest_path))
                    seen_fnos.add(fno)
                    save_seen_files(seen_fnos)
                    print(f"   [Saved!] {dest_path}")
                    if gemini_client:
                        try:
                            generate_summary(gemini_client, dest_path, summary_path)
                        except Exception as e:
                            print(f"   [Summary Error] {raw_name}: {e}")
        await browser.close()
    print("\nAll courses synced and summarized!")


if __name__ == "__main__":
    asyncio.run(main())