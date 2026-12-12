"""DSN from the User-level PILLAI_DB_PASSWORD (never printed)."""
import os, urllib.parse
def _user_env(name):
    v = os.environ.get(name)
    if v: return v
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment') as k:
        return winreg.QueryValueEx(k, name)[0]
def dsn():
    pw = urllib.parse.quote(_user_env('PILLAI_DB_PASSWORD'), safe='')
    return f"postgresql://postgres.tmwdtttwzwjeogtwaiht:{pw}@aws-0-ap-southeast-2.pooler.supabase.com:5432/postgres"
def openai_key(): return _user_env('OPENAI_API_KEY')
