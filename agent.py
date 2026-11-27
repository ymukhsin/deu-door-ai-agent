import asyncio
import os
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from browser_use import Agent, Browser, BrowserConfig

load_dotenv()

async def main():
    browser = Browser(
        config=BrowserConfig(
            headless=False,  # Visible so you can watch the first test!
            extra_chromium_args=[
                f"--download.default_directory={os.getenv('DOWNLOAD_DIR')}"
            ]
        )
    )

    llm = ChatGoogleGenerativeAI(
        model="gemini-2.5-flash",
        api_key=os.getenv("GEMINI_API_KEY")
    )

    task = f"""
    1. Go to https://deu.ac.kr
    2. Enter '{os.getenv('DOOR_ID')}' into the ID field and '{os.getenv('DOOR_PW')}' into the password field, then click the blue '로그인' button.
    3. On the main dashboard (door.deu.ac.kr), look at '나의 강의' on the left and click '객체지향프로그래밍 II (1)'.
    4. Click '강의자료' in the left sidebar menu.
    5. Click the top post ('15. System Design - Extra Material') and download its attached file.
    """

    agent = Agent(task=task, llm=llm, browser=browser)
    result = await agent.run()
    print("Done:", result.final_result())
    await browser.close()

if __name__ == "__main__":
    asyncio.run(main())
