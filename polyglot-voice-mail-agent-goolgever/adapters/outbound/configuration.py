import os

def owner_email():
    return os.environ.get("VOICE_MAIL_OWNER_EMAIL", "").strip().casefold()

def allowed_emails():
    """기존 실습 계정과 추가 허용 계정의 정확한 이메일 집합 반환."""
    entries = os.environ.get("VOICE_MAIL_ALLOWED_EMAILS", "").split(",")
    return frozenset(email.strip().casefold() for email in [owner_email(), *entries] if email.strip())

def access_restricted():
    """실습 계정 제한 설정 여부 반환."""
    return bool(allowed_emails())

def is_allowed_account(account):
    """로그인한 계정의 허용 목록 포함 여부 반환."""
    return bool(account and account.authenticated and account.email.casefold() in allowed_emails())

def demo_mode():
    setting = os.getenv("VOICE_MAIL_MODE", "").strip().lower()
    return setting != "live" if setting else not os.getenv("VOICE_MAIL_CONTACTS_FILE", "").strip()
