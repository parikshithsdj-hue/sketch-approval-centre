"""Encrypted access for other devices on the office network."""
import http.server
import os
import pathlib
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time


class TLSServer(http.server.ThreadingHTTPServer):
    """Each connection does its TLS handshake in its own thread, so one stalled device cannot block the rest."""
    def __init__(self, address, handler, cert, key):
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.minimum_version = ssl.TLSVersion.TLSv1_2
        self.context.load_cert_chain(cert, key)
        self.asked = threading.local()  # the name in the link this device opened; links by number send none
        self.context.sni_callback = lambda link, name, context: setattr(self.asked, "name", name)
        self.secure = True
        super().__init__(address, handler)

    def finish_request(self, request, client_address):
        request.settimeout(15)
        self.asked.name = None
        link = self.context.wrap_socket(request, server_side=True)
        try:
            super().finish_request(link, client_address)
        finally:
            try: link.shutdown(socket.SHUT_RDWR)
            except OSError: pass
            link.close()

    def handle_error(self, request, client_address):
        # Browsers drop the first connection while they ask about the certificate, so one line is enough.
        error = sys.exc_info()[1]
        print(client_address[0], time.strftime("[%d/%b/%Y %H:%M:%S]"), "connection not completed:",
              getattr(error, "reason", None) or type(error).__name__,
              "link:", ascii(getattr(self.asked, "name", None) or "number")[:100], flush=True)


def computer_name():
    name = socket.gethostname().split(".")[0]
    if shutil.which("scutil"):
        name = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, encoding="utf-8").stdout.strip() or name
    return name + ".local"


def address():
    """This computer's address on the network. Nothing is sent: connecting UDP only picks a route."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))
            return probe.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def certificate(folder, limited=True):
    """Return (cert, key), creating this office's own certificates the first time.

    office-ca.pem is the one other devices install to stop the browser warning. It can only vouch for this
    computer's name, and its signing key is thrown away once office-cert.pem is signed, so it can never
    vouch for anything else. Addresses are left out: they change, and the name does not. limited=False leaves
    out the name limit, for devices that refuse it; discarding the key is then the only protection.
    """
    folder = pathlib.Path(folder)
    authority, cert, key = folder / "office-ca.pem", folder / "office-cert.pem", folder / "office-key.pem"
    if cert.exists() and key.exists():
        return cert, key
    tool = shutil.which("openssl")
    if not tool:
        raise SystemExit("OpenSSL was not found. Ask IT for a certificate and use --host, --cert and --key.")
    name = computer_name()

    def run(*args):
        done = subprocess.run([tool, *map(str, args)], capture_output=True, encoding="utf-8")
        if done.returncode:
            raise SystemExit("The certificate could not be created: " + done.stderr.strip()[-200:])

    with tempfile.TemporaryDirectory() as temp:  # readable by this account only
        temp = pathlib.Path(temp)
        settings, issuer = temp / "cert.cnf", temp / "issuer.cnf"
        settings.write_text(
            "[req]\ndistinguished_name=dn\nprompt=no\n[dn]\nCN=" + name[:64] + "\n"
            "[ca]\nbasicConstraints=critical,CA:TRUE,pathlen:0\nkeyUsage=critical,keyCertSign,cRLSign\nsubjectKeyIdentifier=hash\n" +
            ("extendedKeyUsage=serverAuth\nnameConstraints=critical,permitted;DNS:" + name +
             ",excluded;IP:0.0.0.0/0.0.0.0,excluded;IP:0:0:0:0:0:0:0:0/0:0:0:0:0:0:0:0\n" if limited else "") +
            "[site]\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n"
            "extendedKeyUsage=serverAuth\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n"
            "subjectAltName=DNS:" + name + "\n", encoding="utf-8")
        issuer.write_text(settings.read_text(encoding="utf-8").replace("CN=" + name[:64], "CN=Office register " + ("" if limited else "plain ") + name[:40], 1), encoding="utf-8")
        new = ["-newkey", "rsa:2048", "-nodes", "-sha256", "-config"]
        run("req", "-x509", *new, issuer, "-extensions", "ca", "-days", 800,
            "-keyout", temp / "ca.key", "-out", temp / "ca.pem")
        run("req", *new, settings, "-keyout", temp / "site.key", "-out", temp / "site.csr")
        run("x509", "-req", "-in", temp / "site.csr", "-CA", temp / "ca.pem", "-CAkey", temp / "ca.key", "-sha256", "-days", 799,
            "-set_serial", "0x" + os.urandom(8).hex(), "-extfile", settings, "-extensions", "site", "-out", temp / "site.pem")
        if key.exists(): key.unlink()
        with os.fdopen(os.open(str(key), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as out:
            out.write((temp / "site.key").read_text())
        authority.write_text((temp / "ca.pem").read_text())
        cert.write_text((temp / "site.pem").read_text())
    return cert, key


def fingerprint(cert):
    import hashlib
    der = ssl.PEM_cert_to_DER_cert(pathlib.Path(cert).read_text())
    return ":".join(f"{b:02X}" for b in hashlib.sha256(der).digest())
