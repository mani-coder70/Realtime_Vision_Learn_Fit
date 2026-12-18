============================================================================
  Realtime-Vision Learn Fit for Human Resources (Project ID: CSE-2261)
  Multi-Source Smart Link Analyzer — Portable Setup & Presentation Guide
============================================================================

NO ANTIGRAVITY OR CODE EDITOR REQUIRED!
This project runs directly on Windows 10/11 using standard double-click .bat files.


----------------------------------------------------------------------------
1. FIRST-TIME SETUP ON A FRIEND'S WINDOWS LAPTOP
----------------------------------------------------------------------------
Requirement: Python 3.11+ (tested up to Python 3.15.3) installed from:
  https://www.python.org/downloads/
  IMPORTANT: Check "Add Python to PATH" when installing Python.

Step A: Extract the ZIP folder cleanly onto the laptop (e.g. Desktop\Realtime_Vision_Learn_Fit).
Step B: Double-click  install.bat  (or PORTABLE_SETUP.bat)
        - Automatically finds Python 3.10 - 3.15 (even if PATH wasn't checked)
        - Safely removes any old .venv copied from another laptop and creates
          a clean local .venv for THIS computer
        - Installs required Python packages and prepares .env + SQLite database
Step C: Double-click  START_PROJECT.bat  (or run.bat)
        - Opens your browser automatically at http://127.0.0.1:5000


----------------------------------------------------------------------------
2. HOW TO START THE PROJECT
----------------------------------------------------------------------------
- Double-click  START_PROJECT.bat
- Wait a few seconds while it verifies Python, packages, configuration, and
  SQLite database.
- Your default web browser will open automatically to:
    http://127.0.0.1:5000
- KEEP the black terminal window open while using or presenting the website.


----------------------------------------------------------------------------
3. HOW TO STOP THE PROJECT
----------------------------------------------------------------------------
- Click the black terminal window and press  Ctrl + C
  OR simply click the  X  button to close that window.
- Wait 1-2 seconds before closing the browser tab. All saved analyses stay
  safely stored in data\summaries.db.


----------------------------------------------------------------------------
4. OPTIONAL: ADDING YOUR OWN FREE GEMINI API KEY (.env)
----------------------------------------------------------------------------
The website works in FREE "Demonstration Mode" even with NO API key.
To enable "Gemini AI Mode" on your laptop:

1. Get a free-tier Gemini API key from Google AI Studio:
     https://aistudio.google.com/apikey
   (Do NOT turn on paid billing unless you intentionally want a paid plan.)
2. Right-click the file named  .env  -> Open with -> Notepad.
3. Find the line:
     GEMINI_API_KEY=
   Paste your key right after the "=" sign (no spaces, no quotes).
4. Keep the model line as:
     GEMINI_MODEL=gemini-3.5-flash-lite
5. Save the file (Ctrl + S) and close Notepad.
6. Double-click  FIX_PROJECT.bat  to confirm the key works.

SECURITY RULE:
- Never share your .env file, screenshot your key, or paste someone else's
  key into shared source code.
- Our diagnostic tool NEVER writes your API key into logs or reports.


----------------------------------------------------------------------------
5. HOW TO TROUBLESHOOT BEFORE OR DURING PRESENTATION
----------------------------------------------------------------------------
If anything fails, double-click:
  FIX_PROJECT.bat   (same checker as CHECK_AND_FIX.bat)

It will:
- Automatically create a safety backup in backups\ before repairing anything.
- Automatically fix safe local issues (missing .venv, missing packages, missing
  .env template, or outdated model name in .env).
- NEVER delete your database, summary history, or .env API key.
- NEVER reveal your API key in the terminal or in diagnostic_report.txt.
- Explain clearly if something requires manual action (such as no internet,
  invalid API key, exhausted free quota, or temporary Google server overload).

Full check results are always saved to:
  diagnostic_report.txt


----------------------------------------------------------------------------
6. YOUTUBE & PRESENTATION BACKUP TIPS
----------------------------------------------------------------------------
- Auto Mode automatically checks YouTube captions first (Method 1), then falls
  back to Gemini audio/video analysis when captions are disabled (Method 2).
- If a specific YouTube video is private, blocked, or offline, the site shows
  an honest recovery panel (Upload Permitted Video, Paste Transcript, View Video
  Info, or Retry) without inventing fake results.
- Always keep Demonstration Mode ready as an instant offline backup if room
  Wi-Fi drops during your presentation.


----------------------------------------------------------------------------
7. CREATING A CLEAN SHAREABLE COPY FOR ANOTHER LAPTOP
----------------------------------------------------------------------------
To share this project with a friend WITHOUT copying your personal .env API key
or personal database history:
1. Open Command Prompt / PowerShell in this folder.
2. Run:
     PORTABLE_SETUP.bat --export-clean
3. Copy the created folder inside  portable_bundle\Realtime_Vision_Learn_Fit
   to a USB drive or ZIP file.
============================================================================
