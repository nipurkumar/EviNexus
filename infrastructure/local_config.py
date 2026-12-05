"""Generate isolated development configuration. Existing files are never replaced."""

import os
import sys
from pathlib import Path
from secrets import token_hex


def write(folder, name, values):
    with (folder / name).open("x", encoding="utf-8") as file:
        for key, value in values.items():
            file.write(f"{key}={value}\n")


def main():
    os.umask(0o077)
    folder = Path(sys.argv[1]).resolve()
    folder.mkdir(mode=0o700)
    secrets = {
        key: token_hex(32)
        for key in (
            "postgres",
            "owner",
            "runtime",
            "redis",
            "minio",
            "auth",
            "reader",
            "writer",
            "worker",
            "relay",
            "api",
            "preserve",
        )
    }
    names = {
        "api": "evi_api",
        "preserve": "evi_preserve",
        "reader": "evi_reader",
        "writer": "evi_writer",
    }

    def pg(user, key):
        return f"postgresql+psycopg://{user}:{secrets[key]}@postgres:5432/evinexus"

    redis = f"redis://:{secrets['redis']}@redis:6379/0"
    paths = {
        "EVINEXUS_API_ENV_FILE": folder / "api.env",
        "EVINEXUS_PRESERVATION_ENV_FILE": folder / "preservation.env",
        "EVINEXUS_FORENSIC_WORKER_ENV_FILE": folder / "forensic.env",
        "EVINEXUS_FORENSIC_RELAY_ENV_FILE": folder / "relay.env",
    }
    write(
        folder,
        "compose.env",
        {
            **paths,
            "POSTGRES_PASSWORD": secrets["postgres"],
            "EVINEXUS_OWNER_PASSWORD": secrets["owner"],
            "EVINEXUS_RUNTIME_PASSWORD": secrets["runtime"],
            "REDIS_PASSWORD": secrets["redis"],
            "MINIO_ROOT_USER": "evi_operator",
            "MINIO_ROOT_PASSWORD": secrets["minio"],
        },
    )
    common = {
        "EVINEXUS_ENVIRONMENT": "development",
        "EVINEXUS_REDIS_URL": redis,
        "EVINEXUS_MINIO_ENDPOINT": "minio:9000",
        "EVINEXUS_MINIO_SECURE": "false",
    }

    def storage(key):
        return {
            "EVINEXUS_MINIO_ACCESS_KEY": names[key],
            "EVINEXUS_MINIO_SECRET_KEY": secrets[key],
        }

    write(
        folder,
        "api.env",
        {
            **common,
            **storage("api"),
            "EVINEXUS_DATABASE_URL": pg("evi_runtime", "runtime"),
            "EVINEXUS_AUTH_ORIGIN": "http://localhost:8080",
            "EVINEXUS_AUTH_KEY": secrets["auth"],
        },
    )
    write(
        folder,
        "preservation.env",
        {
            **common,
            **storage("preserve"),
            "EVINEXUS_DATABASE_URL": pg("evi_runtime", "runtime"),
        },
    )
    forensic = {
        "EVINEXUS_ENVIRONMENT": "development",
        "EVINEXUS_FORENSIC_REDIS_URL": redis,
    }
    write(
        folder,
        "relay.env",
        {
            **forensic,
            "EVINEXUS_FORENSIC_RELAY_DATABASE_URL": pg("evi_relay_login", "relay"),
        },
    )
    write(
        folder,
        "forensic.env",
        {
            **forensic,
            "EVINEXUS_FORENSIC_DATABASE_URL": pg("evi_worker_login", "worker"),
            "EVINEXUS_FORENSIC_MINIO_ENDPOINT": "minio:9000",
            "EVINEXUS_FORENSIC_MINIO_SECURE": "false",
            "EVINEXUS_FORENSIC_ORIGINAL_ACCESS_KEY": names["reader"],
            "EVINEXUS_FORENSIC_ORIGINAL_SECRET_KEY": secrets["reader"],
            "EVINEXUS_FORENSIC_ARTIFACT_ACCESS_KEY": names["writer"],
            "EVINEXUS_FORENSIC_ARTIFACT_SECRET_KEY": secrets["writer"],
        },
    )
    write(
        folder,
        "migration.env",
        {"EVINEXUS_MIGRATION_DATABASE_URL": pg("evi_owner", "owner")},
    )
    write(
        folder,
        "storage-init.env",
        {
            "MINIO_ROOT_USER": "evi_operator",
            "MINIO_ROOT_PASSWORD": secrets["minio"],
            **{f"EVI_{key.upper()}_SECRET": secrets[key] for key in names},
        },
    )
    with (folder / "forensic-logins.sql").open("x", encoding="utf-8") as sql:
        for name, group in (
            ("worker", "evi_forensic_worker"),
            ("relay", "evi_forensic_relay"),
        ):
            sql.write(
                f"CREATE ROLE evi_{name}_login LOGIN PASSWORD '{secrets[name]}' IN ROLE {group};\n"
            )


if __name__ == "__main__":
    main()
