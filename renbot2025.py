import os
import asyncio
import logging
from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart, Command
from aiogram.types import Message
import aiosqlite
from aiohttp import web

# === Конфиг (без переменных окружения) ===
TELEGRAM_TOKEN = "8390063057:AAFs8LL9ok5QUUFqEBeGJZ16-LXUoA_-IdM"   # <-- Вставь сюда токен бота от @BotFather
ADMIN_TG_ID = 7575457724                 # <-- Вставь сюда свой Telegram user id (числом)
ADMIN_PASSWORD = "password123"           # <-- Пароль для входа в веб-админку
DB_PATH = "users.db"

# === Инициализация ===
bot = Bot(TELEGRAM_TOKEN)
dp = Dispatcher()

# === БД ===
CREATE_SQL = """
CREATE TABLE IF NOT EXISTS users (
  user_id INTEGER PRIMARY KEY,
  username TEXT,
  first_name TEXT,
  last_name TEXT,
  joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(CREATE_SQL)
        await db.commit()

async def save_user(m: Message):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO users(user_id, username, first_name, last_name) VALUES (?, ?, ?, ?)",
            (m.from_user.id, m.from_user.username, m.from_user.first_name, m.from_user.last_name),
        )
        await db.commit()

# === Хэндлеры бота ===
@dp.message(CommandStart())
async def on_start(m: Message):
    await save_user(m)
    await m.answer("Привет! Я работаю на Render ✅")

@dp.message(Command("stats"))
async def on_stats(m: Message):
    if m.from_user.id != ADMIN_TG_ID:
        return
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(*) FROM users") as cur:
            (count,) = await cur.fetchone()
    await m.answer(f"Пользователей в базе: {count}")

# === Веб-сервер (healthcheck + простая админка) ===
routes = web.RouteTableDef()

def _ok(request: web.Request) -> bool:
    return request.query.get("p") == ADMIN_PASSWORD

@routes.get("/healthz")
async def health(_: web.Request):
    return web.Response(text="ok")

@routes.get("/admin")
async def admin_page(request: web.Request):
    if not _ok(request):
        return web.Response(status=401, text="Unauthorized. Add ?p=PASSWORD")

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT user_id, username, first_name, last_name, joined_at FROM users ORDER BY joined_at DESC") as cur:
            rows = await cur.fetchall()

    html_rows = "".join(
        f"<tr><td>{u}</td><td>{un or ''}</td><td>{fn or ''}</td><td>{ln or ''}</td><td>{ts}</td></tr>"
        for (u, un, fn, ln, ts) in rows
    )
    html = f"""
    <html><head><meta charset="utf-8"><title>Admin</title>
    <style>body{{font-family:system-ui;margin:24px}} table{{border-collapse:collapse}} td,th{{border:1px solid #444;padding:6px}}</style>
    </head><body>
    <h2>Пользователи ({len(rows)})</h2>
    <table><tr><th>ID</th><th>username</th><th>first</th><th>last</th><th>joined</th></tr>{html_rows}</table>
    <h3>Рассылка</h3>
    <form method="POST" action="/admin/broadcast?p={ADMIN_PASSWORD}">
      <textarea name="text" rows="4" cols="60" placeholder="Текст сообщения" required></textarea><br/>
      <button type="submit">Отправить всем</button>
    </form>
    </body></html>
    """
    return web.Response(content_type="text/html", text=html)

@routes.post("/admin/broadcast")
async def admin_broadcast(request: web.Request):
    if not _ok(request):
        return web.Response(status=401, text="Unauthorized")
    data = await request.post()
    text = (data.get("text") or "").strip()
    if not text:
        return web.Response(text="no text")

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT user_id FROM users") as cur:
            rows = await cur.fetchall()

    sent = 0
    for (uid,) in rows:
        try:
            await bot.send_message(uid, text)
            sent += 1
        except Exception as e:
            logging.warning(f"Send fail to {uid}: {e}")

    return web.Response(text=f"Sent to {sent} users")

async def main():
    logging.basicConfig(level=logging.INFO)
    await init_db()

    # Запускаем aiohttp-сервер
    app = web.Application()
    app.add_routes(routes)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", "8080"))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logging.info(f"Admin/health on :{port}")

    # Запускаем long-polling бота
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
