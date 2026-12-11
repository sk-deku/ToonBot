import os
import json
import traceback
from urllib.parse import urlparse
from selenium.webdriver.common.action_chains import ActionChains
from seleniumbase import SB

LINKS_JSON = os.environ.get("LINKS_JSON", "[]")
QUALITY_INDEX = int(os.environ.get("QUALITY_INDEX", "0"))

links_data = json.loads(LINKS_JSON) if LINKS_JSON else []
TARGET_DOMAIN = "shrinki.cc"

os.makedirs("results", exist_ok=True)
os.makedirs("screenshots", exist_ok=True)


def save_result(quality, url, final_url=None, status="❌ Failed"):
    out_path = f"results/result_{QUALITY_INDEX}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "index": QUALITY_INDEX,
                "quality": quality,
                "url": url,
                "final_url": final_url,
                "status": status,
            },
            f,
        )


def bypass_one():
    if QUALITY_INDEX >= len(links_data):
        return

    item = links_data[QUALITY_INDEX]
    target_url = item["url"]
    quality = item["quality"]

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
        sb.driver.set_page_load_timeout(20)
        sb.maximize_window()

        snap_counter = [0]

        def snap(label, save_html=False):
            """Saves numbered screenshot (and optional HTML) at each step."""
            snap_counter[0] += 1
            prefix = f"screenshots/q{QUALITY_INDEX}_{snap_counter[0]:02d}_{label}"
            try:
                sb.save_screenshot(f"{prefix}.png")
                print(f"📸 Saved {prefix}.png | URL: {sb.get_current_url()}")
            except Exception as e:
                print(f"Screenshot warning ({label}): {e}")
            if save_html:
                try:
                    with open(f"{prefix}.html", "w", encoding="utf-8") as f:
                        f.write(sb.get_page_source())
                except Exception:
                    pass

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
                ActionChains(sb.driver).move_to_element_with_offset(body, 220, 200).move_by_offset(45, 25).move_by_offset(-25, 35).perform()
            except Exception:
                pass
            try:
                sb.execute_script("window.scrollBy(0, 120);")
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
        max_retries = 6
        main_handle = None
        landed_url = None

        for attempt in range(1, max_retries + 1):
            print(f"[{quality}] Step 1 attempt {attempt}/{max_retries}")
            try:
                if attempt == 1:
                    sb.uc_open_with_reconnect(target_url, reconnect_time=3)
                else:
                    sb.open(target_url)
            except Exception as e:
                print(f"Open warning: {e}")

            main_handle = close_other_tabs()
            if attempt == 1:
                snap("step1_toonworld_opened")

            clicked_manual = False
            clicked_continue = False

            for _ in range(20):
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
                    print(f"[{quality}] Landed on other shortener: {urlparse(curr_main).netloc}")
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
                snap("step1_landed_shrinki")
                break
            close_other_tabs()

        if not landed_url:
            snap("step1_failed", save_html=True)
            save_result(quality, target_url, status=f"❌ Failed to reach {TARGET_DOMAIN}")
            return

        # ==========================================
        # STEP 2: Pass Cloudflare Interstitial (If Shown)
        # ==========================================
        for cf_i in range(4):
            try:
                title = sb.get_title().lower()
            except Exception:
                title = ""

            if sb.is_element_present("#invisibleCaptchaShortlink") or "shrinkme" in title:
                break

            is_cf_interstitial = (
                any(k in title for k in ["just a moment", "attention required", "checking your browser"])
                or sb.is_element_present("#challenge-running")
                or sb.is_element_present("#challenge-stage")
            )
            if not is_cf_interstitial:
                sb.sleep(1.5)
                continue

            snap(f"step2_interstitial_before_{cf_i+1}")
            try:
                sb.uc_gui_click_captcha()
            except Exception:
                pass
            sb.sleep(3)
            main_handle = close_other_tabs(main_handle)
            snap(f"step2_interstitial_after_{cf_i+1}")

        try:
            sb.wait_for_element_present("#invisibleCaptchaShortlink", timeout=12)
            snap("step2_shrinkme_first_page")
        except Exception:
            snap("step2_interstitial_failed", save_html=True)
            save_result(quality, target_url, status="❌ Stuck on CF Interstitial")
            return

        # ==========================================
        # STEP 3: Solve ShrinkMe Turnstile -> Enter Blog (#j-journey)
        # ==========================================
        continue_btn = "#invisibleCaptchaShortlink"
        sb.sleep(2)
        snap("step3_turnstile_before")

        token_solved = False
        for t_i in range(3):
            if is_shrinkme_cf_solved():
                token_solved = True
                break

            pages_before = len(sb.driver.window_handles)
            try:
                sb.uc_gui_click_captcha()
            except Exception:
                pass

            sb.sleep(1.5)
            if len(sb.driver.window_handles) > pages_before:
                main_handle = close_other_tabs(main_handle)
                sb.sleep(0.8)
                if is_shrinkme_cf_solved():
                    token_solved = True
                    break
                continue

            for _ in range(16):
                if is_shrinkme_cf_solved():
                    token_solved = True
                    break
                sb.sleep(0.5)

            snap(f"step3_turnstile_attempt_{t_i+1}")
            if token_solved:
                break

        if not token_solved:
            snap("step3_turnstile_failed", save_html=True)
            save_result(quality, target_url, status="❌ Failed ShrinkMe Turnstile")
            return

        snap("step3_turnstile_solved")

        try:
            sb.wait_for_attribute_not_present(continue_btn, "disabled", timeout=8)
        except Exception:
            try:
                sb.execute_script('document.getElementById("invisibleCaptchaShortlink").removeAttribute("disabled");')
            except Exception:
                pass

        blog_url = None
        for click_attempt in range(1, 5):
            try:
                sb.js_click(continue_btn)
            except Exception:
                try:
                    sb.click(continue_btn)
                except Exception:
                    pass

            for _ in range(16):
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
                snap("step3_entered_blog")
                break

            if click_attempt >= 2 and sb.is_element_present("#link-view"):
                try:
                    sb.execute_script('document.getElementById("link-view").submit();')
                except Exception:
                    pass

        if not blog_url:
            snap("step3_blog_enter_failed", save_html=True)
            save_result(quality, target_url, status="❌ Failed to enter Blog")
            return

        # ==========================================
        # STEP 4: Solve All 3 Journey Steps on Blog (#j-journey)
        # ==========================================
        blog_domain = urlparse(blog_url).netloc

        for j_loop in range(1, 6):
            for _ in range(14):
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
            snap(f"step4_blog_{step_num}_start")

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

            snap(f"step4_blog_{step_num}_after_jstart")

            next_unlocked = False
            for wait_tick in range(25):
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
                    snap(f"step4_blog_{step_num}_protect_turnstile")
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
                snap(f"step4_blog_{step_num}_timeout", save_html=True)
                save_result(quality, target_url, status=f"❌ Timeout on Blog Step {step_num}")
                return

            snap(f"step4_blog_{step_num}_jnext_unlocked")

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

                for _ in range(16):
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

            snap(f"step4_blog_{step_num}_after_jnext")
            if not sb.is_element_present("#j-journey") and blog_domain not in sb.get_current_url():
                break

        # ==========================================
        # STEP 5: Click Get Link -> Pass Toonworld /verify/ -> Extract HubCloud / Filepress / GDFlix
        # ==========================================
        snap("step5_final_page_entered")

        try:
            sb.wait_for_element_present("a.get-link", timeout=12)
        except Exception:
            snap("step5_no_getlink", save_html=True)
            save_result(quality, target_url, status="❌ Get Link missing")
            return

        get_link_ready = False
        for _ in range(40):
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
            snap("step5_getlink_timer_stuck", save_html=True)
            save_result(quality, target_url, status="❌ Get Link timer stuck")
            return

        snap("step5_getlink_unlocked")
        verify_href = safe_attr("a.get-link", "href") or ""
        print(f"[{quality}] Unlocked a.get-link href = {verify_href}")

        target_hosts = (
            "hubcloud", "filepress", "gdflix", "appdrive", "vcloud",
            "gofile", "drive.google", "mega.nz", "mediafire", "pixeldrain", "gdtot"
        )
        ad_keywords = (
            "hai8g", "srchtopdeals", "dd133", "adsboosters",
            "doubleclick", "googleads", "popads", "adsterra"
        )

        sb.driver.set_page_load_timeout(12)

        final_dest = None
        after_click_snapped = False
        verify_snapped = False
        left_shrinki = False

        for click_attempt in range(1, 4):
            # NEVER re-click or re-open verify_href if browser ALREADY left shrinki.cc (token is 1-time!)
            if left_shrinki:
                break

            print(f"[{quality}] Step 5 click attempt {click_attempt}/3")
            try:
                if click_attempt == 1:
                    sb.js_click("a.get-link")
                elif click_attempt == 2 and verify_href.startswith("http"):
                    sb.execute_script(f"window.location.href = '{verify_href}';")
                elif sb.is_element_present("#go-link"):
                    sb.execute_script("document.getElementById('go-link').submit();")
            except Exception as e:
                print(f"[{quality}] Step 5 click warning: {e}")

            # Fast JS poll (up to 20s) for /verify/ -> HubCloud / Filepress / GDFlix
            for tick in range(40):
                sb.sleep(0.5)
                handles = list(sb.driver.window_handles)

                # 1. Check EVERY open tab for HubCloud / Filepress / GDFlix
                for h in handles:
                    try:
                        sb.driver.switch_to.window(h)
                        curr = sb.get_current_url()
                        low = curr.lower()

                        if TARGET_DOMAIN not in low and "shrinkme" not in low and curr.startswith("http"):
                            if "toonworld4all" in low or any(host in low for host in target_hosts):
                                left_shrinki = True

                        if any(host in low for host in target_hosts):
                            main_handle = h
                            final_dest = curr
                            break
                    except Exception:
                        pass

                if final_dest:
                    break

                if not after_click_snapped and tick == 4:
                    after_click_snapped = True
                    snap("step5_after_getlink_click", save_html=True)

                # 2. If on Toonworld (/verify/ or /), scan instantaneously via JS (0ms overhead!)
                verify_handle = None
                for h in list(sb.driver.window_handles):
                    try:
                        sb.driver.switch_to.window(h)
                        curr = sb.get_current_url()
                        if "toonworld4all" in curr:
                            verify_handle = h
                            main_handle = h
                            left_shrinki = True

                            if not verify_snapped and "/verify/" in curr:
                                verify_snapped = True
                                snap("step5_toonworld_verify", save_html=True)

                            # Instant JS scan for direct host links or Continue/Download buttons
                            js_res = sb.execute_script("""
                                var out = { host_url: null, clicked: false };
                                var links = document.querySelectorAll('a[href]');
                                for (var i = 0; i < links.length; i++) {
                                    var hl = (links[i].href || '').toLowerCase();
                                    if (hl.indexOf('hubcloud') !== -1 || hl.indexOf('filepress') !== -1 || hl.indexOf('gdflix') !== -1 || hl.indexOf('appdrive') !== -1) {
                                        out.host_url = links[i].href;
                                        return out;
                                    }
                                }
                                var btns = document.querySelectorAll('button, a');
                                for (var j = 0; j < btns.length; j++) {
                                    var b = btns[j];
                                    if (b.offsetParent === null) continue;
                                    var txt = (b.innerText || '').toLowerCase();
                                    if (txt.indexOf('continue') !== -1 || txt.indexOf('download') !== -1 || txt.indexOf('verify') !== -1 || txt.indexOf('proceed') !== -1) {
                                        b.click();
                                        out.clicked = true;
                                        return out;
                                    }
                                }
                                return out;
                            """)
                            if js_res and js_res.get("host_url"):
                                final_dest = js_res["host_url"]
                                break
                            break
                    except Exception:
                        pass

                if final_dest:
                    break

                # 3. Close obvious ad popup tabs (keep shrinki & toonworld4all tabs)
                for h in list(sb.driver.window_handles):
                    if h != main_handle and h != verify_handle:
                        try:
                            sb.driver.switch_to.window(h)
                            h_low = sb.get_current_url().lower()
                            if any(ad in h_low for ad in ad_keywords) or (
                                "shrinki" not in h_low and "shrinkme" not in h_low and "toonworld4all" not in h_low and not any(host in h_low for host in target_hosts)
                            ):
                                sb.driver.close()
                        except Exception:
                            pass

                if main_handle in sb.driver.window_handles:
                    sb.driver.switch_to.window(main_handle)

                # 4. Fallback: clean unknown filehost after 6s
                if tick >= 12:
                    try:
                        curr_m = sb.get_current_url()
                        m_low = curr_m.lower()
                        if (
                            curr_m.startswith("http")
                            and TARGET_DOMAIN not in m_low
                            and "shrinkme" not in m_low
                            and "toonworld4all" not in m_low
                            and not any(ad in m_low for ad in ad_keywords)
                        ):
                            final_dest = curr_m
                            break
                    except Exception:
                        pass

            if final_dest:
                break

        if final_dest:
            snap("step5_final_destination")
            save_result(quality, target_url, final_url=final_dest, status="✅ Extracted!")
        else:
            snap("step5_final_redirect_failed", save_html=True)
            save_result(quality, target_url, status="❌ Final redirect failed")

            
if __name__ == "__main__":
    try:
        bypass_one()
    except Exception as e:
        print(f"FATAL ERROR:\n{traceback.format_exc()}")
        if QUALITY_INDEX < len(links_data):
            item = links_data[QUALITY_INDEX]
            save_result(item["quality"], item["url"], status=f"❌ Error: {str(e)[:60]}")