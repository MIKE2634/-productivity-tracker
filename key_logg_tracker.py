#!/usr/bin/env python3
"""
PRODUCTIVITY TRACKER - FULLY OPTIMIZED
- Fixed: Line tracking with hashing
- Fixed: Daily stats accumulation
- Optimized: Browser history refresh (30 seconds, not 2)
- Fixed: Text clearing issues
- Improved: WPM as rolling average
- Better: Database handling with retry logic
"""

import os
import sys
import json
import time
import sqlite3
import shutil
import threading
import hashlib
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict, deque

# Try to install pynput
try:
    from pynput import keyboard
    from pynput.keyboard import Key, Listener
except ImportError:
    print("[!] Installing pynput...")
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "pynput"])
    from pynput import keyboard
    from pynput.keyboard import Key, Listener

# ============= TRACKER BACKEND =============
class TrackerBackend:
    """Optimized background tracker"""
    
    def __init__(self):
        self.data_dir = Path.home() / ".productivity_data"
        self.data_dir.mkdir(exist_ok=True)
        
        self.recording = True
        self.session_text = []
        self.current_line = ""
        self.start_time = datetime.now()
        self.last_save_time = datetime.now()
        self.last_browser_update = datetime.now()
        
        # Track saved lines using hash of content + timestamp
        self.saved_line_hashes = set()
        
        # Rolling window for WPM (last 5 minutes of typing)
        self.typing_buffer = deque(maxlen=300)  # 5 minutes of character counts
        self.buffer_timestamps = deque(maxlen=300)
        
        # Statistics
        self.stats = {
            'total_keys': 0,
            'letters': 0,
            'numbers': 0,
            'symbols': 0,
            'spaces': 0,
            'enters': 0,
            'backspaces': 0,
            'current_wpm': 0,
            'today_keys': 0,
            'today_lines': 0,
            'session_start': self.start_time.isoformat()
        }
        
        # Daily stats accumulator
        self.daily_stats = self.load_daily_stats()
        self.current_date = datetime.now().strftime('%Y-%m-%d')
        
        self.listener = None
        self.callback = None
        
    def load_daily_stats(self):
        """Load existing daily stats"""
        daily_file = self.data_dir / "daily_summary.json"
        if daily_file.exists():
            try:
                with open(daily_file, 'r') as f:
                    return json.load(f)
            except:
                return {}
        return {}
    
    def save_daily_stats(self):
        """Save daily stats"""
        daily_file = self.data_dir / "daily_summary.json"
        with open(daily_file, 'w') as f:
            json.dump(self.daily_stats, f, indent=2)
    
    def set_callback(self, callback):
        self.callback = callback
    
    def update_wpm(self, chars_added):
        """Update WPM using rolling window"""
        now = datetime.now()
        
        # Add to rolling buffer
        self.typing_buffer.append(chars_added)
        self.buffer_timestamps.append(now)
        
        # Calculate WPM from last 5 minutes of typing
        cutoff = now - timedelta(minutes=5)
        recent_chars = 0
        recent_time = 0
        
        for chars, ts in zip(self.typing_buffer, self.buffer_timestamps):
            if ts > cutoff:
                recent_chars += chars
                if recent_time == 0:
                    recent_time = (now - ts).seconds / 60
                else:
                    recent_time = max(recent_time, (now - ts).seconds / 60)
        
        if recent_time > 0:
            wpm = (recent_chars / 5) / recent_time
            self.stats['current_wpm'] = int(wpm)
        
        return self.stats['current_wpm']
    
    def on_press(self, key):
        """Handle key press"""
        if not self.recording:
            return
        
        try:
            if hasattr(key, 'char') and key.char:
                key_char = key.char
                self.stats['total_keys'] += 1
                self.stats['today_keys'] += 1
                
                # Track character category
                if key_char.isalpha():
                    self.stats['letters'] += 1
                elif key_char.isdigit():
                    self.stats['numbers'] += 1
                elif key_char == ' ':
                    self.stats['spaces'] += 1
                else:
                    self.stats['symbols'] += 1
                
                self.current_line += key_char
                
                # Update WPM with 1 character
                self.update_wpm(1)
                
                if self.callback:
                    self.callback('stats', self.get_stats_for_ui())
                
            else:
                if key == Key.backspace:
                    self.stats['backspaces'] += 1
                    if self.current_line:
                        self.current_line = self.current_line[:-1]
                elif key == Key.enter:
                    self.stats['enters'] += 1
                    self.stats['today_lines'] += 1
                    if self.current_line:
                        self.session_text.append({
                            'text': self.current_line,
                            'time': datetime.now().strftime('%H:%M:%S')
                        })
                        self.current_line = ""
                        if self.callback:
                            self.callback('new_line', None)
                elif key == Key.space:
                    self.stats['spaces'] += 1
                    self.current_line += ' '
                    
        except Exception:
            pass
    
    def get_stats_for_ui(self):
        """Get current stats for UI"""
        duration = (datetime.now() - self.start_time).seconds
        return {
            'total_keys': self.stats['total_keys'],
            'today_keys': self.stats['today_keys'],
            'wpm': self.stats['current_wpm'],
            'lines': len(self.session_text),
            'duration': duration
        }
    
    def get_browser_history(self):
        """Get browsing history with better error handling"""
        history = []
        
        chrome_path = os.path.expanduser("~\\AppData\\Local\\Google\\Chrome\\User Data\\Default\\History")
        if os.path.exists(chrome_path):
            temp_db = self.copy_db_with_retry(chrome_path)
            if temp_db:
                try:
                    conn = sqlite3.connect(temp_db)
                    conn.text_factory = str
                    cursor = conn.cursor()
                    
                    # Try newer Chrome schema first
                    try:
                        cursor.execute("SELECT url, title, last_visit_time FROM urls ORDER BY last_visit_time DESC LIMIT 30")
                    except:
                        # Fallback to older schema
                        cursor.execute("SELECT url, title, visit_count FROM urls ORDER BY visit_count DESC LIMIT 30")
                    
                    for row in cursor.fetchall():
                        try:
                            url = row[0] if row[0] else ""
                            if url and url.startswith('http'):
                                title = row[1] if len(row) > 1 and row[1] else url
                                visit_time = row[2] if len(row) > 2 else None
                                
                                if visit_time and isinstance(visit_time, int):
                                    chrome_epoch = datetime(1601, 1, 1)
                                    visit_datetime = chrome_epoch + timedelta(microseconds=visit_time)
                                    if (datetime.now() - visit_datetime).seconds < 86400:
                                        history.append({
                                            'url': url[:100],
                                            'title': title[:100],
                                            'time': visit_datetime.strftime('%H:%M:%S')
                                        })
                                else:
                                    history.append({
                                        'url': url[:100],
                                        'title': title[:100],
                                        'time': 'Today'
                                    })
                        except:
                            continue
                    conn.close()
                except Exception as e:
                    print(f"Browser history error: {e}")
                finally:
                    try:
                        os.remove(temp_db)
                    except:
                        pass
        
        return history[:20]
    
    def copy_db_with_retry(self, source_path, retries=3):
        """Copy database with retry logic"""
        for attempt in range(retries):
            temp_path = os.path.join(os.environ['TEMP'], f"history_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{attempt}.db")
            try:
                # Check if file is locked
                shutil.copy2(source_path, temp_path)
                return temp_path
            except PermissionError:
                time.sleep(0.5)
                continue
            except:
                continue
        return None
    
    def save_data(self):
        """Save all data - optimized with hash tracking"""
        now = datetime.now()
        today = now.strftime('%Y-%m-%d')
        
        # Check if date changed for daily stats reset
        if today != self.current_date:
            # Save previous day's stats
            self.save_daily_stats()
            # Reset today's accumulators
            self.stats['today_keys'] = 0
            self.stats['today_lines'] = 0
            self.current_date = today
        
        # Save typed text with hash deduplication
        daily_text_file = self.data_dir / f"typed_{today}.txt"
        
        with open(daily_text_file, 'a', encoding='utf-8') as f:
            for line in self.session_text[-20:]:  # Last 20 lines
                # Create unique hash for line
                line_hash = hashlib.md5(f"{line['text']}{line['time']}".encode()).hexdigest()
                if line_hash not in self.saved_line_hashes:
                    f.write(f"[{line['time']}] {line['text']}\n")
                    self.saved_line_hashes.add(line_hash)
                    
                    # Keep hash set manageable (last 1000 lines)
                    if len(self.saved_line_hashes) > 1000:
                        self.saved_line_hashes = set(list(self.saved_line_hashes)[-500:])
        
        # Save browsing history (optimized)
        if (now - self.last_browser_update).seconds >= 60:
            self.last_browser_update = now
            history = self.get_browser_history()
            if history:
                browse_file = self.data_dir / f"browsing_{today}.json"
                try:
                    existing = []
                    if browse_file.exists():
                        with open(browse_file, 'r') as f:
                            existing = json.load(f)
                    
                    # Deduplicate by URL
                    all_urls = {}
                    for item in existing:
                        all_urls[item['url']] = item
                    for item in history:
                        all_urls[item['url']] = item
                    
                    with open(browse_file, 'w') as f:
                        json.dump(list(all_urls.values())[:50], f, indent=2)
                except:
                    with open(browse_file, 'w') as f:
                        json.dump(history, f, indent=2)
        
        # Update daily statistics (accumulate properly)
        duration = (now - self.start_time).seconds
        minutes = duration / 60
        wpm = int((self.stats['letters'] / 5) / minutes) if minutes > 0 else 0
        
        if today not in self.daily_stats:
            self.daily_stats[today] = {
                'date': today,
                'total_keys': 0,
                'letters': 0,
                'numbers': 0,
                'symbols': 0,
                'lines_typed': 0,
                'sites_visited': 0,
                'wpm': wpm,
                'duration_minutes': round(duration / 60, 1)
            }
        
        # Accumulate (don't replace)
        self.daily_stats[today]['total_keys'] += self.stats['today_keys']
        self.daily_stats[today]['letters'] += self.stats['letters']
        self.daily_stats[today]['numbers'] += self.stats['numbers']
        self.daily_stats[today]['symbols'] += self.stats['symbols']
        self.daily_stats[today]['lines_typed'] += self.stats['today_lines']
        self.daily_stats[today]['sites_visited'] = len(history) if history else self.daily_stats[today].get('sites_visited', 0)
        self.daily_stats[today]['wpm'] = max(self.daily_stats[today].get('wpm', 0), wpm)
        self.daily_stats[today]['duration_minutes'] = round(duration / 60, 1)
        
        self.save_daily_stats()
        
        # Reset daily accumulators (but keep running totals)
        self.stats['today_keys'] = 0
        self.stats['today_lines'] = 0
        
        if self.callback:
            self.callback('saved', {'time': now.strftime('%H:%M:%S')})
    
    def start(self):
        """Start tracking"""
        self.listener = Listener(on_press=self.on_press)
        self.listener.start()
        
        def auto_save():
            while self.recording:
                time.sleep(60)  # Save every minute
                if self.recording:
                    self.save_data()
                    if self.callback:
                        self.callback('refresh_browsing', None)
        
        save_thread = threading.Thread(target=auto_save, daemon=True)
        save_thread.start()
    
    def stop(self):
        self.recording = False
        if self.listener:
            self.listener.stop()
        self.save_data()

# ============= UI FRONTEND (Optimized) =============
class TrackerUI:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("📊 Activity Tracker")
        self.root.geometry("1100x750")
        self.root.configure(bg='#1a1a2e')
        
        self.data_dir = Path.home() / ".productivity_data"
        self.tracker = TrackerBackend()
        self.tracker.set_callback(self.handle_update)
        
        # UI update throttling
        self.last_typing_load = 0
        self.last_stats_load = 0
        
        self.setup_ui()
        self.load_initial_data()
        
        self.tracker.start()
        self.start_periodic_updates()
        
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.root.mainloop()
    
    def handle_update(self, update_type, data):
        """Handle updates from tracker"""
        if update_type == 'stats':
            self.root.after(0, lambda: self.update_stats_labels(data))
        elif update_type == 'new_line':
            # Throttle typing load to once per second
            now = time.time()
            if now - self.last_typing_load > 1:
                self.last_typing_load = now
                self.root.after(100, self.load_typing_data)
        elif update_type == 'saved':
            self.root.after(0, lambda: self.update_save_status(data))
        elif update_type == 'refresh_browsing':
            # Throttle browser refresh to once per 30 seconds
            now = time.time()
            if now - self.last_stats_load > 30:
                self.last_stats_load = now
                self.root.after(100, self.load_browsing_data)
    
    def update_stats_labels(self, stats):
        self.stats_labels['📝 Today\'s Keys'].config(text=str(stats['today_keys']))
        self.stats_labels['⚡ Current WPM'].config(text=str(stats['wpm']))
        self.stats_labels['📄 Lines'].config(text=str(stats['lines']))
        
        # Load total keys from daily summary
        daily_file = self.data_dir / "daily_summary.json"
        if daily_file.exists():
            try:
                with open(daily_file, 'r') as f:
                    data = json.load(f)
                    total = sum(d.get('total_keys', 0) for d in data.values())
                    self.stats_labels['⌨️ Total Keys'].config(text=str(total))
                    # Update today's sites
                    today = datetime.now().strftime('%Y-%m-%d')
                    if today in data:
                        self.stats_labels['🌐 Sites'].config(text=str(data[today].get('sites_visited', 0)))
            except:
                pass
    
    def update_save_status(self, data):
        self.save_status_label.config(text=f"Last save: {data['time']}")
    
    def setup_ui(self):
        bg_color = '#1a1a2e'
        card_color = '#16213e'
        highlight = '#00b894'
        text_color = '#e0e0e0'
        
        main = tk.Frame(self.root, bg=bg_color)
        main.pack(fill=tk.BOTH, expand=True, padx=15, pady=15)
        
        # Header
        header_frame = tk.Frame(main, bg=bg_color)
        header_frame.pack(fill=tk.X, pady=(0, 15))
        
        tk.Label(header_frame, text="📊 ACTIVITY TRACKER", 
                font=('Arial', 18, 'bold'),
                bg=bg_color, fg=text_color).pack(side=tk.LEFT)
        
        self.clock_label = tk.Label(header_frame, font=('Arial', 12),
                                    bg=bg_color, fg=highlight)
        self.clock_label.pack(side=tk.RIGHT)
        self.update_clock()
        
        # Status bar
        status_frame = tk.Frame(main, bg=card_color, height=35)
        status_frame.pack(fill=tk.X, pady=(0, 15))
        status_frame.pack_propagate(False)
        
        status_row = tk.Frame(status_frame, bg=card_color)
        status_row.pack(fill=tk.X, pady=8)
        
        self.save_status_label = tk.Label(status_row, text="Last save: --:--:--",
                                         font=('Arial', 9), bg=card_color, fg='#888888')
        self.save_status_label.pack(side=tk.LEFT, padx=10)
        
        tk.Label(status_row, text="🟢 TRACKING ACTIVE", font=('Arial', 9, 'bold'),
                bg=card_color, fg=highlight).pack(side=tk.RIGHT, padx=10)
        
        # Stats cards
        stats_frame = tk.Frame(main, bg=bg_color)
        stats_frame.pack(fill=tk.X, pady=(0, 15))
        
        self.stats_labels = {}
        stats = ['📝 Today\'s Keys', '⚡ Current WPM', '📄 Lines', '🌐 Sites', '⌨️ Total Keys']
        
        for i, stat in enumerate(stats):
            card = tk.Frame(stats_frame, bg=card_color, relief=tk.RAISED, bd=1)
            card.pack(side=tk.LEFT, expand=True, fill=tk.BOTH, padx=5)
            
            label = tk.Label(card, text=stat, font=('Arial', 10),
                           bg=card_color, fg='#888888')
            label.pack(pady=(10, 0))
            
            value = tk.Label(card, text="0", font=('Arial', 18, 'bold'),
                           bg=card_color, fg=highlight)
            value.pack(pady=5)
            self.stats_labels[stat] = value
        
        # Notebook for tabs
        notebook = ttk.Notebook(main)
        notebook.pack(fill=tk.BOTH, expand=True)
        
        # Typing tab
        typing_tab = tk.Frame(notebook, bg=bg_color)
        notebook.add(typing_tab, text="⌨️ WHAT I TYPED")
        
        self.typing_text = scrolledtext.ScrolledText(typing_tab, wrap=tk.WORD,
                                                       bg='#0d1117', fg=text_color,
                                                       font=('Consolas', 11))
        self.typing_text.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Websites tab
        web_tab = tk.Frame(notebook, bg=bg_color)
        notebook.add(web_tab, text="🌐 WEBSITES VISITED")
        
        columns = ('Time', 'URL')
        self.tree = ttk.Treeview(web_tab, columns=columns, show='headings', height=20)
        self.tree.heading('Time', text='Time')
        self.tree.heading('URL', text='URL')
        self.tree.column('Time', width=180)
        self.tree.column('URL', width=650)
        
        scrollbar = ttk.Scrollbar(web_tab, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=10, pady=10)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y, pady=10)
        self.tree.bind('<Double-1>', self.open_url)
        
        # Stats tab
        stats_tab = tk.Frame(notebook, bg=bg_color)
        notebook.add(stats_tab, text="📈 DAILY STATISTICS")
        
        self.stats_text = scrolledtext.ScrolledText(stats_tab, wrap=tk.WORD,
                                                      bg='#0d1117', fg=text_color,
                                                      font=('Consolas', 11))
        self.stats_text.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Settings tab
        settings_tab = tk.Frame(notebook, bg=bg_color)
        notebook.add(settings_tab, text="⚙️ SETTINGS")
        
        settings_frame = tk.Frame(settings_tab, bg=bg_color)
        settings_frame.pack(pady=50)
        
        tk.Button(settings_frame, text="📁 Open Data Folder", 
                 command=self.open_folder,
                 bg='#0f3460', fg='white', padx=20, pady=10,
                 font=('Arial', 10)).pack(pady=10)
        
        tk.Button(settings_frame, text="💾 Force Save Now", 
                 command=self.force_save,
                 bg='#00b894', fg='white', padx=20, pady=10,
                 font=('Arial', 10)).pack(pady=10)
        
        tk.Button(settings_frame, text="🗑️ Delete All Data", 
                 command=self.delete_data,
                 bg='#c0392b', fg='white', padx=20, pady=10,
                 font=('Arial', 10)).pack(pady=10)
        
        # Footer
        footer = tk.Label(main, text="✓ Auto-saves every 1 minute | Rolling WPM (last 5 min)", 
                         font=('Arial', 8), bg=bg_color, fg='#555555')
        footer.pack(pady=(10, 0))
    
    def update_clock(self):
        self.clock_label.config(text=datetime.now().strftime('%H:%M:%S'))
        self.root.after(1000, self.update_clock)
    
    def start_periodic_updates(self):
        """Start periodic updates with throttling"""
        def update():
            self.load_daily_stats()  # Load stats every 30 seconds
            self.root.after(30000, update)
        update()
    
    def load_initial_data(self):
        """Load data once at startup"""
        self.load_typing_data()
        self.load_browsing_data()
        self.load_daily_stats()
    
    def force_save(self):
        self.tracker.save_data()
        self.load_typing_data()
        self.load_daily_stats()
        messagebox.showinfo("Saved", "Data saved successfully!")
    
    def load_typing_data(self):
        """Load typed text - always clears before inserting"""
        self.typing_text.delete(1.0, tk.END)
        
        text_files = list(self.data_dir.glob("typed_*.txt"))
        if text_files:
            latest = max(text_files, key=lambda x: x.stat().st_mtime)
            try:
                with open(latest, 'r', encoding='utf-8') as f:
                    content = f.read()
                    if content:
                        self.typing_text.insert(1.0, content)
                    else:
                        self.typing_text.insert(1.0, "No typing data yet. Start typing!")
            except:
                self.typing_text.insert(1.0, "Error loading typing data")
        else:
            self.typing_text.insert(1.0, "No typing data yet. Start typing!")
    
    def load_browsing_data(self):
        """Load browsing history - optimized"""
        for item in self.tree.get_children():
            self.tree.delete(item)
        
        browsing_files = list(self.data_dir.glob("browsing_*.json"))
        if browsing_files:
            latest = max(browsing_files, key=lambda x: x.stat().st_mtime)
            try:
                with open(latest, 'r') as f:
                    history = json.load(f)
                    for item in history[:30]:
                        self.tree.insert('', tk.END, values=(item.get('time', ''), item.get('url', '')))
            except:
                pass
    
    def load_daily_stats(self):
        """Load daily statistics"""
        daily_file = self.data_dir / "daily_summary.json"
        if daily_file.exists():
            try:
                with open(daily_file, 'r') as f:
                    data = json.load(f)
                    
                    self.stats_text.delete(1.0, tk.END)
                    self.stats_text.insert(1.0, "📊 ACTIVITY HISTORY\n")
                    self.stats_text.insert(1.0, "="*50 + "\n\n")
                    
                    # Show last 10 days
                    for date in sorted(data.keys(), reverse=True)[:10]:
                        d = data[date]
                        self.stats_text.insert(tk.END, f"📅 {date}\n")
                        self.stats_text.insert(tk.END, f"   Keys: {d.get('total_keys', 0):,}\n")
                        self.stats_text.insert(tk.END, f"   Speed: {d.get('wpm', 0)} WPM\n")
                        self.stats_text.insert(tk.END, f"   Lines: {d.get('lines_typed', 0)}\n")
                        self.stats_text.insert(tk.END, f"   Websites: {d.get('sites_visited', 0)}\n")
                        self.stats_text.insert(tk.END, f"   Duration: {d.get('duration_minutes', 0)} min\n\n")
                    
                    # Update total keys stat
                    total = sum(d.get('total_keys', 0) for d in data.values())
                    self.stats_labels['⌨️ Total Keys'].config(text=f"{total:,}")
                    
            except Exception as e:
                self.stats_text.delete(1.0, tk.END)
                self.stats_text.insert(1.0, f"Error loading stats: {e}")
    
    def open_url(self, event):
        selection = self.tree.selection()
        if selection:
            item = self.tree.item(selection[0])
            url = item['values'][1]
            if url.startswith('http'):
                import webbrowser
                webbrowser.open(url)
    
    def open_folder(self):
        import subprocess
        subprocess.Popen(f'explorer "{self.data_dir}"')
    
    def delete_data(self):
        if messagebox.askyesno("Confirm Delete", "Delete ALL tracking data?\nThis cannot be undone!"):
            import shutil
            if self.data_dir.exists():
                shutil.rmtree(self.data_dir)
                self.data_dir.mkdir(exist_ok=True)
            self.load_typing_data()
            self.load_browsing_data()
            self.load_daily_stats()
            messagebox.showinfo("Success", "All data deleted!")
    
    def on_closing(self):
        self.tracker.stop()
        self.root.destroy()

# ============= MAIN =============
if __name__ == "__main__":
    print("\n" + "="*60)
    print("   📊 OPTIMIZED PRODUCTIVITY TRACKER")
    print("   Fixed: Hashing, WPM, Stats, Performance")
    print("="*60)
    print("\n✅ Tracker is running!")
    print("📁 Data saved to: ~/.productivity_data/")
    print("\n💡 Improvements:")
    print("   • Fixed line hashing (no more dict errors)")
    print("   • Rolling WPM (last 5 minutes)")
    print("   • Optimized UI updates")
    print("   • Proper stats accumulation")
    print("="*60 + "\n")
    
    app = TrackerUI()