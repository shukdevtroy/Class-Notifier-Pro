# 📬 Class Notifier Pro

A desktop application that automatically sends **email and Telegram notifications** before your scheduled classes — so you never miss a session.

Built with Python and a dark-themed GUI, it runs quietly in your system tray and fires reminders at three key moments: morning of the class day, 15 minutes before, and exactly at class time.

---

## 📸 Features at a Glance

| Feature | Description |
|---|---|
| 📅 Smart Scheduling | Per-class schedules with custom days and times |
| 📧 Rich HTML Emails | Beautiful dark-themed emails via Gmail SMTP |
| 💬 Telegram Alerts | Instant bot notifications on your phone |
| 🔔 3-Stage Reminders | Morning → 15 min before → Class starts |
| 📊 Dashboard | Live stats — total sent, by class, weekly activity |
| 🗂 Activity Logs | Full notification history with viewer |
| 🖥 System Tray | Minimises to tray; keeps running in background |
| 🚀 Windows Startup | Optional auto-launch on Windows login |

---

## 🛠 Requirements

### Python Version
Python **3.8 or higher** is required.

### Install Dependencies

```bash
pip install customtkinter schedule requests pystray pillow
```

| Package | Purpose |
|---|---|
| `customtkinter` | Modern dark-themed GUI framework |
| `schedule` | Background job scheduling |
| `requests` | Sending Telegram API calls |
| `pystray` | System tray icon support |
| `pillow` | Tray icon image rendering |

> **Note:** `smtplib` and `tkinter` are part of Python's standard library — no extra install needed.

---

## 🚀 Getting Started

### 1. Clone or Download

```bash
git clone https://github.com/your-username/class-notifier-pro.git
cd class-notifier-pro
```

Or simply download `app.py` directly.

### 2. Install Dependencies

```bash
pip install customtkinter schedule requests pystray pillow
```

### 3. Run the App

```bash
python app.py
```

The app window will open. On first launch, all settings will be empty — follow the setup steps below.

---

## ⚙️ Setup Guide

### Step 1 — Configure Email (Settings Tab)

Navigate to the **Settings** page and fill in:

| Field | What to Enter |
|---|---|
| **Sender Gmail Address** | The Gmail account that will send notifications |
| **Gmail App Password** | A 16-character app-specific password *(not your main Gmail password)* |
| **Recipient Email** | The email address that will receive alerts |

> **How to get a Gmail App Password:**
> 1. Go to your Google Account → **Security**
> 2. Enable **2-Step Verification** (if not already on)
> 3. Go to **App Passwords**
> 4. Generate a password for "Mail" → "Windows Computer"
> 5. Copy the 16-character code into the app

Click **Save Settings** when done.

---

### Step 2 — Configure Telegram (Optional)

To also receive Telegram messages, fill in the **Telegram** section on the Settings page:

| Field | What to Enter |
|---|---|
| **Bot Token** | Token from [@BotFather](https://t.me/BotFather) on Telegram |
| **Chat ID** | Your personal chat ID (get it from [@userinfobot](https://t.me/userinfobot)) |
| **Enable Telegram** | Toggle the switch to ON |

> **Quick setup:**
> 1. Open Telegram → search `@BotFather` → type `/newbot`
> 2. Follow the prompts to get your **Bot Token**
> 3. Message your bot once, then visit `https://api.telegram.org/bot<TOKEN>/getUpdates` to find your **Chat ID**

---

### Step 3 — Add Your Classes (Classes Tab)

1. Click **"＋ Add Class"**
2. Fill in:
   - **Class Name** — e.g. `Data Analytics`
   - **Batch** — e.g. `Batch 03`
   - **Time** — in 24-hour format, e.g. `21:30`
   - **Days** — tick the days this class runs (Mon, Tue, Wed, etc.)
3. Click **Save Class**

The class card will appear on the Classes page. You can **Edit**, **Remove**, or send a **Test Email** directly from each card.

---

## 🔔 How Notifications Work

For every class on its scheduled day, the app automatically sends **3 notifications**:

```
10:00 AM    →  📅 Morning Reminder   ("Your class is today at 9:30 PM")
9:15 PM     →  ⏰ Pre-Class Alert    ("Starting in 15 minutes!")
9:30 PM     →  🔴 Class Starting Now ("Join immediately!")
```

Both email and Telegram (if enabled) are sent at each stage. The emails are rich HTML with a dark theme, showing class name, batch, time, next class day, and the full notification timeline.

---

## 📊 Dashboard

The **Dashboard** page shows a live overview:

- **Total notifications sent** across all classes
- **Weekly activity** count (last 7 days)
- **Breakdown by class** — how many alerts sent per subject
- **Breakdown by type** — morning / soon / now counts
- **Recent activity** — last 10 notifications fired
- **Last sent** timestamp per class

Stats are parsed from the local log file and update each time you visit the dashboard or click Refresh.

---

## 📋 Activity Logs

The **Logs** page shows the raw log file (`~/.class_notifier/notifier.log`) with the last 300 lines. You can:

- **Refresh** — reload the latest log entries
- **Clear Logs** — permanently delete all logs and reset dashboard stats

---

## 🗂 File Storage

All data is stored locally on your machine — nothing is uploaded to any server.

| File | Location | Contents |
|---|---|---|
| `config.json` | `~/.class_notifier/config.json` | Email & Telegram credentials, SMTP settings |
| `classes.json` | `~/.class_notifier/classes.json` | Your saved class schedule |
| `notifier.log` | `~/.class_notifier/notifier.log` | Notification activity log |

> **Privacy note:** These files stay on your machine. Sharing `app.py` with others does **not** expose your credentials or class data.

---

## 🖥 System Tray

When you close the main window, the app **minimises to the system tray** (bottom-right on Windows) rather than quitting. The scheduler keeps running in the background.

To restore the window: **double-click** the tray icon, or right-click → **Open Class Notifier Pro**.

To fully exit: right-click the tray icon → **Exit**.

> If `pystray` or `pillow` is not installed, closing the window will show a warning and stop the scheduler.

---

## 🚀 Auto-Start on Windows Login (Optional)

On the **Settings** page, toggle **"Launch on Windows startup"** to ON. The app will register itself in the Windows Registry so it launches automatically (minimised to tray) every time you log in.

To disable, toggle the switch to OFF.

> This feature is **Windows only**. It has no effect on macOS or Linux.

---

## 🧪 Testing Your Setup

On any class card, click **✉ Test Email** to immediately fire a test notification for that class — without waiting for the scheduled time. This is useful to verify your email credentials and HTML template are working correctly.

---

## ❓ Troubleshooting

**App won't open / crashes on launch**
- Make sure all dependencies are installed: `pip install customtkinter schedule requests pystray pillow`
- Check that you're running Python 3.8+

**Emails not sending**
- Confirm you're using a **Gmail App Password**, not your regular Gmail password
- Ensure 2-Step Verification is enabled on your Google account
- Check `~/.class_notifier/notifier.log` for error details

**Telegram messages not arriving**
- Verify your Bot Token and Chat ID are correct
- Make sure you have sent at least one message to your bot on Telegram first
- Confirm the **Enable Telegram** toggle is ON and settings are saved

**Notifications not firing at the right time**
- The app must be running (in tray or open) for the scheduler to work
- Class time is in **24-hour format** — e.g. `21:30` for 9:30 PM
- Check the Logs page to see if jobs are being triggered

**System tray icon not appearing**
- Install `pystray` and `pillow`: `pip install pystray pillow`
- Restart the app after installing

---

## 📁 Project Structure

```
app.py                  ← Single-file application (entire codebase)

~/.class_notifier/
├── config.json         ← Your credentials & settings (auto-created)
├── classes.json        ← Your class schedule (auto-created)
└── notifier.log        ← Activity log (auto-created)
```

---

## 🤝 Contributing

Pull requests are welcome! If you find a bug or have a feature idea, feel free to open an issue.

---

## 📄 License

This project is open source. Feel free to use, modify, and distribute it for personal or educational purposes.

---

*Built with ❤️ using Python, CustomTkinter, and Gmail SMTP.*
