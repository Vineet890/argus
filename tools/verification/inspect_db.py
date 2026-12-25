"""Read-only database inspection script."""
import sys
sys.path.insert(0, r"C:\Users\Vineet Kumar\veridict")
from packages.db.connection import get_connection

conn = get_connection()
try:
    with conn.cursor() as cur:
        cur.execute("SELECT current_user, current_database()")
        print("USER_DB:", cur.fetchone())
        cur.execute("SELECT rolname, rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname = current_user")
        print("ROLE_FLAGS:", cur.fetchone())
        cur.execute("SELECT extname, extversion FROM pg_extension ORDER BY 1")
        print("EXTENSIONS:", cur.fetchall())
        cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY 1")
        print("TABLES:", [r[0] for r in cur.fetchall()])
        cur.execute("SELECT version, applied_at FROM schema_migrations ORDER BY 1")
        print("MIGRATIONS:", cur.fetchall())
        cur.execute("SELECT count(*) FROM documents")
        print("DOCS_COUNT:", cur.fetchone()[0])
        cur.execute("SELECT count(*) FROM chunks")
        print("CHUNKS_COUNT:", cur.fetchone()[0])
        cur.execute("SELECT source_type, count(*) FROM documents GROUP BY source_type ORDER BY 1")
        print("DOCS_BY_TYPE:", cur.fetchall())
finally:
    conn.close()
