# Realtime-Vision Learn Fit for Human Resources (`CSE-2261`)

A portable **Multi-Source AI Link Analyzer** built with **Python**, **Flask**, **HTML/CSS/JavaScript**, and **SQLite** with support for **English**, **Hindi**, and **Telugu** output.

## Key Capabilities

### 1. Automatic Two-Method YouTube Analysis
- **Method 1 — YouTube WITH Captions**: Automatically detects available captions (English, Hindi, Telugu, or other languages), extracts timestamps, summarizes the spoken content, and translates into your chosen output language.
- **Method 2 — YouTube WITHOUT Captions**: When captions are disabled/unavailable and `GEMINI_API_KEY` is configured, automatically attempts multimodal video & audio analysis (separating visible activities/demonstrations from spoken audio).
- **Honest Fallback Recovery**: If neither Method 1 nor Method 2 can access the video content, the app explains the exact limitation and lets you **Upload a Permitted Video**, **Paste Transcript**, **View Video Information (Metadata Only)**, or **Retry**.

### 2. Three Supported Output Languages
- **English** (default)
- **Hindi (हिन्दी)**
- **Telugu (తెలుగు)**
Timestamps (`[MM:SS]`) remain unchanged when translating summaries, key points, explanations, conclusions, and yoga steps.

### 3. Special Yoga Video Analysis
- Explains poses and step-by-step instructions grounded strictly in the video.
- Separates **Visually Observed Movements** from **Spoken Instructions & Cues** and never invents poses.

### 4. News Articles & Accessible Websites
- Automatically identifies News Articles and shows Headline, Publisher, Publication Date, Article Content, Detailed Summary, Key Points, and Conclusion (translated to English, Hindi, or Telugu).
- Respects `robots.txt`, paywalls, and login restrictions on general websites.

---

## Quick Start & Optional Gemini Setup

1. **Start the app**: Double-click `run.bat` (opens `http://127.0.0.1:5000`).
2. **Free Mode (No API Key)**: Demonstration Mode runs locally with zero paid subscription.
3. **Optional Gemini AI Mode**: Open `.env` in Notepad, add your Google AI Studio key after `GEMINI_API_KEY=`, save, and click **Mode & API Setup → Refresh .env Status** on the site.
4. **Move to another Windows 11 laptop**: Copy the project folder (skipping `.venv` and optionally `.env`, keeping `data/summaries.db` if you want your history), then run `install.bat` and `run.bat`.
5. **Before a Presentation (One-Click Check & Repair)**: Double-click **`CHECK_AND_FIX.bat`** to verify Python, packages, `.env`, Gemini API, YouTube access, and SQLite health, and generate `diagnostic_report.txt` cleanly. See [PRESENTATION_CHECKLIST_README.md](PRESENTATION_CHECKLIST_README.md) for a beginner-friendly guide.
