"""Independent, user-scoped HTTPS probe. No database or clinic files needed."""
import json
import os
import ssl
import time
from http.client import HTTPSConnection
from pathlib import Path
from urllib.parse import urlencode

HOST = "staff.shamov-clinic.ru"
NOTICES = {
    "site": "Нет ответа от сайта или базы данных.",
    "tls": "Сертификат HTTPS истекает менее чем через 14 дней.",
    "jobs": "Планировщик или фоновое задание сообщает об ошибке.",
}


def probe():
    conn = HTTPSConnection(HOST, timeout=9)
    try:
        conn.connect()
        expiry = ssl.cert_time_to_seconds(conn.sock.getpeercert()["notAfter"])
        conn.request("GET", "/api/health")
        response = conn.getresponse()
        health = json.loads(response.read(4096))
        if response.status not in (200, 503) or health.get("database") != "ok":
            raise ValueError
        issues = set()
        if response.status != 200 or health.get("status") != "ok":
            issues.add("jobs")
        if expiry - time.time() < 14 * 86400:
            issues.add("tls")
        return issues
    except Exception:
        return {"site"}
    finally:
        conn.close()


def transition(old, issues):
    previous = set(old.get("sent", []))
    if "site" in issues:
        issues |= previous
    samples = sorted(issues)
    if samples != old.get("samples", []):
        return {"samples": samples, "sent": sorted(previous)}, None
    if issues == previous:
        return old, None
    text = [NOTICES[k] for k in sorted(issues - previous)]
    if previous - issues:
        text.append("Работа восстановлена." if not issues else "Часть проблем устранена.")
    return {"samples": samples, "sent": samples}, "Clinic Flow · London\n" + "\n".join(text)


def send(message):
    env = Path.home() / "apps/survey_bot/.env"
    token = next(line.split("=", 1)[1].strip().strip(chr(34)+chr(39))
                 for line in env.read_text().splitlines() if line.startswith("BOT_TOKEN="))
    chat = Path("recipient").read_text().strip()
    if not chat.isdecimal() or not token:
        raise ValueError
    conn = HTTPSConnection("api.telegram.org", timeout=10)
    try:
        conn.request("POST", "/bot" + token + "/sendMessage", urlencode(dict(chat_id=chat, text=message)),
                     {"Content-Type": "application/x-www-form-urlencoded"})
        if not json.loads(conn.getresponse().read()).get("ok"):
            raise ValueError
    finally:
        conn.close()


if __name__ == "__main__":
    os.umask(0o077)
    path = Path("status.json")
    old = json.loads(path.read_text()) if path.exists() else {}
    new, message = transition(old, probe())
    if message:
        try:
            send(message)
        except Exception:
            raise SystemExit("Delivery failed, will retry") from None
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({**new, "updated": int(time.time())}))
    tmp.replace(path)
