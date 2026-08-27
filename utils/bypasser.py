import asyncio
from seleniumbase import SB
from pyvirtualdisplay import Display

def _sync_process_link(url: str, target_domain: str):
    """
    EXTREME SPEED Bypass Logic.
    Uses page_load_strategy="none" to ignore ad loading and network delays.
    """
    with Display(visible=0, size=(1280, 720)):
        
        # 🛑 SPEED HACK: page_load_strategy="none" prevents the bot from waiting for ads/pages to fully load!
        with SB(uc=True, headless=False, page_load_strategy="none") as sb:
            max_retries = 8
            success = False
            domain_prefix = target_domain.split('.')[0]
            main_tab = None # Will store the exact ID of the shortener tab
            
            print(f"\n⚡ [SB-UC] Starting ULTRA-FAST bypass for: {url}")
            
            def close_ads(keep_handle):
                """Instantly closes all tabs except the designated main tab."""
                handles = sb.driver.window_handles
                if len(handles) > 1:
                    print("🚫 Closing popup ad instantly...")
                    for h in handles:
                        if h != keep_handle:
                            sb.driver.switch_to.window(h)
                            sb.driver.close()
                    # Return focus to the main tab
                    sb.driver.switch_to.window(keep_handle)
            
            # ==========================================
            # STEP 1: Handle Initial Toonworld Redirect 
            # ==========================================
            for attempt in range(max_retries):
                print(f"➡️ Attempt {attempt + 1}/{max_retries} to reach {target_domain}")
                sb.uc_open_with_reconnect(url, reconnect_time=2)
                
                # Instantly check for elements without waiting for page load
                try:
                    manual_xpath = '//div[contains(text(), "Manual System")]'
                    sb.wait_for_element_visible(manual_xpath, timeout=3)
                    sb.click(manual_xpath)
                except Exception:
                    pass
                
                try:
                    btn_xpath = 'button:contains("Go to Destination")'
                    sb.wait_for_element_visible(btn_xpath, timeout=2)
                    sb.click(btn_xpath)
                except Exception:
                    pass
                
                # ⚡ FAST POLLING: Check all open tabs every 0.5 seconds for exeygo
                print("⏳ Scanning tabs for redirect...")
                for _ in range(20): # Up to 10 seconds total
                    for handle in sb.driver.window_handles:
                        try:
                            sb.driver.switch_to.window(handle)
                            if domain_prefix in sb.get_current_url():
                                main_tab = handle
                                break
                        except Exception:
                            pass
                            
                    if main_tab:
                        break
                    sb.sleep(0.5)
                
                if main_tab:
                    print(f"✅ Landed on {target_domain}!")
                    success = True
                    # Close the original Toonworld tab instantly
                    close_ads(main_tab)
                    break
                    
            if not success:
                return False, f"Failed to reach {target_domain} after {max_retries} attempts."

            # ==========================================
            # STEP 2: Wait for Timer & Click Continue
            # ==========================================
            print("⏳ Waiting for 'Continue' button to become enabled...")
            continue_selector = 'button[data-ref="continue"]'
            sb.wait_for_element_visible(continue_selector, timeout=10)
            sb.wait_for_attribute_not_present(continue_selector, 'disabled', timeout=15)
            
            for click_attempt in range(5):
                try:
                    sb.click(continue_selector)
                except Exception:
                    sb.js_click(continue_selector)
                    
                sb.sleep(0.5) # Give the browser a microsecond to react
                close_ads(main_tab)
                
                current_url = sb.get_current_url()
                if domain_prefix not in current_url:
                    sb.go_back()
                    sb.wait_for_attribute_not_present(continue_selector, 'disabled', timeout=10)
                else:
                    if not sb.is_element_visible(continue_selector):
                        print("✅ Successfully submitted first form!")
                        break

            # ==========================================
            # STEP 3: Smart Cloudflare Verification
            # ==========================================
            print("⏳ Scanning for Cloudflare Turnstile...")
            cf_input = 'input[name="cf-turnstile-response"]'
            
            sb.sleep(1) # Short wait for CF iframe to attach to DOM
            
            if sb.is_element_present(cf_input):
                print("🛡️ Cloudflare Turnstile DETECTED!")
                
                # Check if already solved
                token_val = sb.get_attribute(cf_input, "value")
                if token_val and len(token_val) > 10:
                    print("✅ Cloudflare Auto-Solved!")
                else:
                    try:
                        print("🪄 Clicking CF Widget...")
                        sb.uc_gui_click_captcha()
                        sb.wait_for_element_present(f'{cf_input}[value]', timeout=25)
                        print("✅ Token Generated!")
                    except Exception as e:
                        return False, f"❌ CF Verification Failed: {str(e)}"
                
                # Post-CF Submit Button
                post_cf_btn = 'button#invisibleCaptchaShortlink, button[data-ref="captcha"]'
                try:
                    sb.wait_for_element_visible(post_cf_btn, timeout=3)
                    for click_attempt in range(5):
                        try:
                            sb.click(post_cf_btn)
                        except Exception:
                            sb.js_click(post_cf_btn)
                            
                        sb.sleep(0.5)
                        close_ads(main_tab)
                        if not sb.is_element_visible(post_cf_btn):
                            break
                except Exception:
                    pass

           # ==========================================
            # STEP 4: FAST POLLING For "Get Link" 
            # ==========================================
            print("⏳ Polling for 'Get Link' button visibility...")
            
            get_link_selector = None
            
            # ⚡ Check manually every 0.5s instead of relying on blocking Selenium waits
            for _ in range(40): # Max 20 seconds
                if sb.is_element_visible('a:contains("Get Link")'):
                    get_link_selector = 'a:contains("Get Link")'
                    break
                elif sb.is_element_visible('button:contains("Get Link")'):
                    get_link_selector = 'button:contains("Get Link")'
                    break
                elif sb.is_element_visible('//a[contains(text(), "Get Link")]'):
                    get_link_selector = '//a[contains(text(), "Get Link")]'
                    break
                elif sb.is_element_visible('//button[contains(text(), "Get Link")]'):
                    get_link_selector = '//button[contains(text(), "Get Link")]'
                    break
                
                sb.sleep(0.5)
            
            if not get_link_selector:
                return False, "❌ Timed out waiting for 'Get Link' button."
                
            print("✅ 'Get Link' button is visible!")
            
            final_url = None
            
            for click_attempt in range(5):
                print(f"🖱️ Clicking 'Get Link', attempt {click_attempt + 1}/5")
                
                try:
                    sb.click(get_link_selector)
                except Exception:
                    sb.js_click(get_link_selector)
                    
                sb.sleep(1) # Micro-wait to allow the browser to redirect
                close_ads(main_tab)
                
                try:
                    # ⚡ FAST POLLING: Check for final destination
                    for _ in range(10): # 5 seconds max
                        current_url = sb.get_current_url()
                        # If the URL is no longer exeygo, we got our link!
                        if "http" in current_url and domain_prefix not in current_url:
                            final_url = current_url
                            break
                        sb.sleep(0.5)
                        
                    if final_url:
                        print(f"🎉 Redirected to final destination: {final_url}")
                        break
                except Exception:
                    pass
                    
            if not final_url:
                final_url = sb.get_current_url()
                
            return True, final_url

async def process_toonworld_link(url: str, target_domain: str):
    return await asyncio.to_thread(_sync_process_link, url, target_domain)