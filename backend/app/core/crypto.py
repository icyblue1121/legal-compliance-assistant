"""AES-256-GCM 加密/解密，用于保护数据库中的敏感配置"""
import os
import base64
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_SECRET_KEY = bytes.fromhex(os.environ.get("SECRET_KEY", "0" * 64))


def encrypt(plaintext: str) -> str:
    """加密字符串，返回 base64 编码的 nonce+ciphertext"""
    nonce = os.urandom(12)
    aesgcm = AESGCM(_SECRET_KEY)
    ct = aesgcm.encrypt(nonce, plaintext.encode(), None)
    return base64.b64encode(nonce + ct).decode()


def decrypt(token: str) -> str:
    """解密 base64 编码的 nonce+ciphertext"""
    raw = base64.b64decode(token.encode())
    nonce, ct = raw[:12], raw[12:]
    aesgcm = AESGCM(_SECRET_KEY)
    return aesgcm.decrypt(nonce, ct, None).decode()
