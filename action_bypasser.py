import os
import json
import requests
import traceback
from urllib.parse import urlparse
from selenium.webdriver.common.action_chains import ActionChains
from seleniumbase import SB

print("🚀 Starting shrinki.cc Full Multi-Step Bypasser...")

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
    msg += f"🎯 **Shortener:** `{TARGET_DOMAIN}`\n"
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


def run_shrinki_bypass():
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
        page_load_strategy="eager",  # <-- Ignores slow ad scripts like xe.diapsidbuchloe.com!
        proxy="socks5://127.0.0.1:40000",
        chromium_arg=custom_args,
    ) as sb:
        sb.driver.set_page_load_timeout(20)
        sb.maximize_window()

        def safe_attr(selector, attr):
            """Returns attribute value or None without throwing when attribute is absent."""
            try:
                el = sb.find_element(selector, timeout=1)
                return el.get_attribute(attr)
            except Exception:
                return None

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

        def human_activity():
            """Feeds natural mouse moves & scroll events into the Journey page sig tracker."""
            try:
                body = sb.find_element("body")
                ActionChains(sb.driver).move_to_element_with_offset(body, 220, 200).move_by_offset(45, 25).move_by_offset(-25, 35).perform()
            except Exception:
                pass
            try:
                sb.execute_script("window.scrollBy(0, 120);")
            except Exception:
                pass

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
        # STEP 2: Pass Full Cloudflare Interstitial (If Shown)
        # ==========================================
        update_ui(f"🛡️ **Step 2:** Reached `{TARGET_DOMAIN}`!\nChecking for Cloudflare Interstitial...")

        for cf_attempt in range(1, 6):
            sb.sleep(3)
            try:
                title = sb.get_title().lower()
            except Exception:
                title = ""

            is_cf_interstitial = (
                any(k in title for k in ["just a moment", "attention required", "checking your browser"])
                or sb.is_element_present("#challenge-running")
                or sb.is_element_present("#challenge-stage")
            )

            if not is_cf_interstitial and (sb.is_element_present("#invisibleCaptchaShortlink") or "shrinkme" in title):
                break

            update_ui(f"🪄 **Step 2:** Solving Cloudflare Interstitial (Attempt {cf_attempt}/5)...")
            try:
                sb.uc_gui_click_captcha()
            except Exception as e:
                print(f"Interstitial click warning: {e}")

            sb.sleep(4)
            main_handle = close_other_tabs(main_handle)

        try:
            sb.wait_for_element_present("#invisibleCaptchaShortlink", timeout=15)
        except Exception:
            try:
                sb.save_screenshot("screenshots/shrinki_interstitial_failed.png")
            except Exception:
                pass
            update_ui("❌ Stuck on Cloudflare Interstitial before ShrinkMe first page.", is_done=True)
            return

        # ==========================================
        # STEP 3: Solve Turnstile on ShrinkMe First Page -> Reach Blog (#j-journey)
        # ==========================================
        update_ui("🧩 **Step 3:** Solving Turnstile on ShrinkMe first page...")
        continue_btn = "#invisibleCaptchaShortlink"

        def is_shrinkme_cf_solved():
            """True if ANY cf-turnstile-response has a token OR #invisibleCaptchaShortlink is enabled."""
            try:
                return sb.execute_script("""
                    var btn = document.getElementById('invisibleCaptchaShortlink');
                    if (btn && !btn.disabled) return true;
                    var inputs = document.querySelectorAll('input[name="cf-turnstile-response"]');
                    for (var i = 0; i < inputs.length; i++) {
                        if (inputs[i].value && inputs[i].value.length > 10) return true;
                    }
                    return false;
                """)
            except Exception:
                return False

        sb.sleep(3)

        token_solved = False
        for t_attempt in range(1, 6):
            if is_shrinkme_cf_solved():
                token_solved = True
                break

            update_ui(f"🪄 **Step 3:** Clicking ShrinkMe Turnstile (Attempt {t_attempt}/5)...")
            pages_before = len(sb.driver.window_handles)

            try:
                sb.uc_gui_click_captcha()
            except Exception as e:
                print(f"Turnstile click warning: {e}")

            sb.sleep(2)

            if len(sb.driver.window_handles) > pages_before:
                main_handle = close_other_tabs(main_handle)
                sb.sleep(1)
                if is_shrinkme_cf_solved():
                    token_solved = True
                    break
                continue

            for _ in range(24):  # Poll every 0.5s for up to 12s
                if is_shrinkme_cf_solved():
                    token_solved = True
                    break
                sb.sleep(0.5)

            if token_solved:
                break

        if not token_solved:
            try:
                sb.save_screenshot("screenshots/shrinki_turnstile_failed.png")
            except Exception:
                pass
            update_ui("❌ Failed to solve Turnstile on ShrinkMe first page.", is_done=True)
            return

        update_ui("🖱️ **Step 3:** Token generated! Clicking Continue & waiting for blog page...")
        try:
            sb.wait_for_attribute_not_present(continue_btn, "disabled", timeout=10)
        except Exception:
            try:
                sb.execute_script('document.getElementById("invisibleCaptchaShortlink").removeAttribute("disabled");')
            except Exception:
                pass

        blog_url = None
        for click_attempt in range(1, 6):
            try:
                sb.js_click(continue_btn)
            except Exception:
                try:
                    sb.click(continue_btn)
                except Exception:
                    pass

            for _ in range(20):
                for h in list(sb.driver.window_handles):
                    try:
                        sb.driver.switch_to.window(h)
                        curr = sb.get_current_url()
                        if curr.startswith("http") and "toonworld4all" not in curr and "hai8g" not in curr:
                            if sb.is_element_present("#j-journey") or sb.is_element_present("#j-start") or sb.is_element_present("#j-next"):
                                main_handle = h
                                blog_url = curr
                                break
                    except Exception:
                        pass

                if blog_url:
                    break

                for h in list(sb.driver.window_handles):
                    if h != main_handle:
                        try:
                            sb.driver.switch_to.window(h)
                            h_url = sb.get_current_url()
                            if TARGET_DOMAIN not in h_url and not sb.is_element_present("#j-journey"):
                                sb.driver.close()
                        except Exception:
                            pass

                if main_handle in sb.driver.window_handles:
                    sb.driver.switch_to.window(main_handle)

                sb.sleep(0.5)

            if blog_url:
                main_handle = close_other_tabs(main_handle)
                break

            if click_attempt >= 2 and sb.is_element_present("#link-view"):
                try:
                    sb.execute_script('document.getElementById("link-view").submit();')
                except Exception:
                    pass

        if not blog_url:
            try:
                sb.save_screenshot("screenshots/blog_redirect_failed.png")
            except Exception:
                pass
            update_ui(f"❌ Failed to detect Journey Blog page (`#j-journey`).\nCurr URL: `{sb.get_current_url()}`", is_done=True)
            return

        # ==========================================
        # STEP 4: Solve All 3 Journey Steps on the Blog Page (#j-journey)
        # ==========================================
        blog_domain = urlparse(blog_url).netloc
        update_ui(f"📖 **Step 4:** Reached Blog (`{blog_domain}`)!\nStarting 3-step Journey...")

        for j_loop in range(1, 6):  # Normally 3 steps: 1 -> 2 -> 3
            # Wait briefly for #j-journey to attach to DOM (no need to wait for slow ad scripts)
            for _ in range(16):
                if sb.is_element_present("#j-journey") or sb.is_element_present("#j-start") or sb.is_element_present("#j-next"):
                    break
                if blog_domain not in sb.get_current_url():
                    break
                sb.sleep(0.5)

            main_handle = close_other_tabs(main_handle)

            if not sb.is_element_present("#j-journey") and not sb.is_element_present("#j-next"):
                print("✅ #j-journey is gone! Moving to 3rd & final page...")
                break

            step_num = safe_attr("#j-journey", "data-step") or str(j_loop)
            prev_url = sb.get_current_url()
            update_ui(f"📖 **Step 4:** Blog (`{blog_domain}`) — **Step {step_num}/3**...")

            # Small wait for inline Journey JS to bind click listeners
            sb.sleep(1.5)
            human_activity()

            # 1. Click #j-start ("Click to verify" / "Generate Link" / etc.) if visible
            for _ in range(3):
                if not sb.is_element_visible("#j-start"):
                    break
                try:
                    sb.scroll_to("#j-start")
                    sb.sleep(0.3)
                    human_activity()
                    sb.click("#j-start")
                except Exception:
                    try:
                        sb.js_click("#j-start")
                    except Exception:
                        pass
                sb.sleep(0.8)
                main_handle = close_other_tabs(main_handle)

            # 2. Wait for ~8-10s server countdown (handling any Protect Mode Turnstile)
            next_unlocked = False
            for wait_tick in range(35):
                try:
                    is_ready = sb.execute_script(
                        "var el = document.getElementById('j-next'); return !!(el && !el.disabled && el.offsetParent !== null);"
                    )
                    if is_ready:
                        next_unlocked = True
                        break
                except Exception:
                    pass

                if sb.is_element_visible('iframe[src*="challenges.cloudflare.com"]'):
                    update_ui(f"🛡️ **Step 4 (Step {step_num}/3):** Solving Protect Mode Turnstile...")
                    try:
                        sb.uc_gui_click_captcha()
                    except Exception:
                        pass
                    sb.sleep(2)
                    main_handle = close_other_tabs(main_handle)

                if main_handle in sb.driver.window_handles:
                    sb.driver.switch_to.window(main_handle)

                if wait_tick % 4 == 0:
                    human_activity()

                sb.sleep(1)

            if not next_unlocked:
                try:
                    sb.save_screenshot(f"screenshots/blog_step_{step_num}_timeout.png")
                    with open(f"screenshots/blog_step_{step_num}_timeout.html", "w", encoding="utf-8") as f:
                        f.write(sb.get_page_source())
                except Exception:
                    pass
                update_ui(f"❌ Timed out waiting for `Continue Next` on Blog Step {step_num}.", is_done=True)
                return

            # 3. Click middle "Continue…" jump button (.smg-jump a) if visible
            if sb.is_element_visible(".smg-jump a, [data-smg-reveal] a"):
                try:
                    sb.scroll_to(".smg-jump a, [data-smg-reveal] a")
                    sb.sleep(0.2)
                    sb.click(".smg-jump a, [data-smg-reveal] a")
                except Exception:
                    pass
                sb.sleep(0.4)
                main_handle = close_other_tabs(main_handle)

            # 4. Click #j-next ("Continue Next" / "Continue to your link" / etc.)
            update_ui(f"🖱️ **Step 4 (Step {step_num}/3):** Clicking `Continue Next`...")
            transitioned = False

            for click_try in range(1, 5):
                # Before retrying, make sure Step didn't ALREADY advance
                curr_step_check = safe_attr("#j-journey", "data-step")
                curr_url_check = sb.get_current_url()
                if (curr_step_check and curr_step_check != step_num) or (not sb.is_element_present("#j-journey") and blog_domain not in curr_url_check):
                    transitioned = True
                    break

                try:
                    sb.scroll_to("#j-next")
                    sb.sleep(0.3)
                    human_activity()
                    if click_try == 1:
                        sb.click("#j-next")
                    else:
                        sb.js_click("#j-next")
                except Exception:
                    try:
                        sb.js_click("#j-next")
                    except Exception:
                        pass

                sb.sleep(1.5)
                main_handle = close_other_tabs(main_handle)

                # Poll immediately for step change or exit from blog (without waiting for slow ads!)
                for _ in range(20):
                    try:
                        curr_step_now = safe_attr("#j-journey", "data-step")
                        curr_url_now = sb.get_current_url()

                        if curr_step_now and curr_step_now != step_num:
                            transitioned = True
                            break
                        if not sb.is_element_present("#j-journey") and curr_url_now != prev_url:
                            transitioned = True
                            break
                        if TARGET_DOMAIN in curr_url_now or "shrinkme" in curr_url_now.lower():
                            transitioned = True
                            break
                    except Exception:
                        pass
                    sb.sleep(0.5)

                if transitioned:
                    break

            if not sb.is_element_present("#j-journey") and blog_domain not in sb.get_current_url():
                print("✅ Completed all 3 blog steps! On final page.")
                break

        # ==========================================
        # STEP 5: Save 3rd & Final Page HTML + Screenshot
        # ==========================================
        sb.sleep(3)
        main_handle = close_other_tabs(main_handle)
        final_url = sb.get_current_url()
        final_title = sb.get_title()

        try:
            sb.save_screenshot("screenshots/shrinki_final_page.png")
            with open("screenshots/shrinki_final_page.html", "w", encoding="utf-8") as f:
                f.write(sb.get_page_source())
        except Exception as e:
            print(f"Warning saving final page HTML/screenshot: {e}")

        update_ui(
            f"✅ **Completed All 3 Blog Steps & Reached Final Page!**\n\n"
            f"🌐 **URL:** `{final_url}`\n"
            f"📄 **Title:** `{final_title}`\n\n"
            f"📁 Saved `shrinki_final_page.html` & `shrinki_final_page.png` in GitHub Artifacts (`Bypass-Screenshots`)!",
            is_done=True,
        )


if __name__ == "__main__":
    try:
        run_shrinki_bypass()
    except Exception as e:
        print(f"FATAL ERROR:\n{traceback.format_exc()}")
        update_ui("⚠️ Process interrupted.", is_done=True, fatal_error=str(e))