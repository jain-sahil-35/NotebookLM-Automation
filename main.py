import os
import time
from playwright.sync_api import sync_playwright
import pyperclip
from yt_dlp import YoutubeDL
import re
import config
import logging
from urllib.parse import urlparse

os.makedirs(config.LOG_DIR, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.FileHandler(f"{config.LOG_DIR}/run.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)

logger = logging.getLogger(__name__)

def launch_browser(playwright):
    context = playwright.firefox.launch_persistent_context(
        user_data_dir=config.USER_DATA_DIR,
        headless=config.HEADLESS
    )

    page = context.pages[0] if context.pages else context.new_page()

    open_notebooklm(page)

    return context, page

def load_prompt() -> str:
    """Load the NotebookLM prompt from prompt.txt."""
    with open("prompt.txt", "r", encoding="utf-8") as f:
        return f.read()

def get_playlist_videos(url):
    ydl_opts = {
        **config.BASE_YDL_OPTS,
        "extract_flat": True
    }
    with YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)

    videos = []

    for entry in info.get("entries", []):

        if entry is None:
            continue

        videos.append({
            "url": f"https://www.youtube.com/watch?v={entry['id']}",
            "title": entry.get("title", "Unknown Title")
        })
    
    return videos

def is_playlist(url):
    ydl_opts = {
        **config.BASE_YDL_OPTS,
        "extract_flat": True,
    }

    with YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)

    return "entries" in info

def open_notebooklm(page):
    page.goto(config.NOTEBOOKLM_URL)
    page.wait_for_load_state("domcontentloaded")

def is_notebooklm_url(url: str) -> bool:
    """Return True only for URLs hosted on the official NotebookLM domain."""
    return urlparse(url).hostname == "notebooklm.google.com"


def create_notebook(page) -> str:
    """Create a notebook and return its exact URL for later identity checks."""
    logger.info("Creating a new notebook...")
    starting_url = page.url

    create_card = page.get_by_label("Create new notebook")
    create_card.wait_for(state="visible")
    create_card.click()

    # Do not guess which notebook was created. Capture the URL reached by this
    # exact create action, and fail safely if navigation cannot be identified.
    page.wait_for_url(
        lambda current_url: current_url != starting_url,
        timeout=60000
    )

    notebook_url = page.url
    if not is_notebooklm_url(notebook_url) or notebook_url == starting_url:
        raise RuntimeError(
            "Could not verify the newly created NotebookLM notebook URL; "
            "automatic cleanup must remain disabled."
        )

    logger.info("Created notebook at verified URL: %s", notebook_url)
    return notebook_url

def import_youtube(page, url):
    logger.info("Importing YouTube video...")
    dialog = page.get_by_role("dialog", name="Create Audio and Video")
    dialog.wait_for()
    search_box = dialog.get_by_placeholder("Search the web for new sources")
    search_box.fill(url)
    search_box.press("Enter")

def wait_for_summary(page):
    logger.info("Waiting for summary...")
    summary_ready = page.get_by_role("button", name="Good summary")
    summary_ready.wait_for()
    logger.info("✅ Summary generated!")

def send_prompt(page, prompt):
    logger.info("Generating notes...")
    chat_box = page.get_by_role("textbox", name="Query box")
    chat_box.fill(prompt)
    chat_box.press("Enter")

def wait_for_response(page):

    logger.info("Waiting for NotebookLM...")

    copy_button = page.get_by_role(
        "button",
        name=re.compile("Copy model response")
    )

    copy_button.wait_for(state="visible", timeout=600000)

    while not copy_button.is_enabled():
        time.sleep(1)

    stable = 0
    previous = ""

    while stable < config.STABLE_COUNT:

        current = ""

        # Retry copying up to 3 times
        for _ in range(3):
            copy_button.click()
            time.sleep(config.CLIPBOARD_WAIT)

            current = pyperclip.paste().strip()

            if current:
                break

        if current and current == previous:
            stable += 1
        else:
            stable = 0
            previous = current

        time.sleep(config.STABLE_WAIT)

    return current

def get_video_title(url) -> str:
    ydl_opts = {
        **config.BASE_YDL_OPTS,
        "no_warnings": True,
    }
    with YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        return info.get('title', 'Unknown Title')

def sanitize_filename(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*]', '-', name)
    name = re.sub(r"\s+", " ", name)
    return name.strip()

def get_output_path(title: str, index=None) -> str:
    """Return the exact output path used for a video's Markdown notes."""
    filename = sanitize_filename(title)

    if index is not None:
        filename = f"{index:02d} - {filename}"

    return os.path.join(config.OUTPUT_DIR, f"{filename}.md")


def save_notes(notes, title, index=None):
    os.makedirs(config.OUTPUT_DIR, exist_ok=True)
    output_path = get_output_path(title, index)

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(notes)

    logger.info(f"✅ Saved: {os.path.basename(output_path)}")

def return_to_homepage(page):
    """
    Return to the NotebookLM homepage without deleting anything.

    Automatic deletion is intentionally disabled until the automation can
    identify the exact notebook it created and verify that identity before
    acting. This avoids accidentally deleting a user's existing notebook.
    """
    logger.info(
        "Automatic notebook deletion is disabled for safety. "
        "Returning to the NotebookLM homepage; the generated notebook is retained."
    )
    page.goto(config.NOTEBOOKLM_URL)
    page.wait_for_load_state("domcontentloaded")
    page.get_by_label("Create new notebook").wait_for(timeout=60000)

def process_video(url, title, page, prompt, index=None):
    notebook_url = create_notebook(page)
    logger.info("Processing notebook: %s", notebook_url)
    import_youtube(page, url)
    wait_for_summary(page)
    time.sleep(config.SUMMARY_WAIT)
    send_prompt(page, prompt)
    notes = wait_for_response(page)
    save_notes(notes, title, index)
    return_to_homepage(page)
    logger.info(f"Finished: {title}")

def note_exists(title: str, index=None) -> bool:
    """Check for notes using the same filename convention as save_notes()."""
    return os.path.exists(get_output_path(title, index))

def main():

    url = pyperclip.paste().strip()

    if not url.startswith("https://"):
        logger.error("Clipboard doesn't contain a valid URL.")
        return

    prompt = load_prompt()

    with sync_playwright() as p:

        context, page = launch_browser(p)

        if is_playlist(url):
        
            playlist = get_playlist_videos(url)
    
            logger.info(f"Found {len(playlist)} videos.")

            processed = 0
    
            for i, video in enumerate(playlist, start=1):
                logger.info(f"\n[{i}/{len(playlist)}] {video['title']}")

                if note_exists(video["title"], i):
                    logger.info(f"⏭ Skipping: {video['title']}")
                    continue

                try:
                    process_video(
                        video["url"],
                        video["title"],
                        page,
                        prompt,
                        i
                    )

                    processed += 1

                    if processed % config.RESTART_INTERVAL == 0:
                        logger.info(
                            f"Restarting browser after {processed} processed videos..."
                        )

                        context.close()

                        context, page = launch_browser(p)

                except Exception as e:
                    logger.error(f"❌ Failed: {video['title']}")
                    logger.exception(e)
                    continue
        
        else:
    
            title = get_video_title(url)
            if note_exists(title):
                logger.info(f"⏭ Skipping: {title}")
            else:
                process_video(url, title, page, prompt)

        context.close()

if __name__ == "__main__":
    main()