"""Offline checks: python test_imap_mcp.py"""
import email
from email.policy import default as default_policy

import imap_mcp as im

assert im.imap_date("2026-11-04") == "04-Nov-2026"
assert im.msg_time("Sun, 06 Dec 2026 15:14:49 +0100") == 1796566489 and im.msg_time("") == 0 and im.msg_time("basura") == 0
assert im.quote('a "b" \\c') == '"a \\"b\\" \\\\c"'
assert im.decode("=?utf-8?q?Caf=C3=A9?=") == "Café"
assert im.html_to_text("<style>x{}</style><p>Hola&nbsp;<b>Diego</b></p><br>Adiós") == "Hola\xa0Diego\n\nAdiós"

orig = email.message_from_bytes(
    b"From: a@x.com\r\nSubject: Hola\r\nMessage-ID: <1@x.com>\r\nReferences: <0@x.com>\r\n\r\nbody",
    policy=default_policy)
msg = im.build_message("you@example.com", "a@x.com", "Re: Hola", "Gracias, ñ", reply_to_msg=orig)
assert msg["In-Reply-To"] == "<1@x.com>"
assert msg["References"] == "<0@x.com> <1@x.com>"
assert msg["Message-ID"].endswith("@example.com>")
assert "ñ" in msg.get_content()

# attachments: type from the extension, checked before anything is sent
import os, tempfile
tmp = tempfile.mkdtemp()
png = os.path.join(tmp, "captura.png"); open(png, "wb").write(b"\x89PNG fake")
pdf = os.path.join(tmp, "Factura 1.pdf"); open(pdf, "wb").write(b"%PDF-1.4")
msg = im.build_message("you@example.com", "a@x.com", "Hola", "Te adjunto", attachments=[png, pdf])
parts = list(msg.iter_attachments())
assert [p.get_filename() for p in parts] == ["captura.png", "Factura 1.pdf"]
assert [p.get_content_type() for p in parts] == ["image/png", "application/pdf"]
assert parts[0].get_content() == b"\x89PNG fake" and msg.get_body(("plain",)).get_content().strip() == "Te adjunto"
assert im.attachment_names(msg) == ["captura.png", "Factura 1.pdf"]
for bad in ([os.path.join(tmp, "no.png")], [tmp]):
    try:
        im.read_attachments(bad)
        raise SystemExit("missing attachment accepted")
    except ValueError:
        pass
old = im.MAX_ATTACH_BYTES; im.MAX_ATTACH_BYTES = 12
try:
    im.read_attachments([png, pdf])
    raise SystemExit("oversized attachments accepted")
except ValueError:
    pass
finally:
    im.MAX_ATTACH_BYTES = old
assert im.read_attachments(None) == []
print("OK attachments")

# protocol
box = None
r = im.handle(box, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
assert r["result"]["protocolVersion"] == "2025-06-18"
assert im.handle(box, {"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
names = [t["name"] for t in im.handle(box, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]]
assert names == ["list_folders", "search_emails", "read_email", "create_draft", "send_email",
                 "move_email", "mark_spam", "not_spam", "trash_email", "mark_email"]

# special folders: SPECIAL-USE flag first, then name (Junk preferred over spam)
class FakeList:
    def __init__(self, lines): self.lines = lines
    def list(self): return "OK", [l.encode() for l in self.lines]
b = im.Mailbox({})
fake = FakeList([r'(\HasNoChildren) "." INBOX.spam', r'(\HasNoChildren) "." INBOX.Junk',
                 r'(\HasNoChildren) "." INBOX.Trash', r'(\HasNoChildren \Sent) "." "INBOX.Enviados"'])
assert b.special(fake, "Junk") == "INBOX.Junk"
assert b.special(fake, "Trash") == "INBOX.Trash"
assert b.special(fake, "Sent") == "INBOX.Enviados"
assert b.special(fake, "Drafts") == "INBOX.Drafts"
try:
    im.Mailbox({}).set_flags(1)
    raise SystemExit("mark_email accepted no flags")
except ValueError:
    pass
r = im.handle(box, {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "nope"}})
assert r["result"]["isError"]
assert im.handle(box, {"jsonrpc": "2.0", "id": 4, "method": "foo"})["error"]["code"] == -32601

# security
import time
for bad in ("a\r\nb", "x\n", "\0"):
    try:
        im.quote(bad)
        raise SystemExit(f"quote accepted {bad!r}")
    except ValueError:
        pass
for bad in ("1:*", "1 BODY[]", 0, -1, True, 1.5):
    try:
        im.check_uid(bad)
        raise SystemExit(f"check_uid accepted {bad!r}")
    except ValueError:
        pass
assert im.check_uid(42) == "42"
t0 = time.time()
im.html_to_text("<script " * 20000)
assert time.time() - t0 < 1, "html_to_text is slow on unclosed tags"
assert im.html_to_text("a<script>x</script>b<SCRIPT>y</Script>c<style>z") == "abc"
try:
    im.Mailbox({}).send(body="x", reply_to_uid=1)
    raise SystemExit("send_email accepted a reply without 'to'")
except ValueError:
    pass
print("OK")

# setup helpers
import json, os, tempfile
cfg = {"user": "you@example.com", "imap_host": "mail.example.com", "smtp_host": "mail.example.com",
       "imap_port": 993, "smtp_port": 465}
assert im.server_env(cfg) == {"MAIL_USER": "you@example.com"}
assert im.server_env({**cfg, "imap_host": "x.host", "smtp_host": "x.host"})["IMAP_HOST"] == "x.host"
with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "claude_desktop_config.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"mcpServers": {"other": {"command": "x"}}, "keep": 1}, f)
    im.add_to_desktop(path, "mail-example", cfg)
    data = json.load(open(path, encoding="utf-8"))
    assert data["keep"] == 1 and "other" in data["mcpServers"]
    assert data["mcpServers"]["mail-example"]["env"] == {"MAIL_USER": "you@example.com"}
    assert os.path.exists(path + ".bak")
    os.remove(path); os.remove(path + ".bak")
    im.add_to_desktop(path, "mail-example", cfg)  # no config file yet
    assert "mail-example" in json.load(open(path, encoding="utf-8"))["mcpServers"]
assert "server name" in im.test_login({**cfg, "imap_host": "nonexistent.invalid"}, "x")
print("OK setup")

# password prompt: Ctrl+V pastes from the clipboard instead of storing "\x16"
def keys(seq):
    it = iter(seq)
    return lambda: next(it)
out = []
assert im.collect_password(keys("ab\x16\r"), out.append, lambda: "C$d e\r\n") == "abC$d e"
assert "".join(out) == "**" + "*" * 5
assert im.collect_password(keys("xy\bz\r"), lambda s: None, lambda: "") == "xz"
assert im.collect_password(keys("\x00Ha\r"), lambda s: None, lambda: "") == "a"  # arrow key skipped
try:
    im.collect_password(keys("a\x03"), lambda s: None, lambda: "")
    raise SystemExit("Ctrl+C did not interrupt the password prompt")
except KeyboardInterrupt:
    pass
assert callable(im.read_password) and im.read_password.__code__.co_varnames[0] == "user"
print("OK password prompt")

# STARTTLS, custom CA cert and Proton Mail Bridge support
assert im._tls_mode(None, 993, (143, 1143)) == "ssl"
assert im._tls_mode(None, 1143, (143, 1143)) == "starttls"
assert im._tls_mode(None, 143, (143, 1143)) == "starttls"
assert im._tls_mode(None, 465, (587, 1025)) == "ssl"
assert im._tls_mode(None, 1025, (587, 1025)) == "starttls"
assert im._tls_mode(None, 587, (587, 1025)) == "starttls"
assert im._tls_mode("ssl", 1143, (143, 1143)) == "ssl"
assert im._tls_mode("STARTTLS", 993, (143, 1143)) == "starttls"
try:
    im._tls_mode("none", 1143, (143, 1143))
    raise SystemExit("invalid TLS mode accepted")
except ValueError:
    pass

try:
    im.ssl_context({"ca_cert": os.path.join(tmp, "does-not-exist.pem")})
    raise SystemExit("missing TLS_CA_CERT accepted")
except ValueError:
    pass

proton_cfg = {
    "user": "you@proton.me", "imap_host": "127.0.0.1", "smtp_host": "127.0.0.1",
    "imap_port": 1143, "smtp_port": 1025, "imap_tls": "starttls", "smtp_tls": "starttls",
    "ca_cert": "C:/bridge/cert.pem", "skip_sent_append": True,
}
penv = im.server_env(proton_cfg)
assert penv == {
    "MAIL_USER": "you@proton.me", "IMAP_HOST": "127.0.0.1",
    "IMAP_PORT": "1143", "SMTP_PORT": "1025",
    "TLS_CA_CERT": "C:/bridge/cert.pem", "SKIP_SENT_APPEND": "1",
}, penv
# explicit override of default TLS mode for port is preserved in server_env
assert im.server_env({**proton_cfg, "imap_tls": "ssl"})["IMAP_TLS"] == "ssl"

# open_imap / open_smtp dispatch (STARTTLS vs implicit SSL)
events = []
class FakeIMAP:
    def __init__(self, host, port, timeout=None): events.append(("imap4", host, port))
    def starttls(self, ssl_context=None): events.append(("imap_starttls", ssl_context is not None))
class FakeIMAPSSL:
    def __init__(self, host, port, ssl_context=None, timeout=None): events.append(("imap4_ssl", host, port))
class FakeSMTP:
    def __init__(self, host, port, timeout=None): events.append(("smtp", host, port))
    def ehlo(self): events.append(("ehlo",))
    def starttls(self, context=None): events.append(("smtp_starttls", context is not None))
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def login(self, u, p): events.append(("smtp_login", u))
    def send_message(self, msg): events.append(("smtp_send", msg["To"]))
class FakeSMTPSSL:
    def __init__(self, host, port, context=None, timeout=None): events.append(("smtp_ssl", host, port))

orig_imap4, orig_imap4_ssl = im.imaplib.IMAP4, im.imaplib.IMAP4_SSL
orig_smtp, orig_smtp_ssl = im.smtplib.SMTP, im.smtplib.SMTP_SSL
orig_read_pw = im.read_password
try:
    im.imaplib.IMAP4, im.imaplib.IMAP4_SSL = FakeIMAP, FakeIMAPSSL
    im.smtplib.SMTP, im.smtplib.SMTP_SSL = FakeSMTP, FakeSMTPSSL
    im.read_password = lambda u: "bridge-pw"
    im.open_imap({"imap_host": "127.0.0.1", "imap_port": 1143, "imap_tls": "starttls"})
    im.open_imap({"imap_host": "mail.x.com", "imap_port": 993, "imap_tls": "ssl"})
    im.open_smtp({"smtp_host": "127.0.0.1", "smtp_port": 1025, "smtp_tls": "starttls"})
    im.open_smtp({"smtp_host": "mail.x.com", "smtp_port": 465, "smtp_tls": "ssl"})
    assert events == [
        ("imap4", "127.0.0.1", 1143), ("imap_starttls", True),
        ("imap4_ssl", "mail.x.com", 993),
        ("smtp", "127.0.0.1", 1025), ("ehlo",), ("smtp_starttls", True), ("ehlo",),
        ("smtp_ssl", "mail.x.com", 465),
    ], events
    # skip_sent_append skips IMAP completely when not replying
    events.clear()
    box_p = im.Mailbox({
        "user": "you@proton.me", "imap_host": "127.0.0.1", "imap_port": 1143, "imap_tls": "starttls",
        "smtp_host": "127.0.0.1", "smtp_port": 1025, "smtp_tls": "starttls", "skip_sent_append": True,
    })
    res = box_p.send(to="dest@example.com", subject="Hi", body="Test")
    assert res["sent"] is True and res["copied_to"] is None
    assert not any(e[0].startswith("imap") for e in events), events
finally:
    im.imaplib.IMAP4, im.imaplib.IMAP4_SSL = orig_imap4, orig_imap4_ssl
    im.smtplib.SMTP, im.smtplib.SMTP_SSL = orig_smtp, orig_smtp_ssl
    im.read_password = orig_read_pw
print("OK proton / starttls")

# search: the UID and flags can come before or after the header literal (Proton Mail Bridge sends them after)
class FakeSearch:
    def __init__(self, fetched): self.fetched = fetched
    def select(self, folder, readonly=True): return "OK", [b"2"]
    def uid(self, cmd, *args): return "OK", [b"7 9"] if cmd == "SEARCH" else self.fetched
hdr7, hdr9 = b"From: a@x.com\r\nSubject: Siete\r\n\r\n", b"From: b@x.com\r\nSubject: Nueve\r\n\r\n"
for fetched in (
    [(b"1 (UID 7 FLAGS (\\Seen) BODY[HEADER.FIELDS (FROM)] {39}", hdr7), b")",
     (b"2 (UID 9 FLAGS () BODY[HEADER.FIELDS (FROM)] {39}", hdr9), b")"],
    [(b"1 (FLAGS (\\Seen) BODY[HEADER.FIELDS (FROM)] {39}", hdr7), b" UID 7)",
     (b"2 (FLAGS () BODY[HEADER.FIELDS (FROM)] {39}", hdr9), b" UID 9)"],
    [(b"1 (BODY[HEADER.FIELDS (FROM)] {39}", hdr7), b" FLAGS (\\Seen) UID 7)",
     (b"2 (BODY[HEADER.FIELDS (FROM)] {39}", hdr9), b" FLAGS () UID 9)"],
):
    rows = im.Mailbox({})._search_one(FakeSearch(fetched), "INBOX", [], None, 20)
    assert [(r["uid"], r["subject"], r["unread"]) for r in rows] == [(9, "Nueve", True), (7, "Siete", False)], rows
print("OK search")

# text with accents also searches its quoted-printable form (Proton Mail Bridge does not decode messages)
assert im.encoded_text_criteria("factura") == []
assert im.encoded_text_criteria("ó") == ["OR", "TEXT", '"=C3=B3"', "OR", "TEXT", '"=C3=93"']
assert im.encoded_text_criteria('ñ="\r\n')[2] == '"=C3=B1=3D\\"=0D=0A"'
class FakeText(FakeSearch):
    def uid(self, cmd, *args):
        if cmd == "SEARCH": self.args, self.sent = args, self.literal
        return super().uid(cmd, *args)
for text, extra in (("factura", ()), ("ó", ("OR", "TEXT", '"=C3=B3"', "OR", "TEXT", '"=C3=93"'))):
    ft = FakeText(fetched)
    im.Mailbox({})._search_one(ft, "INBOX", ["UNSEEN"], text, 20)
    assert ft.args == ("CHARSET", "UTF-8", "UNSEEN", *extra, "TEXT") and ft.sent == text.encode("utf-8"), ft.args
print("OK search with accents")
