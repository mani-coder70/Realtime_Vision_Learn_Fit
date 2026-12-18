# Realtime-Vision Learn Fit for Human Resources (`CSE-2261`)

A complete, portable YouTube Video Summarizer web application built with **Python**, **Flask**, **HTML/CSS/JavaScript**, and **SQLite** for HR and Learning & Development (L&D) workflows.

## Key Features

- **Real YouTube Caption Extraction**: Extracts manual or auto-generated transcripts from public YouTube URLs (`youtube.com/watch?v=...`, `youtu.be/...`, Shorts, Live). If captions are disabled or unavailable, the app reports it honestly and never fabricates transcripts.
- **Dual Summarization Modes**:
  - **Demonstration Mode (Default without API key)**: Uses a built-in local extractive NLP engine on real extracted transcripts—plus two offline HR sample training demos—with zero paid subscriptions required.
  - **Optional Gemini AI Mode**: If you add your own `GEMINI_API_KEY` inside `.env`, the app uses Google Gemini (`gemini-2.5-flash` by default) to generate structured summaries. Your API key stays on your laptop and is never sent to the browser or saved in SQLite.
- **Portable SQLite History**: Saves summaries, metadata, and searchable transcripts locally in `data/summaries.db`.
- **One-Click Exports**: Copy summaries to clipboard, download Markdown (`.md`), or download timestamped transcripts (`.txt`).

---

## Quick Start (For Beginners — No Coding Needed)

1. **First-time setup**: Double-click `install.bat`.
   - It creates an isolated `.venv` virtual environment, installs the required Python packages, and creates a `.env` file from `.env.example`.
2. **Start the website**: Double-click `run.bat`.
   - Your default web browser will automatically open `http://127.0.0.1:5000`.
3. **Stop the website**: Close the black terminal window or press `Ctrl + C`.

---

## Optional: Enable Gemini AI Mode

You can use Demonstration Mode without any API key. If you want Gemini AI summaries:

1. Open `.env` in Notepad (in the same folder as `app.py`).
2. Paste your key after `GEMINI_API_KEY=`:
   ```env
   GEMINI_API_KEY=your_actual_key_here
   ```
3. Save `.env`. Never share your `.env` file publicly or upload it to GitHub.

---

## Moving the Project Between Two Windows 11 Laptops

Because all paths in this project are relative:

1. On **Laptop 1**, copy the project folder (`Realtime_Vision_Learn_Fit`) to a USB drive or cloud folder—**skip the `.venv` folder** (virtual environments belong to a single machine) and **skip `.env`** if you do not want to copy your API key.
   - Keep `data/summaries.db` if you want to carry over your saved SQLite summary history!
2. On **Laptop 2** (which has Python 3.11+ or 3.15 installed with *Add Python to PATH* checked):
   - Paste the folder anywhere (e.g., `Desktop\Realtime_Vision_Learn_Fit` or `D:\Projects\Realtime_Vision_Learn_Fit`).
   - Double-click `install.bat` (or `run.bat` directly, which auto-runs `install.bat` if `.venv` is missing).
   - Double-click `run.bat` to launch the website.
