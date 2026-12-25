import os
import sys
import html
import logging
from datetime import datetime

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes
)

from http.server import HTTPServer, BaseHTTPRequestHandler
import threading


class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain")
        self.end_headers()
        self.wfile.write(b"Audit Bot is Running!")

    def log_message(self, format, *args):
        return  # Silence http logs


def start_health_check_server():
    port = int(os.getenv("PORT", "10000"))
    server = HTTPServer(("0.0.0.0", port), HealthCheckHandler)
    server.serve_forever()


import db

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger("audit_bot")

# Admin Bot Token
AUDIT_BOT_TOKEN = os.getenv("AUDIT_BOT_TOKEN", "8886544302:AAG9u_Xcv_n4mwOSTQzg4i66_F41QpNgN5Y").strip()
try:
    OWNER_ID = int(os.getenv("OWNER_ID", "6416451659").strip())
except ValueError:
    OWNER_ID = 6416451659


def is_owner(user_id: int) -> bool:
    return user_id == OWNER_ID


def get_main_menu():
    keyboard = [
        [
            InlineKeyboardButton("📊 Latest Quiz Report", callback_data="aud_latest"),
        ],
        [
            InlineKeyboardButton("🟢 Present", callback_data="aud_present"),
            InlineKeyboardButton("⏰ Late Joiners", callback_data="aud_late")
        ],
        [
            InlineKeyboardButton("⚠️ Left Mid-way", callback_data="aud_left"),
            InlineKeyboardButton("🔴 Absent", callback_data="aud_absent")
        ],
        [
            InlineKeyboardButton("📜 Recent Quizzes History", callback_data="aud_history")
        ]
    ]
    return InlineKeyboardMarkup(keyboard)


def format_list_message(header_lines: list, items: list, empty_text: str, max_chars: int = 3800) -> str:
    lines = list(header_lines)
    if not items:
        lines.append(empty_text)
        return "\n".join(lines)

    current_len = sum(len(l) + 1 for l in lines)
    shown = 0
    for item in items:
        safe_item = html.escape(str(item))
        if current_len + len(safe_item) + 1 > max_chars:
            remaining = len(items) - shown
            lines.append(f"\n<i>...and {remaining} more members</i>")
            break
        lines.append(safe_item)
        current_len += len(safe_item) + 1
        shown += 1

    return "\n".join(lines)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not is_owner(user.id):
        await update.message.reply_text("⛔ You are not authorized to access this Audit Bot.")
        return

    safe_first = html.escape(str(user.first_name or "Admin"))
    welcome_text = (
        f"👋 <b>Namaste {safe_first}!</b>\n\n"
        f"🤖 <b>Quiz Audit &amp; Attendance Bot Control Panel</b>\n"
        f"Yahan aap apne Quiz group ke members ki live attendance, late joiners, "
        f"aur beech me quiz chhorne walo ka pura audit dekh sakte hain.\n\n"
        f"Niche diye buttons se option select karein 👇"
    )
    await update.message.reply_text(welcome_text, reply_markup=get_main_menu(), parse_mode="HTML")


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user

    if not user or not is_owner(user.id):
        return

    data = query.data
    reports = db.get_latest_quiz_reports(limit=5)
    latest_report = reports[0] if reports else None

    if data == "aud_menu":
        await query.edit_message_text(
            "🤖 <b>Quiz Audit &amp; Attendance Bot Control Panel</b>\n\nNiche diye buttons se option select karein 👇",
            reply_markup=get_main_menu(),
            parse_mode="HTML"
        )
        return

    if not latest_report:
        no_data_text = (
            "⚠️ <b>Abhi koi Quiz Report database me available nahi hai!</b>\n\n"
            "Jab main bot se koi quiz complete hoga, attendance report automatic yahan aa jayegi."
        )
        back_kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Main Menu", callback_data="aud_menu")]])
        await query.edit_message_text(no_data_text, reply_markup=back_kb, parse_mode="HTML")
        return

    rep_data = latest_report.get("report_data", {})
    quiz_name = html.escape(str(latest_report.get("quiz_name", "Quiz")))
    total_q = latest_report.get("total_q", 0)
    ts = latest_report.get("timestamp", 0)
    date_str = datetime.fromtimestamp(ts).strftime("%d %b %Y, %I:%M %p") if ts else "Recent"

    back_kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Main Menu", callback_data="aud_menu")]])

    if data == "aud_latest":
        present = rep_data.get("present", [])
        late = rep_data.get("late", [])
        left = rep_data.get("left_midway", [])
        absent = rep_data.get("absent", [])

        text = (
            f"📊 <b>LATEST QUIZ ATTENDANCE OVERVIEW</b>\n"
            f"────────────────────────────\n"
            f"📝 <b>Quiz:</b> {quiz_name}\n"
            f"🕒 <b>Date:</b> {date_str}\n"
            f"❓ <b>Questions:</b> {total_q}\n\n"
            f"🟢 <b>Present (Full):</b> {len(present)} members\n"
            f"⏰ <b>Late Joiners:</b> {len(late)} members\n"
            f"⚠️ <b>Left Mid-way:</b> {len(left)} members\n"
            f"🔴 <b>Absent:</b> {len(absent)} members\n\n"
            f"<i>Kisi category ki poori list dekhne ke liye menu se button select karein.</i>"
        )
        await query.edit_message_text(text, reply_markup=get_main_menu(), parse_mode="HTML")

    elif data == "aud_present":
        present = rep_data.get("present", [])
        header = [f"🟢 <b>PRESENT MEMBERS ({len(present)})</b>", f"📝 <b>Quiz:</b> {quiz_name}", "────────────────────────────"]
        text = format_list_message(header, present, "• Koi nahi")
        await query.edit_message_text(text, reply_markup=back_kb, parse_mode="HTML")

    elif data == "aud_late":
        late = rep_data.get("late", [])
        header = [f"⏰ <b>LATE JOINERS ({len(late)})</b>", f"📝 <b>Quiz:</b> {quiz_name}", "────────────────────────────"]
        text = format_list_message(header, late, "• Koi member late nahi aaya! 🎉")
        await query.edit_message_text(text, reply_markup=back_kb, parse_mode="HTML")

    elif data == "aud_left":
        left = rep_data.get("left_midway", [])
        header = [f"⚠️ <b>LEFT MID-WAY ({len(left)})</b>", f"📝 <b>Quiz:</b> {quiz_name}", "────────────────────────────"]
        text = format_list_message(header, left, "• Kisi ne bhi bich me quiz nahi chhora! 👏")
        await query.edit_message_text(text, reply_markup=back_kb, parse_mode="HTML")

    elif data == "aud_absent":
        absent = rep_data.get("absent", [])
        header = [f"🔴 <b>ABSENT MEMBERS ({len(absent)})</b>", f"📝 <b>Quiz:</b> {quiz_name}", "────────────────────────────"]
        text = format_list_message(header, absent, "• Sabhi members ne attend kiya! 🌟")
        await query.edit_message_text(text, reply_markup=back_kb, parse_mode="HTML")

    elif data == "aud_history":
        lines = ["📜 <b>RECENT QUIZZES HISTORY</b>", "────────────────────────────"]
        for idx, r in enumerate(reports, 1):
            q_name = html.escape(str(r.get("quiz_name", "Quiz")))
            r_ts = r.get("timestamp", 0)
            d_str = datetime.fromtimestamp(r_ts).strftime("%d/%m %I:%M%p") if r_ts else "N/A"
            r_data = r.get("report_data", {})
            p_cnt = len(r_data.get("present", [])) + len(r_data.get("late", []))
            lines.append(f"{idx}. <b>{q_name}</b> ({d_str}) - {p_cnt} attended")
        lines.append("\n<i>Latest quiz report dekhne ke liye Main Menu jayein.</i>")
        await query.edit_message_text("\n".join(lines), reply_markup=back_kb, parse_mode="HTML")


def main():
    print("🚀 Starting Web Health Check Server for Render...", flush=True)
    t = threading.Thread(target=start_health_check_server, daemon=True)
    t.start()

    print("🚀 Starting Audit & Attendance Bot...", flush=True)
    app = ApplicationBuilder().token(AUDIT_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("report", start_command))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
