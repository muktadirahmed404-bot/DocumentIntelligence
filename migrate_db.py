from sqlalchemy import inspect, text

from app.database import engine


def migrate():
    inspector = inspect(engine)

    if not inspector.has_table("users"):
        raise RuntimeError(
            "Users table does not exist. Stop and check the database setup."
        )

    if not inspector.has_table("documents"):
        raise RuntimeError(
            "Documents table does not exist. Stop and check the database setup."
        )

    columns = {
        column["name"]
        for column in inspector.get_columns("documents")
    }

    if "owner_id" not in columns:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "ALTER TABLE documents "
                    "ADD COLUMN owner_id INTEGER REFERENCES users(id)"
                )
            )
        print("Added documents.owner_id successfully.")
    else:
        print("documents.owner_id already exists.")

    inspector = inspect(engine)
    print(
        "Current documents columns:",
        [column["name"] for column in inspector.get_columns("documents")],
    )


if __name__ == "__main__":
    migrate()
