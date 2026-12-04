import os

def owner_email():
    return os.environ.get("VOICE_MAIL_OWNER_EMAIL", "").strip().casefold()

def is_owner(account):
    owner = owner_email()
    return bool(owner and account.authenticated and account.email.casefold() == owner)

def demo_mode():
    setting = os.getenv("VOICE_MAIL_MODE", "").strip().lower()
    return setting != "live" if setting else not os.getenv("VOICE_MAIL_CONTACTS_FILE", "").strip()
