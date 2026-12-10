import os
import json
import time
import requests
import traceback
import threading
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse
from pymongo import MongoClient
from selenium.webdriver.common.action_chains import ActionChains
from seleniumbase import SB

print("🚀 Starting Parallel 3-Window shrinki.cc Bypasser...")

CHAT_ID = os.environ.get("CHAT_ID")
MESSAGE_ID = os.environ.get("MESSAGE_ID")
LINKS_JSON = os.environ.get("LINKS_JSON", "[]")
CACHED_JSON = os.environ.get("CACHED_JSON", "[]")
BOT_TOKEN = os.environ.get("BOT_TOKEN")
MONGO_URI = os.environ.get("MONGO_URI", "")
LOG_CHANNEL = os.environ.get("LOG_CHANNEL", "")

links_data = json.loads(LINKS_JSON) if LINKS_JSON else []
cached_data = json.loads(CACHED_JSON) if CACHED_JSON else []

TARGET_DOMAIN = "shrinki.cc"

links_collection = None
if MONGO_URI and MONGO_URI.strip():
    db_client = MongoClient(MONGO_URI)
    links_collection = db_client["ToonBotDB"]["bypassed_links"]

# Thread synchronization locks
INIT_LOCK = threading.Lock()
GUI_LOCK = threading.Lock()
UI_LOCK = threading.Lock()
LAST_UI_PUSH = [0.0]


def push_ui(tabs_state, is_done=False, fatal_error=None):
    """Thread-safe Telegram UI updater + MongoDB saver + Log Channel sender."""
    if not links_data and not cached_data:
        return

    with UI_LOCK:
        now = time.time()
        # Throttle intermediate edits to max once every 2.5s to avoid Telegram FloodWait
        if not is_done and not fatal_error and (now - LAST_UI_PUSH[0] < 2.5):
            return
        LAST_UI_PUSH[0] = now

        ref_data = links_data[0] if links_data else cached_data[0]
        anime = ref_data.get("anime_name", "Unknown")
        season = ref_data.get("season", "1")
        episode = int(ref_data.get("episode", 1))

        msg = f"🎬 {anime}\n┈┈┈┈┈┈┈┈┈\n📺 Season {season} • Episode {episode:02d}\n\n"

        for c in cached_data:
            msg += f"🎞 {c['quality']}\n"
            msg += f"└ 🔗 [Source]({c['initial_url']})\n"
            msg += f"└ 📥 Bypassed - `{c['final_url']}`\n\n"

        for t in tabs_state:
            msg += f"🎞 {t['quality']}\n"
            msg += f"└ 🔗 [Source]({t['url']})\n"
            if t.get("final_url"):
                msg += f"└ 📥 Bypassed - `{t['final_url']}`\n\n"
            else:
                msg += f"└ 🔄 *{t['status']}*\n\n"

        if fatal_error:
            msg += f"❌ **FATAL ERROR:** `{fatal_error}`\n\n"

        msg += "━━━━━━━━━━━━━━\n"
        if is_done:
            msg += "🏁 **PROCESS COMPLETED**"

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
            print(f"Telegram edit failed: {e}")

        if is_done and not fatal_error:
            if links_collection is not None:
                for t in tabs_state:
                    if t.get("final_url"):
                        links_collection.update_one(
                            {
                                "anime": anime,
                                "season": str(season),
                                "episode": episode,
                                "quality": t["quality"],
                            },
                            {"$set": {"initial_url": t["url"], "final_url": t["final_url"]}},
                            upsert=True,
                        )

            if LOG_CHANNEL and LOG_CHANNEL.strip():
                try:
                    requests.post(
                        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                        json={
                            "chat_id": LOG_CHANNEL,
                            "text": msg,
                            "disable_web_page_preview": True,
                        },
                        timeout=10,
                    )
                except Exception as e:
                    print(f"Log channel send failed: {e}")


def process_quality_worker(idx, state_item, all_states):
    """Runs an independent Chrome window for 1 quality in parallel with the others."""
    target_url = state_item["url"]
    quality_label = state_item["quality"]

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

    # Safely boot Chrome one-by-one via INIT_LOCK so uc_driver never collides
    with INIT_LOCK:
        sb_cm = SB(
            uc=True,
            headless=False,
            page_load_strategy="eager",
            proxy="socks5://127.0.0.1:40000",
            chromium_arg=custom_args,
        )
        sb = sb_cm.__enter__()

    try:
        sb.driver.set_page_load_timeout(20)
        # Tile up to 3 windows side-by-side on 1920x1080 so ALL stay 'visible' simultaneously!
        tile_x = (idx % 3) * 550
        try:
            sb.driver.set_window_rect(x=tile_x, y=0, width=820, height=950)
        except Exception:
            sb.maximize_window()

        def safe_attr(selector, attr):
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
            try:
                body = sb.find_element("body")
                ActionChains(sb.driver).move_to_element_with_offset(body, 180, 180).move_by_offset(35, 20).move_by_offset(-20, 25).perform()
            except Exception:
                pass
            try:
                sb.execute_script("window.scrollBy(0, 120);")
            except Exception:
                pass

        def gui_click_captcha_safe(current_handle):
            """Locks the shared virtual mouse, brings this window to front, clicks CF, restores tile."""
            with GUI_LOCK:
                try:
                    sb.driver.switch_to.window(current_handle)
                    sb.maximize_window()
                    sb.execute_script("window.focus();")
                    sb.sleep(0.4)
                    sb.uc_gui_click_captcha()
                    sb.sleep(0.5)
                finally:
                    try:
                        sb.driver.set_window_rect(x=tile_x, y=0, width=820, height=950)
                    except Exception:
                        pass

        def is_shrinkme_cf_solved():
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

        # ==========================================
        # STEP 1: Reach shrinki.cc from Toonworld
        # ==========================================
        max_retries = 8
        main_handle = None
        landed_url = None

        for attempt in range(1, max_retries + 1):
            state_item["status"] = f"Step 1: Reaching {TARGET_DOMAIN} ({attempt}/{max_retries})..."
            push_ui(all_states)

            try:
                if attempt == 1:
                    sb.uc_open_with_reconnect(target_url, reconnect_time=3)
                else:
                    sb.open(target_url)
            except Exception as e:
                print(f"[{quality_label}] Open warning on attempt {attempt}: {e}")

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
            state_item["status"] = f"❌ Failed to reach {TARGET_DOMAIN}"
            push_ui(all_states)
            return

        # ==========================================
        # STEP 2: Pass Cloudflare Interstitial (If Shown)
        # ==========================================
        state_item["status"] = "Step 2: Checking Cloudflare Interstitial..."
        push_ui(all_states)

        for _ in range(5):
            sb.sleep(2.5)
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

            gui_click_captcha_safe(main_handle)
            sb.sleep(3.5)
            main_handle = close_other_tabs(main_handle)

        try:
            sb.wait_for_element_present("#invisibleCaptchaShortlink", timeout=15)
        except Exception:
            sb.save_screenshot(f"screenshots/fail_interstitial_{idx}_{quality_label}.png")
            state_item["status"] = "❌ Stuck on CF Interstitial"
            push_ui(all_states)
            return

        # ==========================================
        # STEP 3: Solve ShrinkMe Turnstile -> Enter Blog (#j-journey)
        # ==========================================
        state_item["status"] = "Step 3: Solving ShrinkMe Turnstile..."
        push_ui(all_states)
        continue_btn = "#invisibleCaptchaShortlink"

        sb.sleep(2.5)

        token_solved = False
        for _ in range(1, 6):
            if is_shrinkme_cf_solved():
                token_solved = True
                break

            pages_before = len(sb.driver.window_handles)
            gui_click_captcha_safe(main_handle)

            sb.sleep(2)
            if len(sb.driver.window_handles) > pages_before:
                main_handle = close_other_tabs(main_handle)
                sb.sleep(1)
                if is_shrinkme_cf_solved():
                    token_solved = True
                    break
                continue

            for _ in range(24):
                if is_shrinkme_cf_solved():
                    token_solved = True
                    break
                sb.sleep(0.5)

            if token_solved:
                break

        if not token_solved:
            sb.save_screenshot(f"screenshots/fail_turnstile_{idx}_{quality_label}.png")
            state_item["status"] = "❌ Failed ShrinkMe Turnstile"
            push_ui(all_states)
            return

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
            sb.save_screenshot(f"screenshots/fail_blog_enter_{idx}_{quality_label}.png")
            state_item["status"] = "❌ Failed to enter Blog"
            push_ui(all_states)
            return

        # ==========================================
        # STEP 4: Solve All 3 Journey Steps on Blog (#j-journey)
        # ==========================================
        blog_domain = urlparse(blog_url).netloc

        for j_loop in range(1, 6):
            for _ in range(16):
                if sb.is_element_present("#j-journey") or sb.is_element_present("#j-start") or sb.is_element_present("#j-next"):
                    break
                if blog_domain not in sb.get_current_url():
                    break
                sb.sleep(0.5)

            main_handle = close_other_tabs(main_handle)

            if not sb.is_element_present("#j-journey") and not sb.is_element_present("#j-next"):
                break

            step_num = safe_attr("#j-journey", "data-step") or str(j_loop)
            prev_url = sb.get_current_url()
            state_item["status"] = f"Step 4: Blog Step {step_num}/3..."
            push_ui(all_states)

            sb.sleep(1.5)
            human_activity()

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
                    gui_click_captcha_safe(main_handle)
                    sb.sleep(2)
                    main_handle = close_other_tabs(main_handle)

                if main_handle in sb.driver.window_handles:
                    sb.driver.switch_to.window(main_handle)

                if wait_tick % 4 == 0:
                    human_activity()

                sb.sleep(1)

            if not next_unlocked:
                sb.save_screenshot(f"screenshots/fail_blog_step_{step_num}_{idx}_{quality_label}.png")
                state_item["status"] = f"❌ Timeout on Blog Step {step_num}"
                push_ui(all_states)
                return

            if sb.is_element_visible(".smg-jump a, [data-smg-reveal] a"):
                try:
                    sb.scroll_to(".smg-jump a, [data-smg-reveal] a")
                    sb.sleep(0.2)
                    sb.click(".smg-jump a, [data-smg-reveal] a")
                except Exception:
                    pass
                sb.sleep(0.4)
                main_handle = close_other_tabs(main_handle)

            transitioned = False
            for click_try in range(1, 5):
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
                break

        # ==========================================
        # STEP 5: Final ShrinkMe Timer -> Extract HubCloud / Filepress Link
        # ==========================================
        state_item["status"] = "Step 5: Waiting for Get Link timer..."
        push_ui(all_states)

        try:
            sb.wait_for_element_present("a.get-link", timeout=15)
        except Exception:
            sb.save_screenshot(f"screenshots/fail_no_getlink_{idx}_{quality_label}.png")
            state_item["status"] = "❌ Get Link missing"
            push_ui(all_states)
            return

        get_link_ready = False
        for _ in range(50):
            try:
                ready = sb.execute_script("""
                    var a = document.querySelector('a.get-link');
                    if (!a) return false;
                    var txt = (a.innerText || '').toLowerCase();
                    return !a.classList.contains('disabled') && txt.indexOf('wait') === -1;
                """)
                if ready:
                    get_link_ready = True
                    break
            except Exception:
                pass
            sb.sleep(0.5)

        if not get_link_ready:
            sb.save_screenshot(f"screenshots/fail_getlink_timer_{idx}_{quality_label}.png")
            state_item["status"] = "❌ Get Link timer stuck"
            push_ui(all_states)
            return

        href_now = safe_attr("a.get-link", "href") or ""
        if href_now.startswith("http") and TARGET_DOMAIN not in href_now and "shrinkme" not in href_now.lower():
            state_item["final_url"] = href_now
            state_item["status"] = "✅ Extracted!"
            push_ui(all_states)
            return

        state_item["status"] = "Step 5: Clicking Get Link..."
        push_ui(all_states)

        final_dest = None
        for click_attempt in range(1, 5):
            try:
                sb.scroll_to("a.get-link")
                sb.sleep(0.2)
                if click_attempt == 1:
                    sb.click("a.get-link")
                else:
                    sb.js_click("a.get-link")
            except Exception:
                try:
                    sb.js_click("a.get-link")
                except Exception:
                    pass

            if click_attempt >= 3 and sb.is_element_present("#go-link"):
                try:
                    sb.execute_script("document.getElementById('go-link').submit();")
                except Exception:
                    pass

            for _ in range(24):
                sb.sleep(0.5)
                main_handle = close_other_tabs(main_handle)
                try:
                    curr = sb.get_current_url()
                    if curr.startswith("http") and TARGET_DOMAIN not in curr and "shrinkme" not in curr.lower():
                        final_dest = curr
                        break
                except Exception:
                    pass

            if final_dest:
                break

        if final_dest:
            state_item["final_url"] = final_dest
            state_item["status"] = "✅ Extracted!"
        else:
            sb.save_screenshot(f"screenshots/fail_final_redirect_{idx}_{quality_label}.png")
            state_item["status"] = "❌ Final redirect failed"

        push_ui(all_states)

    except Exception as e:
        print(f"[{quality_label}] Worker error:\n{traceback.format_exc()}")
        state_item["status"] = f"❌ Error: {str(e)[:60]}"
        push_ui(all_states)
    finally:
        with INIT_LOCK:
            try:
                sb_cm.__exit__(None, None, None)
            except Exception:
                pass


def run_all_qualities_parallel():
    if not links_data:
        push_ui([], is_done=True)
        return

    tabs_state = [
        {
            "quality": link["quality"],
            "url": link["url"],
            "status": "Booting Chrome...",
            "final_url": None,
        }
        for link in links_data
    ]

    push_ui(tabs_state)

    with ThreadPoolExecutor(max_workers=len(tabs_state)) as executor:
        futures = [
            executor.submit(process_quality_worker, idx, item, tabs_state)
            for idx, item in enumerate(tabs_state)
        ]
        for f in futures:
            f.result()

    push_ui(tabs_state, is_done=True)


if __name__ == "__main__":
    try:
        run_all_qualities_parallel()
    except Exception as e:
        print(f"FATAL ERROR:\n{traceback.format_exc()}")
        push_ui([], is_done=True, fatal_error=str(e))