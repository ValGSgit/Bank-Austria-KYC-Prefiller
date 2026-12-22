"""The TLS check, against real TLS servers on this machine."""

import datetime
import socket
import ssl
import threading

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from scripts.check_tls import Unclear, chosen_group, main, supports_post_quantum

HYBRID = ssl.OPENSSL_VERSION_INFO[:2] >= (3, 5)


@pytest.fixture(scope="module")
def certificate(tmp_path_factory):
    key = ec.generate_private_key(ec.SECP256R1())
    name, now = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")]), datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
            .not_valid_before(now).not_valid_after(now + datetime.timedelta(days=1)).sign(key, hashes.SHA256()))
    path = tmp_path_factory.mktemp("tls") / "server.pem"
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
                     + cert.public_bytes(serialization.Encoding.PEM))
    return path


@pytest.fixture
def serve():
    listeners = []

    def start(handle):
        listener = socket.create_server(("127.0.0.1", 0))
        listeners.append(listener)

        def run():
            connection, _ = listener.accept()
            with connection:
                handle(connection)

        threading.Thread(target=run, daemon=True).start()
        return listener.getsockname()[1]

    yield start
    for listener in listeners:
        listener.close()


def tls(certificate, **limits):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate)
    if "curve" in limits:
        context.set_ecdh_curve(limits["curve"])
    if "maximum" in limits:
        context.maximum_version = limits["maximum"]

    def handle(connection):
        try:
            context.wrap_socket(connection, server_side=True)
        except (ssl.SSLError, OSError):
            pass  # the check hangs up after the greeting
    return handle


@pytest.mark.skipif(not HYBRID, reason="this Python's OpenSSL is older than 3.5")
def test_hybrid_server_is_recognised(certificate, serve):
    assert supports_post_quantum("127.0.0.1", serve(tls(certificate)))


@pytest.mark.parametrize("limits", [{"curve": "prime256v1"}, {"maximum": ssl.TLSVersion.TLSv1_2}], ids=["classical curve", "TLS 1.2"])
def test_classical_server_is_recognised(certificate, serve, limits):
    assert not supports_post_quantum("127.0.0.1", serve(tls(certificate, **limits)))


def test_no_verdict_without_a_tls_answer(serve, capsys):
    with pytest.raises(Unclear):
        supports_post_quantum("127.0.0.1", serve(lambda c: c.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")), timeout=2)
    with pytest.raises(Unclear):
        supports_post_quantum("127.0.0.1", serve(lambda c: None))
    for answer in ((22, b"\x02\x00"), (22, b""), (21, b"\x02\x70"), (23, b"abc")):
        with pytest.raises(Unclear):
            chosen_group(*answer)
    assert main("") == 2
