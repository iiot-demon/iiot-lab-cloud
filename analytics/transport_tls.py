"""TLS contexts that never disable server identity or certificate verification."""
import os
from pathlib import Path
import ssl


def required_path(variable):
    value = os.getenv(variable)
    if os.getenv("IIOT_TLS_REQUIRED") == "1" and not value:
        raise RuntimeError(f"{variable} must be configured in secure mode")
    return Path(value) if value else None


def client_context(directory):
    directory = Path(directory)
    ctx = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=str(directory/"ca.pem"))
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(directory/"cert.pem", directory/"key.pem")
    return ctx


def server_context(directory):
    directory = Path(directory)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(directory/"cert.pem", directory/"key.pem")
    # Only the issuing CA for this protocol may authenticate clients.
    ctx.load_verify_locations(cafile=str(directory/"peer-ca.pem"))
    ctx.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


def mqtt_tls(client, variable="MQTT_TLS_DIR"):
    directory = required_path(variable)
    if directory:
        client.tls_set_context(client_context(directory))
    return client
