"""FeedbackBridge: Flask routes only. Conversion logic lives in phin/.

Run with:  python app.py   (serves on http://127.0.0.1:5000 only)
"""

import logging
import re
import shutil
import socket
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
import webbrowser
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

from flask import Flask, abort, redirect, render_template, request, send_file, url_for
from werkzeug.exceptions import RequestEntityTooLarge

from phin import APP_AUTHOR, APP_NAME, APP_TAGLINE, APP_VERSION
from phin import settings as settings_store
from phin.convert import DATE_FORMATS, ERROR, convert_rows
from phin.desktop import disable_quick_edit, ensure_shortcut
from phin.excel_io import MissingColumnsError, Set1Error, read_set1, write_set2

# 127.0.0.1 only: this app handles patient data and must never be reachable from the network.
HOST = "127.0.0.1"
PORT = 5000
OUTPUT_MAX_AGE_SECONDS = 30 * 60
ISSUES_SHOWN = 200
BLANK_ROWS = 5  # empty "add" rows shown in each settings table
MAX_BLANK_ROWS = 100
TOKEN_RE = re.compile(r"[0-9a-f]{32}")
LOCAL_HOSTS = {"127.0.0.1", "localhost"}
XLSX_MIMETYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# Logs hold counts only, never patient data.
log = logging.getLogger("phin")


def purge_expired(output_dir, max_age=OUTPUT_MAX_AGE_SECONDS):
    """Delete output folders older than max_age seconds."""
    output_dir = Path(output_dir)
    if not output_dir.is_dir():
        return
    cutoff = time.time() - max_age
    for folder in output_dir.iterdir():
        try:
            if folder.stat().st_mtime < cutoff:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            pass


def create_app(test_config=None):
    app = Flask(__name__, template_folder=str(settings_store.RESOURCE_ROOT / "templates"),
                static_folder=str(settings_store.RESOURCE_ROOT / "static"))
    app.config.update(
        MAX_CONTENT_LENGTH=10 * 1024 * 1024,
        SETTINGS_PATH=settings_store.DEFAULT_PATH,
        OUTPUT_DIR=Path(tempfile.gettempdir()) / "phin-feedback-converter",
        TODAY=None,  # tests pin "today"; otherwise date.today()
    )
    if test_config:
        app.config.update(test_config)

    def output_dir():
        return Path(app.config["OUTPUT_DIR"])

    def load_settings():
        return settings_store.load_settings(app.config["SETTINGS_PATH"])

    purge_expired(output_dir())
    if not app.config.get("TESTING"):
        def purge_loop():
            while True:
                time.sleep(60)
                purge_expired(output_dir())
        threading.Thread(target=purge_loop, name="purge-outputs", daemon=True).start()

    @app.context_processor
    def inject_branding():
        return {"app_name": APP_NAME, "app_version": APP_VERSION,
                "app_author": APP_AUTHOR, "app_tagline": APP_TAGLINE,
                "settings_path": str(app.config["SETTINGS_PATH"])}

    @app.before_request
    def guard_requests():
        # Only this computer's browser, addressing the app by its local name,
        # may use it. The Host check stops DNS-rebinding tricks; the Origin
        # check stops another website's page from submitting forms here
        # (for example changing Settings) while the app is open.
        host = request.host.lower()
        if host.rsplit(":", 1)[0] not in LOCAL_HOSTS:
            abort(400)
        origin = request.headers.get("Origin")
        if request.method == "POST" and origin and origin.lower() != f"http://{host}":
            abort(403)
        purge_expired(output_dir())

    @app.errorhandler(settings_store.SettingsError)
    def broken_settings(exc):
        return render_template("problem.html", title="Settings file can't be read", message=str(exc),
                               show_settings_path=True), 500

    @app.errorhandler(403)
    def forbidden(_):
        return render_template("problem.html", title="Request blocked",
                               message="This request came from another website, so it was blocked. "
                                       "Use the app directly at http://127.0.0.1:5000."), 403

    @app.errorhandler(404)
    def not_found(_):
        if request.path.startswith("/download/"):
            return render_template(
                "problem.html", title="This download is no longer available",
                message="Each converted file can be downloaded once, and is deleted after 30 minutes if it "
                        "isn't downloaded. This one has already been downloaded or has expired. Check your "
                        "Downloads folder, or convert the survey file again to get a new copy."), 404
        return render_template("problem.html", title="Page not found",
                               message="There's no page at this address."), 404

    def upload_page(error=None, found_headers=None, status=200, date_format=None):
        settings = load_settings()
        missing = settings_store.missing_required(settings)
        if date_format not in DATE_FORMATS:
            date_format = settings["set1_date_format"]  # the default saved in Settings
        return render_template("index.html", missing=missing, error=error, found_headers=found_headers,
                               date_formats=DATE_FORMATS, date_format=date_format), status

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(_):
        return upload_page("The file is larger than 10 MB. Please upload a smaller export.", status=413)

    @app.get("/")
    def index():
        return upload_page()

    @app.post("/convert")
    def convert():
        # The date format declared for this file on the upload form; the
        # Settings default applies only when the form doesn't send one.
        date_format = request.form.get("date_format") or load_settings()["set1_date_format"]
        upload = request.files.get("file")

        def fail(message, found_headers=None):
            if upload is not None:
                upload.close()
            return upload_page(message, found_headers=found_headers, status=400, date_format=date_format)

        if date_format not in DATE_FORMATS:
            return fail("Choose the date format used in the file.")
        if upload is None or not upload.filename:
            return fail("Please choose a file to upload.")
        if not upload.filename.lower().endswith(".xlsx"):
            return fail("Only Excel .xlsx files can be converted. Save the export as .xlsx and try again.")

        # Read into memory, then close the upload so any spooled temp file is deleted.
        data = BytesIO(upload.read())
        upload.close()
        try:
            records = read_set1(data)
        except MissingColumnsError as exc:
            return fail(str(exc), found_headers=exc.found)
        except Set1Error as exc:
            return fail(str(exc))
        finally:
            data.close()

        settings = load_settings()
        missing = settings_store.missing_required(settings)
        today = app.config["TODAY"] or date.today()
        result = convert_rows(records, {**settings, "set1_date_format": date_format}, today=today)
        del records

        filename = f"PHIN_feedback_{today.isoformat()}.xlsx"
        token = None
        if not missing:
            token = uuid.uuid4().hex
            folder = output_dir() / token
            folder.mkdir(parents=True)
            now = datetime.now()
            (folder / "clean.xlsx").write_bytes(write_set2(result, include_errors=False, now=now, date_format=date_format).getvalue())
            (folder / "all.xlsx").write_bytes(write_set2(result, include_errors=True, now=now, date_format=date_format).getvalue())
            (folder / "filename.txt").write_text(filename, encoding="utf-8")

        exported = len(result.exported_rows())
        log.info("Converted: %d rows read, %d exported, %d errors, %d warnings",
                 result.rows_read, exported, result.error_count, result.warning_count)
        includable = len(result.exported_rows(include_errors=True)) - exported
        return render_template(
            "results.html",
            rows_read=result.rows_read,
            exported=exported,
            excluded=result.rows_read - exported,
            errors=result.error_count,
            warnings=result.warning_count,
            issues=result.issues[:ISSUES_SHOWN],
            more_issues=max(0, len(result.issues) - ISSUES_SHOWN),
            issue_groups=result.issue_groups(),
            notices=result.notices,
            first_date=result.first_date,
            last_date=result.last_date,
            error_label=ERROR,
            includable=includable,
            token=token,
            filename=filename,
            missing=missing,
            date_format=date_format,
        )

    @app.get("/download/<token>")
    def download(token):
        if not TOKEN_RE.fullmatch(token):
            abort(404)
        folder = output_dir() / token
        path = folder / ("all.xlsx" if request.args.get("include_errors") else "clean.xlsx")
        if not path.is_file():
            abort(404)
        payload = BytesIO(path.read_bytes())
        filename = (folder / "filename.txt").read_text(encoding="utf-8").strip()
        shutil.rmtree(folder, ignore_errors=True)
        return send_file(payload, mimetype=XLSX_MIMETYPE, as_attachment=True, download_name=filename)

    def settings_form(s, sites, surgeons, blank_rows=BLANK_ROWS, saved=False, errors=(), notice=None):
        return render_template(
            "settings.html", s=s, sites=sites, surgeons=surgeons, blank_rows=blank_rows,
            fixed_fields=settings_store.FIXED_FIELDS, q_fields=settings_store.Q_COMPLETED_FIELDS,
            saved=saved, errors=list(errors), notice=notice, date_formats=DATE_FORMATS,
        )

    @app.route("/settings", methods=["GET", "POST"])
    def settings_page():
        current = load_settings()
        if request.method == "GET":
            return settings_form(current, list(current["sites"].items()), list(current["surgeons"].items()),
                                 saved=request.args.get("saved") == "1")
        new, sites, surgeons, errors = settings_store.apply_form(request.form, current)
        if request.form.get("action") == "more_rows":
            # Redisplay what was typed with extra blank rows; nothing is saved yet.
            blank_rows = min(request.form.get("blank_rows", type=int, default=BLANK_ROWS) + BLANK_ROWS, MAX_BLANK_ROWS)
            return settings_form(new, sites, surgeons, blank_rows=blank_rows,
                                 notice="More blank rows added. Your changes are not saved until you press Save settings.")
        if errors:
            return settings_form(new, sites, surgeons, errors=errors), 400
        settings_store.save_settings(new, app.config["SETTINGS_PATH"])
        log.info("Settings saved: %d sites, %d surgeons", len(new["sites"]), len(new["surgeons"]))
        return redirect(url_for("settings_page", saved=1))

    return app


def port_status():
    """'free', 'this app' (already running) or 'other' (another program has the port)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        if probe.connect_ex((HOST, PORT)) != 0:
            return "free"
    try:
        with urllib.request.urlopen(f"http://{HOST}:{PORT}/", timeout=3) as response:
            page = response.read(200_000).decode("utf-8", "replace")
    except (OSError, ValueError):
        return "other"
    return "this app" if APP_NAME in page else "other"


def open_browser_when_ready(url, timeout=120):
    """Open the browser once the app is actually accepting connections.

    A fixed delay isn't enough: on a slow start (just after logging in,
    antivirus scanning) the browser would arrive first and show "can't be
    reached".
    """
    def wait_then_open():
        deadline = time.time() + timeout
        while time.time() < deadline:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                probe.settimeout(0.5)
                if probe.connect_ex((HOST, PORT)) == 0:
                    webbrowser.open(url)
                    return
            time.sleep(0.25)
    threading.Thread(target=wait_then_open, name="open-browser", daemon=True).start()


def pause_if_frozen():
    """Keep the .exe's window open so its message can be read."""
    if getattr(sys, "frozen", False):
        try:
            input("Press Enter to close this window.")
        except (EOFError, OSError):
            pass


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    url = f"http://{HOST}:{PORT}"
    # The packaged .exe and start_app.bat (--open-browser) open the browser;
    # plain "python app.py" doesn't.
    open_browser = getattr(sys, "frozen", False) or "--open-browser" in sys.argv[1:]
    status = port_status()
    if status == "this app":
        print(f"{APP_NAME} is already running at {url}")
        if open_browser:
            webbrowser.open(url)
        return
    if status == "other":
        print(f"\n  {APP_NAME} can't start: another program is already using port {PORT} on this computer.")
        print("  Close that program (or restart the computer) and try again.\n")
        pause_if_frozen()
        return
    disable_quick_edit()  # clicking in the window must not pause the app
    if getattr(sys, "frozen", False):  # only the .exe makes its own desktop shortcut
        marker = settings_store.DATA_ROOT / "config" / "shortcut_created.txt"
        if ensure_shortcut(Path(sys.executable).resolve(), marker):
            print("  A shortcut to this app is now on your desktop.")
    app = create_app()
    print(f"\n  {APP_NAME} {APP_VERSION}: {APP_TAGLINE}")
    print(f"  Built by {APP_AUTHOR}\n")
    print(f"  Running at {url}")
    print("  Keep this window open while you use it. Close it to stop the app.")
    print(f"  Settings file: {settings_store.DEFAULT_PATH}\n")
    if open_browser:
        open_browser_when_ready(url)
    try:
        app.run(host=HOST, port=PORT, debug=False)
    except OSError as exc:
        print(f"\n  {APP_NAME} stopped because of a problem: {exc}\n")
        pause_if_frozen()


if __name__ == "__main__":
    main()
