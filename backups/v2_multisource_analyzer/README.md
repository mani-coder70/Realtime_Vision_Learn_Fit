# Realtime-Vision Learn Fit (`CSE-2261`) — Multi-Source AI Link Analyzer

A portable **Multi-Source AI Link Analyzer** built with **Python**, **Flask**, **HTML/CSS/JavaScript**, and **SQLite**.

## Supported Link Types

1. **YouTube Video Analysis**:
   - Shows video title, thumbnail, and channel information when available.
   - Extracts accessible manual or auto-generated captions/transcripts.
   - Generates a detailed summary, important points, timestamps, and a plain-English explanation.
2. **Special Yoga Video Analysis**:
   - Automatically detects yoga instruction videos.
   - Lists only the yoga poses actually demonstrated/mentioned in the video, how each pose is performed, step-by-step instructions, and the instructor's timestamped cues.
   - Uses Gemini multimodal video-frame + transcript analysis when a Gemini API key is configured and supported; in free Demonstration Mode, honestly notes that poses come strictly from the spoken captions.
3. **News Article Analysis**:
   - Automatically identifies news article URLs.
   - Extracts headline, publisher, publication date (when available), and accessible article text.
   - Produces a detailed summary, key points, and main conclusion.
4. **Other Accessible Website Links**:
   - Reads accessible public web pages while respecting `robots.txt`, paywalls, logins, and anti-bot protections.
   - Clearly explains when a link is unsupported or inaccessible without inventing content.

---

## Quick Start (For Beginners — No Coding Needed)

1. **First-time setup**: Double-click `install.bat`.
   - Creates `.venv`, installs required Python packages, and creates `.env` from `.env.example`.
2. **Start the website**: Double-click `run.bat`.
   - Opens `http://127.0.0.1:5000` in your default browser automatically.
3. **Try without an API key**:
   - Paste any captioned YouTube video, Yoga video, News article, or accessible webpage link and click **Analyze Link**, **or** click one of the **Offline Sample Demos** (HR Video, Yoga, or News).
4. **Stop the website**: Close the black terminal window or press `Ctrl + C`.

---

## Optional: Enable Gemini AI Mode

You do **not** need a paid subscription. Demonstration Mode works completely offline/locally with zero API key.

If you have a Gemini API key and want AI-enhanced summaries:
1. Open `.env` in Notepad (in the same folder as `app.py`).
2. Add your key after `GEMINI_API_KEY=`.
3. Save `.env` and restart `run.bat`. Never share `.env` or upload it publicly.

---

## Moving Between Two Windows 11 Laptops

1. Copy the `Realtime_Vision_Learn_Fit` folder to your friend's Windows 11 laptop (you can skip `.venv`, and skip `.env` if you don't want to copy your key).
   - Keep `data/summaries.db` if you want to transfer your saved SQLite history.
2. On the second laptop (with Python 3.11+ or 3.15 installed and *Add Python to PATH* checked):
   - Double-click `install.bat` once (or double-click `run.bat`, which runs `install.bat` automatically if `.venv` is missing).
   - Double-click `run.bat` to open the website.
