"""
Chispa Bot - una version de Tinder como bot de Telegram.
Deslizar se simula con botones Like / Pasar. Al hacer match se puede
chatear (con respuestas automaticas de ejemplo) y bloquear al match.

Requiere: python-telegram-bot==21.* (pip install -r requirements.txt)
Necesitas un token de bot (lo da @BotFather en Telegram, gratis).
"""

import logging
import os
import random
import asyncio

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
# httpx registra la URL de cada peticion, y la URL de Telegram incluye el token.
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Datos de ejemplo (puedes editar o ampliar esta lista con tus propios perfiles)
# ---------------------------------------------------------------------------
PROFILES = [
    {"name": "Valentina", "age": 27, "bio": "Café por la mañana, salsa por la noche.", "emoji": "💃"},
    {"name": "Mateo", "age": 30, "bio": "Ingeniero de día, baterista de noche.", "emoji": "🥁"},
    {"name": "Camila", "age": 25, "bio": "Viajera empedernida, ya estuve en 20 países.", "emoji": "🌍"},
    {"name": "Diego", "age": 29, "bio": "Cocino mejor de lo que bailo, lo prometo.", "emoji": "🍳"},
    {"name": "Renata", "age": 26, "bio": "Perros, plantas y buenas series.", "emoji": "🌿"},
    {"name": "Joaquín", "age": 31, "bio": "Surfista los fines de semana.", "emoji": "🏄"},
    {"name": "Sofía", "age": 24, "bio": "Amante del arte y los museos gratis.", "emoji": "🎨"},
]

AUTO_REPLIES = [
    "Jaja me gustó eso 😄",
    "¿Y tú qué planes tienes para el finde?",
    "Cuéntame más de ti",
    "Qué buena onda, ¡sigamos hablando!",
    "Jajaja cierto, totalmente de acuerdo",
]

MATCH_CHANCE = 0.6

# user_data keys usados por usuario (Telegram ya aisla esto por chat):
#   "idx"        -> indice del siguiente perfil a mostrar
#   "matches"    -> dict nombre -> {"profile": {...}, "messages": [...]}
#   "chatting"   -> nombre del match con el que se esta chateando (o None)
#   "blocked"    -> set de nombres bloqueados


def get_state(context: ContextTypes.DEFAULT_TYPE):
    context.user_data.setdefault("idx", 0)
    context.user_data.setdefault("matches", {})
    context.user_data.setdefault("chatting", None)
    context.user_data.setdefault("blocked", set())
    return context.user_data


def profile_card_text(profile: dict) -> str:
    return f"{profile['emoji']} *{profile['name']}, {profile['age']}*\n{profile['bio']}"


def discover_keyboard():
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("❌ Pasar", callback_data="swipe_pass"),
          InlineKeyboardButton("❤️ Me gusta", callback_data="swipe_like")]]
    )


async def send_next_profile(chat_id, context: ContextTypes.DEFAULT_TYPE):
    state = get_state(context)
    # Saltar los perfiles que ya son match o estan bloqueados.
    seen = state["blocked"] | set(state["matches"])
    while state["idx"] < len(PROFILES) and PROFILES[state["idx"]]["name"] in seen:
        state["idx"] += 1
    idx = state["idx"]
    if idx >= len(PROFILES):
        await context.bot.send_message(
            chat_id,
            "✨ Eso es todo por ahora. Usa /descubrir para empezar de nuevo, o /matches para ver tus matches.",
        )
        return
    profile = PROFILES[idx]
    await context.bot.send_message(
        chat_id, profile_card_text(profile), parse_mode="Markdown", reply_markup=discover_keyboard()
    )


# ---------------------------------------------------------------------------
# Comandos
# ---------------------------------------------------------------------------

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    get_state(context)
    await update.message.reply_text(
        "👋 ¡Bienvenido a *Chispa*!\n\n"
        "Te voy a mostrar perfiles uno por uno. Dale ❤️ Me gusta o ❌ Pasar.\n\n"
        "Comandos:\n"
        "/descubrir - ver perfiles\n"
        "/matches - ver tus matches y chatear\n"
        "/bloquear - bloquear a la persona del chat actual\n"
        "/salir - salir del chat actual",
        parse_mode="Markdown",
    )
    await send_next_profile(update.effective_chat.id, context)


async def cmd_descubrir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    state = get_state(context)
    state["chatting"] = None
    if state["idx"] >= len(PROFILES):
        state["idx"] = 0
    await send_next_profile(update.effective_chat.id, context)


async def cmd_matches(update: Update, context: ContextTypes.DEFAULT_TYPE):
    state = get_state(context)
    matches = state["matches"]
    if not matches:
        await update.message.reply_text("💌 Aún no tienes matches. Usa /descubrir para encontrar gente.")
        return
    buttons = [
        [InlineKeyboardButton(f"{m['profile']['emoji']} {name}", callback_data=f"open_{name}")]
        for name, m in matches.items()
    ]
    await update.message.reply_text("Tus matches:", reply_markup=InlineKeyboardMarkup(buttons))


async def cmd_salir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    state = get_state(context)
    state["chatting"] = None
    await update.message.reply_text("Saliste del chat. Usa /matches o /descubrir.")


# ---------------------------------------------------------------------------
# Botones (callback_query)
# ---------------------------------------------------------------------------

async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    state = get_state(context)
    data = query.data
    chat_id = update.effective_chat.id

    if data in ("swipe_like", "swipe_pass"):
        idx = state["idx"]
        if idx < len(PROFILES):
            profile = PROFILES[idx]
            if data == "swipe_like" and random.random() < MATCH_CHANCE:
                match = {"profile": profile, "messages": []}
                state["matches"][profile["name"]] = match
                await context.bot.send_message(
                    chat_id,
                    f"🎉 *¡Es un match!* Tú y {profile['name']} se gustaron mutuamente.",
                    parse_mode="Markdown",
                    reply_markup=InlineKeyboardMarkup(
                        [[InlineKeyboardButton("💬 Enviar mensaje", callback_data=f"open_{profile['name']}")]]
                    ),
                )
        state["idx"] += 1
        await send_next_profile(chat_id, context)

    elif data.startswith("open_"):
        name = data.removeprefix("open_")
        match = state["matches"].get(name)
        if match is None:
            await context.bot.send_message(chat_id, "Ese match ya no está disponible. Usa /matches.")
            return
        state["chatting"] = name
        history = "\n".join(
            f"{'Tú' if msg['from'] == 'me' else match['profile']['name']}: {msg['text']}"
            for msg in match["messages"]
        ) or "_Hiciste match. ¡Rompe el hielo!_"
        await context.bot.send_message(
            chat_id,
            f"💬 Chat con {match['profile']['emoji']} *{match['profile']['name']}*\n\n{history}\n\n"
            "Escribe tu mensaje, o usa /bloquear para bloquear, /salir para salir.",
            parse_mode="Markdown",
        )

    elif data.startswith("block_"):
        name = data.removeprefix("block_")
        if name == "cancel":
            await context.bot.send_message(chat_id, "No se bloqueó a nadie.")
            return
        if state["matches"].pop(name, None) is None:
            await context.bot.send_message(chat_id, "Ese match ya no está disponible. Usa /matches.")
            return
        state["blocked"].add(name)
        state["chatting"] = None
        await context.bot.send_message(chat_id, f"🚫 Bloqueaste a {name}. Ya no podrá escribirte.")


async def cmd_bloquear(update: Update, context: ContextTypes.DEFAULT_TYPE):
    state = get_state(context)
    name = state["chatting"]
    if name is None:
        await update.message.reply_text("No estás en ningún chat. Usa /matches primero.")
        return
    await update.message.reply_text(
        f"¿Seguro que quieres bloquear a {name}? No se le avisará.",
        reply_markup=InlineKeyboardMarkup(
            [[InlineKeyboardButton("🚫 Bloquear", callback_data=f"block_{name}"),
              InlineKeyboardButton("Cancelar", callback_data="block_cancel")]]
        ),
    )


# ---------------------------------------------------------------------------
# Mensajes de texto normales -> se interpretan como mensajes de chat
# ---------------------------------------------------------------------------

async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    state = get_state(context)
    name = state["chatting"]
    if name is None:
        await update.message.reply_text("Usa /descubrir para ver perfiles o /matches para chatear.")
        return
    match = state["matches"][name]
    match["messages"].append({"from": "me", "text": update.message.text})

    async def reply_later():
        await asyncio.sleep(1.2)
        if name in state["blocked"]:
            return
        reply = random.choice(AUTO_REPLIES)
        match["messages"].append({"from": "them", "text": reply})
        await context.bot.send_message(update.effective_chat.id, f"{match['profile']['name']}: {reply}")

    context.application.create_task(reply_later())


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise SystemExit(
            "Falta el token. Crea la variable de entorno TELEGRAM_BOT_TOKEN con el token que te dio @BotFather."
        )
    app = Application.builder().token(token).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("descubrir", cmd_descubrir))
    app.add_handler(CommandHandler("matches", cmd_matches))
    app.add_handler(CommandHandler("salir", cmd_salir))
    app.add_handler(CommandHandler("bloquear", cmd_bloquear))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))

    log.info("Bot corriendo...")
    app.run_polling()


if __name__ == "__main__":
    main()
