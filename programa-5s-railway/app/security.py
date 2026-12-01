"""PBKDF2 password hashes with stdlib. Never put credentials in Git or source."""
import hashlib
import hmac
import secrets

ITERATIONS = 390_000

def hash_password(password):
    if len(password) < 10:
        raise ValueError("Senha precisa ter pelo menos 10 caracteres")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}"

def verify_password(password, stored):
    try:
        method, n, salt, ref = stored.split("$")
        if method != "pbkdf2_sha256": return False
        computed = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(n))
        return hmac.compare_digest(computed, bytes.fromhex(ref))
    except (ValueError, TypeError):
        return False
