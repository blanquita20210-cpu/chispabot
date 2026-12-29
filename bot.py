"""
Chispa Bot - citas tipo Tinder en Telegram, entre personas reales.

Cada usuario crea un perfil con foto, da Me gusta o Pasar, y cuando dos se
gustan pueden chatear a traves del bot sin compartir su usuario de Telegram.

Variables de entorno: TELEGRAM_BOT_TOKEN (de @BotFather) y DATABASE_URL (Postgres).
"""

import logging
import os
from html import escape

from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import Forbidden
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

import db

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
# httpx registra la URL de cada peticion, y la URL de Telegram incluye el token.
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger(__name__)

GENDERS = {"m": "Mujer", "h": "Hombre"}
LOOKING = {"m": "Mujeres", "h": "Hombres", "t": "Todos"}


def keyboard(*rows):
    """keyboard([(texto, data), ...], ...)"""
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(text, callback_data=data) for text, data in row] for row in rows]
    )


def card(user) -> str:
    return f"<b>{escape(user['name'])}, {user['age']}</b>\n{escape(user['bio'])}"


async def send(context, chat_id, text, **kwargs):
    return await context.bot.send_message(chat_id, text, parse_mode=ParseMode.HTML, **kwargs)


async def require_profile(user_id, context):
    user = await db.get_user(user_id)
    if not user:
        await send(context, user_id, "Primero crea tu perfil con /start.")
    return user


# ---------------------------------------------------------------------------
# Registro
# ---------------------------------------------------------------------------

async def start_signup(user_id, context):
    context.user_data["signup"] = {"step": "name"}
    await send(
        context, user_id,
        "👋 ¡Bienvenido a <b>Chispa</b>!\n\n"
        "Es solo para mayores de 18 años. Tu nombre, edad, descripción y foto se mostrarán "
        "a otras personas. Puedes borrar tu perfil cuando quieras con /borrar.\n\n"
        "¿Cómo te llamas?",
    )


async def signup_text(user_id, text, context):
    signup = context.user_data["signup"]
    step, text = signup["step"], text.strip()
    if step == "name":
        if not 2 <= len(text) <= 40:
            return await send(context, user_id, "Escribe un nombre de 2 a 40 letras.")
        signup.update(name=text, step="age")
        await send(context, user_id, "¿Cuántos años tienes?")
    elif step == "age":
        if not (text.isascii() and text.isdigit() and len(text) <= 3 and int(text) <= 100):
            return await send(context, user_id, "Escribe tu edad en números.")
        if int(text) < 18:
            context.user_data.clear()
            return await send(context, user_id, "Lo siento, Chispa es solo para mayores de 18 años.")
        signup.update(age=int(text), step="gender")
        await send(context, user_id, "¿Eres?",
                   reply_markup=keyboard([(label, f"gender:{key}") for key, label in GENDERS.items()]))
    elif step == "bio":
        if not 1 <= len(text) <= 300:
            return await send(context, user_id, "Escribe una descripción de hasta 300 letras.")
        signup.update(bio=text, step="photo")
        await send(context, user_id, "Por último, envíame una foto tuya 📷")
    elif step == "photo":
        await send(context, user_id, "Necesito una foto (envíala como foto, no como archivo).")
    else:
        await send(context, user_id, "Elige una de las opciones de arriba.")


async def signup_choice(user_id, field, value, context):
    signup = context.user_data.get("signup")
    if not signup or signup["step"] != field:
        return
    if field == "gender" and value in GENDERS:
        signup.update(gender=value, step="looking")
        await send(context, user_id, "¿A quién quieres conocer?",
                   reply_markup=keyboard([(label, f"looking:{key}") for key, label in LOOKING.items()]))
    elif field == "looking" and value in LOOKING:
        signup.update(looking=value, step="bio")
        await send(context, user_id, "Cuéntame algo de ti en una o dos frases.")


async def on_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    signup = context.user_data.get("signup")
    if not signup:
        return await relay(update, context)
    user_id = update.effective_user.id
    if signup["step"] != "photo":
        return await send(context, user_id, "Todavía no: responde primero la pregunta anterior.")
    signup["photo_id"] = update.message.photo[-1].file_id
    await db.save_user(user_id, signup)
    del context.user_data["signup"]
    await send(context, user_id, "✅ Perfil listo. Vamos a conocer gente.")
    await show_next(user_id, context)


# ---------------------------------------------------------------------------
# Descubrir
# ---------------------------------------------------------------------------

async def show_next(user_id, context):
    other = await db.next_candidate(user_id)
    if not other:
        return await send(
            context, user_id,
            "✨ No hay más perfiles por ahora. Vuelve más tarde con /descubrir.",
        )
    await context.bot.send_photo(
        user_id, other["photo_id"], caption=card(other), parse_mode=ParseMode.HTML,
        reply_markup=keyboard(
            [("❌ Pasar", f"pass:{other['id']}"), ("❤️ Me gusta", f"like:{other['id']}")],
            [("🚩 Reportar", f"report:{other['id']}")],
        ),
    )


async def announce_match(context, to_id, other):
    try:
        await send(context, to_id, f"🎉 <b>¡Es un match!</b> Tú y {escape(other['name'])} se gustaron.",
                   reply_markup=keyboard([("💬 Enviar mensaje", f"open:{other['id']}")]))
    except Forbidden:
        await db.set_active(to_id, False)


# ---------------------------------------------------------------------------
# Comandos
# ---------------------------------------------------------------------------

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not await db.get_user(user_id):
        return await start_signup(user_id, context)
    context.user_data.clear()
    await db.set_active(user_id, True)
    await send(context, user_id, "Hola de nuevo. /descubrir, /matches, /perfil")
    await show_next(user_id, context)


async def cmd_descubrir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if await require_profile(user_id, context):
        context.user_data.clear()
        await db.set_chatting(user_id, None)
        await db.set_active(user_id, True)
        await show_next(user_id, context)


async def cmd_matches(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not await require_profile(user_id, context):
        return
    found = await db.matches(user_id)
    if not found:
        return await send(context, user_id, "💌 Aún no tienes matches. Usa /descubrir.")
    await send(context, user_id, "Tus matches:",
               reply_markup=keyboard(*[[(f"{m['name']}, {m['age']}", f"open:{m['id']}")] for m in found]))


async def cmd_perfil(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = await require_profile(user_id, context)
    if user:
        await context.bot.send_photo(
            user_id, user["photo_id"], parse_mode=ParseMode.HTML,
            caption=f"{card(user)}\n\nBusco: {LOOKING[user['looking']]}",
            reply_markup=keyboard([("✏️ Editar", "edit:me")]),
        )


async def cmd_salir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await db.set_chatting(update.effective_user.id, None)
    await send(context, update.effective_user.id, "Listo. Usa /matches o /descubrir.")


async def cmd_bloquear(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = await require_profile(user_id, context)
    if not user:
        return
    other = user["chatting"] and await db.get_match(user_id, user["chatting"])
    if not other:
        return await send(context, user_id, "No estás en ningún chat. Usa /matches primero.")
    name = escape(other["name"])
    await send(context, user_id, f"¿Qué quieres hacer con {name}? No se le avisará.",
               reply_markup=keyboard(
                   [("🚫 Bloquear", f"block:{other['id']}"), ("🚩 Reportar", f"report:{other['id']}")],
                   [("Cancelar", "cancel:x")],
               ))


async def cmd_borrar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send(context, update.effective_user.id,
               "¿Borrar tu perfil, likes y matches? No se puede deshacer.",
               reply_markup=keyboard([("🗑️ Sí, borrar", "delete:me"), ("Cancelar", "cancel:x")]))


# ---------------------------------------------------------------------------
# Botones
# ---------------------------------------------------------------------------

async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    action, _, value = query.data.partition(":")

    if action in ("gender", "looking"):
        return await signup_choice(user_id, action, value, context)
    if action == "cancel":
        return await send(context, user_id, "Cancelado.")
    if action == "edit":
        return await start_signup(user_id, context)
    if action == "delete":
        await db.delete_user(user_id)
        context.user_data.clear()
        return await send(context, user_id, "Tu perfil fue borrado. /start si quieres volver.")

    if action not in ("like", "pass", "open", "block", "report") or not value.isdigit():
        return await send(context, user_id, "Ese botón ya no funciona. Usa /descubrir.")
    me = await require_profile(user_id, context)
    if not me:
        return
    other_id = int(value)

    if action in ("like", "pass"):
        if await db.swipe(user_id, other_id, action == "like"):
            await announce_match(context, user_id, await db.get_user(other_id))
            await announce_match(context, other_id, me)
        await show_next(user_id, context)
    elif action == "open":
        other = await db.get_match(user_id, other_id)
        if not other:
            return await send(context, user_id, "Ese match ya no está disponible. Usa /matches.")
        await db.set_chatting(user_id, other_id)
        await send(context, user_id,
                   f"💬 Estás chateando con <b>{escape(other['name'])}</b>. Lo que escribas le llegará.\n"
                   "/salir para salir, /bloquear para bloquear o reportar.")
    elif action == "block":
        await db.block(user_id, other_id)
        await send(context, user_id, "🚫 Bloqueado. Ya no podrá escribirte.")
    elif action == "report":
        await db.report(user_id, other_id)
        await send(context, user_id, "🚩 Reportado y bloqueado. Gracias por avisar.")
        await show_next(user_id, context)


# ---------------------------------------------------------------------------
# Mensajes
# ---------------------------------------------------------------------------

async def relay(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Entrega un mensaje (texto, foto, audio o sticker) al match del chat actual."""
    user_id = update.effective_user.id
    me = await require_profile(user_id, context)
    if not me:
        return
    other = me["chatting"] and await db.get_match(user_id, me["chatting"])
    if not other:
        return await send(context, user_id, "Usa /descubrir para ver perfiles o /matches para chatear.")

    # Si la otra persona no esta en este chat, le damos un boton para responder.
    reply = None if other["chatting"] == user_id else keyboard([("↩️ Responder", f"open:{user_id}")])
    header = f"💬 <b>{escape(me['name'])}</b>"
    message = update.message
    try:
        if message.text:
            # Dos envios si no cabe en el limite de Telegram (4096).
            if len(message.text) > 4000:
                await send(context, other["id"], header)
                await context.bot.send_message(other["id"], message.text, reply_markup=reply)
            else:
                await send(context, other["id"], f"{header}: {escape(message.text, quote=False)}",
                           reply_markup=reply)
        else:
            await send(context, other["id"], header)
            await context.bot.copy_message(other["id"], user_id, message.message_id, reply_markup=reply)
    except Forbidden:
        await db.set_active(other["id"], False)
        await send(context, user_id, "No se pudo entregar: esa persona ya no usa el bot.")


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get("signup"):
        return await signup_text(update.effective_user.id, update.message.text, context)
    await relay(update, context)


# ---------------------------------------------------------------------------

async def post_init(app: Application):
    await db.connect(os.environ["DATABASE_URL"])
    await app.bot.set_my_commands([
        BotCommand("descubrir", "Ver perfiles"),
        BotCommand("matches", "Tus matches"),
        BotCommand("perfil", "Ver o editar tu perfil"),
        BotCommand("salir", "Salir del chat"),
        BotCommand("bloquear", "Bloquear o reportar"),
        BotCommand("borrar", "Borrar tu cuenta"),
    ])


async def post_shutdown(app: Application):
    await db.close()


def main():
    missing = [v for v in ("TELEGRAM_BOT_TOKEN", "DATABASE_URL") if not os.environ.get(v)]
    if missing:
        raise SystemExit(f"Faltan variables de entorno: {', '.join(missing)}")
    app = (
        Application.builder()
        .token(os.environ["TELEGRAM_BOT_TOKEN"])
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    private = filters.ChatType.PRIVATE
    for name, handler in [
        ("start", cmd_start), ("descubrir", cmd_descubrir), ("matches", cmd_matches),
        ("perfil", cmd_perfil), ("salir", cmd_salir), ("bloquear", cmd_bloquear),
        ("borrar", cmd_borrar),
    ]:
        app.add_handler(CommandHandler(name, handler, filters=private))
    app.add_handler(CallbackQueryHandler(on_callback))
    new = private & filters.UpdateType.MESSAGE
    app.add_handler(MessageHandler(new & filters.TEXT & ~filters.COMMAND, on_text))
    app.add_handler(MessageHandler(new & filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(new & (filters.VOICE | filters.Sticker.ALL), relay))

    log.info("Bot corriendo...")
    app.run_polling()


if __name__ == "__main__":
    main()
