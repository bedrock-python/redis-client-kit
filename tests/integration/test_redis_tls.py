"""Certificate files as people have them, against a Redis that demands a client certificate."""

import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import LogMessageWaitStrategy

from redis_client_kit import (
    close_async_redis_client,
    close_redis_client,
    create_async_redis_client,
    create_redis_client,
)

from .conftest import REDIS_IMAGE, FakeRedisSettings, is_docker_available

pytestmark = [
    pytest.mark.skipif(not is_docker_available(), reason="Docker is not available"),
    pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl is not available"),
]

TLS_PORT = 6380

_OPENSSL_CONFIG = """
[req]
distinguished_name = name
prompt = no
[name]
CN = redis-client-kit test
[ca]
basicConstraints = critical, CA:TRUE
keyUsage = critical, keyCertSign, cRLSign
subjectKeyIdentifier = hash
[leaf]
subjectAltName = DNS:localhost, IP:127.0.0.1
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid
"""


def _make_certificates(directory: Path) -> None:
    def openssl(*args: str) -> None:
        subprocess.run(["openssl", *args], cwd=directory, check=True, capture_output=True)  # noqa: S603

    def certificate_authority(name: str) -> None:
        openssl("genrsa", "-out", f"{name}.key", "2048")
        openssl(
            *("req", "-x509", "-new", "-key", f"{name}.key", "-out", f"{name}.crt", "-days", "2"),
            *("-config", "openssl.cnf", "-extensions", "ca", "-subj", f"/CN={name}"),
        )

    def certificate(name: str) -> None:
        openssl("req", "-new", "-key", f"{name}.key", "-out", f"{name}.csr", "-config", "openssl.cnf")
        openssl(
            *("x509", "-req", "-in", f"{name}.csr", "-CA", "ca.crt", "-CAkey", "ca.key", "-CAcreateserial"),
            *("-out", f"{name}.crt", "-days", "2", "-extfile", "openssl.cnf", "-extensions", "leaf"),
        )

    (directory / "openssl.cnf").write_text(_OPENSSL_CONFIG)
    certificate_authority("ca")
    certificate_authority("retired-ca")
    openssl("genrsa", "-out", "rsa.key", "2048")
    openssl("ecparam", "-name", "prime256v1", "-genkey", "-out", "ec.key")
    certificate("rsa")
    certificate("ec")
    openssl("pkcs8", "-topk8", "-nocrypt", "-in", "rsa.key", "-out", "rsa-pkcs8.key")
    _write_traditional_rsa_key(directory)

    ca, retired_ca = (directory / "ca.crt").read_text(), (directory / "retired-ca.crt").read_text()
    (directory / "bundle.crt").write_text(f"# retired in 2027\n{retired_ca}\n# current, Zürich\n{ca}", encoding="utf-8")
    (directory / "chain.crt").write_text((directory / "rsa.crt").read_text() + ca)
    for path in directory.iterdir():
        path.chmod(0o644)  # Redis in the container runs as another user
    directory.chmod(0o755)


def _write_traditional_rsa_key(directory: Path) -> None:
    """Write ``rsa-traditional.key``; only OpenSSL 3 needs, and only it knows, ``-traditional``."""
    command = ["openssl", "rsa", "-in", "rsa.key", "-out", "rsa-traditional.key"]
    if subprocess.run([*command, "-traditional"], cwd=directory, capture_output=True, check=False).returncode:  # noqa: S603
        subprocess.run(command, cwd=directory, capture_output=True, check=True)  # noqa: S603


@pytest.fixture(scope="module")
def certificates(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("tls")
    _make_certificates(directory)
    return directory


@pytest.fixture(scope="module")
def tls_redis(certificates: Path) -> Iterator[DockerContainer]:
    container = (
        DockerContainer(REDIS_IMAGE)
        .with_exposed_ports(TLS_PORT)
        .with_volume_mapping(str(certificates), "/tls", "ro")
        .with_command(
            f"redis-server --port 0 --tls-port {TLS_PORT} --tls-auth-clients yes --tls-ca-cert-file /tls/ca.crt "
            "--tls-cert-file /tls/rsa.crt --tls-key-file /tls/rsa-pkcs8.key"
        )
        .waiting_for(LogMessageWaitStrategy("Ready to accept connections"))
    )
    with container:
        yield container


@pytest.fixture(
    params=[
        ("ca.crt", "rsa.crt", "rsa-pkcs8.key", "BEGIN PRIVATE KEY"),
        ("ca.crt", "rsa.crt", "rsa-traditional.key", "BEGIN RSA PRIVATE KEY"),
        ("ca.crt", "ec.crt", "ec.key", "BEGIN EC PRIVATE KEY"),
        ("bundle.crt", "chain.crt", "rsa-pkcs8.key", "BEGIN PRIVATE KEY"),
    ],
    ids=["pkcs8-key", "rsa-key", "ec-key", "ca-bundle-and-chain"],
)
def tls_settings(request: pytest.FixtureRequest, certificates: Path, tls_redis: DockerContainer) -> FakeRedisSettings:
    ca_certs, certfile, keyfile, key_header = request.param
    assert key_header in (certificates / keyfile).read_text()
    settings = FakeRedisSettings()
    settings.connection.host = "localhost"
    settings.connection.port = int(tls_redis.get_exposed_port(TLS_PORT))
    settings.retry.enabled = False
    settings.ssl.enabled = True
    settings.ssl.cert_reqs = "required"
    settings.ssl.ca_certs = str(certificates / ca_certs)
    settings.ssl.certfile = str(certificates / certfile)
    settings.ssl.keyfile = str(certificates / keyfile)
    return settings


@pytest.mark.asyncio
async def test__async_client__certificate_files__connects_over_mutual_tls(tls_settings: FakeRedisSettings) -> None:
    # Arrange
    client = create_async_redis_client(tls_settings)

    # Act
    try:
        reply = await client.ping()
    finally:
        await close_async_redis_client(client)

    # Assert
    assert reply is True


def test__sync_client__certificate_files__connects_over_mutual_tls(tls_settings: FakeRedisSettings) -> None:
    # Arrange
    client = create_redis_client(tls_settings)

    # Act
    try:
        reply = client.ping()
    finally:
        close_redis_client(client)

    # Assert
    assert reply is True
