"""Build and start the local Docker Compose stack."""
import os
from pathlib import Path
import secrets
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
LOCAL = ROOT / ".local"


def secret(name):
    path = LOCAL / name
    if not path.exists():
        with path.open("x", encoding="ascii") as file:
            file.write(secrets.token_urlsafe(48))
    return path.read_text(encoding="ascii").strip()


def compose(*args, **kwargs):
    subprocess.run(["docker", "compose", *args], check=True, **kwargs)


def main():
    os.chdir(ROOT)
    LOCAL.mkdir(exist_ok=True)
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            key, separator, value = line.partition("=")
            if separator and key.strip() and not key.lstrip().startswith("#"):
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
    os.environ.setdefault("PGHOST", "db")
    os.environ.setdefault("PGPORT", "5432")
    os.environ.setdefault("PGDATABASE", "copilot")
    os.environ.setdefault("PGUSER", "copilot")
    os.environ.setdefault("PGPASSWORD", secret("db-key"))
    os.environ.setdefault("DJANGO_SECRET_KEY", secret("django-key"))
    profiles = ["--profile", "local-db"] if os.environ["PGHOST"] in ("db", "localhost", "127.0.0.1") else []
    if sys.argv[1:]:
        compose(*profiles, *sys.argv[1:])
        return
    compose(*profiles, "up", "--build", "--detach", "--wait")
    pending = LOCAL / "pending-users.json"
    if pending.is_file():
        with pending.open("rb") as data:
            compose("exec", "-T", "web", "python", "manage.py", "import_accounts", stdin=data)
        pending.unlink()
    print("Lighthouse GTM is ready at http://127.0.0.1:8000/")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
