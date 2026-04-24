# 📊 Productivity Tracker - Professional Activity Logger

## Features
- ✅ **Real-time Keyboard Tracking** - Records every keystroke with timestamps
- ✅ **Rolling WPM Calculation** - Typing speed from last 5 minutes
- ✅ **Browser History** - Tracks websites visited (Chrome/Edge)
- ✅ **Daily Statistics** - Comprehensive daily activity reports
- ✅ **Modern Dark Theme UI** - Easy on the eyes with tkinter
- ✅ **Auto-save Every Minute** - Never lose your data
- ✅ **Hash-based Deduplication** - No duplicate entries
- ✅ **Optimized Performance** - Throttled UI updates

## Technical Stack
- Python 3.8+
- pynput (keyboard tracking)
- sqlite3 (browser history)
- tkinter (GUI)
- Threading (background tracking)

## Data Storage
- Local storage only: `~/.productivity_data/`
- JSON and TXT export formats
- Daily aggregated statistics

## Quick Start
```bash
pip install -r requirements.txt
python productivity_tracker.py