import os
import sys
import json
import time
import requests
import logging
import subprocess
from seleniumbase import SB

logging.basicConfig(level=logging.INFO, format='%(asctime)s - [%(levelname)s] - %(message)s')
logger = logging.getLogger(__name__)

BOT_TOKEN = os.environ.get("BOT_TOKEN")
CHAT_ID = os.environ.get("CHAT_ID")

def update_status(msg_id, text):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/editMessageText"
    requests.post(url, json={"chat_id": CHAT_ID, "message_id": msg_id, "text": text, "disable_web_page_preview": True})

def run_worker():
    """Runs a single bypass task in isolated display environment."""
    task = json.loads(os.environ["WORKER_PAYLOAD"])
    QUALITY = task['quality']
    REDIRECT_URL = task['url']
    MESSAGE_ID = task['msg_id']
    
    safe_quality = QUALITY.replace(" ", "_").replace("/", "")
    logger.info(f"Starting Bypass for {QUALITY}: {REDIRECT_URL}")
    
    with SB(
        uc=True, 
        headless=False, 
        page_load_strategy="normal", 
        proxy="socks5://127.0.0.1:40000",
        chromium_arg="--disable-dev-shm-usage --no-sandbox"
    ) as sb:
        sb.maximize_window()
        max_retries = 8
        success = False
        target_domain = "exeygo.com"
        domain_prefix = target_domain.split('.')[0]
        main_tab = None 
        
        update_status(MESSAGE_ID, f"📺 **{QUALITY}**\n🔄 Step 1: Navigating to Redirector...")
        
        def close_ads(keep_handle):
            if len(sb.driver.window_handles) > 1:
                for h in sb.driver.window_handles:
                    if h != keep_handle:
                        sb.driver.switch_to.window(h)
                        sb.driver.close()
                sb.driver.switch_to.window(keep_handle)

        # ==========================================
        # STEP 1: INITIAL REDIRECT
        # ==========================================
        for attempt in range(max_retries):
            logger.info(f"Attempt {attempt+1} to load redirector...")
            sb.uc_open_with_reconnect(REDIRECT_URL, reconnect_time=3)
            
            if sb.is_element_visible('//div[contains(text(), "Manual System")]'):
                sb.click('//div[contains(text(), "Manual System")]')
            
            if sb.is_element_visible('button:contains("Go to Destination")'):
                sb.click('button:contains("Go to Destination")')
            
            for _ in range(30):
                for handle in sb.driver.window_handles:
                    try:
                        sb.driver.switch_to.window(handle)
                        if domain_prefix in sb.get_current_url():
                            main_tab = handle
                            break
                    except: pass
                if main_tab: break
                sb.sleep(0.5)
            
            if main_tab:
                success = True
                close_ads(main_tab)
                break
                
        if not success: 
            sb.save_screenshot(f"screenshots/{safe_quality}_error_step1.png")
            update_status(MESSAGE_ID, f"❌ **{QUALITY}**\n🔗 `{REDIRECT_URL}`\n**Error:** Failed to reach target shortener.")
            return

        # ==========================================
        # STEP 2: CONTINUE BUTTON
        # ==========================================
        update_status(MESSAGE_ID, f"📺 **{QUALITY}**\n⏳ Step 2: Clicking Continue...")
        continue_selector = 'button[data-ref="continue"]'
        
        logger.info("Step 2: Waiting for Continue button to appear...")
        
        # 1. Fast polling for visibility (Max 10 seconds)
        btn_visible = False
        for _ in range(20):
            try:
                if sb.is_element_visible(continue_selector):
                    btn_visible = True
                    break
            except: pass
            sb.sleep(0.5)
            
        if not btn_visible:
            sb.save_screenshot(f"screenshots/{safe_quality}_error_step2_visible.png")
            update_status(MESSAGE_ID, f"❌ **{QUALITY}**\n**Error:** Continue button never appeared.")
            return

        # 2. Fast polling for 'disabled' attribute to vanish (Max 15 seconds)
        logger.info("Step 2: Waiting for Continue button to be enabled...")
        btn_enabled = False
        for _ in range(30):
            try:
                # Direct JavaScript check is 100x faster and never hangs
                is_disabled = sb.execute_script(f'return document.querySelector(`{continue_selector}`).disabled')
                if not is_disabled:
                    btn_enabled = True
                    break
            except: pass
            sb.sleep(0.5)
            
        if not btn_enabled:
            logger.info("Step 2: Website JS failed to enable button. Forcing enable via JavaScript!")
            # 🛑 CRITICAL HACK: Force the button open if Exeygo's timer breaks
            try:
                sb.execute_script(f'document.querySelector(`{continue_selector}`).removeAttribute("disabled")')
            except Exception as e:
                sb.save_screenshot(f"screenshots/{safe_quality}_error_step2_enable.png")
                update_status(MESSAGE_ID, f"❌ **{QUALITY}**\n**Error:** Failed to force-enable button: {str(e)}")
                return

        # 3. Click Loop
        logger.info("Step 2: Commencing click loop...")
        step1_url = sb.get_current_url()
        
        for _ in range(5):
            try: sb.click(continue_selector)
            except: sb.js_click(continue_selector)
            
            sb.sleep(1.5) 
            close_ads(main_tab)
            
            current_url = sb.get_current_url()
            if domain_prefix not in current_url:
                logger.info("Step 2: Ad redirected main tab. Hard reloading original URL...")
                sb.open(step1_url)
                
                # Instantly force the button open again on reload
                for _ in range(10):
                    try:
                        if sb.is_element_visible(continue_selector):
                            sb.execute_script(f'document.querySelector(`{continue_selector}`).removeAttribute("disabled")')
                            break
                    except: pass
                    sb.sleep(0.5)
            else:
                try:
                    if not sb.is_element_visible(continue_selector): 
                        logger.info("Step 2: Successfully submitted!")
                        break
                except: 
                    logger.info("Step 2: Button vanished. Assume success!")
                    break

        # ==========================================
        # STEP 3: CLOUDFLARE SHIELD
        # ==========================================
        update_status(MESSAGE_ID, f"📺 **{QUALITY}**\n🛡️ Step 3: Solving Cloudflare Turnstile...")
        cf_input = 'input[name="cf-turnstile-response"]'
        
        try:
            sb.wait_for_element_present(cf_input, timeout=10)
        except:
            pass # Move on, it might not even exist
            
        if sb.is_element_present(cf_input):
            token_val = sb.get_attribute(cf_input, "value")
            if not (token_val and len(token_val) > 10):
                cf_solved = False
                for cf_attempt in range(5):
                    pages_before = len(sb.driver.window_handles)
                    try: sb.uc_gui_click_captcha()
                    except: pass
                        
                    sb.sleep(1.5) 
                    
                    if len(sb.driver.window_handles) > pages_before:
                        close_ads(main_tab)
                        continue 
                    
                    for _ in range(15): 
                        token_val = sb.get_attribute(cf_input, "value")
                        if token_val and len(token_val) > 10:
                            cf_solved = True
                            break
                        sb.sleep(1)
                        
                    if cf_solved: break
                        
                if not cf_solved:
                    sb.save_screenshot(f"screenshots/{safe_quality}_error_step3.png")
                    update_status(MESSAGE_ID, f"❌ **{QUALITY}**\n**Error:** Cloudflare Verification Blocked.")
                    return
            
            post_cf_btn = 'button#invisibleCaptchaShortlink, button[data-ref="captcha"], button:contains("I am not a robot")'
            try:
                sb.wait_for_element_visible(post_cf_btn, timeout=5)
                for _ in range(5):
                    try: sb.click(post_cf_btn)
                    except: sb.js_click(post_cf_btn)
                    sb.sleep(1)
                    close_ads(main_tab)
                    if not sb.is_element_visible(post_cf_btn): break
            except: pass

        # ==========================================
        # STEP 4: GET LINK
        # ==========================================
        update_status(MESSAGE_ID, f"📺 **{QUALITY}**\n⏳ Step 4: Awaiting 'Get Link'...")
        
        get_link_selector = None
        for _ in range(40): 
            if sb.is_element_visible('a:contains("Get Link")'): get_link_selector = 'a:contains("Get Link")'; break
            elif sb.is_element_visible('button:contains("Get Link")'): get_link_selector = 'button:contains("Get Link")'; break
            elif sb.is_element_visible('//a[contains(text(), "Get Link")]'): get_link_selector = '//a[contains(text(), "Get Link")]'; break
            elif sb.is_element_visible('//button[contains(text(), "Get Link")]'): get_link_selector = '//button[contains(text(), "Get Link")]'; break
            sb.sleep(0.5)
        
        if not get_link_selector: 
            sb.save_screenshot(f"screenshots/{safe_quality}_error_step4.png")
            update_status(MESSAGE_ID, f"❌ **{QUALITY}**\n**Error:** Timeout waiting for Get Link button.")
            return
        
        final_url = None
        for _ in range(5):
            try: sb.click(get_link_selector)
            except: sb.js_click(get_link_selector)
            sb.sleep(1.5) 
            close_ads(main_tab)
            
            for _ in range(20): 
                current_url = sb.get_current_url()
                if "http" in current_url and domain_prefix not in current_url:
                    final_url = current_url
                    break
                sb.sleep(0.5)
            if final_url: break
                
        if not final_url: final_url = sb.get_current_url()
        
        # SUCCESS!
        update_status(MESSAGE_ID, f"✅ **{QUALITY}**\n🔗 **Target:** `{REDIRECT_URL}`\n📥 **Final Link:** `{final_url}`")


def pre_warm_driver():
    """
    CRITICAL FIX: Downloads and patches the Chrome driver once.
    This prevents the 3 parallel workers from fighting over writing the file!
    """
    logger.info("Pre-warming SeleniumBase Driver...")
    try:
        # Launching SB once will force it to do all the hex-patching instantly
        with SB(uc=True, headless=True) as sb:
            pass
    except Exception as e:
        logger.info(f"Warming finished: {str(e)}")


def orchestrator():
    """Reads JSON payload and spawns multiple isolated Displays and Subprocesses."""
    tasks = json.loads(os.environ["PAYLOAD_JSON"])
    processes = []
    
    # 🛑 1. Patch the driver before splitting into parallel processes!
    pre_warm_driver()
    
    for i, task in enumerate(tasks):
        display_num = 99 + i 
        
        env = os.environ.copy()
        env["DISPLAY"] = f":{display_num}"
        env["WORKER_PAYLOAD"] = json.dumps(task)
        
        logger.info(f"Starting Xvfb & Fluxbox on DISPLAY=:{display_num} for {task['quality']}")
        subprocess.Popen(f"Xvfb :{display_num} -screen 0 1920x1080x24", shell=True)
        time.sleep(1)
        
        subprocess.Popen("fluxbox", shell=True, env=env)
        time.sleep(1)
        
        logger.info(f"Spawning SeleniumBase Worker for {task['quality']}...")
        p = subprocess.Popen([sys.executable, __file__, "worker"], env=env)
        processes.append(p)
        
    for p in processes:
        p.wait()

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "worker":
        run_worker()
    else:
        orchestrator()