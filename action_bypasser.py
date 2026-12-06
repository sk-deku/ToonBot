import os
import json
import requests
import traceback
from urllib.parse import urlparse
from seleniumbase import SB

print("🚀 Starting shrinki.cc -> themezon.net Bypasser...")

CHAT_ID = os.environ.get("CHAT_ID")
MESSAGE_ID = os.environ.get("MESSAGE_ID")
LINKS_JSON = os.environ.get("LINKS_JSON", "[]")
CACHED_JSON = os.environ.get("CACHED_JSON", "[]")
BOT_TOKEN = os.environ.get("BOT_TOKEN")

links_data = json.loads(LINKS_JSON) if LINKS_JSON else []
cached_data = json.loads(CACHED_JSON) if CACHED_JSON else []

TARGET_DOMAIN = "shrinki.cc"
NEXT_DOMAIN = "themezon.net"


def update_ui(status_text, is_done=False, fatal_error=None):
    """Live updates the Telegram message cleanly."""
    ref_data = links_data[0] if links_data else (cached_data[0] if cached_data else {})
    anime = ref_data.get("anime_name", "Unknown")
    season = ref_data.get("season", "1")
    episode = int(ref_data.get("episode", 1))
    quality = ref_data.get("quality", "Link")

    msg = f"🎬 **{anime}** • S{season} E{episode:02d} ({quality})\n"
    msg += f"🎯 **Target:** `{TARGET_DOMAIN}` ➔ `{NEXT_DOMAIN}`\n"
    msg += "━━━━━━━━━━━━━━\n\n"
    msg += f"{status_text}\n"

    if fatal_error:
        msg += f"\n❌ **FATAL ERROR:** `{fatal_error}`\n"

    if is_done:
        msg += "\n🏁 **STEP COMPLETED**"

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


def run_shrinki_to_themezon():
    if not links_data:
        update_ui("❌ No redirect links provided.", is_done=True)
        return

    target_url = links_data[0]["url"]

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
        page_load_strategy="normal",
        proxy="socks5://127.0.0.1:40000",
        chromium_arg=custom_args,
    ) as sb:
        sb.driver.set_page_load_timeout(20)
        sb.maximize_window()

        def close_other_tabs(keep_handle=None, prefer_domain=None):
            """Closes popup ad tabs while safely preserving the main (or prefer_domain) tab."""
            handles = list(sb.driver.window_handles)
            if not handles:
                return None

            keep = keep_handle if (keep_handle and keep_handle in handles) else handles[0]

            # If a preferred destination (like themezon.net) opened in a new tab, keep THAT one instead
            if prefer_domain:
                for h in handles:
                    try:
                        sb.driver.switch_to.window(h)
                        if prefer_domain in sb.get_current_url():
                            keep = h
                            break
                    except Exception:
                        pass

            for h in handles:
                if h != keep:
                    try:
                        sb.driver.switch_to.window(h)
                        sb.driver.close()
                    except Exception:
                        pass

            sb.driver.switch_to.window(keep)
            return keep

        # ==========================================
        # STEP 1: Reach shrinki.cc from Toonworld
        # ==========================================
        max_retries = 8
        main_handle = None
        landed_url = None

        for attempt in range(1, max_retries + 1):
            update_ui(f"🔄 **Step 1:** Trying to reach `{TARGET_DOMAIN}` (Attempt {attempt}/{max_retries})...")

            try:
                sb.uc_open_with_reconnect(target_url, reconnect_time=3)
            except Exception as e:
                print(f"Open timeout/warning on attempt {attempt}: {e}")

            main_handle = close_other_tabs()
            clicked_manual = False
            clicked_continue = False

            for _ in range(30):
                handles = list(sb.driver.window_handles)
                if not handles:
                    break

                for h in handles:
                    try:
                        sb.driver.switch_to.window(h)
                        curr = sb.get_current_url()
                        if TARGET_DOMAIN in curr:
                            main_handle = h
                            landed_url = curr
                            break
                    except Exception:
                        pass

                if landed_url:
                    break

                handles = list(sb.driver.window_handles)
                if not handles:
                    break
                if main_handle not in handles:
                    main_handle = handles[0]
                sb.driver.switch_to.window(main_handle)

                curr_main = sb.get_current_url()
                if curr_main.startswith("http") and "toonworld4all" not in curr_main and TARGET_DOMAIN not in curr_main:
                    print(f"Landed on different shortener ({urlparse(curr_main).netloc}). Retrying...")
                    break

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
                main_handle = close_other_tabs(main_handle)
                break

            close_other_tabs()

        if not landed_url:
            try:
                sb.save_screenshot("screenshots/error_step1_shrinki.png")
            except Exception:
                pass
            update_ui(f"❌ Failed to reach `{TARGET_DOMAIN}` after {max_retries} attempts.", is_done=True)
            return

        # ==========================================
        # STEP 2: Solve Turnstile on shrinki.cc
        # ==========================================
        update_ui(f"🛡️ **Step 2:** On `{TARGET_DOMAIN}`! Solving Turnstile...")

        cf_input = 'input[name="cf-turnstile-response"]'
        continue_btn = '#invisibleCaptchaShortlink'

        sb.sleep(3)  # Let Turnstile widget render inside #captchaShortlink

        cf_solved = False
        for cf_attempt in range(1, 6):
            # Check if token already populated
            if sb.is_element_present(cf_input):
                tok = sb.get_attribute(cf_input, "value") or ""
                if len(tok) > 10:
                    cf_solved = True
                    break

            update_ui(f"🪄 **Step 2:** Clicking Turnstile Checkbox (Attempt {cf_attempt}/5)...")
            handles_before = len(sb.driver.window_handles)

            try:
                sb.uc_gui_click_captcha()
            except Exception as e:
                print(f"uc_gui_click_captcha warning: {e}")

            sb.sleep(2)

            # Close any ad popup that intercepted the Turnstile click
            if len(sb.driver.window_handles) > handles_before:
                print("🚫 Ad popup intercepted Turnstile click! Closing ad...")
                main_handle = close_other_tabs(main_handle)
                sb.sleep(1)
                continue

            # Poll up to 12s for Turnstile token to populate
            for _ in range(12):
                if sb.is_element_present(cf_input):
                    tok = sb.get_attribute(cf_input, "value") or ""
                    if len(tok) > 10:
                        cf_solved = True
                        break
                sb.sleep(1)

            if cf_solved:
                break

        if not cf_solved:
            try:
                sb.save_screenshot("screenshots/shrinki_cf_failed.png")
            except Exception:
                pass
            update_ui("❌ **Turnstile verification failed on `shrinki.cc`.**", is_done=True)
            return

        # ==========================================
        # STEP 3: Click Continue & Move to themezon.net
        # ==========================================
        update_ui(f"✅ **Turnstile Passed!**\n🖱️ Clicking `Continue` to reach `{NEXT_DOMAIN}`...")

        try:
            sb.wait_for_attribute_not_present(continue_btn, "disabled", timeout=10)
        except Exception:
            pass

        reached_next = False
        for click_attempt in range(1, 6):
            # Scroll button into view so fixed ad overlays are less likely to cover it
            try:
                sb.scroll_to(continue_btn)
            except Exception:
                pass

            # Click Continue (falls back to js_click if z-index ad div blocks physical click)
            try:
                sb.click(continue_btn)
            except Exception:
                try:
                    sb.js_click(continue_btn)
                except Exception:
                    pass

            # Poll up to 8s per click for redirect to themezon.net while closing ad tabs (hai8g.com)
            for _ in range(16):
                main_handle = close_other_tabs(main_handle, prefer_domain=NEXT_DOMAIN)
                curr = sb.get_current_url()
                if NEXT_DOMAIN in curr or (curr.startswith("http") and TARGET_DOMAIN not in curr):
                    reached_next = True
                    break
                sb.sleep(0.5)

            if reached_next:
                break

        if not reached_next:
            try:
                sb.save_screenshot("screenshots/shrinki_continue_failed.png")
            except Exception:
                pass
            update_ui(f"❌ Clicked Continue, but did not redirect to `{NEXT_DOMAIN}`.", is_done=True)
            return

        # ==========================================
        # STEP 4: Capture themezon.net HTML & Screenshot
        # ==========================================
        sb.sleep(3)
        main_handle = close_other_tabs(main_handle, prefer_domain=NEXT_DOMAIN)
        next_url = sb.get_current_url()
        next_title = sb.get_title()

        try:
            sb.save_screenshot("screenshots/themezon_page.png")
            with open("screenshots/themezon_page.html", "w", encoding="utf-8") as f:
                f.write(sb.get_page_source())
        except Exception as e:
            print(f"Warning saving themezon HTML/screenshot: {e}")

        update_ui(
            f"✅ **Reached Next Step (`{NEXT_DOMAIN}`)!**\n\n"
            f"🌐 **URL:** `{next_url}`\n"
            f"📄 **Title:** `{next_title}`\n\n"
            f"📁 Saved `themezon_page.html` & `themezon_page.png` in GitHub Artifacts (`Bypass-Screenshots`)!",
            is_done=True,
        )


if __name__ == "__main__":
    try:
        run_shrinki_to_themezon()
    except Exception as e:
        print(f"FATAL ERROR:\n{traceback.format_exc()}")
        update_ui("⚠️ Process interrupted.", is_done=True, fatal_error=str(e))