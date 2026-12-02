"""Бот RainyGram в НАСТОЯЩЕМ Telegram: привязка аккаунта, коды входа, покупка звёзд RainyGram за Telegram Stars.

Запуск (где угодно, где открыт api.telegram.org и есть доступ к серверу RainyGram):
    pip install -r requirements.txt
    cp .env.example .env  и заполни (или задай переменные окружения):
    BOT_TOKEN=...                     # от @BotFather
    RG_SERVER=https://rg.scme.su:8099
    RG_BRIDGE_SECRET=...              # тот же, что TG_BRIDGE_SECRET у сервера (32+ случайных символа)
    ADMIN_IDS=123456789               # твой Telegram id (через запятую), для /refund
    python3 tools/tg_bridge_bot.py
"""
import asyncio
import html
import logging
import os
import sys

import aiohttp
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (BotCommand, ErrorEvent, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton,
                           LabeledPrice, Message, PreCheckoutQuery, ReplyKeyboardMarkup)

def _load_env():
    """Переменные из .env рядом со скриптом (если есть). Уже заданные в окружении не перетираются."""
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(p):
        return
    for line in open(p, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("rg-bot")

TOKEN = os.environ.get("BOT_TOKEN", "")
SERVER = os.environ.get("RG_SERVER", "").rstrip("/")
SECRET = os.environ.get("RG_BRIDGE_SECRET", "")
ADMINS = {int(x) for x in os.environ.get("ADMIN_IDS", "").replace(" ", "").split(",") if x}
if not TOKEN or not SERVER or len(SECRET) < 16:
    sys.exit("Нужны переменные BOT_TOKEN, RG_SERVER и RG_BRIDGE_SECRET (16+ символов). См. начало файла.")

router = Router()
http: aiohttp.ClientSession


class ApiError(Exception):
    pass


async def api(method: str, path: str, **kw):
    try:
        async with http.request(method, SERVER + path, headers={"X-Bridge-Secret": SECRET},
                                timeout=aiohttp.ClientTimeout(total=kw.pop("timeout", 20)), **kw) as r:
            data = await r.json(content_type=None)
            if r.status != 200:
                raise ApiError((data or {}).get("detail") or f"сервер ответил {r.status}")
            return data
    except aiohttp.ClientError as e:
        raise ApiError(f"сервер RainyGram недоступен ({e.__class__.__name__})")


MENU = ReplyKeyboardMarkup(resize_keyboard=True, keyboard=[
    [KeyboardButton(text="📱 Получить номер"), KeyboardButton(text="📋 Мои номера")],
    [KeyboardButton(text="⭐ Купить звёзды"), KeyboardButton(text="💰 Баланс")],
    [KeyboardButton(text="🔗 Привязать аккаунт"), KeyboardButton(text="❓ Помощь")]])

HOW_LINK = ("Как привязать:\n1. Зайди в RainyGram\n2. Напиши боту <b>@RainyGramBot</b> команду <code>/link</code>\n"
            "3. Пришли мне 6 цифр, которые он даст")


@router.message(CommandStart())
async def start(m: Message):
    me = await api("GET", "/bridge/user", params={"tg_id": m.from_user.id})
    if me["linked"]:
        text = (f"Привет! Ты привязан к аккаунту RainyGram <b>{html.escape(me['name'])}</b>.\n"
                f"Баланс: <b>{me['stars']} ⭐</b>\n\nСюда приходят коды входа, тут же покупаются звёзды.")
    else:
        text = ("Привет! Я бот RainyGram 🌧\n\nНет аккаунта? Жми <b>📱 Получить номер</b> — выдам номер для "
                "регистрации, код входа пришлю сюда.\n\nУже есть аккаунт? " + HOW_LINK[0].lower() + HOW_LINK[1:])
    await m.answer(text, reply_markup=MENU)


@router.message(F.text.regexp(r"^\s*\d{6}\s*$"))
async def link(m: Message):
    try:
        me = await api("POST", "/bridge/link", json={"code": m.text.strip(), "tg_id": m.from_user.id,
                                                     "tg_name": m.from_user.full_name})
    except ApiError as e:
        return await m.answer(f"❌ {html.escape(str(e))}")
    await m.answer(f"✅ Привязано к <b>{html.escape(me['name'])}</b>! Баланс: <b>{me['stars']} ⭐</b>", reply_markup=MENU)


@router.message(F.text == "🔗 Привязать аккаунт")
@router.message(Command("link"))
async def link_help(m: Message):
    await m.answer(HOW_LINK)


@router.message(Command("unlink"))
async def unlink(m: Message):
    r = await api("POST", "/bridge/unlink", json={"tg_id": m.from_user.id})
    await m.answer("🔗 Отвязано." if r["ok"] else "Ты и так не привязан.")


@router.message(F.text == "💰 Баланс")
@router.message(Command("balance"))
async def balance(m: Message):
    me = await api("GET", "/bridge/user", params={"tg_id": m.from_user.id})
    if not me["linked"]:
        return await m.answer("Сначала привяжи аккаунт.\n\n" + HOW_LINK)
    await m.answer(f"<b>{html.escape(me['name'])}</b>: {me['stars']} ⭐")


@router.message(F.text == "❓ Помощь")
@router.message(Command("help"))
async def help_(m: Message):
    await m.answer("📱 Получить номер — номер для регистрации в RainyGram, код придёт сюда\n📋 Мои номера\n"
                   "⭐ Купить звёзды — звёзды RainyGram за Telegram Stars\n💰 Баланс\n🔗 Привязать аккаунт — коды "
                   "входа будут приходить сюда\n/unlink — отвязать\n\nВопросы по оплате: /paysupport")


@router.message(Command("paysupport"))
async def paysupport(m: Message):
    await m.answer("По оплате пиши администратору RainyGram. Если звёзды не пришли — пришли сюда чек из Telegram, "
                   "разберёмся и при необходимости вернём Stars.")


# ---------------- номера для регистрации ----------------
@router.message(F.text == "📱 Получить номер")
@router.message(Command("number"))
async def number(m: Message):
    cs = await api("GET", "/bridge/countries")
    rows, row = [], []
    for c in cs:
        row.append(InlineKeyboardButton(text=f"{c['flag']} {c['name']} {c['prefix']}", callback_data=f"num:{c['code']}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    await m.answer("Выбери страну номера:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("num:"))
async def number_pick(c: CallbackQuery):
    try:
        r = await api("POST", "/bridge/number", json={"tg_id": c.from_user.id, "country": c.data.split(":", 1)[1]})
    except ApiError as e:
        return await c.answer(str(e), show_alert=True)
    await c.answer()
    await c.message.edit_text(
        f"📱 Твой номер: <code>{r['phone']}</code>\n\n1. Открой RainyGram и введи этот номер\n"
        f"2. Код для входа придёт сюда\n3. После регистрации аккаунт сам привяжется к этому Telegram\n\n"
        f"Номер закреплён за тобой. Список: 📋 Мои номера")


@router.message(F.text == "📋 Мои номера")
@router.message(Command("numbers"))
async def my_numbers(m: Message):
    ns = await api("GET", "/bridge/numbers", params={"tg_id": m.from_user.id})
    if not ns:
        return await m.answer("Номеров пока нет. Жми 📱 Получить номер")
    lines, kb = [], []
    for n in ns:
        st = f"аккаунт {html.escape(n['name'])}" if n["registered"] else "не зарегистрирован"
        lines.append(f"<code>{n['phone']}</code> — {st}")
        if not n["registered"]:
            kb.append([InlineKeyboardButton(text=f"🗑 Удалить {n['phone']}", callback_data=f"delnum:{n['phone']}")])
    await m.answer("\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=kb) if kb else None)


@router.callback_query(F.data.startswith("delnum:"))
async def number_del(c: CallbackQuery):
    try:
        r = await api("POST", "/bridge/number/delete", json={"tg_id": c.from_user.id, "phone": c.data.split(":", 1)[1]})
    except ApiError as e:
        return await c.answer(str(e), show_alert=True)
    await c.answer("Удалён" if r["ok"] else "Не найден")
    await c.message.delete()


# ---------------- покупка ----------------
@router.message(F.text == "⭐ Купить звёзды")
@router.message(Command("buy"))
async def buy(m: Message):
    me = await api("GET", "/bridge/user", params={"tg_id": m.from_user.id})
    if not me["linked"]:
        return await m.answer("Звёзды зачисляются на аккаунт RainyGram — сначала привяжи его.\n\n" + HOW_LINK)
    ps = await api("GET", "/bridge/packs")
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text=f"{p['rg']} ⭐ RainyGram — {p['xtr']} Stars", callback_data=f"buy:{p['id']}")] for p in ps])
    await m.answer(f"Аккаунт: <b>{html.escape(me['name'])}</b>\nВыбери пакет:", reply_markup=kb)


@router.callback_query(F.data.startswith("buy:"))
async def buy_pack(c: CallbackQuery, bot: Bot):
    pid = c.data.split(":", 1)[1]
    p = next((x for x in await api("GET", "/bridge/packs") if x["id"] == pid), None)
    if not p:
        return await c.answer("Пакет больше не продаётся", show_alert=True)
    await c.answer()
    await bot.send_invoice(c.from_user.id, title=f"{p['rg']} звёзд RainyGram",
                           description=f"Зачисление {p['rg']} ⭐ на твой аккаунт в RainyGram",
                           payload=f"{p['id']}:{c.from_user.id}", currency="XTR",
                           prices=[LabeledPrice(label=f"{p['rg']} ⭐ RainyGram", amount=p["xtr"])])


@router.pre_checkout_query()
async def pre_checkout(q: PreCheckoutQuery):
    try:
        pid, tg = q.invoice_payload.split(":")
        p = next((x for x in await api("GET", "/bridge/packs", timeout=6) if x["id"] == pid), None)
        me = await api("GET", "/bridge/user", params={"tg_id": q.from_user.id}, timeout=6)
        ok = bool(p) and p["xtr"] == q.total_amount and q.currency == "XTR" and int(tg) == q.from_user.id and me["linked"]
    except Exception as e:
        log.warning("pre_checkout: %s", e)
        ok = False
    await q.answer(ok=ok, error_message=None if ok else "Не получилось проверить заказ, попробуй ещё раз")


@router.message(F.successful_payment)
async def paid(m: Message):
    sp = m.successful_payment
    pid = sp.invoice_payload.split(":")[0]
    body = {"tg_id": m.from_user.id, "pack": pid, "paid": sp.total_amount, "currency": sp.currency,
            "charge_id": sp.telegram_payment_charge_id}
    for attempt in range(5):        # оплата уже списана — стараемся зачислить даже при сбоях сети
        try:
            r = await api("POST", "/bridge/credit", json=body)
            return await m.answer(f"✅ Зачислено! Баланс RainyGram: <b>{r['stars']} ⭐</b>")
        except ApiError as e:
            log.error("credit %s попытка %s: %s", body, attempt + 1, e)
            await asyncio.sleep(3 * (attempt + 1))
    for a in ADMINS:
        await m.bot.send_message(a, f"⚠️ Оплата не зачислена: <code>{html.escape(str(body))}</code>")
    await m.answer("⚠️ Оплата прошла, но сервер RainyGram не ответил. Администратор уже в курсе — звёзды зачислим "
                   "вручную или вернём Stars.")


# ---------------- админ ----------------
@router.message(Command("refund"))
async def refund(m: Message, command: CommandObject, bot: Bot):
    if m.from_user.id not in ADMINS:
        return
    args = (command.args or "").split()
    if len(args) != 2:
        return await m.answer("Использование: /refund <tg_id покупателя> <charge_id>")
    tg_id, charge = int(args[0]), args[1]
    await bot.refund_star_payment(user_id=tg_id, telegram_payment_charge_id=charge)
    try:
        r = await api("POST", "/bridge/refunded", json={"charge_id": charge})
        await m.answer(f"Stars вернул, с аккаунта RainyGram списано {r['taken']} ⭐")
    except ApiError as e:
        await m.answer(f"Stars вернул, но на сервере: {html.escape(str(e))}")


@router.error()
async def on_error(ev: ErrorEvent):
    msg = ev.update.message or (ev.update.callback_query.message if ev.update.callback_query else None)
    if isinstance(ev.exception, ApiError):
        text = f"⚠️ {html.escape(str(ev.exception))}"
    else:
        log.exception("ошибка в обработчике", exc_info=ev.exception)
        text = "⚠️ Что-то пошло не так, попробуй ещё раз."
    if msg:
        await msg.answer(text)


# ---------------- коды входа и уведомления с сервера ----------------
async def pump(bot: Bot):
    while True:
        try:
            events = await api("GET", "/bridge/poll", params={"timeout": 25}, timeout=40)
        except ApiError as e:
            log.warning("poll: %s", e)
            await asyncio.sleep(5)
            continue
        for ev in events:
            try:
                if ev["type"] == "code":
                    num = f" для <code>{ev['phone']}</code>" if ev.get("phone") else ""
                    await bot.send_message(ev["tg_id"], f"🔑 Код для входа в RainyGram{num}: <code>{ev['code']}</code>\n\n"
                                                        f"Никому его не сообщай. Если это не ты — просто игнорируй.")
                elif ev["type"] == "text":
                    await bot.send_message(ev["tg_id"], html.escape(ev["text"]))
            except Exception as e:
                log.warning("не доставил %s: %s", ev.get("type"), e)


async def main():
    global http
    http = aiohttp.ClientSession()
    bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    await bot.set_my_commands([BotCommand(command="start", description="Меню"),
                               BotCommand(command="number", description="Получить номер для регистрации"),
                               BotCommand(command="numbers", description="Мои номера"),
                               BotCommand(command="buy", description="Купить звёзды RainyGram"),
                               BotCommand(command="balance", description="Баланс"),
                               BotCommand(command="link", description="Привязать аккаунт"),
                               BotCommand(command="unlink", description="Отвязать"),
                               BotCommand(command="paysupport", description="Вопросы по оплате")])
    dp = Dispatcher()
    dp.include_router(router)
    asyncio.create_task(pump(bot))
    try:
        await dp.start_polling(bot)
    finally:
        await http.close()


if __name__ == "__main__":
    asyncio.run(main())
