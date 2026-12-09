"""Online demo mode: sample accounts and sketches, reset every hour. Turned on with DEMO=1.

Nothing here runs in the normal office register.
"""
import math
import os
import struct
import threading
import time
import uuid
import zlib

ENABLED = os.environ.get("DEMO") == "1"
PASSWORD = "demo-password"
RESET_SECONDS = 3600
REPO = "https://github.com/parikshithsdj-hue/sketch-approval-centre"

W, H = 480, 360
INK = (52, 48, 60)


def _png(pixels):
    rows = b"".join(b"\x00" + bytes(pixels[y * W * 3:(y + 1) * W * 3]) for y in range(H))
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def _ellipse(cx, cy, rx, ry):
    m = min(rx, ry)
    return (cx - rx - 3, cy - ry - 3, cx + rx + 3, cy + ry + 3,
            lambda x, y: abs(math.hypot((x - cx) / rx, (y - cy) / ry) - 1) * m)


def _line(x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    length = dx * dx + dy * dy or 1
    def dist(x, y):
        t = max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / length))
        return math.hypot(x - x1 - t * dx, y - y1 - t * dy)
    return (min(x1, x2) - 3, min(y1, y2) - 3, max(x1, x2) + 3, max(y1, y2) + 3, dist)


def _circle(cx, cy, r):
    return _ellipse(cx, cy, r, r)


def _shapes(kind):
    if kind == "ring":
        return [_ellipse(240, 230, 140, 72), _ellipse(240, 232, 120, 56),
                _line(200, 150, 220, 110), _line(220, 110, 260, 110), _line(260, 110, 280, 150),
                _line(280, 150, 240, 175), _line(240, 175, 200, 150), _line(200, 150, 280, 150),
                _line(220, 110, 232, 150), _line(260, 110, 248, 150), _line(232, 150, 240, 175), _line(248, 150, 240, 175)]
    if kind == "earrings":
        out = []
        for cx in (150, 330):
            out += [_circle(cx, 70, 9), _line(cx, 79, cx, 110), _circle(cx, 190, 80), _circle(cx, 190, 66)]
            for a in range(5):
                ang = a * 2 * math.pi / 5 - math.pi / 2
                out.append(_circle(cx + 22 * math.cos(ang), 190 + 22 * math.sin(ang), 16))
            out.append(_circle(cx, 190, 7))
        return out
    if kind == "pendant":
        out = [_line(70, 20, 232, 150), _line(410, 20, 248, 150), _circle(240, 160, 13),
               _line(240, 173, 180, 250), _line(240, 173, 300, 250), _ellipse(240, 268, 64, 52)]
        for a in range(8):
            ang = a * math.pi / 4
            out.append(_ellipse(240 + 24 * math.cos(ang), 268 + 20 * math.sin(ang), 15, 12))
        return out + [_circle(240, 268, 9)]
    if kind == "bangle":
        out = [_ellipse(240, 185, 190, 120), _ellipse(240, 185, 166, 100)]
        for a in range(16):
            ang = a * math.pi / 8
            out.append(_circle(240 + 178 * math.cos(ang), 185 + 110 * math.sin(ang), 6))
        return out
    # bracelet: a gentle curve of linked ovals
    out = []
    for i in range(8):
        x = 50 + i * 54
        y = 150 + 40 * math.sin(i / 7 * math.pi)
        out += [_ellipse(x, y, 34, 22), _ellipse(x, y, 22, 12)]
    return out + [_circle(445, 150, 14)]


def sketch(kind):
    """A pencil-style line drawing on grid paper, made without any image library."""
    pixels = bytearray(W * H * 3)
    for y in range(H):
        for x in range(W):
            grid = x % 24 == 0 or y % 24 == 0
            i = (y * W + x) * 3
            pixels[i:i + 3] = (224, 232, 244) if grid else (252, 251, 247)
    for x0, y0, x1, y1, dist in _shapes(kind):
        for y in range(max(0, int(y0)), min(H, int(y1) + 1)):
            for x in range(max(0, int(x0)), min(W, int(x1) + 1)):
                ink = 1.6 - dist(x + .5, y + .5)
                if ink <= 0:
                    continue
                ink = min(1, ink)
                i = (y * W + x) * 3
                for k in range(3):
                    pixels[i + k] = round(pixels[i + k] * (1 - ink) + INK[k] * ink)
    return _png(pixels)


SAMPLES = [
    # name, kind, collection, brief, history: list of (rev, verdict or None for upload, actor key, feedback)
    ("floral-hoop-earrings.png", "earrings", "Floral", "Light hoops for daily wear. Under 4 g each.",
     [(1, None, "designer", ""),
      (1, "AI recommendation", "ai", "Balanced hoops and a clear flower centre. Check that the petals are thick enough to cast. Suggest approving once the weight is confirmed.")]),
    ("lotus-pendant.png", "pendant", "Floral", "Lotus pendant for the festive catalogue.",
     [(1, None, "designer", ""), (1, "Approved", "reviewer1", "Lovely proportions. Approved for a wax model.")]),
    ("festive-bangle.png", "bangle", "Festive", "Bangle with a row of small domes.",
     [(1, None, "designer", ""), (1, "Needs revision", "reviewer2", "Make the domes slightly larger and space them evenly around the front.")]),
    ("solitaire-ring.png", "ring", "Minimal", "Single stone ring, 6 mm centre.", [(1, None, "designer", "")]),
    ("link-bracelet.png", "bracelet", "Minimal", "Oval link bracelet with a round clasp.",
     [(1, None, "designer", ""), (1, "Needs revision", "reviewer1", "The links look too thin. Thicken the outer ovals."),
      (2, None, "designer", "")]),
]


def seed(c, team, store_password, stamp):
    """Wipe the demo database and put the sample accounts and sketches back."""
    for table in ("users", "password_changed", "sessions", "designs", "revisions", "decisions", "mail", "batches", "manual_ids"):
        c.execute(f"DELETE FROM {table}")
    everyone = [team["designer"]] + team["reviewers"] + team["overview"]
    for person in everyone:
        store_password(c, person, PASSWORD, os.urandom(16))
        c.execute("INSERT INTO password_changed VALUES(?,?)", (person, stamp))
    who = {"designer": team["designer"], "reviewer1": team["reviewers"][0],
           "reviewer2": team["reviewers"][-1], "ai": "Local AI agent"}
    images = {}
    for n, (name, kind, collection, brief, history) in enumerate(SAMPLES):
        id_ = str(uuid.uuid4())
        rev, status = 0, "Pending review"
        if kind not in images:
            images[kind] = sketch(kind)
        for step, (r, verdict, actor, feedback) in enumerate(history):
            at = f"2026-12-0{1 + n}T{9 + step:02d}:00:00+00:00"
            if verdict is None:
                rev, status = r, "Pending review"
                file_name = name if r == 1 else name.replace(".png", f"-r{r}.png")
                c.execute("INSERT INTO revisions VALUES(?,?,?,?,?,?,?,?,?)",
                          (id_, r, file_name, collection, brief, "image/png", images[kind], who[actor], at))
            else:
                c.execute("INSERT INTO decisions(id,rev,verdict,feedback,actor,at) VALUES(?,?,?,?,?,?)",
                          (id_, r, verdict, feedback, who[actor], at))
                if verdict != "AI recommendation":
                    status = verdict
        c.execute("INSERT INTO designs VALUES(?,?,?,?)", (id_, rev, status, len(history)))


def banner(team):
    accounts = [("Designer", team["designer"]), ("Reviewer", team["reviewers"][0]), ("Viewer", team["overview"][0])]
    buttons = "".join(
        f'<button type="button" class="quiet" onclick="email.value=\'{e}\';password.value=\'{PASSWORD}\';'
        f'this.form.requestSubmit()">{label}</button> ' for label, e in accounts)
    return (f'<div class="demo"><p><strong>Online demo.</strong> Pick a role to sign in, or use any of these emails '
            f'with the password <code>{PASSWORD}</code>.</p><p>{buttons}</p>'
            f'<p class="small">Everyone shares this demo and it resets every hour, so please don\'t upload anything private. '
            f'The local AI review, email and password changes are switched off here. '
            f'<a href="{REPO}">Get the free, open-source code</a> to run it in your own studio.</p></div>')


def start_resets(reset):
    def loop():
        while True:
            time.sleep(RESET_SECONDS)
            try:
                reset()
            except Exception as error:  # keep the demo running even if one reset fails
                print("Demo reset failed:", error, flush=True)
    threading.Thread(target=loop, daemon=True).start()


LOGO = (b'<svg xmlns="http://www.w3.org/2000/svg" width="220" height="40" viewBox="0 0 220 40">'
        b'<text x="0" y="28" font-family="Georgia,serif" font-size="24" fill="#34303c">Example Studio</text></svg>')
