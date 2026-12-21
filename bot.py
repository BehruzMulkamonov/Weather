
import os
import re
import asyncio
import logging
import tempfile
from pathlib import Path

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

import yt_dlp
from faster_whisper import WhisperModel


# ==========================================
#             YOUTUBE AI BOT PRO
# ==========================================

TOKEN = "9146572979:AAFO302PBHn9BsFp0rJMl_dAzJZLVSAI_Jw"

if not TOKEN:
    raise RuntimeError("BOT_TOKEN environment variable topilmadi!")

MAX_FILE_SIZE = 49 * 1024 * 1024

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger(__name__)

# Whisper modeli bir marta yuklanadi
whisper_model = None


def get_whisper():
    global whisper_model

    if whisper_model is None:
        whisper_model = WhisperModel(
            "small",
            device="cpu",
            compute_type="int8"
        )

    return whisper_model


# ==========================================
#              YOUTUBE VALIDATION
# ==========================================

def valid_youtube_url(url):
    pattern = (
        r"(https?://)?(www\.)?"
        r"(youtube\.com/watch\?v=|youtu\.be/|"
        r"youtube\.com/shorts/|youtube\.com/embed/)"
        r"[a-zA-Z0-9_-]+"
    )

    return bool(re.search(pattern, url))


# ==========================================
#                DOWNLOAD
# ==========================================

def download_file(url, folder, mode):

    folder = Path(folder)

    if mode == "video":
        options = {
            "format": "best[height<=480][ext=mp4]/best[height<=480]/best",
            "outtmpl": str(folder / "video.%(ext)s"),
            "merge_output_format": "mp4",
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "restrictfilenames": True,
        }

    else:
        options = {
            "format": "bestaudio/best",
            "outtmpl": str(folder / "audio.%(ext)s"),
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "restrictfilenames": True,
        }

        if mode == "audio":
            options["postprocessors"] = [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }]

    with yt_dlp.YoutubeDL(options) as ydl:
        ydl.download([url])

    if mode == "video":
        files = list(folder.glob("video.*"))
    else:
        files = list(folder.glob("audio.*"))

    if not files:
        raise RuntimeError("Yuklangan fayl topilmadi!")

    file_path = max(files, key=lambda p: p.stat().st_size)

    if file_path.stat().st_size > MAX_FILE_SIZE:
        raise RuntimeError(
            "Fayl 49 MB dan katta. Telegram orqali yuborib bo'lmaydi."
        )

    return str(file_path)


# ==========================================
#             TRANSCRIPTION
# ==========================================

def transcribe_audio(audio_path):

    model = get_whisper()

    segments, info = model.transcribe(
        audio_path,
        beam_size=5,
        vad_filter=True
    )

    result = []

    for segment in segments:
        text = segment.text.strip()

        if text:
            result.append(text)

    return "\n".join(result), info.language


# ==========================================
#                  START
# ==========================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    keyboard = [
        [InlineKeyboardButton(
            "📥 YouTube havola yuborish",
            callback_data="help"
        )],
    ]

    await update.message.reply_text(
        "🎬 YOUTUBE AI BOT PRO\n\n"
        "Assalomu alaykum!\n\n"
        "Menga YouTube video havolasini yuboring.\n\n"
        "Men sizga:\n"
        "🎥 MP4 video\n"
        "🎵 MP3 audio\n"
        "📝 Audio matni\n\n"
        "olishda yordam beraman.\n\n"
        "Boshlash uchun YouTube linkini yuboring.",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


# ==========================================
#             RECEIVE URL
# ==========================================

async def receive_link(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    url = update.message.text.strip()

    if not valid_youtube_url(url):
        await update.message.reply_text(
            "❌ To'g'ri YouTube havolasi yuboring."
        )
        return

    context.user_data["youtube_url"] = url

    keyboard = [
        [
            InlineKeyboardButton(
                "🎥 Video MP4",
                callback_data="video"
            ),
            InlineKeyboardButton(
                "🎵 Audio MP3",
                callback_data="audio"
            )
        ],
        [
            InlineKeyboardButton(
                "📝 Audio → Matn",
                callback_data="transcript"
            )
        ]
    ]

    await update.message.reply_text(
        "✅ Havola qabul qilindi!\n\n"
        "Qaysi xizmatdan foydalanamiz?",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


# ==========================================
#             BUTTON HANDLER
# ==========================================

async def button_handler(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = update.callback_query
    await query.answer()

    action = query.data

    if action == "help":
        await query.message.reply_text(
            "YouTube havolasini chatga yuboring."
        )
        return

    url = context.user_data.get("youtube_url")

    if not url:
        await query.message.reply_text(
            "⚠️ Avval YouTube havolasini yuboring."
        )
        return

    if context.user_data.get("processing"):
        await query.message.reply_text(
            "⏳ Oldingi vazifa hali bajarilmoqda."
        )
        return

    context.user_data["processing"] = True

    status = await query.message.reply_text(
        "⏳ Jarayon boshlandi...\n"
        "Iltimos, kuting."
    )

    try:
        with tempfile.TemporaryDirectory() as temp_dir:

            if action == "video":
                await status.edit_text(
                    "🎥 Video yuklanmoqda..."
                )

                file_path = await asyncio.to_thread(
                    download_file,
                    url,
                    temp_dir,
                    "video"
                )

                await status.edit_text(
                    "📤 Video Telegramga yuborilmoqda..."
                )

                with open(file_path, "rb") as video:
                    await query.message.reply_video(
                        video=video,
                        caption="✅ YouTube video tayyor!"
                    )

            elif action == "audio":
                await status.edit_text(
                    "🎵 Audio tayyorlanmoqda..."
                )

                file_path = await asyncio.to_thread(
                    download_file,
                    url,
                    temp_dir,
                    "audio"
                )

                await status.edit_text(
                    "📤 Audio yuborilmoqda..."
                )

                with open(file_path, "rb") as audio:
                    await query.message.reply_audio(
                        audio=audio,
                        title="YouTube Audio",
                        caption="✅ Audio tayyor!"
                    )

            elif action == "transcript":
                await status.edit_text(
                    "🎧 Audio olinmoqda..."
                )

                file_path = await asyncio.to_thread(
                    download_file,
                    url,
                    temp_dir,
                    "transcript"
                )

                await status.edit_text(
                    "🧠 AI audio nutqini tahlil qilmoqda..."
                )

                transcript, language = await asyncio.to_thread(
                    transcribe_audio,
                    file_path
                )

                if not transcript:
                    await status.edit_text(
                        "⚠️ Audio ichidan nutq aniqlanmadi."
                    )
                    return

                await status.edit_text(
                    f"✅ Transkripsiya tayyor!\n"
                    f"Aniqlangan til: {language}"
                )

                # Telegram xabar limiti uchun bo'laklash
                chunks = [
                    transcript[i:i + 3500]
                    for i in range(0, len(transcript), 3500)
                ]

                for index, chunk in enumerate(chunks, 1):
                    await query.message.reply_text(
                        f"📝 Matn ({index}/{len(chunks)}):\n\n"
                        f"{chunk}"
                    )

    except Exception as error:
        logger.exception("Bot xatoligi")

        await status.edit_text(
            "❌ Xatolik yuz berdi.\n\n"
            f"{str(error)[:700]}\n\n"
            "Qayta urinib ko'ring."
        )

    finally:
        context.user_data["processing"] = False


# ==========================================
#                 ERROR
# ==========================================

async def error_handler(update, context):

    logger.error(
        "Telegram bot xatoligi",
        exc_info=context.error
    )


# ==========================================
#                  MAIN
# ==========================================

def main():

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))

    app.add_handler(
        CallbackQueryHandler(button_handler)
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            receive_link
        )
    )

    app.add_error_handler(error_handler)

    print("=" * 45)
    print("YOUTUBE AI BOT PRO IS RUNNING")
    print("=" * 45)

    app.run_polling(
        drop_pending_updates=True
    )


if __name__ == "__main__":
    main()
