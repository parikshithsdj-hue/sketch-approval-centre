"""End-to-end checks against a real server, a throwaway database and a stand-in model server."""
import base64, hashlib, http.client, http.server, io, json, os, pathlib, shutil, subprocess, sys, tempfile, threading, unittest, uuid, zipfile

TMP = tempfile.TemporaryDirectory()
ROOT = pathlib.Path(__file__).resolve().parents[1]
os.environ["SCARLETT_DATA"] = TMP.name
os.environ["OFFICE_TEAM"] = str(ROOT / "team.example.json")
sys.path.insert(0, str(ROOT))
import ssl, struct, time
import network, pdf, studio, vision

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
PASSWORD = "test-only-password"
DESIGNER, REVIEWER, VIEWER = "designer@example.com", "reviewer1@example.com", "viewer@example.com"


def make_pdf(count):
    """A small valid PDF: each page has one black square on white."""
    draw = b"0 0 0 rg 50 50 100 100 re f"
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(count))
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", f"<</Type/Pages/Kids[{kids}]/Count {count}>>".encode()]
    for i in range(count):
        objects.append(f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]/Contents {4 + 2 * i} 0 R>>".encode())
        objects.append(b"<</Length %d>>stream\n%s\nendstream" % (len(draw), draw))
    out, offsets = b"%PDF-1.4\n", []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out)); out += b"%d 0 obj%s endobj\n" % (n, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, xref)


CAN_PDF = sys.platform == "darwin" or shutil.which("pdftoppm")


class FakeModel(http.server.BaseHTTPRequestHandler):
    seen, fail = [], False
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeModel.seen.append((self.path, body))
        out = {"error": {"message": "model not found"}} if FakeModel.fail else {
            "choices": [{"message": {"content": "<think>hidden</think>Approve. Petals match."}}]}
        self.send(404 if FakeModel.fail else 200, out)
    def do_GET(self): self.send(200, {"models": [{"name": "renamed-remote", "remote_host": "https://ollama.com"}, {"name": "test-vl"}]} if self.path == "/api/tags" else
                              {"data": [{"id": n} for n in ("glm:cloud", "renamed-remote", "test-vl")]})
    def send(self, code, value):
        data = json.dumps(value).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def log_message(self, *a): pass


def start(handler):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler); server.secure = False
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class OfficeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        studio.Handler.log_message = lambda *a: None
        studio.initialize()
        for user in studio.ROLES: studio.set_password(user, PASSWORD)
        with studio.db() as c: c.executemany("INSERT INTO password_changed VALUES(?,'test')", [(u,) for u in studio.ROLES])
        cls.app, cls.model = start(studio.Handler), start(FakeModel)
        cls.cookies = {u: cls.login(u) for u in (DESIGNER, REVIEWER, VIEWER)}

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown(); cls.app.server_close(); cls.model.shutdown(); cls.model.server_close(); TMP.cleanup()

    @classmethod
    def call(cls, path, payload=None, cookie="", raw=False):
        c = http.client.HTTPConnection("127.0.0.1", cls.app.server_port, timeout=20)
        headers = {"Cookie": cookie, "Content-Type": "application/json", "X-Office-Request": "1"}
        c.request("GET" if payload is None else "POST", path, None if payload is None else json.dumps(payload), headers)
        r = c.getresponse(); data = r.read(); c.close()
        return (r, data) if raw else (r.status, json.loads(data))

    @classmethod
    def login(cls, user):
        r, _ = cls.call("/login", {"email": user, "password": PASSWORD}, raw=True)
        assert r.status == 200
        return r.getheader("Set-Cookie").split(";")[0]

    def setUp(self):
        FakeModel.fail = False
        studio.save_private(studio.DATA / "model.json", {"port": self.model.server_port, "model": "test-vl"})

    def upload(self, code="", data=PNG, **extra):
        return self.call("/upload", {"batch": str(uuid.uuid4()), "brief": "Lotus petals", "files": [
            {"name": "a.png", "data": base64.b64encode(data).decode(), "collection": "Floral", "manual_code": code}],
            "project": "Bridal 2027", "product_name": "Lotus halo", "product": "Rings", "weight_min": "4", "weight_max": "6", **extra},
            self.cookies[DESIGNER])

    def record(self, id_):
        _, d = self.call("/records", cookie=self.cookies[REVIEWER])
        return next(r for r in d["rows"] if r["id"] == id_)

    def test_pages_and_types(self):
        for path, kind in (("/", "text/html"), ("/office.js", "text/javascript"), ("/style.css", "text/css")):
            r, data = self.call(path, raw=True)
            self.assertEqual(r.status, 200); self.assertTrue(r.getheader("Content-Type").startswith(kind))
            if path == "/": self.assertIn(b"Example Studio", data); self.assertNotIn(b"{{", data)

    def test_batch_keeps_file_order(self):
        names = [f"piece-{n:02d}.png" for n in range(25)]
        data = base64.b64encode(PNG).decode()
        status, ids = self.call("/upload", {"batch": str(uuid.uuid4()), "files": [
            {"name": n, "data": data, "collection": "Floral"} for n in names], "project": "P", "product_name": "N", "product": "Rings", "weight_min": "2", "weight_max": "3"}, self.cookies[DESIGNER])
        self.assertEqual(status, 200)
        _, d = self.call("/records", cookie=self.cookies[VIEWER])
        self.assertEqual([r["name"] for r in d["rows"] if r["id"] in ids], names)
        with studio.db() as c: c.execute("UPDATE designs SET status='Approved' WHERE id IN (%s)" % ",".join("?" * len(ids)), ids)

    def test_login_rules(self):
        self.assertEqual(self.call("/login", {"email": DESIGNER, "password": "wrong"})[0], 401)
        self.assertEqual(self.call("/records")[0], 401)
        self.assertEqual(self.call("/login", [])[0], 400)
        self.assertEqual(self.call("/records", cookie='x={"a":[1, 2]}; ' + self.cookies[DESIGNER])[0], 200)

    def test_password_guessing_is_limited(self):
        studio.FAILED.clear()
        bad = {"email": "reviewer2@example.com", "password": "wrong"}
        self.assertEqual([self.call("/login", bad)[0] for _ in range(9)], [401] * 8 + [429])
        self.assertEqual(self.call("/login", {**bad, "password": PASSWORD})[0], 429)
        self.assertEqual(self.call("/login", {"email": DESIGNER, "password": PASSWORD})[0], 200)  # other accounts still work
        studio.FAILED.clear()
        for n in range(30): studio.guard_login((f"10.0.0.{n}", DESIGNER), True)  # many devices, one account
        self.assertEqual(self.call("/login", {"email": DESIGNER, "password": PASSWORD})[0], 429)
        studio.FAILED.clear()

    def test_office_password_works_and_can_be_changed(self):
        user = "reviewer2@example.com"
        studio.set_password(user, "given-by-office-1")
        sign_in = lambda pw: self.call("/login", {"email": user, "password": pw}, raw=True)
        cookie = sign_in("given-by-office-1")[0].getheader("Set-Cookie").split(";")[0]
        other = sign_in("given-by-office-1")[0].getheader("Set-Cookie").split(";")[0]
        _, (id_,) = self.upload()
        r, d = self.call("/records", cookie=cookie)
        self.assertEqual((r, d["office_password"]), (200, True))  # straight to the register, with a reminder
        self.assertEqual(self.call(f"/file?id={id_}&rev=1", cookie=cookie, raw=True)[0].status, 200)
        change = lambda cur, new, ck=cookie: self.call("/password", {"current": cur, "new": new}, ck)[0]
        self.assertEqual(change("wrong", "my-own-password-1"), 403)
        self.assertEqual(change("given-by-office-1", "short"), 400)
        self.assertEqual(change("given-by-office-1", "given-by-office-1"), 400)
        self.assertEqual(change("given-by-office-1", user), 400)
        self.assertEqual(change("given-by-office-1", 123456789012), 400)
        self.assertEqual(change("x", "my-own-password-1", ""), 401)
        self.assertEqual(change("given-by-office-1", "my-own-password-1"), 200)
        self.assertFalse(self.call("/records", cookie=cookie)[1]["office_password"])
        self.assertEqual(self.call("/records", cookie=other)[0], 401)
        self.assertEqual(sign_in("given-by-office-1")[0].status, 401)
        self.assertEqual(sign_in("my-own-password-1")[0].status, 200)
        self.assertEqual(change("my-own-password-1", "my-own-password-2"), 200)
        studio.set_password(user, PASSWORD)  # an office reset asks again
        cookie2 = sign_in(PASSWORD)[0].getheader("Set-Cookie").split(";")[0]
        self.assertTrue(self.call("/records", cookie=cookie2)[1]["office_password"])
        with studio.db() as c: c.execute("INSERT INTO password_changed VALUES(?,'test')", (user,))
        studio.FAILED.clear()

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("sips"), "sheet splitting uses macOS tools")
    def test_sheet_is_split_into_single_designs(self):
        import sheet
        w, h = 990, 1400
        px = bytearray(b"\xff" * (w * h))
        def box(x, y, bw, bh, filled=False):
            for yy in range(y, y + bh):
                for xx in range(x, x + bw):
                    if filled or yy in (y, y + bh - 1) or xx in (x, x + bw - 1): px[yy * w + xx] = 90
        for row in range(3):
            for col in range(4):
                x, y = 130 + col * 210, 300 + row * 300
                for k in range(9): box(x - 30 + k * 16, y, 10, 14, True)  # a handwritten ID
                box(x, y + 40, 90, 28)                                    # the ring
                box(x + 100, y + 75, 8, 8, True)                          # a tick
        box(3000 % w, 1300, 2, 2, True)                                   # dust
        preview, designs = sheet.split(sheet.png(w, h, px), "image/png")
        self.assertEqual(len(designs), 12)
        self.assertTrue(all(d["png"].startswith(b"\x89PNG") for d in designs))
        wide, high = struct.unpack(">II", designs[0]["png"][16:24])
        self.assertEqual(wide, high)
        self.assertLessEqual(wide, sheet.LARGEST)
        data = base64.b64encode(sheet.png(w, h, px)).decode()
        self.assertEqual(self.call("/split", {"data": data}, self.cookies[VIEWER])[0], 403)
        status, out = self.call("/split", {"data": data}, self.cookies[DESIGNER])
        self.assertEqual((status, len(out["designs"])), (200, 12))
        blank = base64.b64encode(sheet.png(w, h, bytearray(b"\xff" * (w * h)))).decode()
        self.assertEqual(self.call("/split", {"data": blank}, self.cookies[DESIGNER])[0], 422)

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("sips"), "sheet splitting uses macOS tools")
    def test_stacked_products_are_split_and_keep_their_drops(self):
        import sheet
        w, h = 990, 1400
        px = bytearray(b"\xff" * (w * h))
        def block(x, y, size):
            for yy in range(y, y + size): px[yy * w + x:yy * w + x + size] = b"\x5a" * size
        for col in range(4):  # neighbouring columns are staggered, so no empty band crosses the page
            for k in range(3 if col % 2 == 0 else 2):
                x, y = 130 + col * 210, 300 + k * 260 + (col % 2) * 130
                block(x, y, 80); block(x + 36, y + 90, 8); block(x + 22, y + 106, 36)  # stud, link and drop
        _, designs = sheet.split(sheet.png(w, h, px), "image/png")
        self.assertEqual(len(designs), 10)
        for d in designs:  # each picture holds the whole stud with its drop
            self.assertGreater((d["box"][3] - d["box"][1]) * h, 140)
            self.assertLess((d["box"][3] - d["box"][1]) * h, 200)

    def test_signed_out_requests_are_refused(self):
        self.assertEqual(self.call("/upload", {"files": "x" * 3_000_000})[0], 401)
        self.assertEqual(self.call("/login", {"email": "x" * 100_000})[0], 413)

    def test_private_proxy_is_not_this_computer(self):
        def ask(host, path, payload=None):
            c = http.client.HTTPConnection("127.0.0.1", self.app.server_port, timeout=20)
            c.request("POST" if payload else "GET", path, json.dumps(payload) if payload else None,
                      {"Host": host, "Content-Type": "application/json", "X-Office-Request": "1"})
            r = c.getresponse(); data = json.loads(r.read()); c.close(); return r, data
        self.app.lan_port = 8766
        try:
            self.assertEqual(len(ask("127.0.0.1:8765", "/setup-state")[1]["links"]), 2)
            self.assertEqual(ask("office.example.ts.net", "/setup-state")[1]["links"], [])
        finally: del self.app.lan_port
        who = {"email": DESIGNER, "password": PASSWORD}
        self.assertNotIn("Secure", ask("127.0.0.1:8765", "/login", who)[0].getheader("Set-Cookie"))
        self.assertIn("Secure", ask("office.example.ts.net", "/login", who)[0].getheader("Set-Cookie"))

    @unittest.skipUnless(shutil.which("openssl"), "no OpenSSL on this computer")
    def test_encrypted_access(self):
        cert, key = network.certificate(TMP.name)
        self.assertEqual(key.stat().st_mode & 0o77, 0)
        server = network.TLSServer(("127.0.0.1", 0), studio.Handler, cert, key)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            import socket
            stalled = socket.create_connection(("127.0.0.1", server.server_port))  # never starts its handshake
            trust = ssl.create_default_context(); trust.check_hostname = False; trust.verify_mode = ssl.CERT_NONE  # pinned below
            began = time.time()
            c = http.client.HTTPSConnection("127.0.0.1", server.server_port, context=trust, timeout=10)
            c.connect()
            seen = hashlib.sha256(c.sock.getpeercert(binary_form=True)).hexdigest().upper()
            self.assertEqual(seen, network.fingerprint(cert).replace(":", ""))
            # The certificate other devices install accepts this computer's name and nothing else.
            checked = ssl.create_default_context(cafile=str(cert.with_name("office-ca.pem")))
            def accepted(host):
                try:
                    with socket.create_connection(("127.0.0.1", server.server_port), timeout=10) as plain, checked.wrap_socket(plain, server_hostname=host): return True
                except ssl.SSLCertVerificationError: return False
            self.assertTrue(accepted(network.computer_name()))
            self.assertFalse(accepted("example.com"))
            self.assertFalse(accepted("127.0.0.1"))
            plain = pathlib.Path(tempfile.mkdtemp(dir=TMP.name)); network.certificate(plain, limited=False)
            self.assertEqual(sorted(f.name for f in plain.iterdir()), ["office-ca.pem", "office-cert.pem", "office-key.pem"])
            self.assertEqual(sorted(f.name for f in cert.parent.glob("office-*")), ["office-ca.pem", "office-cert.pem", "office-key.pem"])
            c.request("POST", "/login", json.dumps({"email": DESIGNER, "password": PASSWORD}), {"Content-Type": "application/json", "X-Office-Request": "1"})
            r = c.getresponse(); self.assertEqual(r.status, 200); self.assertIn("Secure", r.getheader("Set-Cookie")); r.read(); c.close()
            self.assertLess(time.time() - began, 8); stalled.close()
        finally: server.shutdown(); server.server_close()

    def test_approve_revise_cycle(self):
        _, (id_,) = self.upload("EX26-FLR-ER-0001")
        decide = lambda verdict, v, who=REVIEWER: self.call("/decision", {"id": id_, "version": v, "verdict": verdict, "feedback": "ok"}, self.cookies[who])[0]
        self.assertEqual(decide("Approved", 1, VIEWER), 403)
        self.assertEqual(decide("Approved", 1, DESIGNER), 403)
        self.assertEqual(decide("Needs revision", 1), 200)
        self.assertEqual(decide("Approved", 1), 409)  # out-of-date page
        self.assertEqual(self.record(id_)["status"], "Needs revision")
        self.assertEqual(self.upload(id=id_, version=2)[0], 200)
        r = self.record(id_)
        self.assertEqual((r["rev"], r["status"], r["name"]), (2, "Pending review", "EX26-FLR-ER-0001_SK_R02.png"))
        self.assertEqual(decide("Approved", r["version"]), 200)
        _, data = self.call("/manual-folder?id=" + id_, cookie=self.cookies[DESIGNER], raw=True)
        self.assertEqual(zipfile.ZipFile(io.BytesIO(data)).namelist(), [
            f"Example Designs/EX26/FLR - Floral/ER - Earrings/EX26-FLR-ER-0001/EX26-FLR-ER-0001_SK_R0{n}.png" for n in (1, 2)])

    def test_first_approval_wins(self):
        _, (id_,) = self.upload()
        second = self.login("reviewer2@example.com")
        decide = lambda verdict, cookie: self.call("/decision", {"id": id_, "version": self.record(id_)["version"], "verdict": verdict, "feedback": "ok"}, cookie)[0]
        self.assertEqual(decide("Approved", self.cookies[REVIEWER]), 200)
        for verdict in ("Rejected", "Needs revision"):
            self.assertEqual(decide(verdict, second), 409)
        self.assertEqual(self.record(id_)["status"], "Approved")
        self.assertEqual(decide("Approved", second), 200)
        self.assertEqual({h["actor"] for h in self.record(id_)["history"]}, {REVIEWER, "reviewer2@example.com"})

    def test_a_decision_can_be_changed(self):
        _, (id_,) = self.upload()
        second = self.login("reviewer2@example.com"); mine = self.cookies[REVIEWER]
        decide = lambda verdict, cookie: self.call("/decision", {"id": id_, "version": self.record(id_)["version"], "verdict": verdict, "feedback": "ok"}, cookie)[0]
        for verdict in ("Rejected", "Approved", "Needs revision", "Rejected"):
            self.assertEqual(decide(verdict, mine), 200)
            self.assertEqual(self.record(id_)["status"], verdict)
        self.assertEqual(decide("Approved", second), 200)  # the first reviewer's old approval no longer counts
        self.assertEqual(decide("Rejected", mine), 409)
        self.assertEqual(decide("Rejected", second), 200)
        self.assertEqual(len(self.record(id_)["history"]), 6)

    def test_only_the_designer_deletes(self):
        code = "EX26-FLR-ER-0777"
        _, (id_,) = self.upload(code); _, (other,) = self.upload()
        remove = lambda who, *items: self.call("/delete", {"designs": [{"id": i, "version": v} for i, v in items]}, self.cookies[who])[0]
        for who in (REVIEWER, VIEWER): self.assertEqual(remove(who, (id_, 1)), 403)
        self.assertEqual(remove(DESIGNER, (other, 1), (id_, 9)), 409)  # out of date: nothing is deleted
        self.assertEqual(self.record(other)["status"], "Pending review")
        self.assertEqual(remove(DESIGNER, (id_, 1)), 200)
        _, d = self.call("/records", cookie=self.cookies[REVIEWER])
        self.assertNotIn(id_, [r["id"] for r in d["rows"]]); self.assertIn(other, [r["id"] for r in d["rows"]])
        self.assertEqual(self.call("/file?id=" + id_ + "&rev=1", cookie=self.cookies[REVIEWER], raw=True)[0].status, 404)
        self.assertEqual(self.call("/decision", {"id": id_, "version": 2, "verdict": "Approved"}, self.cookies[REVIEWER])[0], 409)
        self.assertEqual(self.upload(id=id_, version=2)[0], 409)
        self.assertEqual(remove(DESIGNER, (id_, 2)), 409)
        with studio.db() as c:
            self.assertEqual(c.execute("SELECT code,status FROM deleted WHERE id=?", (id_,)).fetchone()[:], (code, "Pending review"))
            self.assertTrue(c.execute("SELECT original FROM revisions WHERE id=?", (id_,)).fetchone()[0])
        self.assertEqual(self.upload(code)[0], 200)  # its number is free again

    def test_upload_rules(self):
        self.assertEqual(self.upload("EX26-FLR-ER-0002")[0], 200)
        self.assertEqual(self.upload("EX26-FES-RG-0002")[0], 409)
        self.assertEqual(self.upload("EX26-FLR-XX-0003")[0], 400)
        self.assertEqual(self.upload(data=b"not an image")[0], 400)

    def test_ai_button(self):
        _, (id_,) = self.upload()
        ask = lambda who, v: self.call("/ai-review", {"id": id_, "version": v}, self.cookies[who])
        self.assertEqual(ask(DESIGNER, 1)[0], 403)
        FakeModel.fail = True
        status, d = ask(REVIEWER, 1)
        self.assertEqual(status, 503); self.assertIn("model not found", d["error"])
        FakeModel.fail = False
        self.assertEqual(ask(REVIEWER, 1)[0], 200)
        path, body = FakeModel.seen[-1]
        self.assertEqual((path, body["model"]), ("/v1/chat/completions", "test-vl"))
        sent = body["messages"][1]["content"][1]["image_url"]["url"]
        self.assertEqual(base64.b64decode(sent.split(",")[1]), PNG)
        r = self.record(id_)
        self.assertEqual((r["history"][0]["feedback"], r["status"]), ("Approve. Petals match.", "Pending review"))

    @unittest.skipUnless(CAN_PDF, "no PDF renderer on this computer")
    def test_ai_reads_pdf(self):
        for count, sent, partial in ((1, 1, False), (2, 2, False), (6, pdf.MAX_PAGES, True)):
            _, (id_,) = self.upload(data=make_pdf(count))
            self.assertEqual(self.call("/ai-review", {"id": id_, "version": 1}, self.cookies[REVIEWER])[0], 200)
            parts = [p for p in FakeModel.seen[-1][1]["messages"][1]["content"] if p["type"] == "image_url"]
            self.assertEqual(len(parts), sent)
            for p in parts:
                head, body = p["image_url"]["url"].split(",")
                self.assertEqual(head, "data:image/png;base64"); self.assertTrue(base64.b64decode(body).startswith(b"\x89PNG"))
            self.assertEqual("first 4 pages" in self.record(id_)["history"][0]["feedback"], partial)

    @unittest.skipUnless(CAN_PDF, "no PDF renderer on this computer")
    def test_broken_pdf_is_explained(self):
        _, (id_,) = self.upload(data=b"%PDF-1.4 broken")
        status, d = self.call("/ai-review", {"id": id_, "version": 1}, self.cookies[REVIEWER])
        self.assertEqual(status, 503); self.assertIn("could not be opened", d["error"])
        self.assertEqual(self.record(id_)["history"], [])
        self.call("/decision", {"id": id_, "version": 1, "verdict": "Rejected", "feedback": "unreadable"}, self.cookies[REVIEWER])

    def test_feedback_needed_only_to_send_back(self):
        _, (id_,) = self.upload()
        send = lambda verdict, feedback: self.call("/decision", {"id": id_, "version": self.record(id_)["version"], "verdict": verdict, "feedback": feedback}, self.cookies[REVIEWER])
        for verdict in ("Rejected", "Needs revision"):
            status, d = send(verdict, "  ")
            self.assertEqual(status, 400); self.assertIn("feedback", d["error"])
        self.assertEqual(self.record(id_)["status"], "Pending review")
        self.assertEqual(send("Approved", "")[0], 200)
        self.assertEqual(self.record(id_)["status"], "Approved")

    def test_jewellery_type_and_weight(self):
        _, (id_,) = self.upload(product="Rings", weight_min="4", weight_max="6.5")
        r = self.record(id_)
        self.assertEqual((r["product"], r["weight_min"], r["weight_max"]), ("Rings", 4, 6.5))
        save = lambda user, **d: self.call("/details", {"id": id_, **d}, self.cookies[user])
        self.assertEqual(save(REVIEWER, product="Solitaire ring", weight_min="3", weight_max="")[0], 200)
        r = self.record(id_)
        self.assertEqual((r["product"], r["weight_min"], r["weight_max"]), ("Solitaire ring", 3, None))
        self.assertEqual(save(REVIEWER, product="Ring", weight_min="7", weight_max="5")[0], 400)
        self.assertEqual(save(REVIEWER, product="Ring", weight_min="heavy")[0], 400)
        self.assertEqual(self.upload(product="Ring", weight_min="-1")[0], 400)
        data = base64.b64encode(PNG).decode()
        status, ids = self.call("/upload", {"batch": str(uuid.uuid4()), "files": [
            {"name": "ring.png", "data": data, "collection": "Floral", "project": "Bridal", "product_name": "Halo", "product": "Solitaire", "weight_min": "4", "weight_max": "6"},
            {"name": "drop.png", "data": data, "collection": "Floral", "project": "Festive", "product_name": "Drop", "product": "Band", "weight_min": "2", "weight_max": "2"}]},
            self.cookies[DESIGNER])
        self.assertEqual(status, 200)
        self.assertEqual([(r["project"], r["product_name"], r["product"], r["weight_min"], r["weight_max"]) for r in map(self.record, ids)],
                         [("Bridal", "Halo", "Solitaire", 4, 6), ("Festive", "Drop", "Band", 2, 2)])
        status, d = self.call("/upload", {"batch": str(uuid.uuid4()), "files": [
            {"name": "ring.png", "data": data, "collection": "Floral", "project": "Bridal", "product_name": "Halo", "product": "Solitaire", "weight_min": "4", "weight_max": "6"},
            {"name": "bare.png", "data": data, "collection": "Floral"}]}, self.cookies[DESIGNER])
        self.assertEqual(status, 400); self.assertIn("bare.png", d["error"])
        _, d = self.call("/records", cookie=self.cookies[REVIEWER])
        self.assertEqual(sum(r["name"] == "ring.png" for r in d["rows"]), 1)  # the refused batch saved nothing
        for missing in ({"project": " "}, {"product_name": ""}, {"product": " "}, {"weight_min": ""}, {"weight_max": ""}):
            status, d = self.upload(**missing)
            self.assertEqual(status, 400, missing); self.assertIn("enter the", d["error"])
        self.assertEqual(self.record(id_)["product"], "Solitaire ring")

    def test_first_setup_once(self):
        self.assertEqual(self.call("/setup-state")[1], {"needed": False, "links": []})
        self.assertEqual(self.call("/first-setup", {})[0], 403)
        original = studio.DATA
        with tempfile.TemporaryDirectory() as fresh:
            studio.DATA = pathlib.Path(fresh)
            try:
                studio.initialize()
                self.assertEqual(self.call("/setup-state")[1], {"needed": True, "links": []})
                c = http.client.HTTPConnection("127.0.0.1", self.app.server_port)
                c.request("POST", "/first-setup", "{}", {"Host": "evil.example", "Content-Type": "application/json", "X-Office-Request": "1"})
                self.assertEqual(c.getresponse().status, 403); c.close()
                status, people = self.call("/first-setup", {})
                self.assertEqual((status, [p["email"] for p in people]), (200, list(studio.ROLES)))
                self.assertEqual(self.call("/login", {"email": people[0]["email"], "password": people[0]["password"]})[0], 200)
                self.assertEqual(self.call("/first-setup", {})[0], 403)
            finally: studio.DATA = original

    def test_cloud_models_refused(self):
        _, (id_,) = self.upload()
        before = len(FakeModel.seen)
        for model in ("glm-5.3-flash:cloud", "gpt-oss:120b-cloud", "renamed-remote"):
            studio.save_private(studio.DATA / "model.json", {"port": self.model.server_port, "model": model})
            status, d = self.call("/ai-review", {"id": id_, "version": 1}, self.cookies[REVIEWER])
            self.assertEqual(status, 503); self.assertIn("cloud model", d["error"])
        self.assertEqual(len(FakeModel.seen), before)

    def test_ai_server_not_running(self):
        spare = start(FakeModel); port = spare.server_port; spare.shutdown(); spare.server_close()
        with self.assertRaisesRegex(ValueError, "No AI model server"):
            vision.request(port, "GET", "/v1/models", timeout=3)

    def test_review_all_pending_once(self):
        _, (id_,) = self.upload()
        self.assertEqual(studio.review_pending(), 0)
        self.assertEqual(studio.review_pending(), 0)
        advice = [h for h in self.record(id_)["history"] if h["verdict"] == "AI recommendation"]
        self.assertEqual(len(advice), 1); self.assertEqual(self.record(id_)["status"], "Pending review")

    def test_discover(self):
        original, vision.SERVERS = vision.SERVERS, [("Test", self.model.server_port)]
        try: self.assertEqual(vision.discover(), [("Test", self.model.server_port, "test-vl")])
        finally: vision.SERVERS = original

    def test_mcp_agent(self):
        _, (id_,) = self.upload()
        def tool(n, name, **args): return {"jsonrpc": "2.0", "id": n, "method": "tools/call", "params": {"name": name, "arguments": args}}
        lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, {"jsonrpc": "2.0", "method": "notifications/initialized"},
                 tool(2, "list_pending_sketches"), tool(3, "read_sketch", id=id_),
                 tool(4, "record_recommendation", id=id_, version=1, advice="कमल — good"),
                 tool(5, "record_recommendation", id=id_, version=1, advice="stale"), {"jsonrpc": "2.0", "id": 6, "method": "nope"}]
        out = subprocess.run([sys.executable, str(ROOT / "agent.py")], input="\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n",
                             capture_output=True, encoding="utf-8", timeout=30).stdout
        replies = {r["id"]: r for r in map(json.loads, out.splitlines())}
        self.assertEqual(sorted(replies), [1, 2, 3, 4, 5, 6])
        self.assertIn(id_, replies[2]["result"]["content"][0]["text"])
        self.assertEqual(base64.b64decode(replies[3]["result"]["content"][1]["data"]), PNG)
        self.assertTrue(replies[5]["result"]["isError"]); self.assertEqual(replies[6]["error"]["code"], -32601)
        self.assertEqual(self.record(id_)["history"][0]["feedback"], "कमल — good")

    def test_release_has_nothing_private(self):
        import make_release
        self.assertFalse({"team.json", "logo.png"} & set(make_release.FILES))
        private = ROOT / "team.json"
        if private.exists():
            team = json.loads(private.read_text(encoding="utf-8"))
            emails = [team["designer"], *team["reviewers"], *team["overview"]]
            for name in make_release.FILES:
                text = (ROOT / name).read_text(encoding="utf-8")
                for e in emails: self.assertNotIn(e, text, name)


if __name__ == "__main__": unittest.main()
