# Chispa Bot — Tinder en Telegram

## 1. Crea tu bot (gratis, 2 minutos)
1. Abre Telegram y busca **@BotFather**.
2. Envíale `/newbot`, ponle un nombre y un usuario (debe terminar en "bot", ej. `ChispaCitasBot`).
3. Te va a dar un **token** parecido a `123456789:ABCdefGhIJKlmNoPQRsTUvwxYZ`. Guárdalo.

## 2. Pon el token
En la computadora donde vas a correr el bot:

```bash
export TELEGRAM_BOT_TOKEN="pega_aqui_tu_token"
```
(En Windows PowerShell: `$env:TELEGRAM_BOT_TOKEN="pega_aqui_tu_token"`)

## 3. Instala dependencias y corre
```bash
pip install -r requirements.txt
python3 bot.py
```

Mientras esta ventana quede abierta, el bot funciona. Ciérrala y el bot se apaga —
por eso es solo para probar.

## 4. Para que quede prendido 24/7 (hosting real)
Necesitas correrlo en un servidor, no en tu computadora. Opciones gratuitas o muy baratas:
- **Railway** (railway.app): subes estos 3 archivos, agregas la variable de entorno
  `TELEGRAM_BOT_TOKEN`, y listo.
- **Render** (render.com): similar, como "Background Worker".
- Un VPS propio con `python3 bot.py` corriendo con `systemd` o `screen`.

## Comandos del bot
- `/start` — empieza a mostrar perfiles
- `/descubrir` — ver el siguiente perfil
- `/matches` — ver tus matches y abrir un chat
- `/bloquear` — bloquear a la persona del chat actual
- `/salir` — salir del chat actual

## Notas
- Los perfiles son de ejemplo (`PROFILES` en `bot.py`) — edítalos o conéctalos a tu
  propia base de datos si quieres perfiles reales.
- Las respuestas en el chat son automáticas (de muestra), igual que en la versión
  web. Para chat real entre dos personas habría que guardar los matches en una base
  de datos compartida y enrutar mensajes entre los dos usuarios de Telegram —
  dímelo si quieres que lo armemos así.
