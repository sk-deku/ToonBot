import asyncio
import time
from seleniumbase import SB
from pyvirtualdisplay import Display

def _sync_process_link(url: str, target_domain: str):
    """
    Synchronous SeleniumBase UC Mode logic wrapped in a Virtual Display.
    """
    with Display(visible=0, size=(1920, 1080)):
        
        with SB(uc=True, headless=False) as sb:
            max_retries = 8
            success = False
            domain_prefix = target_domain.split('.')[0]
            
            print(f"\n🔄 [SB-UC] Starting bypass for: {url}")
            
            # ==========================================
            # STEP 1: Handle Initial Toonworld Redirect
            # ==========================================
            for attempt in range(max_retries):
                print(f"➡️ Attempt {attempt + 1}/{max_retries} to reach {target_domain}")
                sb.uc_open_with_reconnect(url, reconnect_time=4)
                time.sleep(4)
                
                title = sb.get_title().lower()
                if "redirecting" in title:
                    print("⚙️ On redirect page. Looking for Manual System...")
                    
                    manual_xpath = '//div[contains(text(), "Manual System")]'
                    try:
                        sb.wait_for_element_visible(manual_xpath, timeout=5)
                        sb.click(manual_xpath)
                        print("✅ Selected Manual System.")
                        time.sleep(1)
                    except Exception:
                        print("⚠️ Manual System not found. Proceeding...")
                    
                    try:
                        sb.click('button:contains("Go to Destination")')
                    except Exception:
                        pass
                
                time.sleep(5)
                if target_domain in sb.get_current_url():
                    print(f"✅ Landed on {target_domain}!")
                    success = True
                    break
                    
            if not success:
                return False, f"Failed to reach {target_domain} after {max_retries} attempts."

            # ==========================================
            # STEP 2: Wait for 6s Timer & Click Continue
            # ==========================================
            print("⏳ Waiting for 'Continue' button to become enabled...")
            
            continue_selector = 'button[data-ref="continue"]'
            sb.wait_for_element_visible(continue_selector, timeout=15)
            sb.wait_for_attribute_not_present(continue_selector, 'disabled', timeout=20)
            print("✅ 'Continue' button is enabled!")
            
            for click_attempt in range(5):
                print(f"🖱️ Clicking 'Continue', attempt {click_attempt + 1}/5")
                
                try:
                    sb.click(continue_selector)
                except Exception:
                    print("⚠️ Click intercepted by ad overlay! Forcing JS click...")
                    sb.js_click(continue_selector)
                    
                time.sleep(3)
                
                while len(sb.driver.window_handles) > 1:
                    print("🚫 Closing popup ad...")
                    sb.switch_to_window(1)
                    sb.driver.close()
                    sb.switch_to_window(0)
                
                current_url = sb.get_current_url()
                if domain_prefix not in current_url:
                    print("🔙 Redirected to an ad. Going back...")
                    sb.go_back()
                    time.sleep(3)
                    sb.wait_for_attribute_not_present(continue_selector, 'disabled', timeout=15)
                else:
                    if not sb.is_element_visible(continue_selector):
                        print("✅ Successfully submitted the first form!")
                        break

            # ==========================================
            # STEP 3: SeleniumBase Turnstile Magic
            # ==========================================
            print("⏳ Scanning for Cloudflare Turnstile...")
            
            if sb.is_element_present('input[name="cf-turnstile-response"]'):
                print("🛡️ Cloudflare Turnstile DETECTED!")
                time.sleep(3)
                
                try:
                    print("🪄 Executing SeleniumBase UC Captcha Clicker...")
                    sb.uc_gui_click_captcha()
                    time.sleep(3)
                    
                    print("⏳ Waiting for Token Generation...")
                    sb.wait_for_element_present(
                        'input[name="cf-turnstile-response"][value]', 
                        timeout=30
                    )
                    print("✅ Cloudflare Token Generated! Verification PASSED!")
                    
                    # 🛑 STEP 3.5: Click the "I am not robot" button 🛑
                    time.sleep(2)
                    print("⏳ Looking for post-verification submit button...")
                    
                    # Using the exact ID you provided
                    post_cf_btn = 'button#invisibleCaptchaShortlink, button[data-ref="captcha"]'
                    
                    if sb.is_element_present(post_cf_btn):
                        print("✅ Found 'I am not a robot' button!")
                        for click_attempt in range(5):
                            print(f"🖱️ Clicking Post-CF button, attempt {click_attempt + 1}/5")
                            try:
                                # Try normal click
                                sb.click(post_cf_btn)
                            except Exception:
                                # ⚡ CRITICAL FIX: If ad overlay blocks it, force JavaScript click!
                                print("⚠️ Click intercepted! Forcing JS click...")
                                sb.js_click(post_cf_btn)
                                
                            time.sleep(4)
                            
                            while len(sb.driver.window_handles) > 1:
                                print("🚫 Closing popup ad...")
                                sb.switch_to_window(1)
                                sb.driver.close()
                                sb.switch_to_window(0)
                                
                            if not sb.is_element_visible(post_cf_btn):
                                print("✅ Successfully submitted CF page!")
                                break
                            else:
                                print("⚠️ Button still visible, retrying...")
                    else:
                        print("⏩ No extra submit button found. Form might have auto-submitted.")

                except Exception as e:
                    return False, f"❌ CF Verification Failed: {str(e)}"
            else:
                print("⏩ No Turnstile detected. Proceeding...")

            # ==========================================
            # STEP 4: Wait 7 seconds & Click "Get Link"
            # ==========================================
            print("⏳ Waiting for countdown and 'Get Link' button...")
            
            get_link_selector = 'button:contains("Get Link"), a:contains("Get Link")'
            try:
                sb.wait_for_element_visible(get_link_selector, timeout=25)
                print("✅ 'Get Link' button is visible!")
            except Exception:
                return False, "❌ Timed out waiting for 'Get Link' button."
            
            final_url = None
            
            for click_attempt in range(5):
                print(f"🖱️ Clicking 'Get Link', attempt {click_attempt + 1}/5")
                
                try:
                    sb.click(get_link_selector)
                except Exception:
                    print("⚠️ Click intercepted! Forcing JS click...")
                    sb.js_click(get_link_selector)
                    
                time.sleep(5)
                
                while len(sb.driver.window_handles) > 1:
                    print("🚫 Closing popup ad...")
                    sb.switch_to_window(1)
                    sb.driver.close()
                    sb.switch_to_window(0)
                
                current_url = sb.get_current_url()
                if domain_prefix not in current_url:
                    print(f"🎉 Successfully redirected to final destination: {current_url}")
                    final_url = current_url
                    break
                else:
                    print("⚠️ Still on shortener. Retrying click...")
                    
            if not final_url:
                final_url = sb.get_current_url()
                
            return True, final_url

async def process_toonworld_link(url: str, target_domain: str):
    return await asyncio.to_thread(_sync_process_link, url, target_domain)