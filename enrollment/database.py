from django.core.exceptions import ImproperlyConfigured


def database_config(url, base_dir, *, on_render=False, sslmode=None):
    url = url.strip()
    if not url and not on_render:
        return {"ENGINE": "django.db.backends.sqlite3", "NAME": base_dir / "db.sqlite3"}
    if not url.startswith(("postgresql://", "postgres://")):
        raise ImproperlyConfigured("Set DATABASE_URL to the PostgreSQL connection URI for this service.")

    from psycopg import ProgrammingError
    from psycopg.conninfo import conninfo_to_dict

    try:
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
    mode = params.get("sslmode") or sslmode or ("require" if on_render or supabase else "prefer")
    if supabase and mode not in {"require", "verify-ca", "verify-full"}:
        raise ImproperlyConfigured("Supabase requires sslmode=require, verify-ca or verify-full.")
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
