"""Acceso a Postgres: perfiles, likes, matches, bloqueos y reportes."""

import asyncpg

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id        BIGINT PRIMARY KEY,
    name      TEXT NOT NULL,
    age       INT  NOT NULL CHECK (age >= 18),
    gender    TEXT NOT NULL,            -- 'm' mujer, 'h' hombre
    looking   TEXT NOT NULL,            -- 'm', 'h' o 't' (todos)
    bio       TEXT NOT NULL,
    photo_id  TEXT NOT NULL,            -- file_id de Telegram
    active    BOOLEAN NOT NULL DEFAULT TRUE,
    chatting  BIGINT                    -- con quien esta chateando
);
CREATE TABLE IF NOT EXISTS swipes (
    from_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    to_id   BIGINT REFERENCES users(id) ON DELETE CASCADE,
    liked   BOOLEAN NOT NULL,
    PRIMARY KEY (from_id, to_id)
);
CREATE TABLE IF NOT EXISTS blocks (
    blocker BIGINT,
    blocked BIGINT,
    PRIMARY KEY (blocker, blocked)
);
CREATE TABLE IF NOT EXISTS reports (
    reporter BIGINT,
    reported BIGINT,
    created  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (reporter, reported)
);
"""

# Perfiles con esta cantidad de reportes dejan de mostrarse.
MAX_REPORTS = 3

# Verdadero si entre $1 y u.id no hay bloqueo en ninguna direccion.
NOT_BLOCKED = """NOT EXISTS (SELECT 1 FROM blocks b
    WHERE (b.blocker = $1 AND b.blocked = u.id) OR (b.blocker = u.id AND b.blocked = $1))"""

# u es match de $1: like mutuo y sin bloqueo.
IS_MATCH = f"""EXISTS (SELECT 1 FROM swipes WHERE from_id = $1 AND to_id = u.id AND liked)
    AND EXISTS (SELECT 1 FROM swipes WHERE from_id = u.id AND to_id = $1 AND liked)
    AND {NOT_BLOCKED}"""

pool: asyncpg.Pool | None = None


async def connect(url: str):
    global pool
    pool = await asyncpg.create_pool(url, min_size=1, max_size=5)
    await pool.execute(SCHEMA)


async def close():
    if pool:
        await pool.close()


async def get_user(user_id):
    return await pool.fetchrow("SELECT * FROM users WHERE id = $1", user_id)


async def save_user(user_id, p: dict):
    await pool.execute(
        """INSERT INTO users (id, name, age, gender, looking, bio, photo_id)
           VALUES ($1, $2, $3, $4, $5, $6, $7)
           ON CONFLICT (id) DO UPDATE SET name = $2, age = $3, gender = $4,
               looking = $5, bio = $6, photo_id = $7, active = TRUE""",
        user_id, p["name"], p["age"], p["gender"], p["looking"], p["bio"], p["photo_id"],
    )


async def delete_user(user_id):
    # Los reportes y bloqueos se conservan para que borrar la cuenta no los anule.
    await pool.execute("DELETE FROM users WHERE id = $1", user_id)


async def set_active(user_id, active: bool):
    await pool.execute("UPDATE users SET active = $2 WHERE id = $1", user_id, active)


async def set_chatting(user_id, other_id):
    await pool.execute("UPDATE users SET chatting = $2 WHERE id = $1", user_id, other_id)


async def next_candidate(user_id):
    """Siguiente perfil compatible. Primero quienes ya te dieron like."""
    return await pool.fetchrow(
        f"""SELECT u.* FROM users u JOIN users me ON me.id = $1
            WHERE u.id <> $1 AND u.active
              AND (me.looking = 't' OR me.looking = u.gender)
              AND (u.looking = 't' OR u.looking = me.gender)
              AND NOT EXISTS (SELECT 1 FROM swipes s WHERE s.from_id = $1 AND s.to_id = u.id)
              AND {NOT_BLOCKED}
              AND (SELECT count(*) FROM reports r WHERE r.reported = u.id) < {MAX_REPORTS}
            ORDER BY EXISTS (SELECT 1 FROM swipes s
                             WHERE s.from_id = u.id AND s.to_id = $1 AND s.liked) DESC,
                     random()
            LIMIT 1""",
        user_id,
    )


async def swipe(user_id, other_id, liked: bool) -> bool:
    """Guarda el like o pase. Devuelve True solo si esto crea un match nuevo."""
    inserted = await pool.fetchval(
        f"""INSERT INTO swipes (from_id, to_id, liked)
            SELECT $1, u.id, $3 FROM users u
            WHERE u.id = $2 AND {NOT_BLOCKED}
              AND EXISTS (SELECT 1 FROM users WHERE id = $1)
            ON CONFLICT DO NOTHING RETURNING TRUE""",
        user_id, other_id, liked,
    )
    return bool(inserted and liked and await get_match(user_id, other_id))


async def get_match(user_id, other_id):
    return await pool.fetchrow(f"SELECT u.* FROM users u WHERE u.id = $2 AND {IS_MATCH}", user_id, other_id)


async def matches(user_id):
    return await pool.fetch(f"SELECT u.* FROM users u WHERE {IS_MATCH} ORDER BY u.name", user_id)


async def block(user_id, other_id):
    await pool.execute(
        "INSERT INTO blocks VALUES ($1, $2) ON CONFLICT DO NOTHING", user_id, other_id
    )
    await pool.execute(
        "UPDATE users SET chatting = NULL WHERE (id = $1 AND chatting = $2) OR (id = $2 AND chatting = $1)",
        user_id, other_id,
    )


async def report(user_id, other_id):
    await pool.execute(
        "INSERT INTO reports (reporter, reported) VALUES ($1, $2) ON CONFLICT DO NOTHING",
        user_id, other_id,
    )
    await block(user_id, other_id)
