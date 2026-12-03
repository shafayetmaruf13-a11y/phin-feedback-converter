# FeedbackBridge

**Survey exports to PHIN Set 2.** An independent tool by Shafayet Maruf; not made by or affiliated with PHIN (Private Healthcare Information Network).

A small web app that runs on your own computer. You upload the clinic's patient feedback survey export (an Excel `.xlsx` file, "Set 1"). The app converts it into PHIN's patient feedback submission format ("Set 2") and gives you an Excel file to download, together with a list of any problems it found.

The app only runs at `http://127.0.0.1:5000`, so nothing outside this computer can reach it, and it never connects to the internet.

---

## Before your first real submission

The app works without these, but **check each one with PHIN** and enter the answers in **Settings**:

1. The codes for **Q_COMPLETED** (both questionnaires / consultant only / site only) and **ADMINCAT** (private patient category).
2. Whether **COLLECTION** (output column AG), **VERSION**, **DELETED_FLAG** (default `N`) and **TEST_SUBMISSION_FLAG** (default `N`) need values. These are optional: if left empty, the column is blank in the output and downloads are not blocked.
3. Whether **S_Q1** should be blank or `0`. The default is blank. PHIN stopped accepting this question for discharges from 1 April 2020.
4. Whether **C_Q6–C_Q12** and **S_Q9–S_Q12** (questions with nothing defined) should be blank or `0`. The default is blank.
5. The maximum length and allowed characters for **UNIQUE_FEEDBACK_ID**. The default is `SC` plus 16 characters, 18 in total. You can change the prefix and length in Settings.
6. Whether PHIN accepts `.xlsx` directly, or wants CSV.
7. Whether the received date should differ from the completed date. At the moment both are the survey timestamp.

Until the required fields are filled in, the app shows a warning and will not let you download a file.

---

## Install (once)

You need **Python 3.11 or newer**. Check with `python --version`.

Open a terminal in this folder (`phin-feedback-converter`), then:

```bash
python -m venv .venv
```

Activate the environment. On Windows (PowerShell):

```bash
.venv\Scripts\Activate.ps1
```

On macOS or Linux:

```bash
source .venv/bin/activate
```

Then install the two libraries the app needs (Flask and openpyxl):

```bash
pip install -r requirements.txt
```

## Run

```bash
python app.py
```

Open **http://127.0.0.1:5000** in your browser. To stop the app, press `Ctrl+C` in the terminal.

On Windows you can instead double-click **`start_app.bat`** (or a desktop shortcut to it). It starts the app and opens the browser; if the app is already running it just opens the browser. Close the black window to stop the app.

On first run the app creates `config/settings.json` from `config/settings.example.json` and generates a random secret used to build feedback IDs. **Keep `settings.json` safe and don't delete it.** If the secret changes, the same response gets a different ID, and PHIN may then see re-uploads as new responses.

---

## Filling in Settings

Go to **Settings** in the top menu.

- **Set 1 export → default date format.** This is the date format pre-selected on the Convert page. You still choose the format for each file when you upload it (see below).
- **Fixed values.** These are the PHIN identifiers and codes written into every row. Fields marked *required* must be filled in before you can download.
- **Q_COMPLETED codes.** These are the codes for "both questionnaires answered", "consultant only" and "site only".
- **Sites.** Enter each clinic location exactly as patients see it in the survey ("Which Clinic location did you have your procedure?"), with its PHIN site ID. Upper/lower case and extra spaces don't matter. Use the blank row at the bottom to add a site, and tick **Delete** to remove one.
- **Surgeons.** Enter each surgeon's name as it appears in the survey's Surgeon column, with their **7-digit GMC number** (digits only; the app adds the `C`). Titles such as Mr, Mrs, Ms, Miss, Dr and Prof are ignored when matching, so "Mr. Jordan Testwell" matches "Jordan Testwell". The Jordan Testwell entry in the example settings is **not** a real GMC number. Replace it with real data.

Press **Save settings**. Anything invalid, such as a GMC number that isn't 7 digits, is shown in red and nothing is saved until it is fixed.

---

## Converting a file

1. On the **Convert** page, choose the survey export (`.xlsx`).
   Then declare how dates are written in that file's Timestamp column: **DD/MM/YYYY** (day first, UK), **MM/DD/YYYY** (month first, US) or **YYYY-MM-DD** (ISO). A time after the date (including AM/PM) is allowed and dropped. Text dates are read **only** in the format you choose. Any that don't match are listed as errors, never guessed, so 01/07/2026 can't be mistaken for the wrong month. The clinic's survey exports so far write dates **month first**, so choose **MM/DD/YYYY** unless you know otherwise. Press **Convert**.
2. The results page shows how many rows were read, exported and excluded, the range of dates found, a **What to fix** list that groups repeated problems (for example "Surgeon 'Dr X' not in Settings: 54 rows"), and every issue by row.

### Dates that Excel has changed

If a month-first export is opened and saved in Excel set to UK dates, Excel turns every date it *can* read day first into a real date cell, with day and month swapped: 11 July becomes 7 November. Dates it can't read that way, such as 7/13/2026, stay as text. A file whose Timestamp column mixes text and date cells has had this done to it.

- If you choose **MM/DD/YYYY** for such a file, the app swaps those date cells back and tells you how many it fixed.
- If text dates don't match the format you chose but do match another one, the results page says so in red. The dates in that download are probably wrong, so convert again with the suggested format.
- Always check the **Dates in this file** range looks like the period you expected.
- Best of all, download the responses straight from Google Sheets (**File → Download → Microsoft Excel**) and upload that file without opening and re-saving it in Excel.
3. Press **Download** to get `PHIN_feedback_YYYY-MM-DD.xlsx`. The file can be downloaded **once**. It is then deleted from this computer, or after 30 minutes if nobody downloads it. If you need it again, convert the survey file again.

If required settings are empty, the results page says **No Excel file was made** and lists what to fill in. The Settings page shows which settings file the app is using.

If the export is missing a column the app needs, it says which columns are missing and lists the headers it did find.

### Errors and warnings

- **Error**: the row can't be sent to PHIN as it is. Examples: a surgeon or clinic location that isn't in Settings, an answer that isn't one of PHIN's options, or a missing or future date. Rows with errors are **left out** of the submission.
- **Warning**: worth checking, but the row is still included. Example: a response more than 18 months old.

There is a tick box, **Include rows with errors (not recommended)**. If you tick it, rows with errors are included, with the problem cells left blank. Empty responses, rows without a Patient ID and duplicate responses are **never** included.

When the same response appears twice, the first copy is kept with a warning and later copies are excluded with an error.

---

## What's in the download

| Sheet | Contents |
|---|---|
| **PHIN_SUBMISSION** | The data for PHIN: a header row with the 38 PHIN columns in PHIN's order, then one row per valid response. Every cell is stored as text so Excel doesn't change dates or drop leading zeros. |
| **ISSUES** | One line per problem: Set 1 row number, field, severity (Error/Warning), the problem, and the value found. Rows are identified by their row number in your original export only, never by patient details. |
| **SUMMARY** | Rows read, rows exported, rows excluded, error and warning counts, whether error rows were included, the conversion date and time, and the app version. |

## Privacy

- The uploaded file is read in memory and never saved.
- Patient ID, patient initials, free-text feedback, procedure and the management call-back question are **never** copied into the output. Patient ID is only used, together with the secret, to make a one-way `UNIQUE_FEEDBACK_ID` that can't be turned back into the Patient ID.
- Logs contain counts only (e.g. "42 rows read, 3 errors").
- Output files are deleted after download or after 30 minutes.
- Upload limit: 10 MB.
- Other websites can't use the app through your browser. Requests that don't address it as `127.0.0.1` or `localhost`, and form submissions from other websites, are refused.

---

## Sharing with colleagues (standalone .exe)

Colleagues don't need Python. Build a single program file on your own computer:

```bash
build_exe.bat
```

Close the app first; the build stops if it is running. It runs the tests, then makes a ready-to-share folder, `share\FeedbackBridge`, containing `FeedbackBridge.exe` (about 14 MB), `HOW_TO_USE.txt` and a copy of your `config\settings.json`, plus a zip of it, `share\FeedbackBridge.zip`. Send colleagues the zip, privately. Each person extracts it somewhere permanent and double-clicks the `.exe`. On its first run the `.exe` puts a "FeedbackBridge" shortcut on their desktop. It doesn't replace a shortcut that already has that name, and it doesn't recreate the shortcut if they delete it. It opens a black window, which must stay open while the app runs, and opens their browser at http://127.0.0.1:5000. It still runs only on their own computer.

The `.exe` always uses the `config\settings.json` in its own folder. A copy of the `.exe` without that file creates blank settings with a new secret, and won't produce Excel files until the required settings are filled in. That's why the build only offers the complete share folder. The Settings page shows which settings file is in use.

**Everyone must use the same `settings.json`.** The `.exe` keeps its settings in a `config` folder next to itself. The share folder already includes your settings, so colleagues get the same ID secret. Without it, the `.exe` would create its own settings with a new random secret, the same survey response would get a different `UNIQUE_FEEDBACK_ID` depending on who converts it, and PHIN would see duplicates. If you change Settings later, such as adding a site or surgeon, run `build_exe.bat` again, or send colleagues the updated `config\settings.json`. Share it privately, because it contains the ID secret.

Windows may show "Windows protected your PC" the first time, because the program isn't from a software publisher. Click **More info**, then **Run anyway**. Some IT policies block unsigned programs. If yours does, ask IT to allow it.

After changing the code, run `build_exe.bat` again and share the new `.exe`. Colleagues keep their `config` folder.

## Branding

The app name, version, author and organisation are set in `phin/__init__.py`. They appear in the page header and footer, in the console window, in the author field of downloaded Excel files, and in the `.exe` file details (right-click the .exe, then **Properties → Details**). The logo is `static/logo.svg`. `build_exe.bat` draws the matching `.exe` icon with `tools/make_build_assets.py`, so if you change the logo, update the drawing in that script too.

## For developers

Install the test tools and run the tests:

```bash
pip install -r requirements-dev.txt
```

```bash
python -m pytest
```

To write an invented sample export for trying the app by hand, run the command below. It creates `tests/fixtures/sample_set1.xlsx`.

```bash
python tests/fixtures/make_fixtures.py
```

| File | Purpose |
|---|---|
| `app.py` | Flask routes only |
| `phin/codes.py` | All answer → PHIN code tables. Edit here if PHIN changes its options. |
| `phin/headers.py` | Matching the messy Set 1 column headers |
| `phin/convert.py` | Row conversion and validation |
| `phin/excel_io.py` | Reading Set 1 and writing the output workbook |
| `phin/settings.py` | Loading and saving `config/settings.json` |
| `tools/make_build_assets.py` | Draws the `.exe` icon and writes its file details (used by `build_exe.bat`) |

## GitHub: dev and prod

The code lives in a private GitHub repository with two branches:

- `dev`: push fixes here first. The **Tests** workflow runs every test on each push.
- `main` (prod): open a pull request from `dev` to `main` and merge it once the tests pass. The **Release** workflow then tests again, builds the .exe and publishes `FeedbackBridge.zip` as a GitHub Release.

The release never contains `config/settings.json` or the ID secret (`.gitignore` blocks them, along with every `.xlsx`).
Give colleagues your `settings.json` privately; they copy it into the `config` folder of the extracted zip.
To update, they replace only the .exe and keep their `config` folder.

## Browser version (GitHub Pages)

The same conversion code also runs as a web page, with nothing to install:

- Live link (from `main`): https://shafayetmaruf13-a11y.github.io/phin-feedback-converter/
- Test copy (from `dev`): https://shafayetmaruf13-a11y.github.io/phin-feedback-converter/dev/ (made-up files only)

How it works:

- The page runs Python in the browser (Pyodide) and uses `phin/web.py`. Survey files are read in the browser and are **never uploaded**; the page's security policy only allows it to contact this site and the pinned Python runtime on cdn.jsdelivr.net.
- On first use, each person chooses a password of at least 10 characters, then fills in their own **Settings** page (sites, surgeons, PHIN codes). A random ID secret is created for that browser. The settings are stored only in that browser, encrypted with the password (PBKDF2-SHA256, 600,000 rounds, then AES-GCM). They must enter the password every time they open the page.
- Each browser has its own ID secret, so the same response converted by two different people gets two different `UNIQUE_FEEDBACK_ID`s. To share one secret, use **Download settings.json** on the Settings page and have others load it there (privately; the file contains the secret).
- After 5 wrong passwords the page waits 5 minutes. It locks after 30 minutes without use, or when **Lock** is pressed.
- Forgotten password: **Start again** clears that browser's settings; fill them in again or load a backup `settings.json`. Nobody can recover the old password.

Build locally: `python tools/build_web.py build/web`, then serve `build/web` with `python -m http.server`.
The **Pages** workflow rebuilds both links whenever `main` or `dev` changes.
