import customtkinter as ctk
import json
import sys
import threading
import smtplib
import schedule
import time
import re
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from tkinter import messagebox
from pathlib import Path
import logging
try:
    import requests as _requests
    _REQUESTS_OK = True
except ImportError:
    _REQUESTS_OK = False

# Detect if launched via Windows startup (pass --startup flag in registry)
_STARTUP_LAUNCH = "--startup" in sys.argv

try:
    import pystray
    from PIL import Image, ImageDraw
    _TRAY_OK = True
except ImportError:
    _TRAY_OK = False


# ── Paths & Logging ────────────────────────────────────────────────────────────
log_dir = Path.home() / ".class_notifier"
log_dir.mkdir(exist_ok=True)
logging.basicConfig(
    filename=log_dir / "notifier.log",
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

CONFIG_FILE  = log_dir / "config.json"
CLASSES_FILE = log_dir / "classes.json"

DEFAULT_CONFIG = {
    "smtp_email": "", "smtp_password": "",
    "recipient_email": "", "smtp_server": "smtp.gmail.com", "smtp_port": 587,
    "telegram_bot_token": "", "telegram_chat_id": "", "telegram_enabled": False
}
DEFAULT_CLASSES = [
    {"name": "Data Analytics", "batch": "Batch 03", "time": "21:30", "days": ["Monday", "Wednesday"]},
    {"name": "NLP",            "batch": "Batch 09", "time": "21:30", "days": ["Monday", "Wednesday"]},
]

DAYS_ALL = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# Class color themes — each class gets its own accent pair
CLASS_THEMES = [
    ("#4F8EF7", "#1A2540"),  # blue
    ("#A855F7", "#251A40"),  # purple
    ("#22C55E", "#142A1E"),  # green
    ("#F59E0B", "#2A2110"),  # amber
    ("#EF4444", "#2A1414"),  # red
    ("#06B6D4", "#0E2430"),  # cyan
]

# ── JSON Helpers ───────────────────────────────────────────────────────────────
def load_json(path, default):
    if Path(path).exists():
        try:
            with open(path) as f:
                return json.load(f)
        except Exception:
            pass
    return default.copy() if isinstance(default, dict) else list(default)

def save_json(path, data):
    with open(path, "w") as f:
        json.dump(data, f, indent=2)

# ── Next Class Day Helper ──────────────────────────────────────────────────────
def get_next_class_day(days):
    """
    Given a list of scheduled day names (e.g. ['Monday','Wednesday']),
    returns a tuple:
      (day_name, is_today)
    where day_name is the name of the next occurrence and is_today is True
    if that day is today.
    Days are evaluated starting from today.
    """
    if not days:
        return ("Unknown", False)
    today_idx = datetime.now().weekday()          # Monday=0 … Sunday=6
    day_map   = {d: i for i, d in enumerate(
        ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"])}
    # Map each scheduled day to how many days away it is (0 = today)
    candidates = []
    for d in days:
        idx = day_map.get(d)
        if idx is None:
            continue
        delta = (idx - today_idx) % 7
        candidates.append((delta, d))
    if not candidates:
        return (days[0], False)
    candidates.sort()
    delta, name = candidates[0]
    return (name, delta == 0)


# ── HTML Email Builder ─────────────────────────────────────────────────────────
def build_html_email(class_name, batch, class_time, days, reminder_type):
    """
    Builds a rich, professional HTML email.
    `days`  — full list of scheduled day names for this class.
    `reminder_type` — 'morning' | 'soon' | 'now'
    """

    # Convert 24h → 12h
    try:
        h, m = map(int, class_time.split(":"))
        suffix = "AM" if h < 12 else "PM"
        h12    = h % 12 or 12
        display_time = f"{h12}:{m:02d} {suffix}"
    except Exception:
        display_time = class_time

    # Pre-class alert time string
    try:
        pre_h = h
        pre_m = m - 15
        if pre_m < 0:
            pre_m += 60
            pre_h -= 1
        pre_sfx = "AM" if pre_h < 12 else "PM"
        pre_h12 = pre_h % 12 or 12
        pre_time = f"{pre_h12}:{pre_m:02d} {pre_sfx}"
    except Exception:
        pre_time = f"{display_time} - 15 min"

    # Work out next class day label
    next_day, is_today = get_next_class_day(days)
    if is_today:
        day_label      = f"Today — {next_day}"
        day_sub_label  = f"today ({next_day})"
    else:
        day_label      = next_day
        day_sub_label  = f"on {next_day}"

    # Recurring days string  e.g. "Monday & Wednesday"
    recurring = " & ".join(days) if days else "—"

    # Per-type copy
    if reminder_type == "morning":
        badge_text  = "📅 Today's Class"
        badge_color = "#4F8EF7"
        headline    = f"Class Reminder — {next_day}"
        subheadline = (
            f"Your <strong style='color:#E8EAF0;'>{class_name}</strong> class "
            f"({batch}) is scheduled {day_sub_label} at "
            f"<strong style='color:#E8EAF0;'>{display_time}</strong>. "
            f"Get ready — you'll receive another alert 15 minutes before it starts."
        )
        status_icon  = "📋"
        status_label = "Scheduled"
        subject_line = f"📅 Class Today — {class_name} ({batch}) at {display_time}"
    elif reminder_type == "soon":
        badge_text  = "⏰ Starting in 15 Min"
        badge_color = "#F59E0B"
        headline    = f"{class_name} Starts in 15 Minutes!"
        subheadline = (
            f"Your <strong style='color:#E8EAF0;'>{class_name}</strong> class "
            f"({batch}) begins at <strong style='color:#E8EAF0;'>{display_time}</strong> "
            f"{day_sub_label}. Open your materials and join the session now."
        )
        status_icon  = "⚡"
        status_label = "15 Min Left"
        subject_line = f"⏰ Starting Soon — {class_name} ({batch}) at {display_time}"
    else:  # now
        badge_text  = "🔴 Live Now"
        badge_color = "#EF4444"
        headline    = f"{class_name} Is Starting Now!"
        subheadline = (
            f"Your <strong style='color:#E8EAF0;'>{class_name}</strong> class "
            f"({batch}) has started at <strong style='color:#E8EAF0;'>{display_time}</strong> "
            f"{day_sub_label}. Join immediately so you don't miss anything."
        )
        status_icon  = "🔴"
        status_label = "Live Now"
        subject_line = f"🔴 Class Starting Now — {class_name} ({batch})"

    # Timeline row helpers
    def tl_color(target):
        colors = {"morning": "#4F8EF7", "soon": "#F59E0B", "now": "#EF4444"}
        return colors[target] if reminder_type == target else "#374151"

    def tl_prefix(target):
        order = ["morning", "soon", "now"]
        cur   = order.index(reminder_type)
        tgt   = order.index(target)
        if tgt < cur:   return "✓ "
        if tgt == cur:  return "▶ "
        return "○ "

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Class Notification</title>
</head>
<body style="margin:0;padding:0;background-color:#0D0F14;font-family:'Segoe UI',Arial,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background-color:#0D0F14;padding:40px 0;">
    <tr>
      <td align="center">
        <table width="580" cellpadding="0" cellspacing="0" style="max-width:580px;width:100%;">

          <!-- HEADER -->
          <tr>
            <td style="background:linear-gradient(135deg,#1a1f35 0%,#0f1320 100%);
                        border-radius:16px 16px 0 0;
                        padding:32px 36px 24px;
                        border-bottom:1px solid #252A3A;">
              <table width="100%" cellpadding="0" cellspacing="0">
                <tr>
                  <td>
                    <span style="font-size:28px;">📬</span>
                    <span style="font-size:18px;font-weight:700;color:#E8EAF0;
                                 vertical-align:middle;margin-left:10px;">
                      Class Notifier Pro
                    </span>
                  </td>
                  <td align="right">
                    <span style="background-color:{badge_color};
                                 color:#ffffff;font-size:11px;font-weight:700;
                                 padding:5px 12px;border-radius:20px;
                                 letter-spacing:0.5px;">
                      {badge_text}
                    </span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- HERO SECTION -->
          <tr>
            <td style="background:#13161E;padding:36px 36px 20px;">
              <p style="margin:0 0 6px 0;font-size:13px;color:#6B7280;
                        text-transform:uppercase;letter-spacing:1.5px;font-weight:600;">
                Class Notification
              </p>
              <h1 style="margin:0 0 14px 0;font-size:26px;font-weight:800;
                          color:#E8EAF0;line-height:1.3;">
                {headline}
              </h1>
              <p style="margin:0;font-size:15px;color:#9CA3AF;line-height:1.7;">
                {subheadline}
              </p>
            </td>
          </tr>

          <!-- CLASS DETAIL CARD -->
          <tr>
            <td style="background:#13161E;padding:0 36px 32px;">
              <table width="100%" cellpadding="0" cellspacing="0"
                     style="background:#181C27;border-radius:12px;
                             border:1px solid #252A3A;overflow:hidden;">
                <!-- Accent top bar -->
                <tr>
                  <td colspan="2"
                      style="height:4px;background:linear-gradient(90deg,#4F8EF7,#7C5CFC);
                             border-radius:12px 12px 0 0;"></td>
                </tr>
                <tr>
                  <td style="padding:24px 24px 20px;">

                    <!-- Class name + batch row -->
                    <table width="100%" cellpadding="0" cellspacing="0">
                      <tr>
                        <td>
                          <p style="margin:0 0 4px 0;font-size:11px;color:#6B7280;
                                    text-transform:uppercase;letter-spacing:1px;font-weight:600;">
                            Class
                          </p>
                          <p style="margin:0;font-size:22px;font-weight:800;color:#E8EAF0;">
                            {class_name}
                          </p>
                        </td>
                        <td align="right" style="vertical-align:top;">
                          <span style="background:#1E2435;color:#4F8EF7;
                                       font-size:12px;font-weight:700;
                                       padding:6px 14px;border-radius:20px;
                                       border:1px solid #252A3A;">
                            {batch}
                          </span>
                        </td>
                      </tr>
                    </table>

                    <div style="height:1px;background:#252A3A;margin:18px 0;"></div>

                    <!-- Info grid: Time | Next Class Day | Status -->
                    <table width="100%" cellpadding="0" cellspacing="0">
                      <tr>
                        <!-- Time -->
                        <td width="32%" style="text-align:center;padding:14px 8px;
                                               background:#0D0F14;border-radius:10px;">
                          <p style="margin:0 0 4px 0;font-size:22px;">🕐</p>
                          <p style="margin:0 0 2px 0;font-size:11px;color:#6B7280;
                                    text-transform:uppercase;letter-spacing:0.8px;">Time</p>
                          <p style="margin:0;font-size:16px;font-weight:700;color:#E8EAF0;">
                            {display_time}
                          </p>
                        </td>
                        <td width="2%"></td>
                        <!-- Next Class Day -->
                        <td width="32%" style="text-align:center;padding:14px 8px;
                                               background:#0D0F14;border-radius:10px;">
                          <p style="margin:0 0 4px 0;font-size:22px;">📆</p>
                          <p style="margin:0 0 2px 0;font-size:11px;color:#6B7280;
                                    text-transform:uppercase;letter-spacing:0.8px;">Next Class</p>
                          <p style="margin:0;font-size:{"13" if len(day_label)>9 else "15"}px;
                                    font-weight:700;color:#E8EAF0;">
                            {day_label}
                          </p>
                        </td>
                        <td width="2%"></td>
                        <!-- Status -->
                        <td width="32%" style="text-align:center;padding:14px 8px;
                                               background:#0D0F14;border-radius:10px;">
                          <p style="margin:0 0 4px 0;font-size:22px;">{status_icon}</p>
                          <p style="margin:0 0 2px 0;font-size:11px;color:#6B7280;
                                    text-transform:uppercase;letter-spacing:0.8px;">Status</p>
                          <p style="margin:0;font-size:13px;font-weight:700;color:{badge_color};">
                            {status_label}
                          </p>
                        </td>
                      </tr>
                    </table>

                    <div style="height:1px;background:#252A3A;margin:18px 0;"></div>

                    <!-- Recurring schedule line -->
                    <p style="margin:0;font-size:12px;color:#6B7280;">
                      🔁 &nbsp;Recurring every &nbsp;
                      <strong style="color:#9CA3AF;">{recurring}</strong>
                    </p>

                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- NOTIFICATION TIMELINE -->
          <tr>
            <td style="background:#13161E;padding:0 36px 32px;">
              <p style="margin:0 0 14px 0;font-size:12px;color:#6B7280;
                        text-transform:uppercase;letter-spacing:1px;font-weight:600;">
                Notification Timeline for {next_day}
              </p>
              <table width="100%" cellpadding="0" cellspacing="0">
                <tr>
                  <td style="padding:11px 16px;background:#181C27;
                             border-radius:8px 8px 0 0;border-bottom:1px solid #252A3A;">
                    <span style="color:{tl_color('morning')};font-size:13px;font-weight:600;">
                      {tl_prefix('morning')}10:00 AM — Morning reminder sent
                    </span>
                  </td>
                </tr>
                <tr>
                  <td style="padding:11px 16px;background:#181C27;border-bottom:1px solid #252A3A;">
                    <span style="color:{tl_color('soon')};font-size:13px;font-weight:600;">
                      {tl_prefix('soon')}{pre_time} — Pre-class alert (15 min before)
                    </span>
                  </td>
                </tr>
                <tr>
                  <td style="padding:11px 16px;background:#181C27;border-radius:0 0 8px 8px;">
                    <span style="color:{tl_color('now')};font-size:13px;font-weight:600;">
                      {tl_prefix('now')}{display_time} — Class starts
                    </span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- FOOTER -->
          <tr>
            <td style="background:#0D0F14;border-top:1px solid #252A3A;
                        border-radius:0 0 16px 16px;
                        padding:20px 36px;text-align:center;">
              <p style="margin:0;font-size:12px;color:#4B5563;line-height:1.6;">
                This is an automated notification from
                <strong style="color:#6B7280;">Class Notifier Pro</strong><br>
                Running locally on your machine &nbsp;•&nbsp; Sent via Gmail SMTP
              </p>
            </td>
          </tr>

        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""
    return html, subject_line


# ── Email Sender ───────────────────────────────────────────────────────────────
def send_email(config, class_name, batch, class_time, days, reminder_type):
    """
    `days` is now the full list of scheduled day names so the email can
    compute the correct next-class-day label.
    """
    try:
        # Plain-text time display
        try:
            h, m   = map(int, class_time.split(":"))
            suffix  = "AM" if h < 12 else "PM"
            h12     = h % 12 or 12
            disp    = f"{h12}:{m:02d} {suffix}"
        except Exception:
            disp = class_time

        next_day, is_today = get_next_class_day(days)
        day_str = f"today ({next_day})" if is_today else f"on {next_day}"
        plain = (
            f"Class Notification — {class_name} ({batch})\n\n"
            f"Your {class_name} class is {day_str} at {disp}.\n"
            f"Recurring schedule: {', '.join(days)}."
        )

        html, subject = build_html_email(class_name, batch, class_time, days, reminder_type)

        msg = MIMEMultipart("alternative")
        msg["From"]    = f"Class Notifier Pro <{config['smtp_email']}>"
        msg["To"]      = config["recipient_email"]
        msg["Subject"] = subject

        msg.attach(MIMEText(plain, "plain"))
        msg.attach(MIMEText(html,  "html"))

        with smtplib.SMTP(config["smtp_server"], config["smtp_port"]) as server:
            server.starttls()
            server.login(config["smtp_email"], config["smtp_password"])
            server.sendmail(config["smtp_email"], config["recipient_email"], msg.as_string())

        logging.info(f"Email sent: {class_name} {batch} [{reminder_type}] next={next_day}")
        return True
    except Exception as e:
        logging.error(f"Email error: {e}")
        return False

# ── Telegram Sender ────────────────────────────────────────────────────────────
def send_telegram(config, class_name, batch, class_time, days, reminder_type):
    """Send a Telegram notification via Bot API (no extra library needed)."""
    token   = config.get("telegram_bot_token", "").strip()
    chat_id = config.get("telegram_chat_id",   "").strip()
    if not token or not chat_id:
        logging.warning("Telegram: token or chat_id not configured.")
        return False
    if not _REQUESTS_OK:
        logging.error("Telegram: 'requests' library not installed.")
        return False

    # Build display time
    try:
        h, m    = map(int, class_time.split(":"))
        suffix  = "AM" if h < 12 else "PM"
        h12     = h % 12 or 12
        disp    = f"{h12}:{m:02d} {suffix}"
    except Exception:
        disp = class_time

    next_day, is_today = get_next_class_day(days)
    day_str = f"today ({next_day})" if is_today else f"on {next_day}"

    icons   = {"morning": "📅", "soon": "⏰", "now": "🔴"}
    headers = {
        "morning": f"Class Reminder — {next_day}",
        "soon":    f"{class_name} starts in 15 minutes!",
        "now":     f"{class_name} is starting NOW!",
    }
    icon = icons.get(reminder_type, "📬")
    hdr  = headers.get(reminder_type, "Class Notification")

    text = (
        f"{icon} *{hdr}*\n\n"
        f"📚 *{class_name}* — {batch}\n"
        f"🕐 {disp}  |  {day_str}\n"
        f"🔁 Recurring: {', '.join(days)}"
    )

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        r = _requests.post(url, json={"chat_id": chat_id, "text": text,
                                       "parse_mode": "Markdown"}, timeout=10)
        if r.status_code == 200:
            logging.info(f"Telegram sent: {class_name} {batch} [{reminder_type}]")
            return True
        else:
            logging.error(f"Telegram error {r.status_code}: {r.text[:200]}")
            return False
    except Exception as e:
        logging.error(f"Telegram exception: {e}")
        return False

# ── Scheduler ──────────────────────────────────────────────────────────────────
def schedule_notifications(config, classes):
    schedule.clear()
    for cls in classes:
        name, batch, t, days = cls["name"], cls["batch"], cls["time"], cls["days"]
        try:
            h, m = map(int, t.split(":"))
        except ValueError:
            continue
        class_dt  = datetime.now().replace(hour=h, minute=m, second=0, microsecond=0)
        early_str = (class_dt - timedelta(minutes=15)).strftime("%H:%M")

        for day in days:
            def make_fn(n, b, ti, ds, d, rtype):
                def fn():
                    if datetime.now().strftime("%A") == d:
                        send_email(config, n, b, ti, ds, rtype)
                        if config.get("telegram_enabled"):
                            send_telegram(config, n, b, ti, ds, rtype)
                return fn
            schedule.every().day.at("10:00").do(make_fn(name, batch, t, days, day, "morning"))
            schedule.every().day.at(early_str).do(make_fn(name, batch, t, days, day, "soon"))
            schedule.every().day.at(t).do(make_fn(name, batch, t, days, day, "now"))

    logging.info(f"Scheduled {len(schedule.jobs)} jobs.")

def run_scheduler(config_ref, classes_ref, stop_event):
    while not stop_event.is_set():
        schedule_notifications(config_ref[0], classes_ref[0])
        for _ in range(60):
            if stop_event.is_set():
                break
            schedule.run_pending()
            time.sleep(1)

# ── Windows Startup ────────────────────────────────────────────────────────────
def register_startup_windows():
    import winreg
    script = Path(sys.executable).parent / "pythonw.exe"
    app    = Path(__file__).resolve()
    key    = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Run",
                            0, winreg.KEY_SET_VALUE)
    # --startup flag tells the app it was launched by Windows, not manually
    winreg.SetValueEx(key, "ClassNotifier", 0, winreg.REG_SZ,
                      f'"{script}" "{app}" --startup')
    winreg.CloseKey(key)

def unregister_startup_windows():
    import winreg
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Run",
                             0, winreg.KEY_SET_VALUE)
        winreg.DeleteValue(key, "ClassNotifier")
        winreg.CloseKey(key)
    except FileNotFoundError:
        pass

def is_startup_registered():
    if sys.platform != "win32":
        return False
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Run",
                             0, winreg.KEY_READ)
        winreg.QueryValueEx(key, "ClassNotifier")
        winreg.CloseKey(key)
        return True
    except Exception:
        return False

# ── Dashboard Stats Helpers ────────────────────────────────────────────────────
def parse_log_stats():
    """
    Read the log file and return a dict with:
      total_sent, by_class {name: count}, by_type {morning/soon/now: count},
      last_sent {name: datetime_str}, weekly (last 7 days count),
      recent_lines (last 10 sent entries)
    """
    log_path = log_dir / "notifier.log"
    stats = {
        "total_sent":   0,
        "by_class":     {},
        "by_type":      {"morning": 0, "soon": 0, "now": 0},
        "last_sent":    {},
        "weekly":       0,
        "recent_lines": [],
    }
    if not log_path.exists():
        return stats

    week_ago = datetime.now() - timedelta(days=7)
    pattern  = re.compile(
        r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}).*"
        r"(?:Email sent|Telegram sent): (.+?) (Batch \S+) \[(\w+)\]"
    )

    try:
        lines = log_path.read_text(errors="replace").splitlines()
    except Exception:
        return stats

    for line in lines:
        m = pattern.search(line)
        if not m:
            continue
        ts_str, cls_name, batch, rtype = m.group(1), m.group(2), m.group(3), m.group(4)
        # deduplicate email+telegram for same event — count by "Email sent" only
        if "Telegram sent" in line:
            continue
        try:
            ts = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
        except Exception:
            ts = None

        stats["total_sent"] += 1
        stats["by_class"][cls_name] = stats["by_class"].get(cls_name, 0) + 1
        if rtype in stats["by_type"]:
            stats["by_type"][rtype] += 1
        stats["last_sent"][cls_name] = ts_str
        if ts and ts >= week_ago:
            stats["weekly"] += 1
        stats["recent_lines"].append(f"{ts_str}  {cls_name} [{rtype}]")

    stats["recent_lines"] = stats["recent_lines"][-10:]
    return stats


# ══════════════════════════════════════════════════════════════════════════════
#  THEME
# ══════════════════════════════════════════════════════════════════════════════
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

C = {
    "bg":         "#0B0D13",
    "surface":    "#11141D",
    "card":       "#161A26",
    "card2":      "#1C2030",
    "border":     "#232840",
    "accent":     "#4F8EF7",
    "accent2":    "#7C5CFC",
    "success":    "#22C55E",
    "warning":    "#F59E0B",
    "danger":     "#EF4444",
    "text":       "#E8EAF0",
    "muted":      "#6B7280",
    "dim":        "#9CA3AF",
    "hl":         "#1A1F35",
}

# ══════════════════════════════════════════════════════════════════════════════
#  REUSABLE WIDGETS
# ══════════════════════════════════════════════════════════════════════════════
class PrimaryBtn(ctk.CTkButton):
    def __init__(self, master, **kw):
        kw.setdefault("fg_color",      C["accent"])
        kw.setdefault("hover_color",   "#3A75E8")
        kw.setdefault("corner_radius", 10)
        kw.setdefault("font",          ctk.CTkFont("Segoe UI", 13, "bold"))
        kw.setdefault("height",        40)
        super().__init__(master, **kw)

class GhostBtn(ctk.CTkButton):
    def __init__(self, master, **kw):
        kw.setdefault("fg_color",      C["card2"])
        kw.setdefault("hover_color",   C["hl"])
        kw.setdefault("border_width",  1)
        kw.setdefault("border_color",  C["border"])
        kw.setdefault("corner_radius", 9)
        kw.setdefault("font",          ctk.CTkFont("Segoe UI", 12))
        kw.setdefault("text_color",    C["dim"])
        kw.setdefault("height",        34)
        super().__init__(master, **kw)

class DangerBtn(ctk.CTkButton):
    def __init__(self, master, **kw):
        kw.setdefault("fg_color",      "#2A1414")
        kw.setdefault("hover_color",   "#3D1A1A")
        kw.setdefault("border_width",  1)
        kw.setdefault("border_color",  "#5A2020")
        kw.setdefault("corner_radius", 9)
        kw.setdefault("font",          ctk.CTkFont("Segoe UI", 12))
        kw.setdefault("text_color",    C["danger"])
        kw.setdefault("height",        34)
        super().__init__(master, **kw)

class FieldLabel(ctk.CTkLabel):
    def __init__(self, master, text, **kw):
        kw.setdefault("font",       ctk.CTkFont("Segoe UI", 10, "bold"))
        kw.setdefault("text_color", C["muted"])
        super().__init__(master, text=text.upper(), **kw)

def styled_entry(parent, placeholder="", secret=False):
    return ctk.CTkEntry(parent,
                        placeholder_text=placeholder,
                        show="●" if secret else "",
                        height=40,
                        corner_radius=8,
                        fg_color=C["surface"],
                        border_color=C["border"],
                        text_color=C["text"],
                        placeholder_text_color=C["muted"],
                        font=ctk.CTkFont("Segoe UI", 13))

# ══════════════════════════════════════════════════════════════════════════════
#  CLASS CARD — redesigned
# ══════════════════════════════════════════════════════════════════════════════
class ClassCard(ctk.CTkFrame):
    def __init__(self, master, cls_data, index, on_delete, on_test, on_edit=None, theme_index=0, **kw):
        super().__init__(master,
                         fg_color=C["card"],
                         corner_radius=14,
                         border_width=1,
                         border_color=C["border"], **kw)

        accent, accent_bg = CLASS_THEMES[theme_index % len(CLASS_THEMES)]

        # Convert time
        try:
            h, m   = map(int, cls_data["time"].split(":"))
            suffix  = "AM" if h < 12 else "PM"
            h12     = h % 12 or 12
            display = f"{h12}:{m:02d} {suffix}"
        except Exception:
            display = cls_data["time"]

        # ── Top coloured banner ────────────────────────────────────────────────
        banner = ctk.CTkFrame(self, height=5, corner_radius=0,
                              fg_color=accent)
        banner.pack(fill="x")
        # round top corners by overlaying the card radius
        banner.configure(corner_radius=14)

        # ── Body ────────────────────────────────────────────────────────────────
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=18, pady=(14, 16))
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=0)

        # Left — class name + batch pill
        left = ctk.CTkFrame(body, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(left,
                     text=cls_data["name"],
                     font=ctk.CTkFont("Segoe UI", 17, "bold"),
                     text_color=C["text"]).pack(anchor="w")

        batch_pill = ctk.CTkLabel(left,
                                   text=f"  {cls_data['batch']}  ",
                                   font=ctk.CTkFont("Segoe UI", 11, "bold"),
                                   fg_color=accent_bg,
                                   text_color=accent,
                                   corner_radius=6)
        batch_pill.pack(anchor="w", pady=(4, 0))

        # Right — time badge
        right = ctk.CTkFrame(body, fg_color=accent_bg, corner_radius=10)
        right.grid(row=0, column=1, sticky="ne", padx=(10, 0))

        ctk.CTkLabel(right,
                     text="🕐",
                     font=ctk.CTkFont("Segoe UI", 18)).pack(padx=14, pady=(10, 0))
        ctk.CTkLabel(right,
                     text=display,
                     font=ctk.CTkFont("Segoe UI", 14, "bold"),
                     text_color=accent).pack(padx=14, pady=(2, 10))

        # ── Divider ─────────────────────────────────────────────────────────────
        ctk.CTkFrame(self, height=1, fg_color=C["border"]).pack(fill="x", padx=18)

        # ── Footer row: days + buttons ──────────────────────────────────────────
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(fill="x", padx=18, pady=(10, 14))

        # Days section
        days_col = ctk.CTkFrame(footer, fg_color="transparent")
        days_col.pack(side="left")

        ctk.CTkLabel(days_col,
                     text="SCHEDULED DAYS",
                     font=ctk.CTkFont("Segoe UI", 9, "bold"),
                     text_color=C["muted"]).pack(anchor="w")

        days_row = ctk.CTkFrame(days_col, fg_color="transparent")
        days_row.pack(anchor="w", pady=(4, 0))

        for day in DAYS_ALL:
            active = day in cls_data.get("days", [])
            short  = day[:3]
            lbl = ctk.CTkLabel(days_row,
                               text=short,
                               font=ctk.CTkFont("Segoe UI", 10, "bold"),
                               fg_color=accent_bg if active else C["surface"],
                               text_color=accent   if active else C["muted"],
                               corner_radius=5,
                               width=34, height=24)
            lbl.pack(side="left", padx=2)

        # Buttons
        btn_row = ctk.CTkFrame(footer, fg_color="transparent")
        btn_row.pack(side="right", anchor="s")

        GhostBtn(btn_row, text="✉  Test Email", width=114,
                 command=lambda: on_test(index)).pack(side="left", padx=(0, 6))
        if on_edit:
            GhostBtn(btn_row, text="✎  Edit", width=90,
                     command=lambda: on_edit(index)).pack(side="left", padx=(0, 6))
        DangerBtn(btn_row, text="✕  Remove", width=100,
                  command=lambda: on_delete(index)).pack(side="left")


# ══════════════════════════════════════════════════════════════════════════════
#  ADD CLASS DIALOG
# ══════════════════════════════════════════════════════════════════════════════
class AddClassDialog(ctk.CTkToplevel):
    def __init__(self, master, on_save):
        super().__init__(master)
        self.on_save = on_save
        self.title("Add New Class")
        self.geometry("480x500")
        self.resizable(False, False)
        self.configure(fg_color=C["bg"])
        self.grab_set()

        # Header
        hdr = ctk.CTkFrame(self, fg_color=C["surface"],
                           corner_radius=0, height=72)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text="＋  Add New Class",
                     font=ctk.CTkFont("Segoe UI", 16, "bold"),
                     text_color=C["text"]).place(relx=0.5, rely=0.5, anchor="center")

        # Form card
        card = ctk.CTkFrame(self, fg_color=C["card"], corner_radius=14)
        card.pack(fill="both", expand=True, padx=20, pady=16)
        card.grid_columnconfigure(0, weight=1)

        def row(label, r, placeholder="", secret=False):
            FieldLabel(card, label).grid(row=r,   column=0, sticky="w", padx=16, pady=(14,2))
            e = styled_entry(card, placeholder, secret)
            e.grid(row=r+1, column=0, sticky="ew", padx=16, pady=(0,2))
            return e

        self.name_e  = row("Class Name",  0, "e.g. Data Analytics")
        self.batch_e = row("Batch",       2, "e.g. Batch 03")
        self.time_e  = row("Time (HH:MM in 24h)", 4, "e.g. 21:30")

        FieldLabel(card, "Class Days").grid(row=6, column=0, sticky="w", padx=16, pady=(16,6))
        days_frame = ctk.CTkFrame(card, fg_color="transparent")
        days_frame.grid(row=7, column=0, sticky="w", padx=16, pady=(0, 16))

        self.day_vars = {}
        for i, d in enumerate(DAYS_ALL):
            var = ctk.BooleanVar()
            cb  = ctk.CTkCheckBox(days_frame,
                                   text=d[:3],
                                   variable=var,
                                   font=ctk.CTkFont("Segoe UI", 11),
                                   text_color=C["dim"],
                                   fg_color=C["accent"],
                                   hover_color=C["accent2"],
                                   border_color=C["border"],
                                   width=52)
            cb.grid(row=0, column=i, padx=3)
            self.day_vars[d] = var

        PrimaryBtn(self, text="Save Class", command=self._save,
                   height=44).pack(padx=20, pady=(0, 20), fill="x")

    def _save(self):
        name  = self.name_e.get().strip()
        batch = self.batch_e.get().strip()
        t     = self.time_e.get().strip()
        days  = [d for d, v in self.day_vars.items() if v.get()]
        if not all([name, batch, t, days]):
            messagebox.showerror("Missing fields", "Please fill all fields and select at least one day.")
            return
        try:
            h, m = map(int, t.split(":"))
            assert 0 <= h < 24 and 0 <= m < 60
        except Exception:
            messagebox.showerror("Invalid time", "Use HH:MM format, e.g. 21:30")
            return
        self.on_save({"name": name, "batch": batch, "time": t, "days": days})
        self.destroy()


# ══════════════════════════════════════════════════════════════════════════════
#  EDIT CLASS DIALOG
# ══════════════════════════════════════════════════════════════════════════════
class EditClassDialog(ctk.CTkToplevel):
    def __init__(self, master, cls_data, on_save):
        super().__init__(master)
        self.on_save  = on_save
        self.cls_data = cls_data
        self.title("Edit Class")
        self.geometry("480x460")
        self.resizable(False, False)
        self.configure(fg_color=C["bg"])
        self.grab_set()

        # Header
        hdr = ctk.CTkFrame(self, fg_color=C["surface"], corner_radius=0, height=72)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text=f"✎  Edit  —  {cls_data['name']}",
                     font=ctk.CTkFont("Segoe UI", 16, "bold"),
                     text_color=C["text"]).place(relx=0.5, rely=0.5, anchor="center")

        # Form card
        card = ctk.CTkFrame(self, fg_color=C["card"], corner_radius=14)
        card.pack(fill="both", expand=True, padx=20, pady=16)
        card.grid_columnconfigure(0, weight=1)

        # Read-only info row (name + batch shown, not editable)
        info = ctk.CTkFrame(card, fg_color=C["hl"], corner_radius=8)
        info.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 4))
        ctk.CTkLabel(info,
                     text=f"  {cls_data['name']}   ·   {cls_data['batch']}",
                     font=ctk.CTkFont("Segoe UI", 12, "bold"),
                     text_color=C["dim"],
                     padx=10, pady=8).pack(anchor="w")

        # Time entry
        FieldLabel(card, "Time (HH:MM in 24h)").grid(
            row=1, column=0, sticky="w", padx=16, pady=(14, 2))
        self.time_e = styled_entry(card, "e.g. 21:30")
        self.time_e.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 2))
        self.time_e.insert(0, cls_data["time"])

        # Days checkboxes
        FieldLabel(card, "Class Days").grid(
            row=3, column=0, sticky="w", padx=16, pady=(16, 6))
        days_frame = ctk.CTkFrame(card, fg_color="transparent")
        days_frame.grid(row=4, column=0, sticky="w", padx=16, pady=(0, 16))

        self.day_vars = {}
        for i, d in enumerate(DAYS_ALL):
            var = ctk.BooleanVar(value=(d in cls_data.get("days", [])))
            cb  = ctk.CTkCheckBox(days_frame,
                                   text=d[:3],
                                   variable=var,
                                   font=ctk.CTkFont("Segoe UI", 11),
                                   text_color=C["dim"],
                                   fg_color=C["accent"],
                                   hover_color=C["accent2"],
                                   border_color=C["border"],
                                   width=52)
            cb.grid(row=0, column=i, padx=3)
            self.day_vars[d] = var

        PrimaryBtn(self, text="Save Changes", command=self._save,
                   height=44).pack(padx=20, pady=(0, 20), fill="x")

    def _save(self):
        t    = self.time_e.get().strip()
        days = [d for d, v in self.day_vars.items() if v.get()]
        if not t or not days:
            messagebox.showerror("Missing fields",
                                 "Please enter a time and select at least one day.")
            return
        try:
            h, m = map(int, t.split(":"))
            assert 0 <= h < 24 and 0 <= m < 60
        except Exception:
            messagebox.showerror("Invalid time", "Use HH:MM format, e.g. 21:30")
            return
        updated = dict(self.cls_data)   # keep name & batch unchanged
        updated["time"] = t
        updated["days"] = days
        self.on_save(updated)
        self.destroy()


# ══════════════════════════════════════════════════════════════════════════════
#  MAIN APP
# ══════════════════════════════════════════════════════════════════════════════
class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.config_data  = load_json(CONFIG_FILE,  DEFAULT_CONFIG)
        self.classes_data = load_json(CLASSES_FILE, DEFAULT_CLASSES)
        self.stop_event   = threading.Event()
        self.config_ref   = [self.config_data]
        self.classes_ref  = [self.classes_data]
        self._toast_lbl   = None
        self._tray_icon   = None

        if _STARTUP_LAUNCH:
            # Hide BEFORE building UI so window never flashes on screen
            self.withdraw()
            self._build_ui()
            self._start_scheduler()
            self.protocol("WM_DELETE_WINDOW", self._hide_to_tray)
            self._setup_tray()
            self.after(800, self._show_startup_popup)
        else:
            # Normal manual launch — show window, but hide to tray on close
            # so the scheduler keeps running even when the window is closed.
            self._build_ui()
            self._start_scheduler()
            self._setup_tray()
            self.protocol("WM_DELETE_WINDOW", self._hide_to_tray)

    # ── Startup popup ────────────────────────────────────────────────────────────
    def _show_startup_popup(self):
        """Animated slide-in popup from the bottom-right corner."""
        SW = self.winfo_screenwidth()
        SH = self.winfo_screenheight()
        PW, PH = 320, 90
        PAD     = 20
        x_final = SW - PW - PAD
        y_final = SH - PH - PAD - 48

        # Use CTkToplevel but force-show it independently of the withdrawn parent
        pop = ctk.CTkToplevel(self)
        pop.overrideredirect(True)
        pop.attributes("-topmost", True)
        pop.configure(fg_color=C["surface"])
        pop.resizable(False, False)
        pop.deiconify()   # ensure visible even though parent is withdrawn

        card = ctk.CTkFrame(pop,
                            fg_color=C["card"],
                            corner_radius=14,
                            border_width=1,
                            border_color=C["border"])
        card.pack(fill="both", expand=True, padx=2, pady=2)

        accent_bar = ctk.CTkFrame(card, width=4, fg_color=C["success"], corner_radius=12)
        accent_bar.pack(side="left", fill="y")

        content = ctk.CTkFrame(card, fg_color="transparent")
        content.pack(side="left", fill="both", expand=True, padx=(12, 14), pady=12)

        top_row = ctk.CTkFrame(content, fg_color="transparent")
        top_row.pack(fill="x")
        ctk.CTkLabel(top_row, text="📬",
                     font=ctk.CTkFont("Segoe UI", 20)).pack(side="left")
        ctk.CTkLabel(top_row, text="Class Notifier Pro",
                     font=ctk.CTkFont("Segoe UI", 13, "bold"),
                     text_color=C["text"]).pack(side="left", padx=(8, 0))

        status_row = ctk.CTkFrame(content, fg_color="transparent")
        status_row.pack(fill="x", pady=(4, 0))
        ctk.CTkLabel(status_row, text="●",
                     font=ctk.CTkFont("Segoe UI", 11),
                     text_color=C["success"]).pack(side="left")
        ctk.CTkLabel(status_row, text="  Running as a startup app — scheduler active",
                     font=ctk.CTkFont("Segoe UI", 11),
                     text_color=C["muted"]).pack(side="left")

        SLIDE_STEPS = 18
        SLIDE_MS    = 12
        HOLD_MS     = 4000
        FADE_STEPS  = 20
        FADE_MS     = 18

        y_start   = SH
        step_size = (y_start - y_final) / SLIDE_STEPS

        pop.geometry(f"{PW}x{PH}+{x_final}+{y_start}")
        pop.update_idletasks()

        def slide_in(step=0):
            if not pop.winfo_exists():
                return
            y = int(y_start - step * step_size)
            pop.geometry(f"{PW}x{PH}+{x_final}+{y}")
            if step < SLIDE_STEPS:
                pop.after(SLIDE_MS, lambda: slide_in(step + 1))
            else:
                pop.geometry(f"{PW}x{PH}+{x_final}+{y_final}")
                pop.after(HOLD_MS, fade_out)

        def fade_out(step=0):
            if not pop.winfo_exists():
                return
            alpha = 1.0 - (step / FADE_STEPS)
            try:
                pop.attributes("-alpha", max(0.0, alpha))
            except Exception:
                pass
            if step < FADE_STEPS:
                pop.after(FADE_MS, lambda: fade_out(step + 1))
            else:
                try:
                    pop.destroy()
                except Exception:
                    pass

        slide_in()

    # ── Build UI ────────────────────────────────────────────────────────────────
    def _build_ui(self):
        self.title("Class Notifier Pro")
        self.geometry("900x700")
        self.minsize(800, 600)
        self.configure(fg_color=C["bg"])

        # ── Sidebar ──────────────────────────────────────────────────────────────
        side = ctk.CTkFrame(self, width=220, fg_color=C["surface"], corner_radius=0)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)

        # Logo
        logo = ctk.CTkFrame(side, fg_color="transparent")
        logo.pack(padx=20, pady=(28, 16))
        ctk.CTkLabel(logo, text="📬", font=ctk.CTkFont("Segoe UI", 34)).pack()
        ctk.CTkLabel(logo, text="Class Notifier",
                     font=ctk.CTkFont("Segoe UI", 15, "bold"),
                     text_color=C["text"]).pack(pady=(2, 0))
        ctk.CTkLabel(logo, text="Pro",
                     font=ctk.CTkFont("Segoe UI", 11),
                     text_color=C["accent"]).pack()

        ctk.CTkFrame(side, height=1, fg_color=C["border"]).pack(fill="x", padx=16, pady=14)

        # Nav buttons
        self._nav_btns = {}
        nav_items = [
            ("Classes",   "📚  Scheduled Classes"),
            ("Dashboard", "📊  Dashboard"),
            ("Settings",  "⚙️   Email Settings"),
            ("Telegram",  "✈️   Telegram Alerts"),
            ("Logs",      "📋  Activity Logs"),
        ]
        for key, label in nav_items:
            b = ctk.CTkButton(side,
                              text=label,
                              anchor="w",
                              height=46,
                              corner_radius=10,
                              font=ctk.CTkFont("Segoe UI", 13),
                              fg_color="transparent",
                              hover_color=C["hl"],
                              text_color=C["dim"],
                              command=lambda k=key: self._show(k))
            b.pack(fill="x", padx=10, pady=2)
            self._nav_btns[key] = b

        # Bottom of sidebar
        ctk.CTkFrame(side, height=1, fg_color=C["border"]).pack(
            fill="x", padx=16, side="bottom", pady=(0, 62))

        # Startup switch
        self.startup_var = ctk.BooleanVar(value=is_startup_registered())
        ctk.CTkSwitch(side,
                      text="Run at startup",
                      variable=self.startup_var,
                      font=ctk.CTkFont("Segoe UI", 11),
                      text_color=C["dim"],
                      fg_color=C["border"],
                      progress_color=C["success"],
                      command=self._toggle_startup
                      ).pack(side="bottom", padx=16, pady=4, anchor="w")

        # Status indicator
        st = ctk.CTkFrame(side, fg_color="transparent")
        st.pack(side="bottom", padx=16, pady=(0, 4), anchor="w")
        ctk.CTkLabel(st, text="●", font=ctk.CTkFont("Segoe UI", 13),
                     text_color=C["success"]).pack(side="left")
        ctk.CTkLabel(st, text="  Scheduler running",
                     font=ctk.CTkFont("Segoe UI", 11),
                     text_color=C["muted"]).pack(side="left")

        # ── Content area ─────────────────────────────────────────────────────────
        self._content = ctk.CTkFrame(self, fg_color="transparent")
        self._content.pack(side="left", fill="both", expand=True)

        self._pages = {
            "Classes":   self._build_classes_page(),
            "Dashboard": self._build_dashboard_page(),
            "Settings":  self._build_settings_page(),
            "Telegram":  self._build_telegram_page(),
            "Logs":      self._build_logs_page(),
        }
        self._show("Classes")

    def _show(self, name):
        for p in self._pages.values():
            p.pack_forget()
        self._pages[name].pack(fill="both", expand=True)
        for k, b in self._nav_btns.items():
            if k == name:
                b.configure(fg_color=C["hl"], text_color=C["accent"])
            else:
                b.configure(fg_color="transparent", text_color=C["dim"])

    # ── Classes page ─────────────────────────────────────────────────────────────
    def _build_classes_page(self):
        page = ctk.CTkFrame(self._content, fg_color="transparent")

        # Page header
        hdr = ctk.CTkFrame(page, fg_color="transparent")
        hdr.pack(fill="x", padx=28, pady=(28, 8))

        title_col = ctk.CTkFrame(hdr, fg_color="transparent")
        title_col.pack(side="left")
        ctk.CTkLabel(title_col, text="Scheduled Classes",
                     font=ctk.CTkFont("Segoe UI", 22, "bold"),
                     text_color=C["text"]).pack(anchor="w")
        ctk.CTkLabel(title_col, text="Manage your class notification schedule",
                     font=ctk.CTkFont("Segoe UI", 12),
                     text_color=C["muted"]).pack(anchor="w", pady=(2, 0))

        PrimaryBtn(hdr, text="＋  Add Class", width=140,
                   command=self._open_add_dialog).pack(side="right", anchor="n")

        # Info banner
        info = ctk.CTkFrame(page, fg_color=C["hl"], corner_radius=10)
        info.pack(fill="x", padx=28, pady=(4, 16))
        ctk.CTkLabel(info,
                     text="📧  Emails sent at:  10:00 AM  ·  15 min before class  ·  At class start time",
                     font=ctk.CTkFont("Segoe UI", 11),
                     text_color=C["dim"],
                     padx=16, pady=10).pack(side="left")

        # Scrollable cards
        self._cards_frame = ctk.CTkScrollableFrame(page,
                                                    fg_color="transparent",
                                                    scrollbar_button_color=C["border"])
        self._cards_frame.pack(fill="both", expand=True, padx=28, pady=(0, 24))
        self._refresh_cards()
        return page

    def _refresh_cards(self):
        for w in self._cards_frame.winfo_children():
            w.destroy()
        if not self.classes_data:
            empty = ctk.CTkFrame(self._cards_frame, fg_color=C["card"],
                                 corner_radius=14)
            empty.pack(fill="x", pady=8)
            ctk.CTkLabel(empty,
                         text="📭\n\nNo classes yet.\nClick '+ Add Class' to get started.",
                         font=ctk.CTkFont("Segoe UI", 13),
                         text_color=C["muted"],
                         justify="center").pack(pady=50)
            return
        for i, cls in enumerate(self.classes_data):
            ClassCard(self._cards_frame, cls, i,
                      on_delete=self._delete_class,
                      on_test=self._test_email,
                      on_edit=self._open_edit_dialog,
                      theme_index=i).pack(fill="x", pady=6)

    def _open_add_dialog(self):
        AddClassDialog(self, on_save=self._add_class)

    def _add_class(self, cls):
        self.classes_data.append(cls)
        save_json(CLASSES_FILE, self.classes_data)
        self.classes_ref[0] = self.classes_data
        self._refresh_cards()
        self._restart_scheduler()

    def _open_edit_dialog(self, idx):
        EditClassDialog(self, cls_data=self.classes_data[idx],
                        on_save=lambda updated: self._edit_class(idx, updated))

    def _edit_class(self, idx, updated):
        self.classes_data[idx] = updated
        save_json(CLASSES_FILE, self.classes_data)
        self.classes_ref[0] = self.classes_data
        self._refresh_cards()
        self._restart_scheduler()
        self._toast("✅  Class updated!", C["success"])

    def _delete_class(self, idx):
        if messagebox.askyesno("Remove Class", "Are you sure you want to remove this class?"):
            self.classes_data.pop(idx)
            save_json(CLASSES_FILE, self.classes_data)
            self.classes_ref[0] = self.classes_data
            self._refresh_cards()
            self._restart_scheduler()

    def _test_email(self, idx):
        cls = self.classes_data[idx]
        self._toast("⏳  Sending test email…", C["accent"])
        def _send():
            ok = send_email(self.config_data,
                            cls["name"], cls["batch"],
                            cls["time"],
                            cls["days"],
                            "morning")
            self.after(0, lambda: self._toast(
                "✅  Test email sent successfully!" if ok else "❌  Failed — check Settings",
                C["success"] if ok else C["danger"]
            ))
        threading.Thread(target=_send, daemon=True).start()

    def _toast(self, msg, color):
        if self._toast_lbl:
            try: self._toast_lbl.destroy()
            except Exception: pass
        self._toast_lbl = ctk.CTkLabel(self,
                                        text=f"   {msg}   ",
                                        font=ctk.CTkFont("Segoe UI", 12, "bold"),
                                        fg_color=color,
                                        text_color="#FFFFFF",
                                        corner_radius=10,
                                        padx=14, pady=8)
        self._toast_lbl.place(relx=0.5, rely=0.96, anchor="center")
        self.after(3800, self._clear_toast)

    def _clear_toast(self):
        if self._toast_lbl:
            try: self._toast_lbl.destroy()
            except Exception: pass
            self._toast_lbl = None

    # ── Dashboard page ────────────────────────────────────────────────────────────
    def _build_dashboard_page(self):
        page = ctk.CTkFrame(self._content, fg_color="transparent")

        # Header
        hdr = ctk.CTkFrame(page, fg_color="transparent")
        hdr.pack(fill="x", padx=28, pady=(28, 8))
        ctk.CTkLabel(hdr, text="Dashboard",
                     font=ctk.CTkFont("Segoe UI", 22, "bold"),
                     text_color=C["text"]).pack(side="left", anchor="w")
        GhostBtn(hdr, text="🔄  Refresh",
                 command=self._refresh_dashboard, width=120).pack(side="right")

        # Scrollable body
        self._dash_scroll = ctk.CTkScrollableFrame(page, fg_color="transparent",
                                                    scrollbar_button_color=C["border"])
        self._dash_scroll.pack(fill="both", expand=True, padx=28, pady=(0, 24))

        self._refresh_dashboard()
        return page

    def _refresh_dashboard(self):
        # Clear old widgets
        for w in self._dash_scroll.winfo_children():
            w.destroy()

        s = parse_log_stats()

        # ── Top stat cards ───────────────────────────────────────────────────────
        stat_row = ctk.CTkFrame(self._dash_scroll, fg_color="transparent")
        stat_row.pack(fill="x", pady=(0, 14))
        stat_row.grid_columnconfigure((0, 1, 2), weight=1)

        def stat_card(parent, col, icon, value, label, color):
            card = ctk.CTkFrame(parent, fg_color=C["card"], corner_radius=12,
                                border_width=1, border_color=C["border"])
            card.grid(row=0, column=col, padx=(0 if col == 0 else 8, 0), sticky="ew")
            ctk.CTkLabel(card, text=icon, font=ctk.CTkFont("Segoe UI", 26)).pack(pady=(18, 2))
            ctk.CTkLabel(card, text=str(value),
                         font=ctk.CTkFont("Segoe UI", 28, "bold"),
                         text_color=color).pack()
            ctk.CTkLabel(card, text=label,
                         font=ctk.CTkFont("Segoe UI", 11),
                         text_color=C["muted"]).pack(pady=(2, 16))

        stat_card(stat_row, 0, "📧", s["total_sent"],  "Total Emails Sent",  C["accent"])
        stat_card(stat_row, 1, "📅", s["weekly"],      "Sent This Week",     C["success"])
        stat_card(stat_row, 2, "📚", len(s["by_class"]), "Active Classes",   C["accent2"])

        # ── By notification type ──────────────────────────────────────────────────
        type_card = ctk.CTkFrame(self._dash_scroll, fg_color=C["card"],
                                  corner_radius=12, border_width=1, border_color=C["border"])
        type_card.pack(fill="x", pady=(0, 14))
        ctk.CTkLabel(type_card, text="Notifications by Type",
                     font=ctk.CTkFont("Segoe UI", 13, "bold"),
                     text_color=C["text"]).pack(anchor="w", padx=18, pady=(14, 8))

        type_colors = {"morning": C["accent"], "soon": C["warning"], "now": C["danger"]}
        type_icons  = {"morning": "📅 Morning", "soon": "⏰ Pre-class", "now": "🔴 At Start"}
        total_typed = sum(s["by_type"].values()) or 1

        for rtype, count in s["by_type"].items():
            row = ctk.CTkFrame(type_card, fg_color="transparent")
            row.pack(fill="x", padx=18, pady=3)
            ctk.CTkLabel(row, text=type_icons[rtype],
                         font=ctk.CTkFont("Segoe UI", 12),
                         text_color=C["dim"], width=120, anchor="w").pack(side="left")
            bar_bg = ctk.CTkFrame(row, height=14, fg_color=C["surface"], corner_radius=7)
            bar_bg.pack(side="left", fill="x", expand=True, padx=(8, 12))
            frac = count / total_typed
            if frac > 0:
                bar_fg = ctk.CTkFrame(bar_bg, height=14,
                                       fg_color=type_colors[rtype], corner_radius=7)
                bar_fg.place(relx=0, rely=0, relwidth=frac, relheight=1)
            ctk.CTkLabel(row, text=str(count),
                         font=ctk.CTkFont("Segoe UI", 11, "bold"),
                         text_color=C["dim"], width=30).pack(side="left")

        ctk.CTkFrame(type_card, height=1, fg_color=C["border"]).pack(fill="x", padx=18, pady=8)

        # ── Per-class breakdown ───────────────────────────────────────────────────
        ctk.CTkLabel(type_card, text="Emails per Class",
                     font=ctk.CTkFont("Segoe UI", 13, "bold"),
                     text_color=C["text"]).pack(anchor="w", padx=18, pady=(0, 8))

        if s["by_class"]:
            for cls_name, cnt in sorted(s["by_class"].items(), key=lambda x: -x[1]):
                last = s["last_sent"].get(cls_name, "—")
                r = ctk.CTkFrame(type_card, fg_color=C["hl"], corner_radius=8)
                r.pack(fill="x", padx=18, pady=3)
                ctk.CTkLabel(r, text=cls_name,
                             font=ctk.CTkFont("Segoe UI", 12, "bold"),
                             text_color=C["text"]).pack(side="left", padx=12, pady=10)
                ctk.CTkLabel(r, text=f"{cnt} sent  ·  last: {last}",
                             font=ctk.CTkFont("Segoe UI", 11),
                             text_color=C["muted"]).pack(side="right", padx=12)
        else:
            ctk.CTkLabel(type_card, text="No emails logged yet.",
                         font=ctk.CTkFont("Segoe UI", 12),
                         text_color=C["muted"]).pack(padx=18, pady=(0, 14), anchor="w")

        ctk.CTkFrame(type_card, height=8, fg_color="transparent").pack()

        # ── Recent activity ───────────────────────────────────────────────────────
        rec_card = ctk.CTkFrame(self._dash_scroll, fg_color=C["card"],
                                 corner_radius=12, border_width=1, border_color=C["border"])
        rec_card.pack(fill="x", pady=(0, 14))
        ctk.CTkLabel(rec_card, text="Recent Activity",
                     font=ctk.CTkFont("Segoe UI", 13, "bold"),
                     text_color=C["text"]).pack(anchor="w", padx=18, pady=(14, 8))

        if s["recent_lines"]:
            for line in reversed(s["recent_lines"]):
                ctk.CTkLabel(rec_card, text=f"  {line}",
                             font=ctk.CTkFont("Consolas", 11),
                             text_color="#5BDB8A",
                             anchor="w").pack(fill="x", padx=14, pady=1)
        else:
            ctk.CTkLabel(rec_card, text="Nothing logged yet.",
                         font=ctk.CTkFont("Segoe UI", 12),
                         text_color=C["muted"]).pack(padx=18, pady=(0, 14), anchor="w")
        ctk.CTkFrame(rec_card, height=10, fg_color="transparent").pack()

    # ── Telegram page ─────────────────────────────────────────────────────────────
    def _build_telegram_page(self):
        page = ctk.CTkFrame(self._content, fg_color="transparent")

        ctk.CTkLabel(page, text="Telegram Alerts",
                     font=ctk.CTkFont("Segoe UI", 22, "bold"),
                     text_color=C["text"]).pack(anchor="w", padx=28, pady=(28, 2))
        ctk.CTkLabel(page, text="Get instant Telegram messages in addition to email",
                     font=ctk.CTkFont("Segoe UI", 12),
                     text_color=C["muted"]).pack(anchor="w", padx=28, pady=(0, 18))

        card = ctk.CTkFrame(page, fg_color=C["card"], corner_radius=14)
        card.pack(fill="x", padx=28, pady=(0, 14))
        card.grid_columnconfigure(0, weight=1)

        # Enable toggle
        toggle_row = ctk.CTkFrame(card, fg_color="transparent")
        toggle_row.grid(row=0, column=0, sticky="ew", padx=18, pady=(18, 6))
        ctk.CTkLabel(toggle_row, text="Enable Telegram notifications",
                     font=ctk.CTkFont("Segoe UI", 13, "bold"),
                     text_color=C["text"]).pack(side="left")
        self._tg_enabled_var = ctk.BooleanVar(
            value=bool(self.config_data.get("telegram_enabled", False)))
        ctk.CTkSwitch(toggle_row, text="",
                      variable=self._tg_enabled_var,
                      fg_color=C["border"],
                      progress_color=C["success"]).pack(side="right")

        ctk.CTkFrame(card, height=1, fg_color=C["border"]).grid(
            row=1, column=0, sticky="ew", padx=18, pady=4)

        self._tg_entries = {}
        tg_fields = [
            ("telegram_bot_token", "Bot Token",   "123456:ABCdef…",  True),
            ("telegram_chat_id",   "Chat ID",     "Your chat ID",    False),
        ]
        for i, (key, label, ph, secret) in enumerate(tg_fields):
            FieldLabel(card, label).grid(row=2+i*2, column=0, sticky="w",
                                          padx=18, pady=(14, 3))
            e = styled_entry(card, ph, secret)
            e.grid(row=3+i*2, column=0, sticky="ew", padx=18, pady=(0, 4))
            if self.config_data.get(key):
                e.insert(0, self.config_data[key])
            self._tg_entries[key] = e

        # How-to note
        note = ctk.CTkFrame(card, fg_color=C["hl"], corner_radius=8)
        note.grid(row=6, column=0, sticky="ew", padx=18, pady=(10, 4))
        ctk.CTkLabel(note,
                     text="💡  How to set up:\n"
                          "  1. Message @BotFather on Telegram → /newbot → copy the token\n"
                          "  2. Message your bot once, then visit:\n"
                          "     https://api.telegram.org/bot<TOKEN>/getUpdates\n"
                          "  3. Copy the 'id' value from 'chat' → that's your Chat ID",
                     font=ctk.CTkFont("Segoe UI", 11),
                     text_color=C["dim"],
                     justify="left",
                     padx=14, pady=10).pack(anchor="w")

        note2 = ctk.CTkFrame(card, fg_color=C["hl"], corner_radius=8)
        note2.grid(row=7, column=0, sticky="ew", padx=18, pady=(6, 18))
        ctk.CTkLabel(note2,
                     text="📦  Requires:  pip install requests",
                     font=ctk.CTkFont("Segoe UI", 11),
                     text_color=C["dim"],
                     padx=14, pady=8).pack(anchor="w")

        # Buttons
        btn_row = ctk.CTkFrame(page, fg_color="transparent")
        btn_row.pack(fill="x", padx=28, pady=(0, 8))
        PrimaryBtn(btn_row, text="  Save Telegram Settings  ",
                   command=self._save_telegram, height=46).pack(side="left", fill="x", expand=True)
        GhostBtn(btn_row, text="📨  Send Test Message", width=200,
                 command=self._test_telegram, height=46).pack(side="left", padx=(10, 0))

        return page

    def _save_telegram(self):
        for key, e in self._tg_entries.items():
            self.config_data[key] = e.get().strip()
        self.config_data["telegram_enabled"] = self._tg_enabled_var.get()
        save_json(CONFIG_FILE, self.config_data)
        self.config_ref[0] = self.config_data
        self._toast("✅  Telegram settings saved!", C["success"])

    def _test_telegram(self):
        # Save first so the test uses latest values
        self._save_telegram()
        self._toast("⏳  Sending test Telegram message…", C["accent"])
        def _send():
            ok = send_telegram(self.config_data,
                               "Test Class", "Batch 00", "21:30",
                               ["Monday"], "morning")
            self.after(0, lambda: self._toast(
                "✅  Telegram message sent!" if ok else "❌  Failed — check token & chat ID",
                C["success"] if ok else C["danger"]
            ))
        threading.Thread(target=_send, daemon=True).start()

    # ── Settings page ─────────────────────────────────────────────────────────────
    def _build_settings_page(self):
        page = ctk.CTkFrame(self._content, fg_color="transparent")

        ctk.CTkLabel(page, text="Email Settings",
                     font=ctk.CTkFont("Segoe UI", 22, "bold"),
                     text_color=C["text"]).pack(anchor="w", padx=28, pady=(28, 2))
        ctk.CTkLabel(page, text="Configure Gmail credentials for sending notifications",
                     font=ctk.CTkFont("Segoe UI", 12),
                     text_color=C["muted"]).pack(anchor="w", padx=28, pady=(0, 18))

        card = ctk.CTkFrame(page, fg_color=C["card"], corner_radius=14)
        card.pack(fill="x", padx=28, pady=(0, 14))
        card.grid_columnconfigure(0, weight=1)

        self._settings_entries = {}
        fields = [
            ("smtp_email",      "Sender Gmail Address",  "your@gmail.com",       False),
            ("smtp_password",   "Gmail App Password",    "16-character app password", True),
            ("recipient_email", "Recipient Email",       "student@gmail.com",     False),
        ]
        for i, (key, label, ph, secret) in enumerate(fields):
            FieldLabel(card, label).grid(row=i*2,   column=0, sticky="w", padx=18, pady=(16, 3))
            e = styled_entry(card, ph, secret)
            e.grid(row=i*2+1, column=0, sticky="ew", padx=18, pady=(0, 4))
            if self.config_data.get(key):
                e.insert(0, self.config_data[key])
            self._settings_entries[key] = e

        # Help note
        note = ctk.CTkFrame(card, fg_color=C["hl"], corner_radius=8)
        note.grid(row=7, column=0, sticky="ew", padx=18, pady=(10, 18))
        ctk.CTkLabel(note,
                     text="💡  App Password required — not your main Gmail password.\n"
                          "     Google Account → Security → 2-Step Verification → App Passwords",
                     font=ctk.CTkFont("Segoe UI", 11),
                     text_color=C["dim"],
                     justify="left",
                     padx=14, pady=10).pack(anchor="w")

        PrimaryBtn(page, text="  Save Settings  ",
                   command=self._save_settings, height=46).pack(padx=28, fill="x")
        return page

    def _save_settings(self):
        for key, e in self._settings_entries.items():
            self.config_data[key] = e.get().strip()
        save_json(CONFIG_FILE, self.config_data)
        self.config_ref[0] = self.config_data
        self._restart_scheduler()
        self._toast("✅  Settings saved!", C["success"])

    # ── Logs page ─────────────────────────────────────────────────────────────────
    def _build_logs_page(self):
        page = ctk.CTkFrame(self._content, fg_color="transparent")

        hdr = ctk.CTkFrame(page, fg_color="transparent")
        hdr.pack(fill="x", padx=28, pady=(28, 16))
        ctk.CTkLabel(hdr, text="Activity Logs",
                     font=ctk.CTkFont("Segoe UI", 22, "bold"),
                     text_color=C["text"]).pack(side="left")
        GhostBtn(hdr, text="🔄  Refresh",
                 command=self._refresh_logs, width=120).pack(side="right")
        DangerBtn(hdr, text="🗑  Clear Logs",
                  command=self._clear_logs, width=130).pack(side="right", padx=(0, 8))

        self._log_box = ctk.CTkTextbox(page,
                                        fg_color=C["card"],
                                        text_color="#5BDB8A",
                                        font=ctk.CTkFont("Consolas", 11),
                                        corner_radius=12,
                                        border_width=1,
                                        border_color=C["border"],
                                        scrollbar_button_color=C["border"])
        self._log_box.pack(fill="both", expand=True, padx=28, pady=(0, 24))
        self._refresh_logs()
        return page

    def _refresh_logs(self):
        log_path = log_dir / "notifier.log"
        self._log_box.configure(state="normal")
        self._log_box.delete("1.0", "end")
        if log_path.exists():
            lines = log_path.read_text(errors="replace").strip().splitlines()
            text  = "\n".join(lines[-300:]) if lines else "No logs yet."
        else:
            text = "No logs yet."
        self._log_box.insert("end", text)
        self._log_box.see("end")
        self._log_box.configure(state="disabled")

    def _clear_logs(self):
        if not messagebox.askyesno(
            "Clear Logs",
            "This will permanently delete all activity logs.\n"
            "Your Dashboard stats will reset to zero.\n\n"
            "Are you sure?"
        ):
            return
        log_path = log_dir / "notifier.log"
        try:
            log_path.write_text("")
        except Exception as e:
            messagebox.showerror("Error", f"Could not clear logs:\n{e}")
            return
        self._refresh_logs()
        self._refresh_dashboard()
        self._toast("🗑  Logs cleared — dashboard reset", C["warning"])

    # ── Scheduler ─────────────────────────────────────────────────────────────────
    def _start_scheduler(self):
        self.stop_event.clear()
        t = threading.Thread(
            target=run_scheduler,
            args=(self.config_ref, self.classes_ref, self.stop_event),
            daemon=True)
        t.start()
        logging.info("Scheduler started.")

    def _restart_scheduler(self):
        self.stop_event.set()
        time.sleep(0.1)
        self._start_scheduler()

    # ── Startup toggle ─────────────────────────────────────────────────────────────
    def _toggle_startup(self):
        if sys.platform != "win32":
            messagebox.showinfo("Not supported", "Auto-startup is Windows-only.")
            self.startup_var.set(False)
            return
        if self.startup_var.get():
            try:
                register_startup_windows()
                self._toast("✅  Will launch automatically on Windows login", C["success"])
            except Exception as ex:
                messagebox.showerror("Error", str(ex))
                self.startup_var.set(False)
        else:
            unregister_startup_windows()
            self._toast("Removed from startup", C["warning"])

    def _hide_to_tray(self):
        """Hide window; tray icon stays active."""
        self.withdraw()

    def _show_window(self):
        """Restore window from tray."""
        self.deiconify()
        self.lift()
        self.focus_force()

    def _on_close(self):
        """Fallback close — only reached when pystray is not installed.
        Warn the user that the scheduler will stop, then quit."""
        if messagebox.askyesno(
            "Exit Class Notifier Pro?",
            "The scheduler will stop and you won't receive email notifications.\n\n"
            "Install 'pystray' and 'pillow' to keep it running in the system tray.\n\n"
            "Quit anyway?"
        ):
            self.stop_event.set()
            self.destroy()

    def _quit_app(self):
        """Exit triggered from tray menu."""
        self.stop_event.set()
        if self._tray_icon:
            try:
                self._tray_icon.stop()
            except Exception:
                pass
        self.destroy()

    # ── System tray via pystray + Pillow ──────────────────────────────────────
    def _setup_tray(self):
        if not _TRAY_OK:
            logging.warning("pystray/Pillow not installed — pip install pystray pillow")
            # No tray available: fall back to quit-with-warning on close
            self.protocol("WM_DELETE_WINDOW", self._on_close)
            return

        def make_icon():
            """Draw a 64x64 envelope icon using Pillow."""
            img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            d   = ImageDraw.Draw(img)
            # Background pill
            d.rounded_rectangle([0, 0, 63, 63], radius=12, fill=(22, 26, 38, 255))
            # Envelope body
            d.rectangle([8, 22, 56, 46], fill=(79, 142, 247, 255))
            # Envelope V-flap
            d.polygon([(8, 22), (32, 38), (56, 22)], fill=(20, 40, 90, 255))
            # Two content lines
            d.rectangle([14, 50, 50, 53], fill=(79, 142, 247, 160))
            d.rectangle([14, 56, 38, 59], fill=(79, 142, 247, 100))
            return img

        menu = pystray.Menu(
            pystray.MenuItem(
                "Open Class Notifier Pro",
                lambda icon, item: self.after(0, self._show_window),
                default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Exit",
                lambda icon, item: self.after(0, self._quit_app)),
        )

        self._tray_icon = pystray.Icon(
            name    = "ClassNotifierPro",
            icon    = make_icon(),
            title   = "Class Notifier Pro",
            menu    = menu,
        )

        # Run tray in background thread — never blocks main tkinter loop
        t = threading.Thread(target=self._tray_icon.run, daemon=True)
        t.start()
        logging.info("System tray icon started.")



# ── Entry ──────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    app = App()
    app.mainloop()