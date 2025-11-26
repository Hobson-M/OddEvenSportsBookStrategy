import tkinter as tk
from tkinter import scrolledtext
import threading
import time
import random
from datetime import datetime

# --- SELENIUM IMPORTS ---
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
from selenium.common.exceptions import NoSuchElementException, TimeoutException

# ==============================================================================
# PART 1: THE LOGIC ENGINE (SAME AS BEFORE)
# ==============================================================================

class BotLogic:
    def __init__(self, log_callback, status_callback):
        self.running = False
        self.log = log_callback
        self.update_status = status_callback
        
        # User Settings
        self.even_threshold = 2
        self.odd_threshold = 2
        
        # Internal State
        self.streak_type = None 
        self.streak_count = 0
        self.current_sport_index = 0
        
        # Sports Map (Flashscore URL keys)
        self.sports_urls = {
            "Football": "football",
            "Tennis": "tennis",
            "Basketball": "basketball",
            "Ice Hockey": "hockey",
            "Volleyball": "volleyball",
            "Table Tennis": "table-tennis",
            "Badminton": "badminton"
        }
        self.sports_list = list(self.sports_urls.keys())

    def calculate_result(self, total_score):
        return "Even" if total_score % 2 == 0 else "Odd"

    def process_score(self, sport, total_score):
        outcome = self.calculate_result(total_score)
        
        self.log(f"📊 {sport} Update | Total Score: {total_score} -> {outcome}")

        # LOGIC: Only trigger logic on 'Final' result or significant change?
        # For this bot, we track the LIVE status.
        # However, streaks usually apply to "Games Won". 
        # *CRITICAL*: In a continuous loop, we don't want to count the SAME score 
        # as a new streak item 100 times a second.
        # We only update streak if this is a NEW Finished game result.
        # BUT, your prompt asked for "Live feedback".
        # To keep it simple: We will just log the status. 
        # The "Streak" logic below is applied when a GAME FINISHES.

    def process_match_finished(self, sport, total_score):
        outcome = self.calculate_result(total_score)
        self.log(f"🏁 MATCH FINISHED: {sport} | Final Score: {total_score} ({outcome})")

        # Update Streak Logic
        if self.streak_type is None:
            self.streak_type = outcome
            self.streak_count = 1
            self.log(f"ℹ️ New Pattern Started: {outcome}")

        elif outcome == self.streak_type:
            self.streak_count += 1
            self.log(f"⚠️ Streak Continues: {self.streak_count} x {self.streak_type}")

        else:
            self.log(f"✅ WIN / RESET! Pattern switched from {self.streak_type} to {outcome}")
            self.streak_type = outcome
            self.streak_count = 1

        self.check_thresholds()
        self.update_gui_status()

    def check_thresholds(self):
        if self.streak_type == "Even" and self.streak_count >= self.even_threshold:
            self.log(f"🚨 ALERT: EVEN Threshold hit ({self.streak_count})! Expecting ODD next.")
        elif self.streak_type == "Odd" and self.streak_count >= self.odd_threshold:
            self.log(f"🚨 ALERT: ODD Threshold hit ({self.streak_count})! Expecting EVEN next.")

    def update_gui_status(self):
        if self.streak_type:
            msg = f"Streak: {self.streak_type} ({self.streak_count})"
        else:
            msg = "Streak: Idle"
        self.update_status(msg)

    # ==========================================================================
    # PART 2: THE REAL SELENIUM SCRAPER
    # ==========================================================================
    
    def start_automation(self):
        self.running = True
        self.log("--- 🚀 STARTING SELENIUM AUTOMATION ---")
        threading.Thread(target=self._selenium_loop, daemon=True).start()

    def stop_automation(self):
        self.running = False
        self.log("--- 🛑 STOPPING AUTOMATION ---")

    def _selenium_loop(self):
        # 1. Setup Chrome Driver
        options = webdriver.ChromeOptions()
        # options.add_argument("--headless") # Uncomment to hide browser
        options.add_argument("--start-maximized")
        options.add_argument("--disable-notifications")
        
        try:
            driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
        except Exception as e:
            self.log(f"❌ Error starting Chrome: {e}")
            return

        wait = WebDriverWait(driver, 10)

        while self.running:
            # Pick next sport sequentially
            sport_name = self.sports_list[self.current_sport_index]
            sport_slug = self.sports_urls[sport_name]
            
            # Move to next sport for next time
            self.current_sport_index = (self.current_sport_index + 1) % len(self.sports_list)

            url = f"https://www.flashscore.com/{sport_slug}/"
            self.log(f"🌍 Navigating to {sport_name}: {url}")
            
            try:
                driver.get(url)
                
                # A. Handle Cookies (If pop-up appears)
                try:
                    cookie_btn = wait.until(EC.element_to_be_clickable((By.ID, "onetrust-accept-btn-handler")))
                    cookie_btn.click()
                    self.log("🍪 Cookies Accepted")
                except:
                    pass # Cookies might not appear or already accepted

                # B. Click "LIVE" Filter to find In-Play games
                # Flashscore often has a "Live" tab. We try to find it by text or class.
                try:
                    # Generic strategy: Look for the 'Live' filters
                    live_tab = driver.find_element(By.XPATH, "//div[contains(@class, 'filters__tab') and contains(text(), 'LIVE')]")
                    live_tab.click()
                    time.sleep(2) # Wait for load
                except:
                    self.log("⚠️ Could not click LIVE tab (maybe none live?), trying main feed...")

                # C. Find the First Match 
                # Flashscore structure varies, but matches usually have an ID in the id attribute or a specific class
                match_found = False
                match_id = None
                
                try:
                    # Look for event rows
                    matches = driver.find_elements(By.CSS_SELECTOR, ".event__match")
                    if len(matches) > 0:
                        # Grab the first one
                        first_match = matches[0]
                        # Extract ID from attribute (usually id="g_1_bw482...")
                        raw_id = first_match.get_attribute("id") 
                        if raw_id:
                            match_id = raw_id.split("_")[-1]
                            match_found = True
                except Exception as e:
                    self.log(f"⚠️ Error finding matches: {e}")

                if not match_found:
                    self.log(f"❌ No live games found for {sport_name}. Skipping to next sport...")
                    time.sleep(2)
                    continue

                # D. Navigate to Match Detail Page (More reliable for scoring)
                match_url = f"https://www.flashscore.com/match/{match_id}/#/match-summary"
                self.log(f"🟢 Found Game! Opening: {match_url}")
                driver.get(match_url)
                
                # E. Watch the Game Loop
                self.log(f"👀 Watching {sport_name} game...")
                
                last_total = -1
                
                # Loop until game ends or bot stopped
                while self.running:
                    try:
                        # Scrape Scores
                        # Structure: .detailScore__wrapper -> span (Home) - span (Away)
                        # Note: Selectors change. We try a robust method.
                        wrapper = wait.until(EC.presence_of_element_located((By.CLASS_NAME, "detailScore__wrapper")))
                        spans = wrapper.find_elements(By.TAG_NAME, "span")
                        
                        # Usually [Home, -, Away] or [Home, Away]
                        scores = [s.text for s in spans if s.text.isdigit()]
                        
                        if len(scores) >= 2:
                            h_score = int(scores[0])
                            a_score = int(scores[1])
                            total = h_score + a_score
                            
                            if total != last_total:
                                self.process_score(sport_name, total)
                                last_total = total
                        
                        # Check if finished
                        # Usually there is a "Finished" text in .detailScore__status or fixed header
                        status_el = driver.find_element(By.CLASS_NAME, "detailScore__status")
                        status_text = status_el.text.upper()
                        
                        if "FINISHED" in status_text or "ENDED" in status_text:
                            self.log("🏁 Game Ended detected.")
                            self.process_match_finished(sport_name, last_total)
                            break # Break loop to go to next game
                            
                    except Exception as e:
                        # self.log(f"⚠️ Scraping error (retrying): {e}") # specific debug
                        pass
                    
                    time.sleep(5) # Update frequency
                
            except Exception as e:
                self.log(f"❌ Error in sport loop: {e}")
                time.sleep(2)

        driver.quit()

# ==============================================================================
# PART 3: THE GUI (TKINTER)
# ==============================================================================

class App:
    def __init__(self, root):
        self.root = root
        self.root.title("Flashscore Real-Time Bot")
        self.root.geometry("600x550")
        
        self.bot = BotLogic(self.log_message, self.update_status_label)

        # GUI Elements
        tk.Label(root, text="Flashscore Automation (Selenium)", font=("Arial", 16, "bold")).pack(pady=10)

        # Settings
        frame = tk.Frame(root)
        frame.pack(pady=5)
        tk.Label(frame, text="Even Threshold:").grid(row=0, column=0)
        self.even_entry = tk.Entry(frame, width=5); self.even_entry.insert(0, "2"); self.even_entry.grid(row=0, column=1)
        tk.Label(frame, text="Odd Threshold:").grid(row=0, column=2)
        self.odd_entry = tk.Entry(frame, width=5); self.odd_entry.insert(0, "2"); self.odd_entry.grid(row=0, column=3)

        self.status_label = tk.Label(root, text="Status: Ready", fg="blue", font=("Arial", 12))
        self.status_label.pack(pady=10)

        btn_frame = tk.Frame(root)
        btn_frame.pack(pady=5)
        self.start_btn = tk.Button(btn_frame, text="START SCRAPING", bg="green", fg="white", command=self.start_bot)
        self.start_btn.pack(side=tk.LEFT, padx=10)
        self.stop_btn = tk.Button(btn_frame, text="STOP", bg="red", fg="white", command=self.stop_bot, state=tk.DISABLED)
        self.stop_btn.pack(side=tk.LEFT, padx=10)

        self.log_area = scrolledtext.ScrolledText(root, height=20, width=70, font=("Consolas", 9))
        self.log_area.pack(pady=10, padx=10)

    def log_message(self, msg):
        self.log_area.insert(tk.END, f"[{datetime.now().strftime('%H:%M:%S')}] {msg}\n")
        self.log_area.see(tk.END)

    def update_status_label(self, text):
        self.status_label.config(text=text)

    def start_bot(self):
        try:
            self.bot.even_threshold = int(self.even_entry.get())
            self.bot.odd_threshold = int(self.odd_entry.get())
        except: return
        self.start_btn.config(state=tk.DISABLED)
        self.stop_btn.config(state=tk.NORMAL)
        self.bot.start_automation()

    def stop_bot(self):
        self.bot.stop_automation()
        self.start_btn.config(state=tk.NORMAL)
        self.stop_btn.config(state=tk.DISABLED)

if __name__ == "__main__":
    root = tk.Tk()
    app = App(root)
    root.mainloop()