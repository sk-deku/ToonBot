import os
import json
import requests
import traceback
from urllib.parse import urlparse
from seleniumbase import SB

print("🚀 Starting Shortener Probe Script...")

CHAT_ID = os.environ.get("CHAT_ID")
MESSAGE_ID = os.environ.get("MESSAGE_ID")
LINKS_JSON = os.environ.get("LINKS_JSON", "[]")
CACHED_JSON = os.environ.get("CACHED_JSON", "[]")
BOT_TOKEN = os.environ.get("BOT_TOKEN")

links_data = json.loads(LINKS_JSON) if LINKS_JSON else []
cached_data = json.loads(CACHED_JSON) if CACHED_JSON else []

PROBE_ATTEMPTS = 5


def push_probe_ui(results, current_status="", is_done=False, fatal_error=None):
    """Live updates the Telegram message with each discovered shortener domain & URL."""
    ref_data = links_data[0] if links_data else (cached_data[0] if cached_data else {})
    anime = ref_data.get("anime_name", "Unknown")
    season = ref_data.get("season", "1")
    episode = int(ref_data.get("episode", 1))
    quality = ref_data.get("quality", "Link")

    msg = f"🎬 **{anime}** • S{season} E{episode:02d} ({quality})\n"
    msg += f"🔍 **Shortener Probe Mode ({len(results)}/{PROBE_ATTEMPTS})**\n"
    msg += "━━━━━━━━━━━━━━\n\n"

    for i, item in enumerate(results, 1):
        if item["ok"]:
            msg += f"**{i}.** 🌐 `{item['domain']}`\n└ 🔗 `{item['url']}`\n\n"
        else:
            msg += f"**{i}.** ❌ Failed: `{item['error']}`\n\n"

    if current_status and not is_done:
        msg += f"⏳ *{current_status}*\n"

    if fatal_error:
        msg += f"\n❌ **FATAL ERROR:** `{fatal_error}`\n"

    if is_done:
        msg += "🏁 **PROBE COMPLETED** — Tell me which shortener to bypass!"

    try:
        requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/editMessageText",
            json={
                "chat_id": CHAT_ID,
                "message_id": MESSAGE_ID,
                "text": msg,
                "disable_web_page_preview": True,
            },
            timeout=10,
        )
    except Exception as e:
        print(f"Telegram update failed: {e}")


def run_probe():
    if not links_data:
        push_probe_ui([], is_done=True, fatal_error="No redirect links provided.")
        return

    target_url = links_data[0]["url"]
    results = []

    custom_args = (
        "--disable-dev-shm-usage "
        "--disable-blink-features=AutomationControlled "
        "--disable-webrtc-hw-encoding "
        "--disable-webrtc-hw-decoding "
        "--disable-extensions"
    )

    manual_selectors = [
        '//div[contains(text(), "Manual System")]',
        '//div[contains(text(), "Manual Method")]',
        '//*[normalize-space()="Manual System"]',
        '//*[normalize-space()="Manual Method"]',
        'div[data-slot="field-label"]:contains("Manual")',
    ]

    continue_selectors = [
        'button:contains("Go to Destination")',
        'button:contains("Go to Continue")',
        'a:contains("Go to Destination")',
        'a:contains("Go to Continue")',
        'button:contains("Continue")',
    ]

    with SB(
        uc=True,
        headless=False,
        page_load_strategy="eager",
        proxy="socks5://127.0.0.1:40000",
        chromium_arg=custom_args,
    ) as sb:
        sb.driver.set_page_load_timeout(15)
        sb.maximize_window()

        def reset_tabs():
            """Keeps a single valid window handle and closes all other tabs."""
            handles = list(sb.driver.window_handles)
            if not handles:
                return None
            keep = handles[0]
            for h in handles[1:]:
                try:
                    sb.driver.switch_to.window(h)
                    sb.driver.close()
                except Exception:
                    pass
            sb.driver.switch_to.window(keep)
            return keep

        for attempt in range(1, PROBE_ATTEMPTS + 1):
            push_probe_ui(results, current_status=f"Running Attempt {attempt}/{PROBE_ATTEMPTS}...")

            try:
                if attempt == 1:
                    sb.uc_open_with_reconnect(target_url, reconnect_time=3)
                else:
                    try:
                        sb.open(target_url)
                    except Exception:
                        pass
            except Exception as e:
                results.append({"ok": False, "error": f"Open error: {str(e)[:80]}"})
                push_probe_ui(results)
                reset_tabs()
                continue

            # Capture main_handle AFTER uc_open_with_reconnect!
            main_handle = reset_tabs()
            landed_url = None
            clicked_manual = False
            clicked_continue = False

            # Poll up to 15 seconds per attempt for redirect away from toonworld4all
            for tick in range(30):
                handles = list(sb.driver.window_handles)
                if not handles:
                    break

                # 1. Check all open tabs to see if any redirected away from toonworld4all
                for h in handles:
                    try:
                        sb.driver.switch_to.window(h)
                        curr = sb.get_current_url()
                        if curr.startswith("http") and "toonworld4all" not in curr:
                            landed_url = curr
                            break
                    except Exception:
                        pass

                if landed_url:
                    break

                # Ensure main_handle is still valid before switching back
                handles = list(sb.driver.window_handles)
                if not handles:
                    break
                if main_handle not in handles:
                    main_handle = handles[0]
                sb.driver.switch_to.window(main_handle)

                # 2. Select Manual System / Method if visible
                if not clicked_manual:
                    for sel in manual_selectors:
                        try:
                            if sb.is_element_visible(sel):
                                sb.click(sel)
                                clicked_manual = True
                                sb.sleep(0.4)
                                break
                        except Exception:
                            pass

                # 3. Click Go to Destination / Go to Continue if visible
                if not clicked_continue:
                    for sel in continue_selectors:
                        try:
                            if sb.is_element_visible(sel):
                                try:
                                    sb.click(sel)
                                except Exception:
                                    sb.js_click(sel)
                                clicked_continue = True
                                break
                        except Exception:
                            pass

                sb.sleep(0.5)

            if landed_url:
                domain = urlparse(landed_url).netloc
                results.append({"ok": True, "domain": domain, "url": landed_url})
            else:
                try:
                    sb.save_screenshot(f"screenshots/probe_fail_{attempt}.png")
                    curr_debug = sb.get_current_url()
                    err_loc = urlparse(curr_debug).netloc
                except Exception:
                    err_loc = "unknown"
                results.append({"ok": False, "error": f"Stuck at {err_loc}"})

            push_probe_ui(results)
            reset_tabs()

        push_probe_ui(results, is_done=True)


if __name__ == "__main__":
    try:
        run_probe()
    except Exception as e:
        print(f"FATAL ERROR:\n{traceback.format_exc()}")
        push_probe_ui([], is_done=True, fatal_error=str(e))