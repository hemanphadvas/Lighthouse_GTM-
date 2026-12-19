"""Vercel build step: compile the Angular UI, then collect it for the CDN."""
import subprocess
import sys


def run(*cmd, cwd=None):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=cwd, check=True)


if __name__ == "__main__":
    run("npm", "ci", "--no-audit", "--no-fund", cwd="frontend")
    run("npm", "run", "build", cwd="frontend")
    run(sys.executable, "manage.py", "collectstatic", "--noinput")
