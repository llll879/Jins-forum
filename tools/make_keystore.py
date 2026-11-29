#!/usr/bin/env python3
"""Делает ключ подписи APK без Java: python tools/make_keystore.py
Нужен только пакет cryptography (pip install cryptography). Печатает base64 — это значение секрета DEBUG_KEYSTORE_BASE64.
Файл debug.keystore сохраняется рядом — берегите его: потеряете ключ — придётся удалять приложение и ставить заново."""
import base64, datetime, sys
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "BAZAR"), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "BAZAR")])
now = datetime.datetime.now(datetime.timezone.utc)
cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=36500)).sign(key, hashes.SHA256()))
data = pkcs12.serialize_key_and_certificates(b"androiddebugkey", key, cert, None, serialization.BestAvailableEncryption(b"android"))
open("debug.keystore", "wb").write(data)
print(base64.b64encode(data).decode())
print("\nФайл debug.keystore сохранён в текущей папке.", file=sys.stderr)
