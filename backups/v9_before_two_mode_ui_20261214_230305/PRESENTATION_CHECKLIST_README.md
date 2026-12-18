# Friend's Quick Guide: Using `CHECK_AND_FIX.bat` Before Presentation

Project: **Realtime-Vision Learn Fit for Human Resources (`CSE-2261`)**

Run **`CHECK_AND_FIX.bat`** before opening the project on your laptop or right before the live presentation. It safely checks everything, fixes missing local packages/files automatically, creates a backup first, and **never deletes your history or exposes your API key**.

---

## Step 1: Double-Click `CHECK_AND_FIX.bat`

1. Open the `Realtime_Vision_Learn_Fit` folder.
2. Double-click **`CHECK_AND_FIX.bat`**.
3. Wait about **10–20 seconds** while it checks:
   - Python & `.venv` environment
   - Required Python packages (`requirements.txt`)
   - `.env` file and whether `GEMINI_API_KEY` is configured *(key stays hidden)*
   - SQLite database (`data/summaries.db`) and saved history count
   - Internet connection
   - Configured Gemini AI model & live Gemini connection test
   - YouTube metadata & caption check + offline Demonstration Mode

---

## Step 2: Read the Final Result

A report is shown on screen **and saved to `diagnostic_report.txt`**.

- **`ALL CHECKS PASSED`** (or **`[PASS]` / `[FIXED]`**)
  - Everything is ready! Close the window and double-click **`run.bat`** to start the website at `http://127.0.0.1:5000`.
- **`[WARN]` on `GEMINI_API_KEY` or `Internet`**
  - The website **still works** in **Demonstration Mode** (using the built-in HR / Yoga / News sample demos without internet or paid subscriptions).
  - If you want **Gemini AI Mode** on your laptop, open `.env` in Notepad, paste your free Google AI Studio key after `GEMINI_API_KEY=`, save, and double-click `CHECK_AND_FIX.bat` again.
- **`[FAIL]` (Action Required)**
  - Look at the `-> What to do:` line right under the `[FAIL]` item in `diagnostic_report.txt`:
    - **Python not found**: Install Python 3.11+ or 3.15 from `python.org` and check **"Add Python to PATH"**.
    - **Invalid / unauthorized API key**: Re-copy your free-tier key from Google AI Studio into `.env`. *(Do not turn on paid billing unless you want to.)*
    - **Quota exceeded (`429`) or Google busy (`503`/`504`)**: Wait 1–2 minutes and re-run `CHECK_AND_FIX.bat`, or switch the app to **Demonstration Mode** during the demo.
    - **No internet**: Reconnect Wi-Fi and re-run `CHECK_AND_FIX.bat`.

---

## Moving Between Two Windows 11 Laptops

1. Copy the whole `Realtime_Vision_Learn_Fit` folder to the second laptop *(you can skip `.venv` to keep copying fast)*.
2. Double-click **`CHECK_AND_FIX.bat`** — it will automatically set up `.venv`, install missing packages, check SQLite history, and verify everything before you run `run.bat`.

---

## Safety Guarantees

- **Backups**: Any auto-repair saves a timestamped copy inside `backups\auto_repair_...` first.
- **No Data Loss**: Your SQLite database (`data\summaries.db`), summary history, and `.env` key are never deleted or overwritten.
- **Key Privacy**: `GEMINI_API_KEY` is never printed in the terminal or saved in `diagnostic_report.txt` — safe to share `diagnostic_report.txt` when troubleshooting!
