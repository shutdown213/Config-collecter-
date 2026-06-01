import re
import requests
import os
import asyncio
import httpx
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, CallbackQueryHandler

# ==================== توکن ربات (مستقیم) ====================
TOKEN = "8928906189:AAGkzRM6qBtvXq6iTl0j6gLM97oyZA2czX0"
BOT_USERNAME = "@ConfigggCollectorBot"

# آدرس‌های تست برای پینگ
TEST_URLS = [
    "https://www.google.com/gen_204",
    "https://cloudflare.com/cdn-cgi/trace",
    "https://www.microsoft.com/en-us/robots.txt"
]

# ==================== توابع تست پینگ ====================
async def check_config_via_proxy(config_line: str) -> bool:
    if not (config_line.startswith(("vless://", "vmess://", "trojan://", "ss://"))):
        return False
    try:
        from urllib.parse import urlparse
        parsed = urlparse(config_line)
        hostname = parsed.hostname
        port = parsed.port
        if not hostname or not port:
            return False
        proxy_url = f"socks5://{hostname}:{port}"
        async with httpx.AsyncClient(proxies=proxy_url, timeout=httpx.Timeout(10.0), verify=False) as client:
            for test_url in TEST_URLS:
                try:
                    response = await client.get(test_url, follow_redirects=True)
                    if 200 <= response.status_code < 300 or response.status_code == 204:
                        return True
                except:
                    continue
            return False
    except:
        return False

# ==================== استخراج لینک از متن ====================
def extract_all_links(text: str):
    lines = text.replace('\r', '\n').split('\n')
    all_links = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        http_pos = line.find('http')
        if http_pos != -1:
            remaining = line[http_pos:]
            for sep in [' ', ',', '(', ')', '\t']:
                if sep in remaining:
                    remaining = remaining.split(sep)[0]
            potential_link = remaining.strip()
            if 'github.com' in potential_link or 'raw.githubusercontent.com' in potential_link:
                all_links.append(potential_link)
        direct_pattern = r'(vless://|vmess://|trojan://|ss://|socks://)[^\s]+'
        direct_matches = re.findall(direct_pattern, line)
        for match in direct_matches:
            start = line.find(match)
            if start != -1:
                end = start
                while end < len(line) and line[end] not in ' \t\n\r,)]}':
                    end += 1
                full_link = line[start:end]
                all_links.append(full_link)
    seen = set()
    unique = []
    for link in all_links:
        if link not in seen:
            seen.add(link)
            unique.append(link)
    return unique

# ==================== تبدیل لینک گیت‌هاب به raw ====================
def get_raw_url(url: str) -> str:
    if "raw.githubusercontent.com" in url:
        return url
    if "github.com" not in url:
        return url
    if "/blob/" in url:
        return url.replace("github.com", "raw.githubusercontent.com").replace("/blob/", "/")
    elif "/tree/" in url:
        return url.replace("github.com", "raw.githubusercontent.com").replace("/tree/", "/")
    else:
        parts = url.split("/")
        if len(parts) >= 5:
            user = parts[3]
            repo = parts[4]
            branch = parts[6] if len(parts) > 6 else "main"
            file_path = "/".join(parts[7:])
            return f"https://raw.githubusercontent.com/{user}/{repo}/{branch}/{file_path}"
    return url

# ==================== دریافت محتوای فایل ====================
def fetch_file_content(url: str):
    raw_url = get_raw_url(url)
    try:
        response = requests.get(raw_url, timeout=15)
        if response.status_code == 200:
            return response.text, None
        else:
            return None, f"HTTP {response.status_code}"
    except Exception as e:
        return None, str(e)

# ==================== پردازش اصلی ====================
async def process_links(links, update=None):
    result_lines_all = []
    result_lines_alive_only = []
    report = []
    success_count = 0
    fail_count = 0
    alive_count = 0
    dead_count = 0

    for i, link in enumerate(links, 1):
        if update:
            await update.message.reply_text(f"📥 {i}/{len(links)}: در حال پردازش...")
        if link.startswith(('vless://', 'vmess://', 'trojan://', 'ss://')):
            result_lines_all.append(f"# ========== لینک مستقیم {i} ==========")
            is_alive = await check_config_via_proxy(link)
            if is_alive:
                result_lines_all.append(f"[✅ زنده] {link}")
                result_lines_alive_only.append(link)
                alive_count += 1
            else:
                result_lines_all.append(f"[❌ مرده] {link}")
                dead_count += 1
            result_lines_all.append("")
            success_count += 1
            report.append(f"✅ لینک مستقیم {i}: موفق")
            continue
        content, error = fetch_file_content(link)
        if content is None:
            fail_count += 1
            report.append(f"❌ خطا در {link}: {error}")
            continue
        result_lines_all.append(f"# ========== فایل {i}: {link} ==========")
        lines = content.split('\n')
        file_alive = 0
        file_dead = 0
        for line in lines:
            line = line.strip()
            if line and line.startswith(('vless://', 'vmess://', 'trojan://', 'ss://')):
                is_alive = await check_config_via_proxy(line)
                if is_alive:
                    result_lines_all.append(f"[✅ زنده] {line}")
                    result_lines_alive_only.append(line)
                    file_alive += 1
                else:
                    result_lines_all.append(f"[❌ مرده] {line}")
                    file_dead += 1
            elif line and not line.startswith('#'):
                result_lines_all.append(line)
        result_lines_all.append("")
        success_count += 1
        alive_count += file_alive
        dead_count += file_dead
        report.append(f"✅ فایل {i}: موفق (زنده: {file_alive} | مرده: {file_dead})")
    final_text_all = "\n".join(result_lines_all)
    final_text_alive = "\n".join(result_lines_alive_only)
    return final_text_all, final_text_alive, success_count, fail_count, alive_count, dead_count, report

# ==================== دستور start با دکمه ====================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("📖 راهنما", callback_data="help")],
        [InlineKeyboardButton("ℹ️ درباره ربات", callback_data="about")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(
        "✨ **به ربات حرفه‌ای کانفیگ V2Ray خوش آمدید!** ✨\n\n"
        "⚡ **من می‌توانم:**\n"
        "• لینک فایل‌های گیت‌هاب (عادی و خام) را دریافت کنم.\n"
        "• لینک مستقیم کانفیگ (`vless://`, `vmess://`, ...) را قبول کنم.\n"
        "• هر کانفیگ را با ارسال درخواست به Google, Cloudflare, Microsoft تست کنم.\n"
        "• **دو فایل** به شما بدهم: یکی با برچسب زنده/مرده و یکی فقط کانفیگ‌های زنده.\n\n"
        "📌 **نحوه استفاده:**\n"
        "لینک‌های خود را در یک پیام (هر لینک در یک خط) بفرستید.\n"
        "در گروه، ربات را منشن کنید: `@ConfigggCollectorBot`\n\n"
        "🔽 **برای اطلاعات بیشتر، دکمه راهنما را بزنید.**",
        parse_mode="Markdown",
        reply_markup=reply_markup
    )

# ==================== راهنما ====================
async def help_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    help_text = (
        "📖 **راهنمای کامل ربات** 📖\n\n"
        "✅ **لینک‌های مجاز:**\n"
        "• `https://github.com/user/repo/blob/main/file.txt`\n"
        "• `https://raw.githubusercontent.com/user/repo/main/file.txt`\n"
        "• `vless://...` , `vmess://...` , `trojan://...` , `ss://...`\n\n"
        "✅ **نحوه ارسال:**\n"
        "می‌توانید چندین لینک را در یک پیام، هر کدام در یک خط مجزا بفرستید.\n\n"
        "✅ **تست زنده بودن:**\n"
        "ربات از طریق خود کانفیگ به آدرس‌های زیر درخواست می‌دهد:\n"
        "• `https://www.google.com/gen_204`\n"
        "• `https://cloudflare.com/cdn-cgi/trace`\n"
        "• `https://www.microsoft.com/en-us/robots.txt`\n"
        "اگر حداقل یکی از آن‌ها پاسخ دهد، کانفیگ **زنده** محسوب می‌شود.\n\n"
        "✅ **خروجی:**\n"
        "• فایل اول: همه کانفیگ‌ها همراه با برچسب.\n"
        "• فایل دوم: فقط لینک‌های زنده (خام) – قابل import در V2RayNG.\n\n"
        "✅ **گروه:**\n"
        "ربات را ادمین کنید و سپس با منشن `@ConfigggCollectorBot` از آن استفاده کنید.\n\n"
        "✅ **ارسال خودکار:**\n"
        "هر روز ساعت ۸ صبح UTC (≈ ۱۱:۳۰ صبح ایران) دو فایل در گروه ارسال می‌شود.\n\n"
        "❓ **سوالی دارید؟** بپرسید!"
    )
    keyboard = [[InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_start")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await query.edit_message_text(text=help_text, parse_mode="Markdown", reply_markup=reply_markup)

# ==================== درباره ربات ====================
async def about_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    about_text = (
        "ℹ️ **درباره ربات**\n\n"
        "🚀 **نسخه:** 3.2.0\n"
        "👨‍💻 **توسعه‌دهنده:** Hesam\n"
        "⚙️ **فناوری‌ها:** Python, Telegram Bot API, httpx, asyncio\n"
        "📅 **آخرین به‌روزرسانی:** خرداد ۱۴۰۴\n"
        "✨ **ویژگی ویژه:** تست زنده بودن کانفیگ با سه آدرس مختلف و تایم‌اوت ۱۰ ثانیه\n\n"
        "🙏 **از اینکه از ربات استفاده می‌کنید سپاسگزاریم!**"
    )
    keyboard = [[InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_start")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await query.edit_message_text(text=about_text, parse_mode="Markdown", reply_markup=reply_markup)

# ==================== بازگشت به استارت ====================
async def back_to_start_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await start(update, context)

# ==================== پردازش پیام کاربر ====================
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.chat.type in ["group", "supergroup"]:
        if not BOT_USERNAME in update.message.text:
            return
    text = update.message.text
    links = extract_all_links(text)
    if not links:
        await update.message.reply_text(
            "❌ **هیچ لینک معتبری یافت نشد.**\n"
            "لطفاً لینک گیت‌هاب یا لینک مستقیم کانفیگ بفرستید.\n"
            "مثال: `https://raw.githubusercontent.com/user/repo/main/file.txt`"
        )
        return
    await update.message.reply_text(f"🔍 **{len(links)} لینک پیدا شد. در حال پردازش...**")
    all_text, alive_text, success, fail, alive, dead, report = await process_links(links, update)
    if not all_text.strip():
        await update.message.reply_text("⚠️ **هیچ محتوایی دریافت نشد.** لطفاً لینک‌ها را بررسی کنید.")
        return
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    filename_all = f"configs_all_{timestamp}.txt"
    filename_alive = f"configs_alive_{timestamp}.txt"
    with open(filename_all, "w", encoding="utf-8") as f:
        f.write(all_text)
    with open(filename_alive, "w", encoding="utf-8") as f:
        f.write(alive_text)
    with open(filename_all, "rb") as f1, open(filename_alive, "rb") as f2:
        await update.message.reply_document(
            document=f1,
            filename=filename_all,
            caption=(
                f"📦 **فایل کامل (با برچسب)**\n"
                f"✅ لینک‌های موفق: {success}\n"
                f"❌ لینک‌های ناموفق: {fail}\n"
                f"🔵 کانفیگ‌های زنده: {alive}\n"
                f"🔴 کانفیگ‌های مرده: {dead}\n"
                f"📊 مجموع کانفیگ‌ها: {alive + dead}"
            )
        )
        await update.message.reply_document(
            document=f2,
            filename=filename_alive,
            caption="✨ **فقط کانفیگ‌های زنده** – آماده import در V2RayNG"
        )
    os.remove(filename_all)
    os.remove(filename_alive)
    error_reports = [r for r in report if "❌" in r]
    if error_reports:
        await update.message.reply_text("📋 **گزارش خطاها:**\n" + "\n".join(error_reports[:5]))

# ==================== اجرای اصلی ====================
if __name__ == "__main__":
    print("🚀 ربات در حال راه‌اندازی...")
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(help_callback, pattern="^help$"))
    app.add_handler(CallbackQueryHandler(about_callback, pattern="^about$"))
    app.add_handler(CallbackQueryHandler(back_to_start_callback, pattern="^back_to_start$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.run_polling()