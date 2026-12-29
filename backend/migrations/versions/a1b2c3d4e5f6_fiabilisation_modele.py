"""fiabilisation du modèle de données

Revision ID: a1b2c3d4e5f6
Revises: d65227b2c0bf
"""
from alembic import op

revision = "a1b2c3d4e5f6"
down_revision = "d65227b2c0bf"
branch_labels = None
depends_on = None

ECHOES = "('emerveillement','resonance','intrigue','tristesse','frisson')"

# Contrôles préalables : la migration s'arrête (sans rien modifier) si l'un échoue
PREFLIGHT = {
    "chapitres en double (book_id, order)":
        'SELECT 1 FROM chapters GROUP BY book_id, "order" HAVING count(*) > 1',
    "emails alpha en double":
        "SELECT 1 FROM alpha_registrations WHERE email IS NOT NULL GROUP BY lower(email) HAVING count(*) > 1",
    "rôle utilisateur inconnu":
        "SELECT 1 FROM users WHERE role::text NOT IN ('auteur','lecteur')",
    "rôle ou statut alpha inconnu":
        "SELECT 1 FROM alpha_registrations WHERE role::text NOT IN ('auteur','lecteur') OR statut NOT IN ('en_attente','contacte','actif','refuse')",
    "type de média inconnu": "SELECT 1 FROM media WHERE type NOT IN ('image','sound')",
    "type d'écho inconnu": f"SELECT 1 FROM chapter_echoes WHERE type NOT IN {ECHOES}",
}

# (table, colonne, table cible, ON DELETE, nullable)
FKS = [
    ("books", "user_id", "users", "SET NULL", True),
    ("chapters", "book_id", "books", "CASCADE", False),
    ("media", "chapter_id", "chapters", "CASCADE", False),
    ("chapter_views", "chapter_id", "chapters", "CASCADE", False),
    ("chapter_echoes", "chapter_id", "chapters", "CASCADE", False),
    ("comments", "chapter_id", "chapters", "CASCADE", False),
    ("comments", "user_id", "users", "SET NULL", True),
    ("comments", "parent_id", "comments", "CASCADE", True),
    ("generated_images", "user_id", "users", "CASCADE", False),
    ("generated_images", "chapter_id", "chapters", "SET NULL", True),
    ("generated_audios", "user_id", "users", "CASCADE", False),
    ("generated_audios", "chapter_id", "chapters", "SET NULL", True),
]

CHECKS = [
    ("users", "ck_users_role", "role IN ('auteur','lecteur')"),
    ("alpha_registrations", "ck_alpha_role", "role IN ('auteur','lecteur')"),
    ("alpha_registrations", "ck_alpha_statut", "statut IN ('en_attente','contacte','actif','refuse')"),
    ("media", "ck_media_type", "type IN ('image','sound')"),
    ("chapter_echoes", "ck_echo_type", f"type IN {ECHOES}"),
]

NOT_NULL = [
    (t, "created_at", "now()") for t in (
        "users", "alpha_registrations", "books", "chapters", "media", "generated_images",
        "generated_audios", "chapter_views", "chapter_echoes", "comments",
        "questionnaire_responses")
] + [
    ("users", "is_confirmed", "false"), ("books", "is_published", "false"),
    ("chapters", "is_published", "false"), ("comments", "is_author_reply", "false"),
    ("alpha_registrations", "statut", "'en_attente'"),
]


def upgrade() -> None:
    for label, query in PREFLIGHT.items():
        msg = label.replace("'", "''")
        op.execute(f"DO $$ BEGIN IF EXISTS ({query}) THEN "
                   f"RAISE EXCEPTION 'Migration arretee : {msg}'; END IF; END $$;")

    # users.role : enum PostgreSQL éventuel -> VARCHAR (conforme à models.py)
    op.execute("""
    DO $$ DECLARE r record; BEGIN
      FOR r IN SELECT table_name, column_name FROM information_schema.columns
               WHERE table_schema = current_schema() AND udt_name = 'userrole' LOOP
        EXECUTE format('ALTER TABLE %I ALTER COLUMN %I DROP DEFAULT', r.table_name, r.column_name);
        EXECUTE format('ALTER TABLE %I ALTER COLUMN %I TYPE varchar USING %I::text',
                       r.table_name, r.column_name, r.column_name);
      END LOOP;
    END $$;""")
    op.execute("DROP TYPE IF EXISTS userrole")

    op.execute("ALTER TABLE questionnaire_responses ADD COLUMN IF NOT EXISTS experience_ideale TEXT")

    # colonne orpheline : supprimée seulement si elle est entièrement vide
    op.execute("""
    DO $$ DECLARE used boolean; BEGIN
      IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema()
                 AND table_name = 'chapters' AND column_name = 'music_title') THEN
        EXECUTE 'SELECT EXISTS (SELECT 1 FROM chapters WHERE music_title IS NOT NULL)' INTO used;
        IF NOT used THEN ALTER TABLE chapters DROP COLUMN music_title; END IF;
      END IF;
    END $$;""")

    for table, col, default in NOT_NULL:
        op.execute(f"UPDATE {table} SET {col} = {default} WHERE {col} IS NULL")
        op.execute(f"ALTER TABLE {table} ALTER COLUMN {col} SET DEFAULT {default}")
        op.execute(f"ALTER TABLE {table} ALTER COLUMN {col} SET NOT NULL")

    for table, col, ref, on_delete, nullable in FKS:
        # supprime l'ancienne clé étrangère, quel que soit son nom
        op.execute(f"""
        DO $$ DECLARE r record; BEGIN
          FOR r IN SELECT c.conname FROM pg_constraint c
                   JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
                   WHERE c.contype = 'f' AND c.conrelid = '{table}'::regclass AND a.attname = '{col}' LOOP
            EXECUTE format('ALTER TABLE {table} DROP CONSTRAINT %I', r.conname);
          END LOOP;
        END $$;""")
        op.execute(f"ALTER TABLE {table} ALTER COLUMN {col} {'DROP' if nullable else 'SET'} NOT NULL")
        op.execute(f"ALTER TABLE {table} ADD CONSTRAINT {table}_{col}_fkey "
                   f"FOREIGN KEY ({col}) REFERENCES {ref}(id) ON DELETE {on_delete}")
        if (table, col) != ("chapters", "book_id"):
            op.execute(f"CREATE INDEX IF NOT EXISTS ix_{table}_{col} ON {table} ({col})")

    for table, name, expr in CHECKS:
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}")
        op.execute(f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({expr})")

    op.execute("ALTER TABLE chapters DROP CONSTRAINT IF EXISTS uq_chapters_book_order")
    op.execute('ALTER TABLE chapters ADD CONSTRAINT uq_chapters_book_order UNIQUE (book_id, "order")')
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_alpha_email ON alpha_registrations (lower(email))")


def downgrade() -> None:
    raise NotImplementedError("Retour arrière : restaurer la branche Neon créée avant la migration.")
