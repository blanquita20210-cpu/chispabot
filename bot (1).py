import asyncio, logging, os

import asyncpg
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup,
                           KeyboardButton, Message, ReplyKeyboardMarkup, ReplyKeyboardRemove)

logging.basicConfig(level=logging.INFO)
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
dp = Dispatcher()
dp.message.filter(F.chat.type == "private")
db: asyncpg.Pool = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id BIGINT PRIMARY KEY, name TEXT, age INT, gender TEXT, wants TEXT,
  city TEXT, bio TEXT, photo TEXT, chat_with BIGINT);
CREATE TABLE IF NOT EXISTS likes(
  src BIGINT, dst BIGINT, liked BOOLEAN, PRIMARY KEY(src, dst));
CREATE TABLE IF NOT EXISTS blocks(src BIGINT, dst BIGINT, PRIMARY KEY(src, dst));
CREATE TABLE IF NOT EXISTS reports(src BIGINT, dst BIGINT, at TIMESTAMPTZ DEFAULT now());
"""

class Reg(StatesGroup):
    name = State(); age = State(); gender = State(); wants = State()
    city = State(); bio = State(); photo = State()

def kb(*options):
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=o) for o in options]],
                               resize_keyboard=True, one_time_keyboard=True)

def buttons(*rows):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t, callback_data=d) for t, d in row] for row in rows])

async def get_user(uid):
    return await db.fetchrow("SELECT * FROM users WHERE id=$1", uid)

async def is_match(a, b):
    return await db.fetchval("""SELECT
        (SELECT count(*) FROM likes WHERE liked AND ((src=$1 AND dst=$2) OR (src=$2 AND dst=$1)))=2
        AND NOT EXISTS(SELECT 1 FROM blocks WHERE (src=$1 AND dst=$2) OR (src=$2 AND dst=$1))""", a, b)

# ---------- Registro ----------
@dp.message(CommandStart())
async def start(m: Message, state: FSMContext):
    await state.clear()
    await db.execute("UPDATE users SET chat_with=NULL WHERE id=$1", m.from_user.id)
    if await get_user(m.from_user.id):
        return await m.answer("/explorar - ver perfiles\n/matches - chatear\n"
                              "/editar - rehacer tu perfil\n/borrar - eliminar tu cuenta")
    await state.set_state(Reg.name)
    await m.answer("¡Hola! ¿Cómo te llamas?", reply_markup=ReplyKeyboardRemove())

@dp.message(Command("editar"))
async def edit(m: Message, state: FSMContext):
    await db.execute("UPDATE users SET chat_with=NULL WHERE id=$1", m.from_user.id)
    await state.set_state(Reg.name)
    await m.answer("¿Cómo te llamas?")

@dp.message(Reg.name, F.text & ~F.text.startswith("/"))
async def reg_name(m: Message, state: FSMContext):
    await state.update_data(name=m.text[:40])
    await state.set_state(Reg.age)
    await m.answer("¿Cuántos años tienes?")

@dp.message(Reg.age, F.text & ~F.text.startswith("/"))
async def reg_age(m: Message, state: FSMContext):
    if not m.text.isdecimal() or not 18 <= int(m.text) <= 99:
        return await m.answer("Escribe tu edad en números. Este bot es solo para mayores de 18.")
    await state.update_data(age=int(m.text))
    await state.set_state(Reg.gender)
    await m.answer("Eres:", reply_markup=kb("Hombre", "Mujer", "Otro"))

@dp.message(Reg.gender, F.text.in_({"Hombre", "Mujer", "Otro"}))
async def reg_gender(m: Message, state: FSMContext):
    await state.update_data(gender=m.text)
    await state.set_state(Reg.wants)
    await m.answer("Quieres conocer:", reply_markup=kb("Hombre", "Mujer", "Todos"))

@dp.message(Reg.wants, F.text.in_({"Hombre", "Mujer", "Todos"}))
async def reg_wants(m: Message, state: FSMContext):
    await state.update_data(wants=m.text)
    await state.set_state(Reg.city)
    await m.answer("¿En qué ciudad estás?", reply_markup=ReplyKeyboardRemove())

@dp.message(Reg.city, F.text & ~F.text.startswith("/"))
async def reg_city(m: Message, state: FSMContext):
    await state.update_data(city=m.text.strip()[:50])
    await state.set_state(Reg.bio)
    await m.answer("Cuenta algo sobre ti (breve).")

@dp.message(Reg.bio, F.text & ~F.text.startswith("/"))
async def reg_bio(m: Message, state: FSMContext):
    await state.update_data(bio=m.text[:300])
    await state.set_state(Reg.photo)
    await m.answer("Envía tu foto 📸")

@dp.message(Reg.photo, F.photo)
async def reg_photo(m: Message, state: FSMContext):
    d = await state.get_data()
    await db.execute("""INSERT INTO users(id,name,age,gender,wants,city,bio,photo)
        VALUES($1,$2,$3,$4,$5,$6,$7,$8)
        ON CONFLICT(id) DO UPDATE SET name=$2,age=$3,gender=$4,wants=$5,city=$6,bio=$7,photo=$8""",
        m.from_user.id, d["name"], d["age"], d["gender"], d["wants"], d["city"], d["bio"],
        m.photo[-1].file_id)
    await state.clear()
    await m.answer("¡Perfil listo! Usa /explorar")

@dp.message(StateFilter(Reg), ~F.text.startswith("/"))
async def reg_wrong(m: Message):
    await m.answer("Responde a la pregunta anterior (usa los botones si aparecen).")

# ---------- Explorar y likes ----------
async def show_next(bot: Bot, uid):
    me = await get_user(uid)
    if not me:
        return await bot.send_message(uid, "Primero crea tu perfil con /start")
    p = await db.fetchrow("""SELECT * FROM users u WHERE u.id<>$1
        AND lower(u.city)=lower($2)
        AND ($3='Todos' OR u.gender=$3) AND (u.wants='Todos' OR u.wants=$4)
        AND NOT EXISTS(SELECT 1 FROM likes WHERE src=$1 AND dst=u.id)
        AND NOT EXISTS(SELECT 1 FROM blocks WHERE (src=$1 AND dst=u.id) OR (src=u.id AND dst=$1))
        ORDER BY random() LIMIT 1""", uid, me["city"], me["wants"], me["gender"])
    if not p:
        return await bot.send_message(uid, "No hay más perfiles por ahora. Vuelve luego.")
    await bot.send_photo(uid, p["photo"],
        caption=f"{p['name']}, {p['age']} - {p['city']}\n\n{p['bio']}",
        reply_markup=buttons([("❤️", f"like:{p['id']}"), ("❌", f"nope:{p['id']}")],
                             [("🚩 Reportar", f"report:{p['id']}")]))

@dp.message(Command("explorar", "descubrir"))
async def explore(m: Message):
    await db.execute("UPDATE users SET chat_with=NULL WHERE id=$1", m.from_user.id)
    await show_next(m.bot, m.from_user.id)

@dp.callback_query(F.data.regexp(r"^(like|nope|report):\d+$"))
async def vote(c: CallbackQuery):
    action, other = c.data.split(":")
    uid, other = c.from_user.id, int(other)
    me, them = await get_user(uid), await get_user(other)
    await c.answer()
    await c.message.edit_reply_markup(reply_markup=None)
    if not me or not them:
        return await c.message.answer("Ese perfil ya no está disponible.")
    if action == "report":
        await db.execute("INSERT INTO reports(src,dst) VALUES($1,$2)", uid, other)
        await block_user(uid, other)
        if ADMIN_ID:
            await c.bot.send_photo(ADMIN_ID, them["photo"], caption=f"Reporte contra {other}: {them['name']}")
    else:
        await db.execute("""INSERT INTO likes VALUES($1,$2,$3)
            ON CONFLICT(src,dst) DO UPDATE SET liked=$3""", uid, other, action == "like")
        if action == "like" and await is_match(uid, other):
            for to, who in ((uid, them), (other, me)):
                try:
                    await c.bot.send_message(to, f"🎉 ¡Match con {who['name']}!",
                        reply_markup=buttons([("💬 Chatear", f"chat:{who['id']}")]))
                except Exception:
                    logging.warning("No se pudo avisar a %s", to)
    await show_next(c.bot, uid)

# ---------- Matches y chat ----------
async def block_user(uid, other):
    await db.execute("INSERT INTO blocks VALUES($1,$2) ON CONFLICT DO NOTHING", uid, other)
    await db.execute("""UPDATE users SET chat_with=NULL
        WHERE (id=$1 AND chat_with=$2) OR (id=$2 AND chat_with=$1)""", uid, other)

@dp.message(Command("matches"))
async def matches(m: Message):
    rows = await db.fetch("""SELECT u.id,u.name FROM users u
        JOIN likes a ON a.src=$1 AND a.dst=u.id AND a.liked
        JOIN likes b ON b.src=u.id AND b.dst=$1 AND b.liked
        WHERE NOT EXISTS(SELECT 1 FROM blocks WHERE (src=$1 AND dst=u.id) OR (src=u.id AND dst=$1))
        LIMIT 30""", m.from_user.id)
    if not rows:
        return await m.answer("Aún no tienes matches. Usa /explorar")
    await m.answer("¿Con quién quieres chatear?",
                   reply_markup=buttons(*[[(r["name"], f"chat:{r['id']}")] for r in rows]))

@dp.callback_query(F.data.regexp(r"^chat:\d+$"))
async def open_chat(c: CallbackQuery, state: FSMContext):
    other = int(c.data.split(":")[1])
    await c.answer()
    if not await is_match(c.from_user.id, other):
        return await c.message.answer("Ese match ya no está disponible.")
    await state.clear()
    await db.execute("UPDATE users SET chat_with=$2 WHERE id=$1", c.from_user.id, other)
    them = await get_user(other)
    await c.message.answer(f"Estás chateando con {them['name']}.\n/salir para cerrar, /bloquear para bloquear.")

@dp.message(Command("salir"))
async def leave(m: Message):
    await db.execute("UPDATE users SET chat_with=NULL WHERE id=$1", m.from_user.id)
    await m.answer("Saliste del chat. /matches o /explorar")

@dp.message(Command("bloquear"))
async def block(m: Message):
    me = await get_user(m.from_user.id)
    if not me or not me["chat_with"]:
        return await m.answer("Primero abre el chat de esa persona en /matches")
    await block_user(me["id"], me["chat_with"])
    await m.answer("Persona bloqueada.")

@dp.message(Command("borrar"))
async def delete(m: Message, state: FSMContext):
    uid = m.from_user.id
    await state.clear()
    await db.execute("UPDATE users SET chat_with=NULL WHERE chat_with=$1", uid)
    await db.execute("DELETE FROM likes WHERE src=$1 OR dst=$1", uid)
    await db.execute("DELETE FROM users WHERE id=$1", uid)
    await m.answer("Tu perfil fue eliminado.")

@dp.message()
async def relay(m: Message):
    me = await get_user(m.from_user.id)
    if not me or not me["chat_with"] or (m.text or "").startswith("/"):
        return await m.answer("Usa /start para ver las opciones.")
    other = me["chat_with"]
    if not await is_match(me["id"], other):
        return await m.answer("Ese match ya no está disponible.")
    if not (m.text or m.photo or m.voice or m.video or m.video_note or m.sticker or m.animation):
        return await m.answer("Ese tipo de mensaje no se puede enviar.")
    them = await get_user(other)
    try:
        if them["chat_with"] != me["id"]:
            await m.bot.send_message(other, f"💬 Mensaje de {me['name']}:",
                reply_markup=buttons([("Responder", f"chat:{me['id']}")]))
        await m.copy_to(other)
    except Exception:
        await m.answer("No se pudo entregar (quizá bloqueó al bot).")

async def run():
    global db
    db = await asyncpg.create_pool(os.environ["DATABASE_URL"])
    await db.execute(SCHEMA)
    await dp.start_polling(Bot(os.environ["TELEGRAM_BOT_TOKEN"]))

def main():
    asyncio.run(run())

if __name__ == "__main__":
    main()
