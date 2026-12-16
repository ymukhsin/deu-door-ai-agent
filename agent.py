import urllib.request
import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path
from dotenv import load_dotenv
from google import genai
import markdown
from playwright.async_api import async_playwright
from pptx import Presentation

# A scheduled task runs with stdout redirected (which falls back to the ANSI codepage)
# or with no console at all (pythonw, where the stream is simply None). Under the
# first, the very first Korean course name raises UnicodeEncodeError; under the
# second, print() itself raises. Normalise both so an unattended run behaves the
# same as a terminal run.
for _name in ("stdout", "stderr"):
    _stream = getattr(sys, _name)
    if _stream is None:
        setattr(sys, _name, open(os.devnull, "w", encoding="utf-8"))
    elif hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

# Ensure working directory is always the project folder (for Windows Task Scheduler)
BASE_DIR = Path(__file__).resolve().parent
os.chdir(BASE_DIR)
load_dotenv()

BASE_URL = "https://" + "door" + ".deu.ac.kr"
STATE_FILE = Path("downloaded.json")
KATEX_DIR = (BASE_DIR / "static" / "katex").as_uri()
KATEX_JS = BASE_DIR / "static" / "katex" / "katex.min.js"

SUMMARY_PROMPT = """You are an elite university teaching assistant and exam coach. Create high-yield, structured exam-ready study notes from this lecture material in Markdown format.

STRUCTURE (start directly with `## 1. Core Topic & Overview` — do NOT include a top-level `#` document title):
## 1. Core Topic & Overview
- 2–3 sentences explaining what this lecture covers and why it matters.

## 2. Key Concepts & Definitions
- Bullet points with **bold terms**, clear plain-language definitions, and formal notation where relevant.

## 3. Essential Formulas, Algorithms, or Code Patterns
- Present key equations, complexity bounds, or clean code snippets clearly (skip if non-technical).

## 4. Worked Example, Real-World Use & Exam Traps
- **Worked Mini-Example:** 1 brief, concrete step-by-step example showing how to apply the main concept, formula, or code from this lecture.
- **Real-World Implementation:** 1–2 concise bullets explaining where this concept is used in real-world software, systems, or engineering (e.g., specific algorithms, libraries, products, or industries).
- **Common Exam Traps:** 2–3 specific mistakes students commonly make on exams for this topic.

## 5. High-Yield Exam Practice (Active Recall)
- 4–5 likely exam questions formatted as **Q:** followed immediately by a concise **A:** so the student can self-test.

FORMATTING & LANGUAGE RULES:
- Match the primary language of the lecture slides/PDF (English for English lectures, Korean for Korean lectures).
- Use standard LaTeX math: `$ ... $` for inline math (e.g., $\\mathbf{u} \\cdot \\mathbf{v} = 0$, $O(n \\log n)$) and `$$ ... $$` on its own line for display equations, fractions (`\\frac{a}{b}`), roots (`\\sqrt{x}`), and matrices (`\\begin{bmatrix} ... \\end{bmatrix}`).
- Put all programming code inside fenced code blocks (e.g., ```java, ```php, ```cpp, ```sql).
- Be concise, accurate, and dense with exam value—avoid fluff."""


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
  <title>{title}</title>
  <link rel="stylesheet" href="{katex_dir}/katex.min.css" />
  <script src="{katex_dir}/katex.min.js"></script>
  <script src="{katex_dir}/contrib/auto-render.min.js"></script>
  <style>
    @page {{
      size: A4;
      margin: 18mm 16mm 18mm 16mm;
    }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Malgun Gothic", sans-serif;
      line-height: 1.65;
      color: #111827;
      font-size: 11pt;
      margin: 0;
      padding: 0;
    }}
    h1 {{
      font-size: 18pt;
      color: #0f172a;
      border-bottom: 2px solid #2563eb;
      padding-bottom: 6px;
      margin-top: 0;
      margin-bottom: 14px;
    }}
    h2 {{
      font-size: 13.5pt;
      color: #1d4ed8;
      margin-top: 18px;
      margin-bottom: 8px;
      page-break-after: avoid;
    }}
    h3 {{
      font-size: 11.5pt;
      color: #1e293b;
      margin-top: 14px;
      margin-bottom: 6px;
      page-break-after: avoid;
    }}
    ul, ol {{ padding-left: 20px; margin-top: 4px; margin-bottom: 10px; }}
    li {{ margin-bottom: 6px; }}
    p {{ margin-top: 4px; margin-bottom: 8px; }}
    .katex-display {{
      margin: 10px 0;
      padding: 8px 12px;
      background: #f8fafc;
      border-left: 3px solid #2563eb;
      border-radius: 4px;
      overflow-x: auto;
      page-break-inside: avoid;
    }}
    code {{
      background: #f1f5f9;
      padding: 1px 5px;
      border-radius: 4px;
      font-family: Consolas, "Courier New", monospace;
      font-size: 9.5pt;
    }}
    pre {{
      background: #0f172a;
      color: #f8fafc;
      padding: 10px 12px;
      border-radius: 6px;
      font-size: 9pt;
      line-height: 1.45;
      white-space: pre-wrap;
      page-break-inside: avoid;
    }}
    pre code {{ background: transparent; color: inherit; padding: 0; }}
    table {{ border-collapse: collapse; width: 100%; margin: 10px 0; page-break-inside: avoid; }}
    th, td {{ border: 1px solid #cbd5e1; padding: 6px 8px; text-align: left; font-size: 10pt; }}
    th {{ background: #f1f5f9; font-weight: 600; }}
  </style>
</head>
<body>
  <h1>{title}</h1>
  {body}
  <script>
    renderMathInElement(document.body, {{
      delimiters: [
        {{left: '$$', right: '$$', display: true}},
        {{left: '$', right: '$', display: false}},
        {{left: '\\\\(', right: '\\\\)', display: false}},
        {{left: '\\\\[', right: '\\\\]', display: true}}
      ],
      throwOnError: false
    }});
    window.__katexDone = true;
  </script>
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

def build_html_document(md_text: str, source_name: str) -> str:
    # 1. Stash fenced & inline code blocks so PHP $vars or underscores aren't touched
    code_blocks = []
    def _stash_code(match):
        code_blocks.append(match.group(0))
        return f"@@CODE_{len(code_blocks) - 1}@@"

    protected_md = re.sub(r"```.*?```|`[^`\n]+`", _stash_code, md_text, flags=re.DOTALL)

    # 2. Stash LaTeX math blocks before Markdown parses underscores
    math_blocks = []
    def _stash_math(match):
        math_blocks.append(match.group(0))
        return f"@@MATH_{len(math_blocks) - 1}@@"

    protected_md = re.sub(
        r"\$\$.*?\$\$|\\\[.*?\\\]|\$[^\$\n]+?\$|\\\(.*?\\\)",
        _stash_math,
        protected_md,
        flags=re.DOTALL,
    )

    # 3. Restore code blocks for Markdown rendering
    for idx, block in enumerate(code_blocks):
        protected_md = protected_md.replace(f"@@CODE_{idx}@@", block)

    html_body = markdown.markdown(protected_md, extensions=["fenced_code", "tables"])

    # 4. Restore raw LaTeX blocks untouched for KaTeX
    for idx, block in enumerate(math_blocks):
        html_body = html_body.replace(f"@@MATH_{idx}@@", block)

    return HTML_TEMPLATE.format(title=source_name, katex_dir=KATEX_DIR, body=html_body)

async def save_as_pdf(context, md_text: str, source_name: str, pdf_output_path: Path):
    full_html = build_html_document(md_text, source_name)
    tmp_html = BASE_DIR / "_tmp_render.html"
    tmp_html.write_text(full_html, encoding="utf-8")

    pdf_page = await context.new_page()
    try:
        await pdf_page.goto(tmp_html.as_uri(), wait_until="load")
        await pdf_page.wait_for_function("window.__katexDone === true", timeout=10000)
        await pdf_page.evaluate("document.fonts.ready")
        pdf_output_path.parent.mkdir(parents=True, exist_ok=True)
        await pdf_page.pdf(
            path=str(pdf_output_path),
            format="A4",
            print_background=True,
        )
    finally:
        await pdf_page.close()
        if tmp_html.exists():
            tmp_html.unlink()

async def generate_summary(context, gemini_client: genai.Client, file_path: Path, summary_path: Path):
    if not KATEX_JS.exists():
        # Without KaTeX the page throws on renderMathInElement, window.__katexDone is
        # never set, and every file burns a 10s wait_for_function timeout for no
        # stated reason. Say what is wrong and skip.
        print("   [Summary Skipped] static/katex is missing — PDF notes cannot render maths.")
        return False
    ext = file_path.suffix.lower()
    if ext not in {".pdf", ".pptx"}:
        print(f"   [Summary Skipped] Unsupported format ({file_path.name})")
        return False
    if summary_path.exists():
        print(f"   [Summary Exists] {summary_path.name}")
        return False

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
                return False
            prompt_contents = [f"{SUMMARY_PROMPT}\n\nLecture Slides Content:\n{slide_text}"]

        for model_name in FALLBACK_MODELS:
            try:
                response = gemini_client.models.generate_content(
                    model=model_name,
                    contents=prompt_contents,
                )
                await save_as_pdf(context, response.text, file_path.stem, summary_path)
                print(f"   [PDF Summary Saved! ({model_name})] {summary_path}")
                time.sleep(4)
                return True
            except Exception as e:
                err_str = str(e)[:160]
                # Every provider failure degrades to "try the next model" instead of
                # aborting: a transient 400 right after upload, a quota error or a
                # renamed model must never end the whole sync. If all models fail, no
                # summary is written, so the file is simply retried on the next run.
                print(f"   [Retrying] {model_name} failed ({err_str}); trying next model...")
                time.sleep(2)
                continue
        print(f"   [Summary Deferred] All models temporarily busy for {file_path.name}; will retry on next run.")
        return False
    finally:
        if uploaded is not None:
            try:
                gemini_client.files.delete(name=uploaded.name)
            except Exception:
                pass  # a cleanup failure must not mask the real result

def notify(stats, duration_s, error=None):
    """Post the run summary to the door-probe Worker, which sends the Telegram
    message. No bot token lives here: the Worker holds it, this machine only has
    a shared key. Never raises — a failed notification must not fail the sync."""
    url = os.getenv("AGENT_REPORT_URL")
    key = os.getenv("AGENT_REPORT_KEY")
    if not url or not key:
        print("   [Notify] AGENT_REPORT_URL / AGENT_REPORT_KEY not set — skipping")
        return False

    payload = {
        "courses": stats.get("courses", 0),
        "new": stats.get("new", 0),
        "synced": stats.get("skipped", 0),
        "summaries": stats.get("summaries", 0),
        "failed": stats.get("failed", 0),
        "durationS": round(duration_s),
        "names": list(stats.get("names", []))[:5],
    }
    if error:
        payload["error"] = error

    last_error = None
    for attempt in range(1, 4):
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    # Cloudflare answers 403 to the default "Python-urllib/x.y" agent
                    # (bot heuristic); a descriptive one passes. Do not remove.
                    "User-Agent": "deu-door-agent/1.0 (Windows scheduled task)",
                    "X-Agent-Key": key,
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as r:
                status = r.status
                body = json.loads(r.read().decode("utf-8") or "{}")
            ok = bool(body.get("ok"))
            print(f"   [Notify] {'sent' if ok else 'rejected'} (HTTP {status})")
            return ok
        except Exception as e:
            last_error = e
            print(f"   [Notify] attempt {attempt}/3 failed: {e}")
            if attempt < 3:
                time.sleep(3 * attempt)
    print(f"   [Notify] failed: {last_error}")
    return False


async def goto_retry(page, url, *, attempts=3, timeout=60000, wait_until="domcontentloaded"):
    """DOOR's portal occasionally stalls at the TLS handshake or loads slowly.
    One retry with a longer timeout turns a lost night into a short delay."""
    last = None
    for i in range(attempts):
        try:
            return await page.goto(url, wait_until=wait_until, timeout=timeout)
        except Exception as e:
            last = e
            first = str(e).splitlines()[0][:140] if str(e) else type(e).__name__
            print(f"   [Retry] goto {url} failed (attempt {i+1}/{attempts}): {first}")
            await asyncio.sleep(3 * (i + 1))
    raise last


async def main():
    started = time.time()
    lectures_dir = Path(os.getenv("DOWNLOAD_DIR"))
    summaries_dir = lectures_dir.parent / "DEU_Summaries_Out"
    lectures_dir.mkdir(parents=True, exist_ok=True)
    summaries_dir.mkdir(parents=True, exist_ok=True)

    if not KATEX_JS.exists():
        print("WARNING: static/katex is missing — summary PDFs will be skipped (maths cannot render).")

    seen_fnos = load_seen_files()
    door_id = os.getenv("DOOR_ID")
    door_pw = os.getenv("DOOR_PW")
    gemini_key = os.getenv("GEMINI_API_KEY")
    gemini_client = genai.Client(api_key=gemini_key) if gemini_key else None

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(accept_downloads=True)
        page = await context.new_page()
        # DOOR pages settle in 1-2s. A 20s ceiling means a stuck navigation costs one
        # post instead of the whole run (Playwright's default is 30s).
        page.set_default_timeout(20000)

        print("1. Logging into Dong-eui DOOR...")
        last_login_error = None
        for attempt in range(1, 4):
            try:
                await goto_retry(page, f"{BASE_URL}/Account/Index")
                await page.locator("input[type='text']:visible").first.fill(door_id)
                await page.locator("input[type='password']:visible").first.fill(door_pw)
                await page.locator("a.btnLogin, button:has-text('로그인'), a:has-text('로그인')").first.click()
                await page.wait_for_url(lambda url: "Account/Index" not in url, timeout=30000)
                await page.wait_for_timeout(1500)
                last_login_error = None
                break
            except Exception as e:
                last_login_error = e
                first = str(e).splitlines()[0][:140] if str(e) else type(e).__name__
                print(f"   [Retry] login attempt {attempt}/3 failed: {first}")
                if attempt == 3:
                    raise
                await asyncio.sleep(5 * attempt)

        raw_courses = await page.eval_on_selector_all(
            "a[href*='/CRoom/index/']",
            r"""els => els.map(e => {
                const href = e.getAttribute('href') || '';
                const parts = href.split('/CRoom/index/');
                const courseId = parts.length > 1 ? parts[1].replace(/\D/g, '') : '';
                if (!courseId) return null;

                const row = e.closest('li, tr, div');
                const raw = (row ? row.innerText : e.innerText)
                    .split('\n')
                    .map(s => s.trim())
                    .filter(Boolean);
                // DOOR badges every room: 정규 for a real lecture, 일반 for
                // 비교과/내부교육 (인권센터, 도서관, 취업지원팀…).
                const badge = raw.find(s => s === '정규' || s === '일반') || '';
                const lines = raw.filter(s => s !== '정규' && s !== '일반' && !s.startsWith('운영기간'));

                return {
                    id: courseId,
                    badge: badge,
                    name: lines.length > 0 ? lines[0] : ('Course_' + courseId)
                };
            }).filter(Boolean)"""
    )


        courses = {}
        skipped_rooms = []
        for c in raw_courses:
            if c["id"] in courses:
                continue
            # 일반 rooms are 비교과/내부교육; they never carry lecture materials, so
            # each one is a wasted page load per run. An unknown badge is kept
            # rather than dropped: if DOOR rewords it, this run should do too much
            # work, never silently too little.
            if c.get("badge") == "일반":
                skipped_rooms.append(c["name"])
                continue
            courses[c["id"]] = safe_folder_name(c["name"])

        print(f"2. Found {len(courses)} lecture course(s); skipped {len(skipped_rooms)} 비교과/일반 room(s).")

        # Counters for the closing report. "All courses synced and summarized!" used
        # to print unconditionally, which is a lie on a run where every course
        # failed — exactly the case a log reader needs to spot.
        stats = {"courses": 0, "new": 0, "skipped": 0, "summaries": 0, "failed": 0, "names": []}

        async def scan_course(course_id: str, course_name: str):
            stats["courses"] += 1
            print(f"\n--- Checking [{course_name}] ---")
            course_lecture_folder = lectures_dir / course_name
            course_summary_folder = summaries_dir / course_name
            course_lecture_folder.mkdir(parents=True, exist_ok=True)

            ref_url = f"{BASE_URL}/CRoom/CourseReference/{course_id}"
            await goto_retry(page, ref_url)
            await page.wait_for_timeout(1200)

            posts = await page.eval_on_selector_all(
                "a[href*='movedetail'], a[onclick*='movedetail']",
                """els => els.map(a => ({
title: a.innerText.trim(),
href: a.getAttribute('href') || '',
onclick: a.getAttribute('onclick') || ''
})).filter(x => x.title)"""
            )

            # Newest three posts per course. One is not enough: a post that carries
            # no attachment (plain notice, "exam next week" text) would hide the
            # files below it for good, and two materials posted the same day would
            # mean the older one is never fetched. Three covers a normal posting
            # burst without opening every detail page.
            top_posts = posts[:3]
            if not top_posts:
                print("   No posts in 강의자료.")
                return

            for post in top_posts:
                try:
                    await goto_retry(page, ref_url)
                except Exception:
                    await page.wait_for_load_state("domcontentloaded")

                await page.wait_for_timeout(800)
                js_source = post["onclick"] or post["href"]
                m = re.search(r"movedetail\([^)]+\)", js_source)

                # A post that will not open (movedetail changed, a popup instead of a
                # navigation, a slow page) must cost this post only, never the run.
                try:
                    async with page.expect_navigation(wait_until="domcontentloaded"):
                        if m:
                            await page.evaluate(m.group(0))
                        else:
                            await page.locator(f"a:has-text({json.dumps(post['title'])})").first.click()
                except Exception as e:
                    print(f"   [Post Error] {post['title'][:60]}: {e}")
                    continue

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
                    summary_path = course_summary_folder / f"{dest_path.stem}_Summary.pdf"

                    if fno in seen_fnos and dest_path.exists():
                        stats["skipped"] += 1
                        print(f"   [Skip] Already synced: {raw_name}")
                        if gemini_client and dest_path.suffix.lower() in {".pdf", ".pptx"} and not summary_path.exists():
                            try:
                                if await generate_summary(context, gemini_client, dest_path, summary_path):
                                    stats["summaries"] += 1
                            except Exception as e:
                                print(f"   [Summary Error] {raw_name}: {e}")
                        continue

                    print(f"   [Downloading] {raw_name} ...")
                    try:
                        async with page.expect_download() as download_info:
                            await f_link.click()
                        download = await download_info.value
                        await download.save_as(str(dest_path))
                    except Exception as e:
                        # fno is not recorded as seen, so the next run retries this file.
                        print(f"   [Download Error] {raw_name}: {e}")
                        continue
                    seen_fnos.add(fno)
                    save_seen_files(seen_fnos)
                    stats["new"] += 1
                    stats["names"].append(raw_name)
                    print(f"   [Saved!] {dest_path}")

                    if gemini_client:
                        try:
                            if await generate_summary(context, gemini_client, dest_path, summary_path):
                                stats["summaries"] += 1
                        except Exception as e:
                            print(f"   [Summary Error] {raw_name}: {e}")

        for course_id, course_name in courses.items():
            try:
                await scan_course(course_id, course_name)
            except Exception as e:
                stats["failed"] += 1
                # One broken course room must never stop the others from syncing.
                print(f"   [Course Error] {course_name}: {e} — continuing with the next course")

        await browser.close()

    print(
        f"\nDone: {stats['courses']} course(s) scanned · {stats['new']} new file(s) downloaded · "
        f"{stats['skipped']} already synced · {stats['summaries']} summary PDF(s) written"
    )
    if stats["failed"]:
        print(f"{stats['failed']} course(s) failed — see [Course Error] above; this run did NOT fully succeed.")
    elif stats["courses"] == 0:
        print("No courses found at all — the login or the 나의 강의 list returned nothing.")

    notify(stats, time.time() - started)


if __name__ == "__main__":
    _t0 = time.time()
    try:
        asyncio.run(main())
    except Exception as e:
        # Without this the task dies with a traceback in a hidden console and the
        # only witness is a log nobody reads.
        notify({"courses": 0, "new": 0, "skipped": 0, "summaries": 0, "failed": 0},
               time.time() - _t0, error=f"crashed: {type(e).__name__}: {e}")
        raise
    