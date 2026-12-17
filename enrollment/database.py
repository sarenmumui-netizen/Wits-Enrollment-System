import re
from urllib.parse import parse_qsl, urlsplit

from django.core.exceptions import ImproperlyConfigured


def configured_database(base_dir, env):
    on_render = env.get("RENDER", "").lower() == "true"
    config = database_config(
        env.get("DATABASE_URL", ""), base_dir, on_render=on_render,
        sslmode=env.get("PGSSLMODE"),
    )
    if on_render:
        # libpq can route to PGHOSTADDR even when HOST is explicitly supplied.
        if env.get("PGHOSTADDR") or env.get("PGSERVICE"):
            raise ImproperlyConfigured("Remove PGHOSTADDR and PGSERVICE when using DATABASE_URL on Render.")
        print(database_diagnostic(config), flush=True)
    return config


def database_diagnostic(config):
    def safe(value):
        return value if re.fullmatch(r"[A-Za-z0-9_.:-]+", value) else "[redacted]"

    return (f"engine={config['ENGINE']} hostname={safe(config['HOST'])} "
            f"port={config['PORT']} username={safe(config['USER'])}")


def database_config(url, base_dir, *, on_render=False, sslmode=None):
    url = url.strip()
    if not url and not on_render:
        return {"ENGINE": "django.db.backends.sqlite3", "NAME": base_dir / "db.sqlite3"}
    if not url.startswith(("postgresql://", "postgres://")):
        raise ImproperlyConfigured("Set DATABASE_URL to the PostgreSQL connection URI for this service.")

    from psycopg import ProgrammingError
    from psycopg.conninfo import conninfo_to_dict

    try:
        uri = urlsplit(url)
        overrides = {"user", "password", "host", "hostaddr", "port", "dbname", "service"}
        if uri.fragment or uri.netloc.count("@") > 1 or any(
            key.lower() in overrides for key, _ in parse_qsl(uri.query, keep_blank_values=True)
        ):
            raise ImproperlyConfigured(
                "Use a single PostgreSQL URI with an encoded password and no connection overrides."
            )
        # libpq handles percent-encoded credentials, database names and IPv6.
        params = conninfo_to_dict(url)
        port = int(params.get("port") or 5432)
        if not 1 <= port <= 65535:
            raise ValueError
    except (ProgrammingError, ValueError, UnicodeError):
        # Parser errors may include portions of the connection URI.
        raise ImproperlyConfigured("Invalid DATABASE_URL. Check the URI, encoded password and port.") from None

    host = params.get("host", "").lower().rstrip(".")
    if host in {"", "host", "hostname", "your-host", "your_host"} or any(c in host for c in " <>[]@/"):
        raise ImproperlyConfigured("DATABASE_URL needs the actual PostgreSQL hostname from your provider.")
    if not params.get("dbname") or not params.get("user"):
        raise ImproperlyConfigured("DATABASE_URL must include the database name and username.")

    supabase = host.endswith((".supabase.co", ".supabase.com"))
    if host.endswith(".pooler.supabase.com") and not re.fullmatch(r".+\.[a-zA-Z0-9-]+", params["user"]):
        raise ImproperlyConfigured(
            "Use the complete Supabase shared pooler username including the project reference."
        )
    if on_render and (not params.get("password") or params["password"] == "[YOUR-PASSWORD]"):
        raise ImproperlyConfigured("Set the encoded database password in Render's DATABASE_URL.")
    mode = params.get("sslmode") or sslmode or ("require" if on_render or supabase else "prefer")
    if (supabase or on_render) and mode not in {"require", "verify-ca", "verify-full"}:
        raise ImproperlyConfigured("Use sslmode=require, verify-ca or verify-full for hosted PostgreSQL.")
    options = {"sslmode": mode}
    if params.get("sslrootcert"):
        options["sslrootcert"] = params["sslrootcert"]

    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": params["dbname"],
        "USER": params["user"],
        "PASSWORD": params.get("password", ""),
        "HOST": host,
        "PORT": port,
        "OPTIONS": options,
    }
