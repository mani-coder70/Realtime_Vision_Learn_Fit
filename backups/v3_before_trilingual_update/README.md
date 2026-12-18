# Realtime-Vision Learn Fit (`CSE-2261`) — Multi-Source AI Link Analyzer

A portable **Multi-Source AI Link Analyzer** built with **Python**, **Flask**, **HTML/CSS/JavaScript**, and **SQLite**.

## Supported Features

1. **YouTube Video Analysis**:
   - Retrieves title, thumbnail, channel, and public description when available.
   - Extracts accessible manual or auto-generated captions/transcripts.
   - If captions are disabled or unavailable, displays a **Recovery Screen** with 4 options:
     - **A. Upload Video**: Analyze a video file you own or have permission to process.
     - **B. Paste Transcript**: Paste spoken transcript text manually (works free in Demonstration Mode).
     - **C. View Video Information**: View available title, channel, thumbnail, and description without faking an analysis.
     - **D. Retry Analysis**: Retry fetching captions or multimodal analysis.
2. **Special Yoga Video Analysis**:
   - Identifies poses and explains how each pose is performed step by step.
   - Separates **Visually Observed Movements** (when video frames are analyzed via Gemini) from **Spoken Instructions & Cues** (from captions/audio).
   - Never invents movements or poses.
3. **News Article & Website Analysis**:
   - Automatically identifies News Articles and shows Headline, Publisher, Publication Date, Detailed Summary, Key Points, and Main Conclusion.
   - Supports other accessible websites while respecting `robots.txt`, paywalls, and logins.

---

## Why Demonstration Mode Shows Instead of Gemini AI

By default, `.env` starts with `GEMINI_API_KEY=` empty so **no paid billing or subscription is required**.
When `GEMINI_API_KEY` is empty, the app runs in **Demonstration Mode (Free Local Engine)** and records results under **Demo**.

### How to Enable Optional Gemini AI Mode (Free Tier Available)
1. Get an API key from **Google AI Studio** (free tier available, no paid subscription required to start).
2. Open `.env` in your project folder with Notepad.
3. Paste your key on the `GEMINI_API_KEY=` line and save:
   ```env
   GEMINI_API_KEY=your_api_key_here
   ```
4. Click **Mode & API Setup → Refresh .env Status** inside the website (or restart `run.bat`). Your key stays on your computer and is never sent to the browser.

---

## Quick Start & Moving Between Two Windows 11 Laptops

1. **Start on your laptop**: Double-click `run.bat`. Your browser will open `http://127.0.0.1:5000`.
2. **Move to your friend's Windows 11 laptop**:
   - Copy the `Realtime_Vision_Learn_Fit` folder (you can skip `.venv` and `.env`, and keep `data/summaries.db` if you want to keep your saved history).
   - On the second laptop (with Python 3.11+ or 3.15 installed with *Add Python to PATH* checked), double-click `install.bat`, then double-click `run.bat`.
