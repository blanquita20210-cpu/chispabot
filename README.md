# Chispa Bot — citas en Telegram

Cada persona crea un perfil con foto (solo mayores de 18), da Me gusta o Pasar, y
cuando dos se gustan chatean a través del bot.

## Variables de entorno
- `TELEGRAM_BOT_TOKEN`: te lo da @BotFather.
- `DATABASE_URL`: una base de datos Postgres. Las tablas se crean solas.

## Correr en local
```bash
docker compose up -d
pip install -r requirements.txt
export TELEGRAM_BOT_TOKEN="token_de_un_bot_de_prueba"
export DATABASE_URL="postgresql://chispa:chispa@localhost:5432/chispa"
python3 bot.py
```
Usa un bot de prueba: Telegram no permite dos procesos con el mismo token.

## Comandos
`/start`, `/descubrir`, `/matches`, `/perfil`, `/salir`, `/bloquear`, `/borrar`

## Moderación
Un perfil con 3 reportes deja de mostrarse. Los reportes quedan en la tabla `reports`.
