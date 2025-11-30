import asyncio
import os
from io import BytesIO
from dataclasses import dataclass
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BufferedInputFile  # если ещё не импортирован

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import CommandStart
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    BufferedInputFile,
)
from PIL import Image, ImageDraw, ImageFont, ImageOps

# ==========================
# НАСТРОЙКИ
# ==========================
BOT_TOKEN = os.getenv("BOT_TOKEN", "8250092211:AAF_Cm9ZSDbVLJm1NI3qezoZoVM9ut8iPcA")

TEMPLATE_PATH = "template.png"                  # картинка №1
FONT_PATH = "fonts/Montserrat-Bold.ttf"         # TTF-шрифт
BASE_FONT_SIZE = 120                            # базовый размер шрифта

# Карта цветов (RGB)
COLOR_MAP = {
    "black":      (0, 0, 0),
    "purple":     (138, 43, 226),
    "red":        (220, 20, 60),
    "pink":       (255, 105, 180),
    "white":      (255, 255, 255),
    "blue":       (0, 0, 205),
    "light_blue": (30, 144, 255),
}

BUTTONS = [
    ("⚫ Чёрный", "black"),
    ("🟣 Фиолетовый", "purple"),
    ("🔴 Красный", "red"),
    ("🌸 Розовый", "pink"),
    ("⚪ Белый", "white"),
    ("🔵 Синий", "blue"),
    ("💎 Голубой", "light_blue"),
]

router = Router()


# ==========================
# МОДЕЛЬ СЕССИИ (опц.)
# ==========================
@dataclass
class Job:
    nick: str


# ==========================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ==========================

def _prepare_nick(raw: str) -> str:
    raw = (raw or "").strip()
    if not raw:
        return "@noname"
    return raw if raw.startswith("@") else f"@{raw}"


def _build_keyboard(nick: str) -> InlineKeyboardMarkup:
    rows, row = [], []
    for i, (title, key) in enumerate(BUTTONS, start=1):
        row.append(InlineKeyboardButton(text=title, callback_data=f"color|{key}|{nick}"))
        if i % 2 == 0:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _load_font(font_size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(FONT_PATH, font_size)
    except Exception:
        # На всякий случай fallback на PIL-шрифт (редко понадобится)
        return ImageFont.load_default()


def _measure_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont):
    # точное измерение текста
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0], bbox[3] - bbox[1]


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * max(0.0, min(1.0, t))


def _rounded_rect(draw: ImageDraw.ImageDraw, xy, radius: int, fill):
    draw.rounded_rectangle(xy, radius=radius, fill=fill)


def _compose_rgba(base: Image.Image, overlay: Image.Image) -> Image.Image:
    return Image.alpha_composite(base.convert("RGBA"), overlay.convert("RGBA"))


# ==========================
# ГЕНЕРАЦИЯ ПРЕВЬЮ
# ==========================

def make_images(nick: str, color_key: str) -> tuple[BytesIO, BytesIO]:
    """
    Возвращает два буфера:
    (картинка №2 — блок без текста, картинка №3 — блок + текст).
    """
    nick = _prepare_nick(nick)

    # 1) база
    base = Image.open(TEMPLATE_PATH).convert("RGBA")
    base = ImageOps.exif_transpose(base)  # корректируем ориентацию
    W, H = base.size

    # 2) типографика
    font = _load_font(BASE_FONT_SIZE)
    d0 = ImageDraw.Draw(base)
    text_w, text_h = _measure_text(d0, nick, font)

    # Пэддинги относительно высоты шрифта
    pad_x = int(text_h * 0.7)
    pad_y = int(text_h * 0.42)

    # -------- Адаптация формы блока под длину ника --------
    # Чем длиннее ник, тем уже (по высоте) и длиннее (по ширине) «таблетка».
    # Нормируем длину [0..1] ~ [короткий..длинный]
    n = max(1, len(nick) - 1)  # без '@'
    t = (n - 6) / 16.0  # ~ от 6 до 22 символов
    t = max(0.0, min(1.0, t))

    # минимальная/максимальная ширина блока как доля ширины картинки
    min_w = int(_lerp(0.58, 0.42, t) * W)           # короткий -> шире, длинный -> уже
    max_w = int(_lerp(0.92, 0.85, t) * W)           # слегка ограничиваем

    # базовые размеры
    block_w = text_w + 2 * pad_x
    block_h = text_h + 2 * pad_y

    # подгоняем
    block_w = max(min_w, min(block_w, max_w))
    # высоту делаем чуть меньше для длинных ников (узкая таблетка),
    # но не меньше базовой, чтобы текст не упёрся.
    target_h = int(block_h * _lerp(1.00, 0.90, t))
    block_h = max(block_h, target_h)

    # позиция блока
    bottom_margin = int(0.09 * H)
    x0 = (W - block_w) // 2
    x1 = x0 + block_w
    y1 = H - bottom_margin
    y0 = y1 - block_h

    # скругление
    radius = int(block_h * 0.40)

    # Цвет блока 50% прозрачности
    rgb = COLOR_MAP.get(color_key, (0, 0, 0))
    fill_color = (*rgb, 102)  # alpha=128 (~50%)

    # 3) рисуем «картинку №2» — только блок
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw_ov = ImageDraw.Draw(overlay)
    _rounded_rect(draw_ov, (x0, y0, x1, y1), radius=radius, fill=fill_color)

    img2 = _compose_rgba(base, overlay)

    # 4) рисуем «картинку №3» — блок + текст
    img3 = img2.copy()
    d = ImageDraw.Draw(img3)

    # цвет текста: для белого блока — чёрный, иначе — белый
    text_color = (10, 10, 10, 255) if color_key == "white" else (255, 255, 255, 255)

    # лёгкая тень для читаемости
    tx = x0 + (block_w - text_w) // 2
    ty = y0 + (block_h - text_h) // 2
    d.text((tx, ty), nick, font=font, fill=text_color)

    # 5) упаковка в буферы
    buf2, buf3 = BytesIO(), BytesIO()
    buf2.name, buf3.name = "step2.png", "preview.png"
    img2.convert("RGB").save(buf2, format="PNG", optimize=True)
    img3.convert("RGB").save(buf3, format="PNG", optimize=True)
    buf2.seek(0), buf3.seek(0)
    return buf2, buf3


# ==========================
# ХЕНДЛЕРЫ
# ==========================

@router.message(CommandStart())
async def on_start(message: Message):
    await message.answer(
        "Привет! Отправь мне ник в формате <code>@nickname</code>.\n"
        "Я сделаю превью: добавлю полупрозрачный цветной блок и напишу ник.\n\n"
        "После отправки ника выбери цвет блока на кнопках."
    )


# Разрешим 1..32 символа (буквы/цифры/подчёркивание) после @
@router.message(F.text.regexp(r"^@[\w\d_]{1,32}$"))
async def on_nick(message: Message):
    nick = message.text.strip()
    kb = _build_keyboard(nick)
    await message.answer(
        f"Ник получен: <b>{nick}</b>\nВыбери цвет блока:",
        reply_markup=kb
    )


@router.callback_query(F.data.startswith("color|"))
async def on_color(cb: CallbackQuery):
    try:
        _, color_key, nick = cb.data.split("|", 2)
    except ValueError:
        await cb.answer("Некорректные данные кнопки.", show_alert=True)
        return

    await cb.answer()

    try:
        img2, img3 = make_images(nick, color_key)
    except Exception as e:
        await cb.message.answer(f"Ошибка генерации: {e}")
        return

    # Отправляем «картинку №3» (готовое превью)
    await cb.message.answer_photo(
        photo=BufferedInputFile(img3.getvalue(), filename="preview.png"),
        caption=f"Готово! Превью для <b>{nick}</b>."
    )


# ==========================
# ЗАПУСК
# ==========================
async def main():
    if BOT_TOKEN == "PASTE_YOUR_TELEGRAM_BOT_TOKEN_HERE":
        raise RuntimeError("Укажи токен бота в BOT_TOKEN или через переменную окружения.")

    bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML)
    )
    dp = Dispatcher()
    dp.include_router(router)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
