"""Sketch Approval Centre: local design register. Python 3.9+, standard library only."""
import io, re, zipfile
import argparse, base64, contextlib, datetime, email.message, getpass, hashlib, hmac
import html, http.server, json, os, pathlib, secrets
import smtplib, sqlite3, ssl, threading, time, urllib.parse, uuid
import demo, network, sheet, team, vision

ROOT = pathlib.Path(__file__).resolve().parent
DATA = pathlib.Path(os.environ.get("SCARLETT_DATA", str(ROOT / "data")))
TEAM = team.load()
REVIEWERS = TEAM["reviewers"]
DESIGNER = TEAM["designer"]
ROLES = {**dict.fromkeys(REVIEWERS, "reviewer"), **dict.fromkeys(TEAM["overview"], "overview"), DESIGNER: "designer"}
COLLECTIONS = TEAM["collections"]
PRODUCTS = TEAM["products"]
PREFIX = TEAM["id_prefix"]
EXAMPLE_ID = f"{PREFIX}26-ABC-{next(iter(PRODUCTS))}-0042"
ID_PATTERN = re.compile(rf"({PREFIX}[0-9]{{2}})-([A-Z0-9]+)-({'|'.join(map(re.escape, PRODUCTS))})-([0-9]{{4}})")
COOKIE = "office_session"
# Fixed types: Windows can report .js as text/plain, which browsers then refuse to run.
STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/logo.png": ("logo.png", "image/png"),
          "/office.js": ("office.js", "text/javascript; charset=utf-8"), "/style.css": ("style.css", "text/css; charset=utf-8")}
SPLITTING = threading.Lock()
SKETCH_EXT = {"image/png":"png","image/jpeg":"jpg","image/webp":"webp","application/pdf":"pdf"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS manual_ids(id TEXT PRIMARY KEY, code TEXT UNIQUE, year TEXT, annual TEXT,
 collection TEXT, UNIQUE(year,annual));
CREATE TABLE IF NOT EXISTS users(email TEXT PRIMARY KEY, salt BLOB, digest BLOB);
CREATE TABLE IF NOT EXISTS password_changed(email TEXT PRIMARY KEY, at TEXT);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,email TEXT,expires REAL);
CREATE TABLE IF NOT EXISTS designs(id TEXT PRIMARY KEY,rev INTEGER,status TEXT,version INTEGER);
CREATE TABLE IF NOT EXISTS revisions(id TEXT,rev INTEGER,name TEXT,collection TEXT,brief TEXT,
 mime TEXT,original BLOB,actor TEXT,at TEXT,PRIMARY KEY(id,rev));
CREATE TABLE IF NOT EXISTS decisions(n INTEGER PRIMARY KEY,id TEXT,rev INTEGER,verdict TEXT,
 feedback TEXT,actor TEXT,at TEXT);
CREATE TABLE IF NOT EXISTS mail(n INTEGER PRIMARY KEY,recipient TEXT,subject TEXT,body TEXT,
 sent INTEGER DEFAULT 0,retry REAL DEFAULT 0,error TEXT DEFAULT '',attempts INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS deleted(id TEXT PRIMARY KEY,actor TEXT,at TEXT,status TEXT,
 code TEXT,year TEXT,annual TEXT,collection TEXT);
CREATE TABLE IF NOT EXISTS batches(id TEXT PRIMARY KEY,owner TEXT,design_ids TEXT);
CREATE TABLE IF NOT EXISTS details(id TEXT PRIMARY KEY,product TEXT,weight_min REAL,weight_max REAL,project TEXT,product_name TEXT);
"""
def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")

@contextlib.contextmanager
def db():
    c = sqlite3.connect(DATA / "studio.sqlite3", timeout=20)
    c.row_factory = sqlite3.Row
    try:
        with c:
            yield c
    finally:
        c.close()

def initialize():
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    DATA.chmod(0o700)  # copying the folder can loosen this
    with db() as c:
        c.executescript(SCHEMA)
        have={r[1] for r in c.execute("PRAGMA table_info(details)")}
        for column in ("project","product_name"):  # registers made before these were asked
            if column not in have:c.execute(f"ALTER TABLE details ADD COLUMN {column} TEXT")

def password_digest(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600000)

def set_password(email, password):
    salt = secrets.token_bytes(16)
    with db() as c:
        store_password(c, email, password, salt)

def store_password(c, email, password, salt):
    c.execute("INSERT OR REPLACE INTO users VALUES(?,?,?)", (email,salt,password_digest(password,salt)))
    c.execute("DELETE FROM sessions WHERE email=?", (email,))
    c.execute("DELETE FROM password_changed WHERE email=?", (email,))  # someone else chose it: change it at next sign-in

def change_password(c, actor, p, client, session):
    row = c.execute("SELECT * FROM users WHERE email=?", (actor,)).fetchone()
    key = (client, actor); guard_login(key)
    good = hmac.compare_digest(row["digest"], password_digest(p["current"], row["salt"]))
    guard_login(key, not good)
    require(good, 403, "The current password is not correct.")
    new = p["new"]
    require(isinstance(new, str) and 12 <= len(new) <= 200, 400, "Use at least 12 characters for the new password.")
    require(new != p["current"], 400, "Choose a password different from the current one.")
    require(new.strip().lower() != actor, 400, "Do not use your email as the password.")
    salt = secrets.token_bytes(16); digest = password_digest(new, salt)
    c.execute("BEGIN IMMEDIATE")
    changed = c.execute("UPDATE users SET salt=?,digest=? WHERE email=? AND digest=?", (salt, digest, actor, row["digest"]))
    require(changed.rowcount == 1, 409, "The password was changed elsewhere. Sign in again.")
    c.execute("INSERT OR REPLACE INTO password_changed VALUES(?,?)", (actor, now()))
    c.execute("DELETE FROM sessions WHERE email=? AND token<>?", (actor, session))  # sign out other devices
    c.commit()

def config():
    path = DATA / "mail.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

def model_config():
    path = DATA / "model.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

def save_private(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.touch(mode=0o600)
    tmp.write_text(json.dumps(value), encoding="utf-8")
    tmp.replace(path)

def enqueue(c, recipients, subject, message, design):
    for recipient in recipients:
        c.execute("INSERT INTO mail(recipient,subject,body) VALUES(?,?,?)",
                  (recipient,subject,message+"\n\nOpen the office register: {url}/#"+design))

def mail_once():
    cfg = config()
    if not cfg.get("host"):
        return
    with db() as c:
        row = c.execute("SELECT * FROM mail WHERE sent=0 AND retry<=? ORDER BY n LIMIT 1",(time.time(),)).fetchone()
        if not row:
            return
        msg = email.message.EmailMessage()
        msg["Subject"],msg["From"],msg["To"] = row["subject"],cfg["sender"],row["recipient"]
        msg["Message-ID"] = "<office."+str(row["n"])+"."+str(cfg["instance"])+"@"+cfg["sender"].rpartition("@")[2]+">"
        msg.set_content(row["body"].replace("{url}",cfg["url"].rstrip("/")))
        try:
            with smtplib.SMTP(cfg["host"],cfg["port"],timeout=15) as link:
                link.starttls(context=ssl.create_default_context())
                if cfg["username"]:
                    link.login(cfg["username"],cfg["password"])
                link.send_message(msg)
            c.execute("UPDATE mail SET sent=1,error='' WHERE n=?",(row["n"],))
        except (OSError,smtplib.SMTPException) as e:
            c.execute("UPDATE mail SET retry=?,attempts=attempts+1,error=? WHERE n=?",
                      (time.time()+min(3600,60*2**min(row["attempts"],6)),type(e).__name__,row["n"]))

def mail_loop():
    while True:
        try:
            mail_once()
        except (ValueError,OSError,sqlite3.Error,KeyError) as e:
            print("Mail queue:",type(e).__name__,flush=True)
        time.sleep(3)

class Problem(Exception):
    def __init__(self,code,message):
        self.code,self.message=code,message

def require(ok,code,msg):
    if not ok:
        raise Problem(code,msg)

def review(c,actor,p):
    require(ROLES[actor]=="reviewer",403,"Reviewer access required.")
    row=c.execute("SELECT * FROM designs WHERE id=?",(p["id"],)).fetchone()
    require(row and row["status"]!="Deleted" and row["version"]==p["version"],409,"Another change was saved. Reload this design.")
    verdict=p["verdict"]; feedback=str(p.get("feedback") or "").strip()
    require(verdict in ("Approved","Needs revision","Rejected"),400,"Choose a decision.")
    require(len(feedback)<=8000,400,"Keep feedback under 8000 characters.")
    require(verdict=="Approved" or feedback,400,"Enter feedback so the designer knows what to change.")  # approval needs none
    # Reviewers may change a decision, but not overturn an approval another reviewer still stands by.
    latest={r["actor"]:r["verdict"] for r in c.execute("SELECT actor,verdict FROM decisions WHERE id=? AND rev=? ORDER BY n",(p["id"],row["rev"]))}
    others=[a for a,v in latest.items() if v=="Approved" and a!=actor]
    require(verdict=="Approved" or not others,409,"Already approved by "+", ".join(others)+". You can add your approval, but not return it.")
    c.execute("INSERT INTO decisions(id,rev,verdict,feedback,actor,at) VALUES(?,?,?,?,?,?)",
              (p["id"],row["rev"],verdict,feedback,actor,now()))
    c.execute("UPDATE designs SET version=version+1,status=? WHERE id=?",(verdict,p["id"]))
    if verdict in ("Rejected","Needs revision"):
        enqueue(c,[DESIGNER],"Sketch returned · "+verdict,"A sketch is in the designer queue. Open the register for feedback.",p["id"])

def delete(c,actor,p):
    """Take designs off the register. Pictures and history stay in the database, so a mistake can be recovered."""
    require(ROLES[actor]=="designer",403,"Only the designer can delete designs.")
    items=p.get("designs"); require(isinstance(items,list) and 1<=len(items)<=200,400,"Choose the designs to delete.")
    for item in items:
        row=c.execute("SELECT * FROM designs WHERE id=?",(str(item["id"]),)).fetchone()
        require(row and row["status"]!="Deleted" and row["version"]==item["version"],409,"A design changed since you opened the page. Nothing was deleted. Refresh and try again.")
        m=c.execute("SELECT * FROM manual_ids WHERE id=?",(row["id"],)).fetchone()
        c.execute("INSERT INTO deleted VALUES(?,?,?,?,?,?,?,?)",(row["id"],actor,now(),row["status"],*((m["code"],m["year"],m["annual"],m["collection"]) if m else (None,)*4)))
        c.execute("DELETE FROM manual_ids WHERE id=?",(row["id"],))  # the issued number can be used again
        c.execute("UPDATE designs SET status='Deleted',version=version+1 WHERE id=?",(row["id"],))
    return {"deleted":len(items)}

def save_advice(c,record,advice):
    c.execute("BEGIN IMMEDIATE")
    changed=c.execute("UPDATE designs SET version=version+1 WHERE id=? AND version=? AND status='Pending review'",(record["id"],record["version"]))
    require(changed.rowcount==1,409,"The design changed during AI review. Review the current revision.")
    c.execute("INSERT INTO decisions(id,rev,verdict,feedback,actor,at) VALUES(?,?,?,?,?,?)",
              (record["id"],record["rev"],"AI recommendation",advice,"Local AI agent",now()))
    c.commit()

def review_pending():
    """Ask the local model for advice on every pending sketch that has none yet. Never decides."""
    settings=model_config()
    if not settings:
        print("Choose Configure the local AI model first.");return 1
    with db() as c:
        ids=[r["id"] for r in c.execute("""SELECT d.id FROM designs d JOIN revisions r USING(id,rev)
          WHERE d.status='Pending review' AND NOT EXISTS
          (SELECT 1 FROM decisions x WHERE x.id=d.id AND x.rev=d.rev AND x.verdict='AI recommendation')
          ORDER BY r.at""")]
    print(f"{len(ids)} sketch(es) waiting for AI advice.")
    failed=0
    for id_ in ids:
        with db() as c:
            record=c.execute("SELECT d.*,r.name,r.mime,r.original,r.collection,r.brief FROM designs d JOIN revisions r USING(id,rev) WHERE d.id=?",(id_,)).fetchone()
            try:
                print("Reviewing",record["name"],"...",flush=True)
                save_advice(c,record,vision.recommend(settings,record))
            except Problem as e:
                c.rollback();failed+=1;print("  Skipped:",e.message)
            except (OSError,ValueError,TypeError,KeyError,IndexError) as e:
                failed+=1;print("  Failed:",e)
    print(f"{len(ids)-failed} saved, {failed} not saved. Reviewers still make every decision.")
    return 1 if failed else 0

def configure_model():
    found=vision.discover()
    if found:
        print("Models found on this computer. Choose one that can read images.")
        for n,(server,port,model) in enumerate(found,1):print(f"  {n}  {model}  ({server})")
        choice=input("Choose a number, or press Enter to type the details: ").strip()
        if choice:
            if not choice.isdigit() or not 1<=int(choice)<=len(found):raise SystemExit("Choose a number from the list.")
            _,port,model=found[int(choice)-1]
            save_private(DATA/"model.json",{"port":port,"model":model});print("Saved",model);return
    else:print("No model server found. Install Ollama (https://ollama.com), then run: ollama pull qwen2.5vl:7b")
    port=input("Local vision server port [11434]: ").strip() or "11434"
    model=input("Exact vision model name: ").strip()
    if not model or not port.isdigit() or not 1<=int(port)<=65535:raise SystemExit("Enter a port and model name.")
    save_private(DATA/"model.json",{"port":int(port),"model":model})

def decode_file(p):
    raw=base64.b64decode(p["data"],validate=True)
    require(0<len(raw)<=12*1024*1024,400,"Each file must be 12 MB or smaller.")
    if raw.startswith(b'%PDF-'): mime='application/pdf'
    elif raw.startswith(b'\x89PNG\r\n\x1a\n'): mime='image/png'
    elif raw.startswith(b'\xff\xd8\xff'): mime='image/jpeg'
    elif raw[:4]==b'RIFF' and raw[8:12]==b'WEBP': mime='image/webp'
    else: raise Problem(400,"Choose a JPEG, PNG, WebP or PDF.")
    return raw,mime

def save_details(c,id_,p):
    """Project name, product name, ring type (free text, e.g. Solitaire) and weight range in grams; blanks are allowed here."""
    product=str(p.get("product") or "").strip()
    require(len(product)<=60,400,"Keep the ring type under 60 characters.")
    project=str(p.get("project") or "").strip(); product_name=str(p.get("product_name") or "").strip()
    require(len(project)<=120 and len(product_name)<=120,400,"Keep the project and product names under 120 characters.")
    def grams(key):
        v=p.get(key)
        if v is None or str(v).strip()=="":return None
        try:v=float(v)
        except (TypeError,ValueError):raise Problem(400,"Enter the weight in grams, for example 4.5.")
        require(0<v<=10000,400,"Enter a weight between 0 and 10000 grams.")
        return round(v,2)
    lo,hi=grams("weight_min"),grams("weight_max")
    require(lo is None or hi is None or lo<=hi,400,"The lower weight must not be more than the higher weight.")
    c.execute("INSERT INTO details(id,product,weight_min,weight_max,project,product_name) VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET product=excluded.product,weight_min=excluded.weight_min,weight_max=excluded.weight_max,project=excluded.project,product_name=excluded.product_name",(id_,product,lo,hi,project,product_name))

def upload(c,actor,p):
    require(ROLES[actor] in ("designer","reviewer"),403,"Upload access required.")
    key=str(uuid.UUID(p["batch"]))
    old=c.execute("SELECT * FROM batches WHERE id=?",(key,)).fetchone()
    if old:
        require(old["owner"]==actor,409,"Batch ID already used.")
        return json.loads(old["design_ids"])
    files=p["files"]; require(1<=len(files)<=100,400,"Choose 1–100 designs per batch.")
    ids=[]
    manual_names=[]
    stamp=now()  # one time for the whole batch, so it keeps the order the files were chosen in
    for f in files:
        data,mime=decode_file(f)
        collection=f["collection"].strip()
        require(0<len(collection)<=120,400,"Choose a collection for each design.")
        name=f["name"].strip()[:250]; require(name,400,"Enter a filename.")
        # each design has its own type and weight; a value sent once for the whole batch fills any gaps
        spec={k:f.get(k) if str(f.get(k) or "").strip() else p.get(k) for k in ("project","product_name","product","weight_min","weight_max")}
        require(str(spec["project"] or "").strip(),400,f"{name}: enter the project name.")
        require(str(spec["product_name"] or "").strip(),400,f"{name}: enter the product name.")
        require(str(spec["product"] or "").strip(),400,f"{name}: enter the ring type, for example Solitaire.")
        require(all(str(spec[k] or "").strip() for k in ("weight_min","weight_max")),400,f"{name}: enter the weight range in grams, from and to. For one exact weight, enter the same number twice.")
        code = (f.get("manual_code") or "").strip().upper()
        if p.get("id"):
            r=c.execute("SELECT * FROM designs WHERE id=?",(p["id"],)).fetchone()
            require(len(files)==1 and r and r["status"]!="Deleted" and r["version"]==p["version"],409,"Reload before uploading the revision.")
            id_,rev=r["id"],r["rev"]+1
            c.execute("UPDATE designs SET rev=?,status='Pending review',version=version+1 WHERE id=?",(rev,id_))
        else:
            id_,rev=str(uuid.uuid4()),1
            c.execute("INSERT INTO designs VALUES(?,1,'Pending review',1)",(id_,))
        saved = c.execute("SELECT code,collection FROM manual_ids WHERE id=?", (id_,)).fetchone()
        if saved:
            require(not code or code == saved["code"], 400, "Use the original manual sketch ID for revisions.")
            code, collection = saved["code"], saved["collection"]
        elif code:
            require(actor == DESIGNER and not p.get("id"), 403, "Manual IDs are assigned by the designer on initial upload.")
            parts = ID_PATTERN.fullmatch(code)
            require(parts and len(code)<=64 and parts[4]!="0000", 400, f"Enter the issued design ID, for example {EXAMPLE_ID}.")
            try:
                c.execute("INSERT INTO manual_ids VALUES(?,?,?,?,?)", (id_, code, parts[1], parts[4], collection))
            except sqlite3.IntegrityError:
                raise Problem(409, "Annual design number already used. Open the existing design to upload a revision.")
        if code:
            name = f"{code}_SK_R{rev:02d}.{SKETCH_EXT[mime]}"
            manual_names.append(name)
        c.execute("INSERT INTO revisions VALUES(?,?,?,?,?,?,?,?,?)",(id_,rev,name,collection,p.get("brief","")[:12000],mime,data,actor,stamp))
        save_details(c,id_,spec)
        ids.append(id_)
    enqueue(c,REVIEWERS,"Sketch upload ready for review",f"{len(ids)} design(s) uploaded by {actor}."+("\n"+"\n".join(manual_names) if manual_names else ""),ids[0])
    if p.get("id"):
        enqueue(c, [DESIGNER], "Sketch revision submitted",
                f"Revision {rev} of {name} was saved by {actor} and is ready for review.", ids[0])
    c.execute("INSERT INTO batches VALUES(?,?,?)",(key,actor,json.dumps(ids)))
    return ids

FAILED = {}
FAILED_LOCK = threading.Lock()
def guard_login(key, failed=None):
    """Wrong passwords: 8 for one account from one device means wait 5 minutes; 30 for one account from all devices
    together (someone guessing over the internet) means wait 15 minutes."""
    if demo.ENABLED: return  # the demo passwords are public; limits would only let one visitor lock out the rest
    client, user = key
    limits = ((key, 8, 300), (("*", user), 30, 900))
    with FAILED_LOCK:
        now_ = time.time()
        if len(FAILED) > 2000:
            for k in [k for k, v in FAILED.items() if now_ - v[1] > 900]: del FAILED[k]
        for k, most, wait in limits:
            count, last = FAILED.get(k, (0, 0))
            if now_ - last > wait: count = 0
            if failed is None:
                if count >= most: raise Problem(429, f"Too many wrong passwords. Wait {wait // 60} minutes, then try again.")
            elif failed: FAILED[k] = (count + 1, now_)
            else: FAILED.pop(k, None)

class Handler(http.server.BaseHTTPRequestHandler):
    timeout=60  # a stalled device cannot hold a connection open
    def reply(self,code,data,mime="application/json",cookie=None):
        if mime=="application/json": data=json.dumps(data).encode()
        self.send_response(code); self.send_header("Content-Type",mime); self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store"); self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","same-origin");self.send_header("X-Frame-Options","SAMEORIGIN")
        if cookie:self.send_header("Set-Cookie",cookie)
        self.end_headers();self.wfile.write(data)
    def index(self,page):
        guide=" · ".join(f"{k} {v}" for k,v in PRODUCTS.items())
        for key,value in (("company",TEAM["company"]),("example",EXAMPLE_ID),("products",guide)):
            page=page.replace("{{"+key+"}}",html.escape(value))
        return page.replace("{{demo}}",demo.banner(TEAM) if demo.ENABLED else "")
    def on_this_computer(self):
        """True only for a browser on this computer. A private-network proxy also arrives on 127.0.0.1, but with its own name."""
        host=self.headers.get("Host","").rsplit(":",1)[0]
        return self.server.server_address[0]=="127.0.0.1" and host in ("127.0.0.1","localhost")
    def first_setup_allowed(self,c):
        """Accounts can be created in the browser once, from this computer only."""
        return (self.on_this_computer()
                and not c.execute("SELECT 1 FROM users LIMIT 1").fetchone())
    def handle_request(self,write):
        path=urllib.parse.urlsplit(self.path); route=path.path
        if not write and route in STATIC:
            name,mime=STATIC[route]
            if demo.ENABLED and name=="logo.png" and not (ROOT/name).exists():return self.reply(200,demo.LOGO,"image/svg+xml")
            require((ROOT/name).exists(),404,"Page unavailable.")
            data=(ROOT/name).read_bytes()
            if name=="index.html":data=self.index(data.decode("utf-8")).encode("utf-8")
            return self.reply(200,data,mime)
        # Read only our own cookie: other apps on 127.0.0.1 share this header and can break strict parsers.
        token=""
        for part in self.headers.get("Cookie","").split(";"):
            key,_,value=part.strip().partition("=")
            if key==COOKIE:token=value
        hashed=hashlib.sha256(token.encode()).hexdigest()
        with db() as c:
            if write:
                require(self.headers.get("Content-Type")=="application/json" and self.headers.get("X-Office-Request")=="1",403,"Use the office register.")
                length=int(self.headers.get("Content-Length",0));require(0<length<=70*1024*1024,413,"Use smaller batches (up to 48 MB of files).")
                if route in ("/login","/first-setup"):require(length<=65536,413,"Request too large.")
                elif not c.execute("SELECT 1 FROM sessions WHERE token=? AND expires>?",(hashed,time.time())).fetchone():
                    while length>0:  # discard without keeping it in memory
                        chunk=self.rfile.read(min(65536,length))
                        if not chunk:break
                        length-=len(chunk)
                    raise Problem(401,"Sign in to the office register.")
                p=json.loads(self.rfile.read(length))
                if route=="/first-setup":
                    c.execute("BEGIN IMMEDIATE")
                    require(self.first_setup_allowed(c),403,"Accounts already exist. Use the launcher to reset a password.")
                    created=[]
                    for person,role in ROLES.items():
                        pwd=secrets.token_urlsafe(12)
                        store_password(c,person,pwd,secrets.token_bytes(16));created.append(dict(email=person,role=role,password=pwd))
                    c.commit();return self.reply(200,created)
                if route=="/login":
                    user=p["email"].strip().lower();key=(self.client_address[0],user);guard_login(key);r=c.execute("SELECT * FROM users WHERE email=?",(user,)).fetchone()
                    digest=password_digest(p["password"],r["salt"] if r else bytes(16))
                    good=bool(r and user in ROLES and hmac.compare_digest(r["digest"],digest))
                    guard_login(key,not good)
                    require(good,401,"Email or password incorrect.")
                    token=secrets.token_urlsafe(32);hashed=hashlib.sha256(token.encode()).hexdigest()
                    c.execute("DELETE FROM sessions WHERE expires<?",(time.time(),))
                    c.execute("INSERT INTO sessions VALUES(?,?,?)",(hashed,user,time.time()+12*3600));c.commit()
                    return self.reply(200,{},cookie=COOKIE+"="+token+"; HttpOnly; SameSite=Strict; Path=/"+("; Secure" if self.server.secure or not self.on_this_computer() else ""))
            if not write and route=="/setup-state":
                # Shown on this computer only, so other devices are never told these addresses.
                port=getattr(self.server,"lan_port",0) if self.on_this_computer() else 0
                links=[f"https://{host}:{port}" for host in (network.computer_name(),network.address())] if port else []
                return self.reply(200,{"needed":self.first_setup_allowed(c),"links":links})
            u=c.execute("SELECT email FROM sessions WHERE token=? AND expires>?",(hashed,time.time())).fetchone()
            require(u and u["email"] in ROLES,401,"Sign in to the office register.");actor=u["email"]
            if write and route=="/password":
                require(not demo.ENABLED,403,"Password changes are switched off in the online demo.")
                change_password(c,actor,p,self.client_address[0],hashed);return self.reply(200,{})
            # A password set by the office still works; the page only suggests changing it.
            if write and route=="/split":
                require(ROLES[actor] in ("designer","reviewer"),403,"Upload access required.")
                data,mime=decode_file(p)
                with SPLITTING:  # one sheet at a time, so this computer stays responsive
                    try:preview,designs=sheet.split(data,mime)
                    except ValueError as e:raise Problem(400,str(e))
                require(designs,422,"No designs were found on this sheet. Upload each design separately instead.")
                require(len(designs)<=100,422,"More than 100 designs were found. Split the sheet into two scans.")
                return self.reply(200,dict(preview=base64.b64encode(preview).decode(),designs=[dict(box=d["box"],data=base64.b64encode(d["png"]).decode()) for d in designs]))
            if write and route=="/ai-review":
                require(ROLES[actor]=="reviewer",403,"Reviewer access required.")
                require(not demo.ENABLED,503,"The AI review runs on your own computer, so it is switched off in the online demo.")
                settings=model_config()
                require(settings,503,"Choose Configure the local AI model in the office launcher first.")
                record=c.execute("SELECT d.*, r.mime,r.original,r.collection,r.brief FROM designs d JOIN revisions r USING(id,rev) WHERE d.id=?",(p["id"],)).fetchone()
                require(record and record["version"]==p["version"] and record["status"]=="Pending review",409,"Reload the pending revision.")
                try:
                    advice=vision.recommend(settings,record)
                except (OSError,ValueError,TypeError,KeyError,IndexError) as e:
                    raise Problem(503,"Local AI review unavailable. "+str(e))
                save_advice(c,record,advice)
                return self.reply(200,{"ok":True})
            if write:
                c.execute("BEGIN IMMEDIATE")
                if route=="/decision":review(c,actor,p);out={}
                elif route=="/upload":out=upload(c,actor,p)
                elif route=="/delete":out=delete(c,actor,p)
                elif route=="/details":
                    require(ROLES[actor] in ("designer","reviewer"),403,"Only the designer and reviewers can change design details.")
                    require(c.execute("SELECT 1 FROM designs WHERE id=? AND status!='Deleted'",(str(p.get("id")),)).fetchone(),404,"Design not found. Reload the register.")
                    save_details(c,str(p["id"]),p);out={}
                elif route=="/logout":c.execute("DELETE FROM sessions WHERE token=?",(hashed,));out={}
                else:raise Problem(404,"Page unavailable.")
                c.commit();return self.reply(200,out)
            if route=="/records":
                rows=[dict(r) for r in c.execute("SELECT d.*,r.name,r.collection,r.brief,r.mime,r.at,m.code manual_code,t.product,t.weight_min,t.weight_max,t.project,t.product_name FROM designs d JOIN revisions r USING(id,rev) LEFT JOIN manual_ids m ON m.id=d.id LEFT JOIN details t ON t.id=d.id WHERE d.status!='Deleted' ORDER BY r.at DESC,r.rowid")]
                uploads={}  # which upload first added each design, so the designer can cancel a whole one
                for b in c.execute("SELECT rowid,design_ids FROM batches ORDER BY rowid"):
                    for i in json.loads(b["design_ids"]):uploads.setdefault(i,b["rowid"])
                for r in rows:
                    r["upload"]=uploads.get(r["id"])
                    if not r["product"] and r["manual_code"] and (m:=ID_PATTERN.fullmatch(r["manual_code"])):r["product"]=PRODUCTS[m[3]]
                    r["history"]=[dict(x) for x in c.execute("SELECT rev,verdict,feedback,actor,at FROM decisions WHERE id=? ORDER BY n DESC",(r["id"],))]
                    r["revisions"]=[dict(x) for x in c.execute("SELECT rev,name,actor,at FROM revisions WHERE id=? ORDER BY rev DESC",(r["id"],))]
                return self.reply(200,dict(mail_configured=bool(config().get("host")),email=actor,role=ROLES[actor],example_id=EXAMPLE_ID,rows=rows,collections=COLLECTIONS,products=list(PRODUCTS.values()),reviewers=[e for e,r in ROLES.items() if r=="reviewer"],office_password=not c.execute("SELECT 1 FROM password_changed WHERE email=?",(actor,)).fetchone(),mail_pending=c.execute("SELECT count(*) FROM mail WHERE sent=0").fetchone()[0]))
            if route=="/manual-folder":
                id_=urllib.parse.parse_qs(path.query)["id"][0]
                manual=c.execute("SELECT * FROM manual_ids WHERE id=?", (id_,)).fetchone()
                require(manual,404,"Manual design unavailable.")
                year, coll, product, _ = manual["code"].split("-")
                label=re.sub(r'[^\w -]+', '', manual["collection"]).strip()
                label=TEAM["folder_labels"].get(coll,{}).get(manual["collection"],label)
                folder=f"{TEAM['folder_root']}/{year}/{coll} - {label}/{product} - {PRODUCTS.get(product,product)}/{manual['code']}"
                import tempfile
                with tempfile.TemporaryFile() as archive:
                    with zipfile.ZipFile(archive,"w") as bundle:
                        for row in c.execute("SELECT name,original FROM revisions WHERE id=? ORDER BY rev",(id_,)):
                            bundle.writestr(folder+"/"+row["name"],row["original"])
                    length=archive.tell();archive.seek(0)
                    self.send_response(200);self.send_header("Content-Type","application/zip")
                    self.send_header("Content-Disposition",f'attachment; filename="{manual["code"]}.zip"')
                    self.send_header("Cache-Control","no-store");self.send_header("Content-Length",str(length));self.end_headers()
                    import shutil
                    shutil.copyfileobj(archive,self.wfile)
                return
            if route=="/file":
                q=urllib.parse.parse_qs(path.query);r=c.execute("SELECT mime,original FROM revisions JOIN designs d USING(id) WHERE id=? AND revisions.rev=? AND d.status!='Deleted'",(q["id"][0],int(q["rev"][0]))).fetchone()
                require(r,404,"Revision unavailable.");return self.reply(200,r["original"],r["mime"])
            raise Problem(404,"Page unavailable.")
    def dispatch(self,write):
        try:self.handle_request(write)
        except Problem as e:self.reply(e.code,dict(error=e.message))
        except (BrokenPipeError,ConnectionResetError):pass
        except (ValueError,TypeError,KeyError,IndexError,AttributeError):self.reply(400,dict(error="Invalid request. Check the file and fields."))
        except sqlite3.Error:self.reply(503,dict(error="Database busy or unavailable. Retry the same batch."))
    def do_GET(self):self.dispatch(False)
    def do_POST(self):self.dispatch(True)

def reset_demo():
    with db() as c:
        c.execute("BEGIN IMMEDIATE");demo.seed(c,TEAM,store_password,now());c.commit()
    print("Demo data reset.",flush=True)

def main():
    parser=argparse.ArgumentParser();parser.add_argument("command",choices=["setup","serve","mail","password","backup","model","review"])
    parser.add_argument("--email",choices=list(ROLES));parser.add_argument("--host",default="127.0.0.1")
    parser.add_argument("--port",type=int,default=8765);parser.add_argument("--cert");parser.add_argument("--key")
    parser.add_argument("--browser",action="store_true")
    parser.add_argument("--lan",action="store_true",help="also serve other devices on this network, encrypted")
    parser.add_argument("--lan-port",type=int,default=8766)
    args=parser.parse_args();initialize()
    if args.command=="setup":
        with db() as c: existing={r[0] for r in c.execute("SELECT email FROM users")}
        for actor in ROLES:
            if actor not in existing:
                pwd=secrets.token_urlsafe(16);set_password(actor,pwd);print(actor,pwd)
        print("Give each person their own password privately. Existing passwords are preserved.")
    elif args.command=="password":
        if not args.email:parser.error("Choose --email")
        pwd=getpass.getpass("New password (12+ characters): ")
        if len(pwd)<12:parser.error("Use at least 12 characters.")
        set_password(args.email,pwd)
    elif args.command=="mail":
        cfg=dict(host=input("SMTP host: ").strip(),port=int(input("STARTTLS port [587]: ") or 587),sender=input("Sender email: ").strip(),
                 username=input("SMTP username (blank for authorized relay): ").strip(),password=getpass.getpass("SMTP app password: "),
                 url=input("Office URL reachable by reviewers: ").strip(),instance=config().get("instance",uuid.uuid4().hex))
        if not cfg["host"] or not cfg["sender"] or urllib.parse.urlsplit(cfg["url"]).scheme not in ("http","https"):parser.error("Enter host, sender and office URL.")
        save_private(DATA/"mail.json",cfg)
    elif args.command=="model":
        configure_model()
    elif args.command=="review":
        raise SystemExit(review_pending())
    elif args.command=="backup":
        dest=DATA/("backup-"+uuid.uuid4().hex+".sqlite3")
        with db() as c, contextlib.closing(sqlite3.connect(dest)) as copy:c.backup(copy);copy.execute("DELETE FROM sessions");copy.commit()
        print(dest)
    else:
        if demo.ENABLED:
            args.host,args.port,args.lan=os.environ.get("HOST","0.0.0.0"),int(os.environ.get("PORT",args.port)),False
            reset_demo();demo.start_resets(reset_demo)
        elif args.host not in ("127.0.0.1","localhost") and not (args.cert and args.key):parser.error("LAN listening needs --cert and --key for HTTPS.")
        if args.lan and args.cert:parser.error("Choose either --lan or your own --cert and --key.")
        try:
            if args.cert:server=network.TLSServer((args.host,args.port),Handler,args.cert,args.key)
            else:server=http.server.ThreadingHTTPServer((args.host,args.port),Handler)
        except OSError as e:
            if args.browser:
                import webbrowser
                webbrowser.open(f"{'https' if args.cert else 'http'}://{args.host}:{args.port}")
            raise SystemExit(f"Port {args.port} is not available ({e.strerror}). The register may already be open in another window.")
        server.secure=bool(args.cert)
        if args.lan:server.lan_port=args.lan_port
        if args.lan:
            cert,key=network.certificate(DATA)
            try:office=network.TLSServer(("0.0.0.0",args.lan_port),Handler,cert,key)
            except OSError as e:raise SystemExit(f"Port {args.lan_port} is not available ({e.strerror}).")
            threading.Thread(target=office.serve_forever,daemon=True).start()
            print(f"Other devices: https://{network.computer_name()}:{args.lan_port} or https://{network.address()}:{args.lan_port}")
            print("Certificate SHA-256:",network.fingerprint(cert),flush=True)
        if not demo.ENABLED:threading.Thread(target=mail_loop,daemon=True).start()
        print(f"Office register running at {'https' if args.cert else 'http'}://{args.host}:{args.port}",flush=True)
        if args.browser:
            import webbrowser
            webbrowser.open(f"{'https' if args.cert else 'http'}://{args.host}:{args.port}")
        try:server.serve_forever()
        except KeyboardInterrupt:print("Register closed.")

if __name__=="__main__":main()
