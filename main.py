import json
import logging
import os
from pathlib import Path
from typing import Any

from aiohttp import web
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.types import (
    ChatJoinRequest,
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

# =========================
# LOGGING
# =========================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

# =========================
# ENV & ADMIN SOZLAMALARI
# =========================
BOT_TOKEN = os.getenv("BOT_TOKEN")
RENDER_EXTERNAL_URL = os.getenv("RENDER_EXTERNAL_URL")
WEBHOOK_PATH = "/telegram-webhook"
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "kino-bot-secret-2026")
JOIN_REQUESTS_FILE = Path(os.getenv("JOIN_REQUESTS_FILE", "join_requests.json"))

# Render Environment'da ADMIN_ID bo'lsa shuni oladi, bo'lmasa pastdagi sonni ishlatadi
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))  # <-- Masalan: "123456789" o'rniga o'z ID'ingizni qo'ying

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN topilmadi!")

if not RENDER_EXTERNAL_URL:
    raise RuntimeError("RENDER_EXTERNAL_URL topilmadi!")

WEBHOOK_URL = f"{RENDER_EXTERNAL_URL.rstrip('/')}{WEBHOOK_PATH}"

# =========================
# KANAL & INSTAGRAM SOZLAMALARI
# =========================
CHANNELS: list[dict[str, Any]] = [
    {
        "badge": "1️⃣ ⚡️",
        "url": "https://t.me/+8ibfJL_Q_FU5YzEy",
        "id": -1003973741534,
        "request_only": False,
    },
    {
        "badge": "2️⃣ 🔥",
        "url": "https://t.me/+I55yoIA3bYhmZDBi",
        "id": -1004406015595,
        "request_only": False,
    },
    {
        "badge": "3️⃣ 🚀",
        "url": "https://t.me/+sM26oXYrgUZiZTA6",
        "id": -1005845321121,
        "request_only": True,
    },
    {
        "badge": "4️⃣ 💎",
        "url": "https://t.me/+mCeUSnCf9Sc4YjEy",
        "id": -1006068695902,
        "request_only": True,
    },
]

INSTAGRAM_URL = "https://www.instagram.com/_kinochibola7?jplx=cGFtZ24wc2VwenQy"
TARGET_CHANNEL = "@kinooooooolar"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


# =========================
# JOIN REQUEST SAQLASH (JSON)
# =========================
def load_join_requests() -> dict[int, set[int]]:
    if not JOIN_REQUESTS_FILE.exists():
        return {}
    try:
        raw = json.loads(JOIN_REQUESTS_FILE.read_text(encoding="utf-8"))
        return {int(uid): {int(cid) for cid in cids} for uid, cids in raw.items()}
    except Exception as exc:
        logger.error("join_requests.json o'qishda xatolik: %s", exc)
        return {}


def save_join_requests(data: dict[int, set[int]]) -> None:
    try:
        serializable = {str(uid): sorted(cids) for uid, cids in data.items() if cids}
        JOIN_REQUESTS_FILE.write_text(
            json.dumps(serializable, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as exc:
        logger.error("join_requests.json yozishda xatolik: %s", exc)


JOIN_REQUESTS: dict[int, set[int]] = load_join_requests()


def record_join_request(user_id: int, chat_id: int) -> None:
    user_chats = JOIN_REQUESTS.setdefault(user_id, set())
    if chat_id not in user_chats:
        user_chats.add(chat_id)
        save_join_requests(JOIN_REQUESTS)


def remove_join_request(user_id: int, chat_id: int) -> None:
    user_chats = JOIN_REQUESTS.get(user_id)
    if user_chats and chat_id in user_chats:
        user_chats.discard(chat_id)
        if not user_chats:
            JOIN_REQUESTS.pop(user_id, None)
        save_join_requests(JOIN_REQUESTS)


# =========================
# ADMIN BILDIRISHNOMALARI
# =========================
def format_user_info(user: types.User) -> str:
    username = f"@{user.username}" if user.username else "yo'q"
    return (
        f"👤 <b>Ism:</b> {user.full_name}\n"
        f"🔗 <b>Username:</b> {username}\n"
        f"🆔 <b>ID:</b> <code>{user.id}</code>"
    )


async def notify_admin(text: str) -> None:
    if not ADMIN_ID:
        return
    try:
        await bot.send_message(chat_id=ADMIN_ID, text=text, parse_mode="HTML")
    except Exception as exc:
        logger.warning("Adminga xabar yuborilmadi: %s", exc)


# =========================
# OBUNA TEKSHIRISH & KLAVIATURA
# =========================
async def check_user_subscriptions(user_id: int) -> list[dict[str, Any]]:
    unsubscribed: list[dict[str, Any]] = []
    user_requests = JOIN_REQUESTS.get(user_id, set())

    for channel in CHANNELS:
        ch_id = channel["id"]

        if ch_id in user_requests:
            continue

        try:
            member = await bot.get_chat_member(chat_id=ch_id, user_id=user_id)
            if member.status in {"left", "kicked"}:
                unsubscribed.append(channel)
        except Exception as exc:
            logger.error("Kanalni tekshirishda xatolik (%s / %s): %s", channel["badge"], ch_id, exc)
            unsubscribed.append(channel)

    return unsubscribed


def build_subscription_keyboard(unsubscribed_channels: list[dict[str, Any]]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for ch in unsubscribed_channels:
        action_text = "so'rov yuborish" if ch.get("request_only") else "a'zo bo'lish"
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{ch['badge']} — {action_text}",
                    url=ch["url"],
                )
            ]
        )
    if INSTAGRAM_URL:
        rows.append(
            [
                InlineKeyboardButton(
                    text="📸 Instagram — follow bo'lish",
                    url=INSTAGRAM_URL,
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="✅ Tekshirish", callback_data="check_sub")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# =========================
# HANDLERS
# =========================
@dp.chat_join_request()
async def process_join_request(event: ChatJoinRequest) -> None:
    record_join_request(event.from_user.id, event.chat.id)
    logger.info("Join request qabul qilindi: user=%s, chat=%s", event.from_user.id, event.chat.id)


@dp.chat_member()
async def process_chat_member_update(event: ChatMemberUpdated) -> None:
    new_status = event.new_chat_member.status
    user_id = event.from_user.id
    chat_id = event.chat.id

    if new_status in {"member", "administrator", "creator", "left", "kicked"}:
        remove_join_request(user_id, chat_id)


@dp.my_chat_member()
async def process_my_chat_member(event: ChatMemberUpdated) -> None:
    if event.chat.type != "private" or not event.from_user:
        return
    if event.from_user.id == ADMIN_ID:
        return

    new_status = event.new_chat_member.status
    if new_status == "kicked":
        await notify_admin(
            f"🔴 <b>Bot bloklandi</b>\n\n"
            f"{format_user_info(event.from_user)}"
        )
    elif new_status == "member":
        await notify_admin(
            f"🔵 <b>Bot qayta faollashtirildi</b>\n\n"
            f"{format_user_info(event.from_user)}"
        )


@dp.message(Command("start"))
async def start_handler(message: types.Message) -> None:
    if not message.from_user:
        return

    if message.from_user.id != ADMIN_ID:
        await notify_admin(
            f"🟢 <b>/start bosildi</b>\n\n"
            f"{format_user_info(message.from_user)}"
        )

    unsubbed = await check_user_subscriptions(message.from_user.id)

    if not unsubbed:
        await message.answer(
            "🎬 <b>Kino kodini yuboring!</b> ⚡️\n"
            "Masalan: <code>3</code>",
            parse_mode="HTML",
        )
        return

    await message.answer(
        "🔒 <b>Davom etish uchun quyidagilarni bajaring:</b>\n"
        "<i>So'ngra «✅ Tekshirish» tugmasini bosing.</i>",
        reply_markup=build_subscription_keyboard(unsubbed),
        parse_mode="HTML",
    )


@dp.callback_query(F.data == "check_sub")
async def check_subscription_callback(callback: types.CallbackQuery) -> None:
    if not callback.from_user or not callback.message:
        return

    unsubbed = await check_user_subscriptions(callback.from_user.id)

    if unsubbed:
        await callback.answer("Bularga ham a'zo bo'ling! 👇", show_alert=False)
        try:
            await callback.message.edit_text(
                "⚠️ <b>Bularga ham a'zo bo'ling:</b>\n"
                "<i>Qolganlarini bajargach, yana «✅ Tekshirish» tugmasini bosing.</i>",
                reply_markup=build_subscription_keyboard(unsubbed),
                parse_mode="HTML",
            )
        except Exception:
            pass
        return

    await callback.answer("Tasdiqlandi! ✅")
    try:
        await callback.message.delete()
    except Exception:
        pass

    await callback.message.answer(
        "✅ <b>Tasdiqlandi! Endi kino kodini yuboring:</b> 🍿\n"
        "Masalan: <code>3</code>",
        parse_mode="HTML",
    )


@dp.message(F.text)
async def search_movie_handler(message: types.Message) -> None:
    if not message.from_user or not message.text:
        return

    unsubbed = await check_user_subscriptions(message.from_user.id)
    if unsubbed:
        await message.answer(
            "⚠️ <b>Bularga ham a'zo bo'ling:</b>",
            reply_markup=build_subscription_keyboard(unsubbed),
            parse_mode="HTML",
        )
        return

    code = message.text.strip()
    if not code.isdigit():
        await message.answer(
            "🔢 Faqat raqamdan iborat kino kodini yuboring (masalan: <code>3</code>).",
            parse_mode="HTML",
        )
        return

    status_msg = await message.answer("🔎 <i>Kino yuborilmoqda...</i>", parse_mode="HTML")

    try:
        await bot.copy_message(
            chat_id=message.chat.id,
            from_chat_id=TARGET_CHANNEL,
            message_id=int(code),
        )
        try:
            await status_msg.delete()
        except Exception:
            pass
    except Exception as exc:
        logger.warning("Kino topilmadi yoki nusxalanmadi (code=%s): %s", code, exc)
        await status_msg.edit_text(
            f"❌ <b>«{code}» kodi bo'yicha kino topilmadi.</b>",
            parse_mode="HTML",
        )


# =========================
# PING & WEBHOOK LIFECYCLE
# =========================
async def handle_ping(request: web.Request) -> web.Response:
    return web.Response(text="OK", status=200)


async def on_startup(bot: Bot) -> None:
    try:
        await bot.set_my_description(
            "🎬 Kino kodini yuboring va darhol tomosha qiling! ⚡️"
        )
        await bot.set_my_short_description(
            "🎬 Kod bo'yicha tezkor kinolar boti ⚡️"
        )
    except Exception as exc:
        logger.error("Bot tavsifini o'rnatishda xatolik: %s", exc)

    await bot.set_webhook(
        url=WEBHOOK_URL,
        secret_token=WEBHOOK_SECRET,
        allowed_updates=[
            "message",
            "callback_query",
            "chat_join_request",
            "chat_member",
            "my_chat_member",
        ],
        drop_pending_updates=False,
    )
    logger.info("Webhook o'rnatildi: %s", WEBHOOK_URL)


async def on_shutdown(bot: Bot) -> None:
    await bot.session.close()


dp.startup.register(on_startup)
dp.shutdown.register(on_shutdown)

app = web.Application()
app.router.add_route("*", "/", handle_ping)

SimpleRequestHandler(
    dispatcher=dp,
    bot=bot,
    secret_token=WEBHOOK_SECRET,
).register(app, path=WEBHOOK_PATH)

setup_application(app, dp, bot=bot)

if __name__ == "__main__":
    port = int(os.getenv("PORT", "10000"))
    web.run_app(app, host="0.0.0.0", port=port)
