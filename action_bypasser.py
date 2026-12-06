import os
import json
import requests
import traceback
from urllib.parse import urlparse
from seleniumbase import SB

print("🚀 Starting shrinki.cc Step 1 & Cloudflare Bypasser...")

CHAT_ID = os.environ.get("CHAT_ID")
MESSAGE_ID = os.environ.get("MESSAGE_ID")
LINKS_JSON = os.environ.get("LINKS_JSON", "[]")
CACHED_JSON = os.environ.get("CACHED_JSON", "[]")
BOT_TOKEN = os.environ.get("BOT_TOKEN")

links_data = json.loads(LINKS_JSON) if LINKS_JSON else []
cached_data = json.loads(CACHED_JSON) if CACHED_JSON else []

TARGET_DOMAIN = "shrinki.cc"


def update_ui(status_text, is_done=False, fatal_error=None):
    """Live updates the Telegram message cleanly."""
    ref_data = links_data[0] if links_data else (cached_data[0] if cached_data else {})
    anime = ref_data.get("anime_name", "Unknown")
    season = ref_data.get("season", "1")
    episode = int(ref_data.get("episode", 1))
    quality = ref_data.get("quality", "Link")

    msg = f"🎬 **{anime}** • S{season} E{episode:02d} ({quality})\n"
    msg += f"🎯 **Target:** `{TARGET_DOMAIN}`\n"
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


def run_shrinki_step1():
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

        def close_other_tabs(keep_handle=None):
            handles = list(sb.driver.window_handles)
            if not handles:
                return None
            keep = keep_handle if (keep_handle and keep_handle in handles) else handles[0]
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

            # Poll up to 15 seconds for redirect to shrinki.cc (or another shortener)
            for _ in range(30):
                handles = list(sb.driver.window_handles)
                if not handles:
                    break

                # Check if any tab reached TARGET_DOMAIN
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

                # If current tab redirected to a DIFFERENT shortener (not toonworld4all), abort this attempt early & retry
                handles = list(sb.driver.window_handles)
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
        # STEP 2: Pass Full Cloudflare Verification Page
        # ==========================================
        update_ui(f"🛡️ **Step 2:** Reached `{TARGET_DOMAIN}`!\nPassing Full Cloudflare Verification...")

        cf_passed = False
        for cf_attempt in range(1, 6):
            sb.sleep(4)  # Give Cloudflare full challenge JS time to render

            try:
                title = sb.get_title().lower()
            except Exception:
                title = ""

            is_cf_interstitial = (
                any(k in title for k in ["just a moment", "attention required", "checking your browser"])
                or sb.is_element_present("#challenge-running")
                or sb.is_element_present("#challenge-stage")
            )
            has_cf_widget = (
                sb.is_element_present('input[name="cf-turnstile-response"]')
                or sb.is_element_present('iframe[src*="challenges.cloudflare.com"]')
            )

            if not is_cf_interstitial and not has_cf_widget:
                cf_passed = True
                break

            # If Turnstile token is already populated and not on "Just a moment..." page
            if not is_cf_interstitial and sb.is_element_present('input[name="cf-turnstile-response"]'):
                tok = sb.get_attribute('input[name="cf-turnstile-response"]', "value") or ""
                if len(tok) > 10:
                    cf_passed = True
                    break

            update_ui(f"🪄 **Step 2:** Solving Cloudflare (Attempt {cf_attempt}/5)...")
            try:
                sb.save_screenshot(f"screenshots/shrinki_cf_before_{cf_attempt}.png")
            except Exception:
                pass

            try:
                sb.uc_gui_click_captcha()
            except Exception as e:
                print(f"uc_gui_click_captcha warning: {e}")

            sb.sleep(4)
            main_handle = close_other_tabs(main_handle)

            # Wait up to 12s for Cloudflare interstitial to clear and load first page
            for _ in range(12):
                try:
                    t_now = sb.get_title().lower()
                except Exception:
                    t_now = ""

                still_interstitial = (
                    any(k in t_now for k in ["just a moment", "attention required", "checking your browser"])
                    or sb.is_element_present("#challenge-running")
                )
                if not still_interstitial:
                    cf_passed = True
                    break
                sb.sleep(1)

            if cf_passed:
                break

        if not cf_passed:
            try:
                sb.save_screenshot("screenshots/shrinki_cf_failed.png")
            except Exception:
                pass
            update_ui("❌ **Cloudflare Verification Failed / Timed Out.** (Check `Bypass-Screenshots` artifact)", is_done=True)
            return

        # ==========================================
        # STEP 3: Save First Page HTML & Screenshot
        # ==========================================
        sb.sleep(2)
        final_first_url = sb.get_current_url()
        final_title = sb.get_title()

        try:
            sb.save_screenshot("screenshots/shrinki_first_page.png")
            with open("screenshots/shrinki_first_page.html", "w", encoding="utf-8") as f:
                f.write(sb.get_page_source())
        except Exception as e:
            print(f"Warning saving HTML/screenshot: {e}")

        update_ui(
            f"✅ **Passed Cloudflare & Reached First Page!**\n\n"
            f"🌐 **URL:** `{final_first_url}`\n"
            f"📄 **Title:** `{final_title}`\n\n"
            f"📁 Saved `shrinki_first_page.html` & `shrinki_first_page.png` in GitHub Artifacts (`Bypass-Screenshots`)!",
            is_done=True,
        )


if __name__ == "__main__":
    try:
        run_shrinki_step1()
    except Exception as e:
        print(f"FATAL ERROR:\n{traceback.format_exc()}")
        update_ui("⚠️ Process interrupted.", is_done=True, fatal_error=str(e))