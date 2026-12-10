"""Run the real bundled Python, PostgreSQL and model on synthetic data only."""

import argparse
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

SETTINGS = "--settings=foreSightAI.desktop_settings"


def ports():
    reservations = [socket.socket() for _ in range(3)]
    try:
        for reservation in reservations:
            reservation.bind(("127.0.0.1", 0))
        return [reservation.getsockname()[1] for reservation in reservations]
    finally:
        for reservation in reservations:
            reservation.close()


def multipart(fields, files):
    boundary = secrets.token_hex(24)
    parts = []
    for key, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
    for key, (name, content) in files.items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"; filename="{name}"\r\n'
            'Content-Type: application/octet-stream\r\n\r\n'.encode() + content + b"\r\n"
        )
    return b"".join(parts) + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


def main(bundle: Path):
    bundle = bundle.resolve()
    pg = bundle / "postgres/bin"
    python = bundle / "python/python.exe"
    manage = bundle / "app/backend/manage.py"
    db_port, model_port, ui_port = ports()
    origin = f"http://127.0.0.1:{ui_port}"
    model_url = f"http://127.0.0.1:{model_port}"
    opener = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
    password = secrets.token_hex(32)
    token = secrets.token_hex(32)

    with tempfile.TemporaryDirectory(prefix="foresight-offline-") as directory:
        state = Path(directory)
        database = state / "database"
        env = {
            key: value for key, value in os.environ.items()
            if not key.upper().startswith(("PG", "PYTHON", "FORESIGHT_DESKTOP_"))
            and key != "DJANGO_SETTINGS_MODULE"
        }
        env.update({
            "PGPASSWORD": password, "FORESIGHT_DESKTOP_DB_PASSWORD": password,
            "FORESIGHT_DESKTOP_DB_PORT": str(db_port), "FORESIGHT_DESKTOP_MODEL_PORT": str(model_port),
            "FORESIGHT_DESKTOP_EMBEDDING_PATH": str(bundle / "models/all-MiniLM-L6-v2"),
            "FORESIGHT_DESKTOP_SECRET": secrets.token_hex(32), "FORESIGHT_DESKTOP_LAUNCH_TOKEN": token,
            "FORESIGHT_DESKTOP_UPLOAD_TEMP": str(state), "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        })
        startup = {"env": env, "cwd": bundle, "creationflags": subprocess.CREATE_NO_WINDOW}
        processes, logs = {}, []

        def run(*args, quiet=False):
            return subprocess.run(
                args, **startup, timeout=120, check=True,
                stdout=subprocess.DEVNULL if quiet else None,
                stderr=subprocess.DEVNULL if quiet else None,
            )

        def start(name, *args):
            log = (state / f"{name}.log").open("w", encoding="utf-8")
            logs.append(log)
            processes[name] = subprocess.Popen(args, **startup, stdout=log, stderr=subprocess.STDOUT)

        def wait(name, condition, timeout):
            expires = time.monotonic() + timeout
            while time.monotonic() < expires:
                if name in processes and processes[name].poll() is not None:
                    raise RuntimeError(f"{name} exited unexpectedly.")
                result = condition()
                if result:
                    return result
                time.sleep(1)
            raise RuntimeError(f"Timed out waiting for {name}.")

        def get(path, headers=None):
            with opener.open(Request(origin + path, headers=headers or {}), timeout=10) as response:
                return response.read().decode(), response.geturl()

        def post(path, page, fields, files=None):
            csrf = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page).group(1)
            fields["csrfmiddlewaretoken"] = csrf
            if files:
                data, content_type = multipart(fields, files)
            else:
                data, content_type = urlencode(fields, doseq=True).encode(), "application/x-www-form-urlencoded"
            request = Request(origin + path, data=data, headers={"Content-Type": content_type, "Origin": origin})
            with opener.open(request, timeout=15) as response:
                return response.read().decode(), response.geturl()

        def healthy():
            try:
                with opener.open(model_url + "/health", timeout=2) as response:
                    return response.status == 200
            except (HTTPError, URLError):
                return False

        def ui_started():
            try:
                get("/")
            except HTTPError as exc:
                return exc.code == 403
            except URLError:
                return False
            return False

        def job_completed(path, pattern):
            page, _ = get(path)
            if 'class="error"' in page:
                messages = re.findall(r'<p class="error"[^>]*>(.*?)</p>', page, re.DOTALL)
                raise RuntimeError("Desktop reported failure: " + " ".join(messages))
            return re.search(pattern, page) or False

        try:
            passfile = state / "password"
            passfile.write_text(password + "\n", encoding="ascii")
            run(pg / "initdb.exe", "-D", database, "-U", "foresight_desktop", "--auth=scram-sha-256",
                "--no-locale", "--encoding=UTF8", "--pwfile", passfile, quiet=True)
            passfile.unlink()
            start("postgres", pg / "postgres.exe", "-D", database, "-h", "127.0.0.1", "-p", str(db_port))
            pg_args = ["-h", "127.0.0.1", "-p", str(db_port), "-U", "foresight_desktop"]

            def database_ready():
                try:
                    run(pg / "pg_isready.exe", *pg_args, "-t", "1", quiet=True)
                    return True
                except subprocess.CalledProcessError:
                    return False

            wait("postgres", database_ready, 25)
            run(pg / "createdb.exe", *pg_args, "foresight_desktop", quiet=True)
            run(pg / "psql.exe", *pg_args, "-d", "foresight_desktop", "-v", "ON_ERROR_STOP=1",
                "-c", "CREATE EXTENSION vector", quiet=True)
            run(python, "-B", manage, "migrate", SETTINGS, "--noinput")
            print("Packaged PostgreSQL with pgvector and Django migrations are ready.", flush=True)

            start("model", bundle / "llama/llama-server.exe", "--model", bundle / "models/qwen3-4b-q4-k-m.gguf",
                  "--alias", "qwen3-4b-q4-k-m", "--host", "127.0.0.1", "--port", str(model_port),
                  "--ctx-size", "16384", "--parallel", "1", "--n-gpu-layers", "0", "--log-disable")
            wait("model", healthy, 120)
            start("server", python, "-B", manage, "desktop_serve", SETTINGS, "--port", str(ui_port))
            wait("server", ui_started, 30)
            start("worker", python, "-B", manage, "desktop_worker", SETTINGS)

            page, _ = get("/launch/", {"X-ForeSight-Launch": token})
            reviews = [
                {"rating": 1, "text": "The application startup time is painfully long on our work computers."},
                {"rating": 2, "text": "I dislike waiting for the slow startup every morning."},
                {"rating": 4, "text": "Crash recovery preserves unsaved work after a system error."},
                {"rating": 5, "text": "The reliable crash recovery safely restored my project."},
                {"rating": 3, "text": "The subscription pricing is similar to other tools."},
                {"rating": 4, "text": "This plan had fair pricing for the advertised features."},
            ]
            page, url = post("/projects/new/", page, {"name": "Synthetic release", "text_column": "text",
                "rating_column": "rating"}, {
                "reviews": ("reviews.json", json.dumps(reviews).encode()),
                "proposal": ("proposal.txt", b"Reduce application startup time from eight seconds to three."),
            })
            project = url.removeprefix(origin)
            if not project.startswith("/projects/"):
                raise RuntimeError("The local fixture was not imported.")
            wait("worker", lambda: job_completed(project, r"Read proposal . Complete"), 240)
            print("Local model extracted the proposal.", flush=True)
            page, _ = get(project)
            post(project + "actions/", page, {"action": "sample"})
            wait("worker", lambda: job_completed(project, r"Analyze review sample . Complete"), 900)
            print("Local model and MiniLM built a six-review cohort.", flush=True)
            page, _ = get(project)
            post(project + "actions/", page, {
                "action": "assess", "description": "Reduce application startup time from eight seconds to three.",
                "source": "Section 1",
            })
            report_link = wait("worker", lambda: job_completed(
                project, r'href="([^"]+/reports/\d+/)"'), 900).group(1)
            report, _ = get(report_link + "?export=html")
            assert "Customer" in report or "Release recommendation" in report
            assert "Reduce application startup time from eight seconds to three." in report
            assert "6 of 6 imported reviews analyzed" in report
            print("Exported a real local-model assessment. No cloud credentials were used.", flush=True)
        except Exception:
            for name, process in processes.items():
                log_path = state / f"{name}.log"
                if log_path.exists():
                    print(f"{name}: {log_path.read_text(encoding='utf-8', errors='replace')[-2000:]}", flush=True)
            raise
        finally:
            for name, process in reversed(processes.items()):
                if process.poll() is None:
                    if name == "postgres":
                        subprocess.run([pg / "pg_ctl.exe", "stop", "-D", database, "-m", "fast"],
                                       **startup, timeout=20, stdout=subprocess.DEVNULL)
                    else:
                        process.terminate()
                process.wait(timeout=20)
            for log in logs:
                log.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    main(parser.parse_args().bundle)
