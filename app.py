from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash,
    send_from_directory,
)
import json
import os
from werkzeug.utils import secure_filename
from datetime import datetime, timedelta
from collections import defaultdict
from typing import Any, Dict

app = Flask(__name__)
app.secret_key = "cyberpro2026admin"  # Change this in production

# Security configurations
ADMIN_LICENSE_KEY = "CYBERPRO2026ADMIN"
PRO_LICENSE_KEY = "CYBERPRO2026"
ADMIN_CONFIG = {"password": "admin123"}
MAX_LOGIN_ATTEMPTS = 3
LOCKOUT_DURATION = 30  # seconds

# Track login attempts per IP
# values are typed as Any to avoid Pylance complaints about stored datetimes
login_attempts: Dict[str, Dict[str, Any]] = defaultdict(
    lambda: {"count": 0, "last_attempt": None, "locked_until": None}
)

# Use absolute path for upload folder
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16MB max

# Ensure upload folder exists
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

TOOLS_FILE = "tools.json"


def load_tools():
    if os.path.exists(TOOLS_FILE):
        with open(TOOLS_FILE, "r") as f:
            return json.load(f)
    return []


def save_tools(tools):
    with open(TOOLS_FILE, "w") as f:
        json.dump(tools, f, indent=4)


def get_next_id(tools):
    if tools:
        return max(t["id"] for t in tools) + 1
    return 1


def get_client_ip() -> str:
    """Get client IP address (always returns a string)"""
    forwarded = request.environ.get("HTTP_X_FORWARDED_FOR")
    if isinstance(forwarded, str) and forwarded:
        # split may only be called on string
        return forwarded.split(",")[0]
    # remote_addr may be None; return empty string instead
    return request.remote_addr or ""


def check_login_lockout(ip):
    """Check if IP is locked out and return remaining time"""
    if ip in login_attempts:
        attempt_info = login_attempts[ip]
        locked_until = attempt_info.get("locked_until")
        # only compare when we actually have a datetime
        if isinstance(locked_until, datetime):
            now = datetime.now()
            if now < locked_until:
                remaining = (locked_until - now).total_seconds()
                return True, int(remaining)
            else:
                # Lockout expired, reset
                login_attempts[ip] = {
                    "count": 0,
                    "last_attempt": None,
                    "locked_until": None,
                }
    return False, 0


def record_failed_attempt(ip):
    """Record a failed login attempt"""
    attempt_info = login_attempts[ip]
    count = attempt_info.get("count") or 0
    count += 1
    attempt_info["count"] = count
    attempt_info["last_attempt"] = datetime.now()

    if count >= MAX_LOGIN_ATTEMPTS:
        # store a datetime object when locking
        attempt_info["locked_until"] = datetime.now() + timedelta(
            seconds=LOCKOUT_DURATION
        )


def reset_login_attempts(ip):
    """Reset login attempts for successful login"""
    if ip in login_attempts:
        login_attempts[ip] = {"count": 0, "last_attempt": None, "locked_until": None}


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/offensive")
def offensive():
    tools = [t for t in load_tools() if t["level"] == "offensive"]
    return render_template("offensive.html", tools=tools)


@app.route("/defensive")
def defensive():
    tools = [t for t in load_tools() if t["level"] == "defensive"]
    return render_template("defensive.html", tools=tools)


@app.route("/pro", methods=["GET", "POST"])
def pro():
    message = ""
    unlocked = False
    if request.method == "POST":
        key = request.form.get("licenseKey", "").strip()
        if key == PRO_LICENSE_KEY:
            session["pro_unlocked"] = True
            unlocked = True
        else:
            message = "Invalid license key. Try again."

    # Check if already unlocked in session
    unlocked = unlocked or session.get("pro_unlocked", False)

    tools = [t for t in load_tools() if t["level"] == "pro"] if unlocked else []
    return render_template("pro.html", unlocked=unlocked, message=message, tools=tools)


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    client_ip: str = get_client_ip() or ""

    if request.method == "POST":
        # Check if IP is locked out before processing credentials
        is_locked, remaining_time = check_login_lockout(client_ip)
        if is_locked:
            flash(
                "Too many failed attempts. Please try again later.",
                "error",
            )
            return render_template(
                "admin_login.html", locked=True, remaining_time=remaining_time
            )

        license_key = request.form.get("license_key", "").strip()
        password = request.form.get("password", "").strip()

        # Validate license key and password
        if license_key == ADMIN_LICENSE_KEY and password == ADMIN_CONFIG["password"]:
            reset_login_attempts(client_ip)
            session["admin"] = True
            flash("Login successful!", "success")
            return redirect(url_for("admin_dashboard"))
        else:
            # record the failed attempt and compute remaining
            record_failed_attempt(client_ip)
            # explicitly type the retrieved value so Pylance knows it's a dict
            # use get() to avoid potential subscript warnings
            attempt_info: Dict[str, Any] = login_attempts.get(client_ip, {})
            remaining_attempts = MAX_LOGIN_ATTEMPTS - (attempt_info.get("count") or 0)

            if remaining_attempts <= 0:
                # user just triggered lockout
                _, remaining_time = check_login_lockout(client_ip)
                flash(
                    f"Too many failed attempts. Locked for {remaining_time} seconds.",
                    "error",
                )
                return render_template(
                    "admin_login.html", locked=True, remaining_time=remaining_time
                )
            else:
                flash(
                    f"Invalid license key or password. {remaining_attempts} attempt(s) remaining.",
                    "error",
                )

        # fall through to redraw form with flash
        return render_template("admin_login.html")

    return render_template("admin_login.html")


@app.route("/admin/logout")
def admin_logout():
    session.pop("admin", None)
    return redirect(url_for("home"))


@app.route("/admin/dashboard")
def admin_dashboard():
    if not session.get("admin"):
        return redirect(url_for("admin_login"))
    tools = load_tools()
    return render_template("admin_dashboard.html", tools=tools)


@app.route("/admin/change_password", methods=["POST"])
def change_password():
    if not session.get("admin"):
        return redirect(url_for("admin_login"))

    old_password = request.form.get("old_password", "").strip()
    new_password = request.form.get("new_password", "").strip()
    confirm_password = request.form.get("confirm_password", "").strip()

    # Verify old password
    if old_password != ADMIN_CONFIG["password"]:
        flash("Current password is incorrect.", "error")
        return redirect(url_for("admin_dashboard"))

    # Check if new passwords match
    if new_password != confirm_password:
        flash("New passwords do not match.", "error")
        return redirect(url_for("admin_dashboard"))

    # Check password strength
    if len(new_password) < 6:
        flash("Password must be at least 6 characters long.", "error")
        return redirect(url_for("admin_dashboard"))

    # Update the password
    ADMIN_CONFIG["password"] = new_password

    flash("Password changed successfully!", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/add_tool", methods=["GET", "POST"])
def add_tool():
    if not session.get("admin"):
        return redirect(url_for("admin_login"))
    if request.method == "POST":
        name = request.form.get("name")
        description = request.form.get("description")
        level = request.form.get("level")
        difficulty = request.form.get("difficulty")

        files = []
        images = []

        # Handle file uploads
        for file in request.files.getlist("files"):
            if file and file.filename:
                filename = secure_filename(file.filename)
                file_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
                file.save(file_path)
                files.append(filename)

        for image in request.files.getlist("images"):
            if image and image.filename:
                filename = secure_filename(image.filename)
                image_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
                image.save(image_path)
                images.append(filename)

        tools = load_tools()
        new_tool = {
            "id": get_next_id(tools),
            "name": name,
            "description": description,
            "level": level,
            "difficulty": difficulty,
            "files": files,
            "images": images,
        }
        tools.append(new_tool)
        save_tools(tools)
        flash("Tool added successfully!")
        return redirect(url_for("admin_dashboard"))
    return render_template("add_tool.html")


@app.route("/admin/delete_tool/<int:tool_id>")
def delete_tool(tool_id):
    if not session.get("admin"):
        return redirect(url_for("admin_login"))
    tools = load_tools()
    tools = [t for t in tools if t["id"] != tool_id]
    save_tools(tools)
    flash("Tool deleted!")
    return redirect(url_for("admin_dashboard"))


@app.route("/uploads/<filename>")
def uploaded_file(filename):
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)


if __name__ == "__main__":
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)
