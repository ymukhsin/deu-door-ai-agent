import asyncio
import os
import shutil
from pathlib import Path
from dotenv import load_dotenv
from browser_use import Agent, Browser, ChatGoogle

load_dotenv()

async def main():
    workspace_dir = Path("./workspace").resolve()
    workspace_dir.mkdir(exist_ok=True)
    drive_dir = Path(os.getenv("DOWNLOAD_DIR"))

    sensitive_data = {
        "door_id": os.getenv("DOOR_ID"),
        "door_pw": os.getenv("DOOR_PW"),
    }

    task = """
    1. Go to https://deu.ac.kr
    2. Use type_secret('door_id') into the ID field and type_secret('door_pw') into the password field, then click the blue '로그인' button.
    3. On the main dashboard (door.deu.ac.kr), look at '나의 강의' on the left and click '객체지향프로그래밍 II (1)'.
    4. Click '강의자료' in the left sidebar menu.
    5. Click the top post ('15. System Design - Extra Material') and download its attached file.
    """

    # Try gemini-3.8-flash with automatic retries in case of temporary 503 traffic spikes
    models_to_try = [
        "gemini-3.7-flash",
        "gemini-3.5-flash-lite",
        "gemma-4-31b-it",
    ]


    for attempt, model_name in enumerate(models_to_try, 1):
        print(f"Attempt {attempt}: Starting agent with {model_name}...")
        browser = Browser("chromium", headless=False)
        llm = ChatGoogle(
            model=model_name,
            api_key=os.getenv("GEMINI_API_KEY")
        )
        agent = Agent(
            task=task,
            llm=llm,
            browser=browser,
            sensitive_data=sensitive_data,
            workspace=str(workspace_dir),
            judge=False,
        )
        result = await agent.run()
        await browser.close()

        if result.error and "503" in str(result.error):
            print(f"{model_name} busy (503). Waiting 5 seconds before retrying...")
            await asyncio.sleep(5)
            continue

        print("Done:", result.final_result())
        break

    dl_folder = workspace_dir / "downloads"
    if dl_folder.exists():
        for file in dl_folder.iterdir():
            if file.is_file():
                shutil.move(str(file), str(drive_dir / file.name))
                print(f"Moved to Google Drive: {file.name}")

if __name__ == "__main__":
    asyncio.run(main())
