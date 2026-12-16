"""Open the local InternConnect on a phone on the same Wi-Fi, over HTTPS.

Phones allow the camera and location only on HTTPS pages, so the normal local site (http://127.0.0.1:5500) cannot test
time in. This script serves pages/ and assets/ over HTTPS on this PC's Wi-Fi address and passes /app-api/ to the app
API (8001) and /ai-api/ to the AI service (8000), the same layout as deploy/nginx-internconnect.conf.

Start the servers first (.\\start-local.cmd), then:

    ai-service\\.venv\\Scripts\\python.exe scripts\\phone_preview.py

and open the printed address on the phone. The certificate is made on this PC (.local\\phone-preview\\, git-ignored), so
the phone warns once that the connection is not private: choose Advanced, then continue. Anyone on the same Wi-Fi can
reach the address while this runs; stop it with Ctrl+C when done. For development only, never on a real server.
"""
import argparse
import datetime
import http.client
import ipaddress
import mimetypes
import socket
import ssl
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
CERT_DIR = ROOT / '.local' / 'phone-preview'
# Hop-by-hop headers are not passed on (RFC 9110 section 7.6.1).
HOP = {'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'te', 'trailer', 'transfer-encoding', 'upgrade', 'host'}
ROUTES = [('/app-api/', 8001, 60), ('/ai-api/', 8000, 120)]


def wifi_address():
    """This PC's address on the local network (no packet is sent: a UDP connect only picks the outgoing interface)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(('10.255.255.255', 1))
        return probe.getsockname()[0]


def make_certificate(address):
    """A self-signed certificate for this address, made again when the address changes."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    CERT_DIR.mkdir(parents=True, exist_ok=True)
    cert_file, key_file, made_for = CERT_DIR / 'cert.pem', CERT_DIR / 'key.pem', CERT_DIR / 'address.txt'
    if cert_file.exists() and key_file.exists() and made_for.exists() and made_for.read_text().strip() == address:
        return cert_file, key_file
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'InternConnect phone preview')])
    now = datetime.datetime.now(datetime.timezone.utc)
    names = [x509.IPAddress(ipaddress.ip_address(address)), x509.DNSName('localhost')]
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=5))
            .not_valid_after(now + datetime.timedelta(days=30))
            .add_extension(x509.SubjectAlternativeName(names), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    made_for.write_text(address)
    return cert_file, key_file


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        sys.stdout.write('%s %s\n' % (self.address_string(), fmt % args))

    def send_plain(self, status, text='', extra=()):
        body = text.encode('utf-8')
        self.send_response(status)
        for header in extra:
            self.send_header(*header)
        self.send_header('Content-Type', 'text/plain; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def handle_any(self):
        path = urlsplit(self.path).path
        if path.startswith('/ai-api/api/resume/'):
            return self.send_plain(404, 'Not found')   # called by the app service only, as on the server
        for prefix, port, timeout in ROUTES:
            if path.startswith(prefix):
                return self.forward(port, timeout, self.path[len(prefix) - 1:])
        if self.command not in ('GET', 'HEAD'):
            return self.send_plain(405, 'Method not allowed')
        if path == '/':
            return self.send_plain(302, '', [('Location', '/pages/auth/login.html')])
        return self.serve_file(path)

    def serve_file(self, path):
        relative = unquote(path).lstrip('/')
        target = (ROOT / relative).resolve()
        allowed = (ROOT / 'pages', ROOT / 'assets')
        if not any(target.is_relative_to(base) for base in allowed) or not target.is_file():
            return self.send_plain(404, 'Not found')
        body = target.read_bytes()
        kind = mimetypes.guess_type(target.name)[0] or 'application/octet-stream'
        if kind.startswith('text/') or kind in ('application/javascript', 'application/json', 'image/svg+xml'):
            kind += '; charset=utf-8'
        self.send_response(200)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def forward(self, port, timeout, target):
        length = int(self.headers.get('Content-Length') or 0)
        body = self.rfile.read(length) if length else None
        headers = {key: value for key, value in self.headers.items() if key.lower() not in HOP}
        headers['Host'] = '127.0.0.1:%d' % port
        headers['X-Forwarded-Proto'] = 'https'
        upstream = http.client.HTTPConnection('127.0.0.1', port, timeout=timeout)
        try:
            upstream.request(self.command, target, body=body, headers=headers)
            answer = upstream.getresponse()
            data = answer.read()
        except OSError:
            return self.send_plain(502, 'Nothing is answering on port %d. Start the servers with .\\start-local.cmd.' % port)
        finally:
            upstream.close()
        self.send_response(answer.status, answer.reason)
        for key, value in answer.getheaders():   # keeps every Set-Cookie header
            if key.lower() not in HOP and key.lower() != 'content-length':
                self.send_header(key, value)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(data)

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = handle_any


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--address', help="this PC's Wi-Fi address (found automatically)")
    parser.add_argument('--port', type=int, default=8443)
    parser.add_argument('--app-port', type=int, default=8001, help='app API port (tests use another copy)')
    parser.add_argument('--ai-port', type=int, default=8000, help='AI service port (tests use another copy)')
    args = parser.parse_args()
    ROUTES[:] = [('/app-api/', args.app_port, 60), ('/ai-api/', args.ai_port, 120)]
    address = args.address or wifi_address()
    if not args.address and ipaddress.ip_address(address).is_loopback:
        sys.exit('No Wi-Fi address found. Connect to Wi-Fi or pass --address.')
    cert_file, key_file = make_certificate(address)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert_file, key_file)
    server = ThreadingHTTPServer((address, args.port), Handler)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    print('Open on the phone (same Wi-Fi): https://%s:%d/' % (address, args.port))
    print('The phone warns once that the connection is not private: choose Advanced, then continue.')
    print('Press Ctrl+C to stop.')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
