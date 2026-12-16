import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
import ssl
import sqlite3
import time
import unicodedata
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen


LIVE = os.getenv("SMS_MODE", "demo") == "solapi"
LIVE_PHONE = os.getenv("DEMO_SMS_RECIPIENT", "")
DB_PATH = Path(os.getenv(
    "SETTLEMENT_DB", Path(__file__).with_name("live.sqlite3" if LIVE else "demo.sqlite3")
))
OTP_SECRET = os.getenv("OTP_SECRET", "").encode() if LIVE else secrets.token_bytes(32)
OTP_LIFETIME = 300
KST = timezone(timedelta(hours=9))
CASES = (
    (1, "active", "김활성", "01000000001", "S-101", 110_000, 3),
    (2, "withdrawn", "이탈퇴", "01000000002", "S-102", 29_000, 2),
    (3, "purged", "박파기", "01000000003", "S-103", 19_000, 5),
)


@contextmanager
def connect(write=False):
    with closing(sqlite3.connect(DB_PATH, timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        if write:
            db.execute("BEGIN IMMEDIATE")
        yield db


def password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def initialize():
    if LIVE and (
        not re.fullmatch(r"010[0-9]{8}", LIVE_PHONE)
        or LIVE_PHONE in {case[3] for case in CASES}
        or len(OTP_SECRET) < 32
        or not os.getenv("SOLAPI_API_KEY")
        or not os.getenv("SOLAPI_API_SECRET")
        or len(os.getenv("SETTLEMENT_ADMIN_PASSWORD", "")) < 16
        or not re.fullmatch(r"[0-9]{8,11}", os.getenv("SOLAPI_SENDER", ""))
    ):
        raise ValueError("솔라피 설정에 빠진 값이 있습니다. README의 환경변수를 확인해 주세요.")
    with connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS demo_setup (mode_and_recipient TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS sellers (
                id INTEGER PRIMARY KEY, withdrawn_at INTEGER
            );
            CREATE TABLE IF NOT EXISTS profiles (
                seller_id INTEGER PRIMARY KEY REFERENCES sellers,
                username TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
                salt BLOB, password_hash BLOB
            );
            CREATE TABLE IF NOT EXISTS claim_contacts (
                seller_id INTEGER PRIMARY KEY REFERENCES sellers,
                name TEXT NOT NULL, phone TEXT UNIQUE NOT NULL
            );
            CREATE TABLE IF NOT EXISTS settlements (
                order_no TEXT PRIMARY KEY, seller_id INTEGER NOT NULL REFERENCES sellers,
                amount INTEGER NOT NULL CHECK(amount > 0), due_on TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS payout_requests (
                order_no TEXT PRIMARY KEY REFERENCES settlements, requested_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS otp_challenges (
                id TEXT PRIMARY KEY, seller_id INTEGER NOT NULL REFERENCES sellers,
                digest TEXT NOT NULL, issued_at INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                consumed INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS otp_seller_time ON otp_challenges(seller_id, issued_at);
            CREATE TABLE IF NOT EXISTS social_claims (
                seller_id INTEGER PRIMARY KEY REFERENCES sellers,
                display_name TEXT NOT NULL, provider TEXT NOT NULL, email TEXT,
                UNIQUE(provider, email)
            );
            CREATE TABLE IF NOT EXISTS support_tickets (
                reference TEXT PRIMARY KEY, provider TEXT NOT NULL, created_at INTEGER NOT NULL
            );
        """)
    with connect(write=True) as db:
        setup = ("solapi:" + LIVE_PHONE) if LIVE else "demo"
        existing = db.execute("SELECT mode_and_recipient FROM demo_setup").fetchone()
        if existing:
            if existing[0] != setup:
                raise ValueError("발송 모드나 수신번호가 변경되었습니다. 새 SQLite 파일을 지정해 주세요.")
            seed_social_claims(db)
            return
        for seller_id, status, name, phone, order_no, amount, days in CASES:
            withdrawn_at = int(time.time()) if status != "active" else None
            db.execute("INSERT INTO sellers VALUES (?, ?)", (seller_id, withdrawn_at))
            if status != "purged":
                salt = secrets.token_bytes(16) if status == "active" else None
                digest = password_hash("Demo-2026!", salt) if salt else None
                db.execute("INSERT INTO profiles VALUES (?, ?, ?, ?, ?)",
                           (seller_id, status + "-01", name, salt, digest))
            recipient = LIVE_PHONE if LIVE and seller_id == 2 else phone
            db.execute("INSERT INTO claim_contacts VALUES (?, ?, ?)", (seller_id, name, recipient))
            due_on = datetime.now(KST).date() + timedelta(days=days)
            db.execute("INSERT INTO settlements VALUES (?, ?, ?, ?)",
                       (order_no, seller_id, amount, due_on.isoformat()))
        db.execute("INSERT INTO demo_setup VALUES (?)", (setup,))
        seed_social_claims(db)


def seed_social_claims(db):
    if db.execute("SELECT 1 FROM social_claims LIMIT 1").fetchone():
        return
    for seller_id, name, provider, email, amount in (
        (4, "카카오 판매자", "카카오", "kakao-seller@example.com", 42000),
        (5, "구글 판매자", "Google", "google-seller@example.com", 36000),
        (6, "이메일 미제공 판매자", "카카오", None, 24000),
    ):
        db.execute("INSERT INTO sellers VALUES (?, ?)", (seller_id, int(time.time())))
        db.execute("INSERT INTO social_claims VALUES (?, ?, ?, ?)", (seller_id, name, provider, email))
        db.execute("INSERT INTO settlements VALUES (?, ?, ?, ?)", (
            f"S-10{seller_id}", seller_id, amount, (datetime.now(KST).date() + timedelta(days=4)).isoformat(),
        ))


def login(username, password):
    if len(username) > 50 or len(password) > 100:
        return None
    with connect() as db:
        row = db.execute("""
            SELECT p.* FROM profiles p JOIN sellers s ON s.id = p.seller_id
            WHERE username = ? AND withdrawn_at IS NULL
        """, (username,)).fetchone()
        if row and hmac.compare_digest(password_hash(password, row["salt"]), row["password_hash"]):
            return row["seller_id"]
    return None


def send_sms(phone, code):
    date_str = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    salt = secrets.token_hex(16)
    api_key = os.environ["SOLAPI_API_KEY"]
    signing_key = os.environ["SOLAPI_API_SECRET"].encode()
    signature = hmac.new(signing_key, (date_str + salt).encode(), "sha256").hexdigest()
    payload = {"messages": [{
        "to": phone, "from": os.environ["SOLAPI_SENDER"], "type": "SMS",
        "text": f"[정산 실습] 인증번호 {code} (5분 이내)",
    }]}
    request = Request("https://api.solapi.com/messages/v4/send-many/detail",
                      data=json.dumps(payload).encode(), method="POST", headers={
        "Content-Type": "application/json",
        "Authorization": f"HMAC-SHA256 apiKey={api_key}, date={date_str}, salt={salt}, signature={signature}",
    })
    with urlopen(request, timeout=10) as response:
        result = json.load(response)
    if result.get("failedMessageList") or result.get("groupInfo", {}).get("count", {}).get("registeredSuccess") != 1:
        raise ValueError("문자 발송 요청이 반려되었습니다.")


def member_revision(seller_id):
    with connect() as db:
        row = db.execute("SELECT salt FROM profiles WHERE seller_id = ?", (seller_id,)).fetchone()
        return row["salt"] if row else None


def code_digest(challenge_id, code):
    return hmac.new(OTP_SECRET, f"{challenge_id}:{code}".encode(), "sha256").hexdigest()


def issue_code(name, phone):
    name = unicodedata.normalize("NFC", name.strip())
    phone = re.sub(r"[ -]", "", phone.strip())
    if not 1 <= len(name) <= 50 or not re.fullmatch(r"010[0-9]{8}", phone):
        return None, None
    if LIVE and phone != LIVE_PHONE:
        return None, None
    with connect() as db:
        row = db.execute("""
            SELECT s.id FROM sellers s JOIN claim_contacts c ON s.id = c.seller_id
            WHERE c.name = ? AND c.phone = ? AND s.withdrawn_at IS NOT NULL
        """, (name, phone)).fetchone()
    return issue_challenge(row["id"], lambda code: send_sms(phone, code)) if row else (None, None)


def issue_email_code(provider, email):
    email = email.strip().lower()
    if LIVE and (
        email != os.getenv("DEMO_EMAIL_RECIPIENT", "").lower()
        or provider != os.getenv("DEMO_EMAIL_PROVIDER")
        or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email)
        or not all(os.getenv(key) for key in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"))
    ):
        return None, None
    # In live mode an explicitly configured recipient replaces only the chosen
    # teaching address. No stored example.com address is sent email.
    lookup_email = email
    if LIVE:
        lookup_email = {"카카오": "kakao-seller@example.com", "Google": "google-seller@example.com"}.get(provider, "")
    with connect() as db:
        row = db.execute("""
            SELECT s.id FROM sellers s JOIN social_claims c ON s.id = c.seller_id
            WHERE c.provider = ? AND c.email = ? AND s.withdrawn_at IS NOT NULL
        """, (provider, lookup_email)).fetchone()
    return issue_challenge(row["id"], lambda code: send_email(email, code)) if row else (None, None)


def send_email(email, code):
    message = EmailMessage()
    message["From"] = os.environ["SMTP_USER"]
    message["To"] = email
    message["Subject"] = "정산 실습 인증번호"
    message.set_content(f"인증번호는 {code}입니다. 5분 이내에 입력해 주세요.")
    with smtplib.SMTP_SSL(os.environ["SMTP_HOST"], 465, timeout=10,
                          context=ssl.create_default_context()) as smtp:
        smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        smtp.send_message(message)


def issue_challenge(seller_id, send):
    now = int(time.time())
    challenge_id = secrets.token_urlsafe(24)
    code = f"{secrets.randbelow(1_000_000):06}"
    with connect(write=True) as db:
        if not db.execute("SELECT 1 FROM sellers WHERE id = ? AND withdrawn_at IS NOT NULL",
                          (seller_id,)).fetchone():
            return None, None
        db.execute("DELETE FROM otp_challenges WHERE issued_at <= ?", (now - 3600,))
        count, last = db.execute("""
            SELECT COUNT(*), MAX(issued_at) FROM otp_challenges WHERE seller_id = ?
        """, (seller_id,)).fetchone()
        if count >= 5 or (last is not None and now - last < 60):
            return None, None
        db.execute("UPDATE otp_challenges SET consumed = 1 WHERE seller_id = ?", (seller_id,))
        db.execute("INSERT INTO otp_challenges (id, seller_id, digest, issued_at) VALUES (?, ?, ?, ?)",
                   (challenge_id, seller_id, code_digest(challenge_id, code), now))
    if LIVE:
        try:
            send(code)
        except (URLError, OSError, ValueError, TypeError, AttributeError):
            with connect(write=True) as db:
                db.execute("UPDATE otp_challenges SET consumed = 1 WHERE id = ?", (challenge_id,))
            return None, None
    return challenge_id, None if LIVE else code


def verify_code(challenge_id, code):
    if not challenge_id or not re.fullmatch(r"[0-9]{6}", code):
        return None
    now = int(time.time())
    with connect(write=True) as db:
        row = db.execute("""
            SELECT o.* FROM otp_challenges o JOIN sellers s ON s.id = o.seller_id
            WHERE o.id = ? AND o.consumed = 0 AND o.attempts < 5 AND o.issued_at > ?
                AND s.withdrawn_at IS NOT NULL
        """, (challenge_id, now - OTP_LIFETIME)).fetchone()
        if not row:
            return None
        matched = hmac.compare_digest(row["digest"], code_digest(challenge_id, code))
        db.execute("UPDATE otp_challenges SET attempts = attempts + 1, consumed = ? WHERE id = ?",
                   (int(matched), challenge_id))
        return row["seller_id"] if matched else None


def settlements(seller_id, withdrawn):
    with connect() as db:
        return db.execute("""
            SELECT t.*, r.requested_at FROM settlements t JOIN sellers s ON s.id = t.seller_id
            LEFT JOIN payout_requests r USING (order_no)
            WHERE s.id = ? AND (s.withdrawn_at IS NOT NULL) = ?
            ORDER BY due_on, order_no
        """, (seller_id, withdrawn)).fetchall()


def request_payout(seller_id, order_no):
    with connect(write=True) as db:
        cursor = db.execute("""
            INSERT INTO payout_requests (order_no, requested_at)
            SELECT t.order_no, ? FROM settlements t JOIN sellers s ON s.id = t.seller_id
            WHERE s.id = ? AND t.order_no = ? AND s.withdrawn_at IS NOT NULL
            ON CONFLICT(order_no) DO NOTHING
        """, (int(time.time()), seller_id, order_no))
        return cursor.rowcount == 1


def restore_account(seller_id, username, password):
    username = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9_-]{4,40}", username) or not 10 <= len(password) <= 100:
        return "아이디는 영문·숫자·하이픈·밑줄 4~40자, 비밀번호는 10~100자로 입력해 주세요."
    salt = secrets.token_bytes(16)
    digest = password_hash(password, salt)
    with connect(write=True) as db:
        if not restorable_profile(db, seller_id):
            return "복구 가능한 회원 프로필이 없습니다. 탈퇴 후 정산 메뉴를 이용해 주세요."
        if db.execute("SELECT 1 FROM profiles WHERE username = ?", (username,)).fetchone():
            return "다른 아이디를 입력해 주세요."
        db.execute("UPDATE profiles SET username = ?, salt = ?, password_hash = ? WHERE seller_id = ?",
                   (username, salt, digest, seller_id))
        db.execute("UPDATE sellers SET withdrawn_at = NULL WHERE id = ?", (seller_id,))
        db.execute("DELETE FROM otp_challenges WHERE seller_id = ?", (seller_id,))
    return None


def restorable_profile(db, seller_id):
    return db.execute("""
        SELECT 1 FROM profiles p JOIN sellers s ON s.id = p.seller_id
        WHERE s.id = ? AND s.withdrawn_at IS NOT NULL
            AND EXISTS (SELECT 1 FROM settlements WHERE seller_id = s.id)
    """, (seller_id,)).fetchone()


def can_restore(seller_id):
    with connect() as db:
        return bool(restorable_profile(db, seller_id))


def withdraw(seller_id):
    with connect(write=True) as db:
        db.execute("UPDATE sellers SET withdrawn_at = ? WHERE id = ? AND withdrawn_at IS NULL",
                   (int(time.time()), seller_id))
        db.execute("UPDATE profiles SET salt = NULL, password_hash = NULL WHERE seller_id = ?",
                   (seller_id,))


def purge_profile(seller_id):
    with connect(write=True) as db:
        db.execute("""
            DELETE FROM profiles WHERE seller_id = ? AND seller_id IN
                (SELECT id FROM sellers WHERE withdrawn_at IS NOT NULL)
        """, (seller_id,))


def admin_settlements():
    with connect() as db:
        return db.execute("""
            SELECT s.id, COALESCE(c.name, sc.display_name) AS name, s.withdrawn_at,
                   p.seller_id IS NOT NULL AS has_profile, sc.provider,
                   t.order_no, t.amount, t.due_on, r.requested_at
            FROM sellers s LEFT JOIN claim_contacts c ON c.seller_id = s.id
            LEFT JOIN social_claims sc ON sc.seller_id = s.id
            LEFT JOIN profiles p ON p.seller_id = s.id
            JOIN settlements t ON t.seller_id = s.id
            LEFT JOIN payout_requests r USING (order_no)
            ORDER BY s.id
        """).fetchall()


def open_support_ticket(provider):
    if provider not in ("카카오", "Google"):
        raise ValueError("가입 경로를 확인해 주세요.")
    reference = "SUP-" + secrets.token_hex(8).upper()
    with connect(write=True) as db:
        db.execute("INSERT INTO support_tickets VALUES (?, ?, ?)", (reference, provider, int(time.time())))
    return reference


def support_tickets():
    with connect() as db:
        return db.execute("SELECT * FROM support_tickets ORDER BY created_at DESC").fetchall()
