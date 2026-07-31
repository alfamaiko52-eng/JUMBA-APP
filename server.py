#!/usr/bin/env python3
"""
Jumba App - Production-style Backend
Python standard library only + SQLite
"""
import json
import os
import sqlite3
import hashlib
import uuid
import mimetypes
import re
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from pathlib import Path

# ---------- Config ----------
BASE_DIR = Path(__file__).parent.resolve()
DB_PATH = BASE_DIR / "jumba.db"
UPLOAD_DIR = BASE_DIR / "uploads"
STATIC_DIRS = {
    "/css/": BASE_DIR / "css",
    "/js/": BASE_DIR / "js",
    "/uploads/": UPLOAD_DIR,
}
PORT = int(__import__("os").environ.get("PORT", 8080))
MPESA_NUMBER = "0768431997"
ADMIN_EMAIL = "admin@jumba.tz"
ADMIN_PASSWORD = "admin123"

UPLOAD_DIR.mkdir(exist_ok=True)

# ---------- Database ----------
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        name TEXT NOT NULL,
        phone TEXT,
        role TEXT NOT NULL CHECK(role IN ('owner','renter','admin')),
        preferred_areas TEXT DEFAULT '[]',
        created_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS listings (
        id TEXT PRIMARY KEY,
        owner_id TEXT NOT NULL,
        title TEXT NOT NULL,
        type TEXT NOT NULL,
        region TEXT NOT NULL,
        mtaa TEXT NOT NULL,
        price INTEGER NOT NULL,
        rooms INTEGER DEFAULT 1,
        owner_lives_there INTEGER DEFAULT 0,
        tenant_criteria TEXT,
        description TEXT,
        amenities TEXT DEFAULT '[]',
        photos TEXT DEFAULT '[]',
        status TEXT DEFAULT 'available',
        created_at TEXT NOT NULL,
        FOREIGN KEY (owner_id) REFERENCES users(id)
    );

    CREATE TABLE IF NOT EXISTS reports (
        id TEXT PRIMARY KEY,
        listing_id TEXT NOT NULL,
        user_id TEXT,
        reason TEXT,
        created_at TEXT NOT NULL,
        FOREIGN KEY (listing_id) REFERENCES listings(id)
    );

    CREATE TABLE IF NOT EXISTS contributions (
        id TEXT PRIMARY KEY,
        user_id TEXT,
        amount INTEGER,
        phone TEXT,
        status TEXT DEFAULT 'pending',
        created_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS notifications (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        title TEXT NOT NULL,
        body TEXT,
        is_read INTEGER DEFAULT 0,
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id)
    );
    """)
    # Seed admin + demo users if empty
    existing = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if existing == 0:
        def h(pw): return hashlib.sha256(pw.encode()).hexdigest()
        now = datetime.utcnow().isoformat()
        admin_id = str(uuid.uuid4())
        owner_id = str(uuid.uuid4())
        renter_id = str(uuid.uuid4())
        c.execute("INSERT INTO users VALUES (?,?,?,?,?,?,?,?)",
                  (admin_id, ADMIN_EMAIL, h(ADMIN_PASSWORD), "Jumba Admin", "0768431997", "admin", "[]", now))
        c.execute("INSERT INTO users VALUES (?,?,?,?,?,?,?,?)",
                  (owner_id, "owner@demo.tz", h("demo123"), "Juma Mwinyi", "+255712345678", "owner", "[]", now))
        c.execute("INSERT INTO users VALUES (?,?,?,?,?,?,?,?)",
                  (renter_id, "renter@demo.tz", h("demo123"), "Amina Hassan", "+255698765432", "renter",
                   json.dumps(["Dar es Salaam", "Pwani"]), now))
        # Sample listings
        for title, typ, region, mtaa, price, rooms, lives, criteria, desc, amens in [
            ("Chumba kizuri Kinondoni", "room", "Dar es Salaam", "Kinondoni", 150000, 1, 1,
             "Mwanafunzi au mfanyakazi, asiyevuta", "Chumba chenye bafu, karibu na soko.", '["water","electricity","security"]'),
            ("Apartment 2 bedrooms Masaki", "apartment", "Dar es Salaam", "Masaki", 850000, 2, 0,
             "Familia ndogo au couple", "Apartment ya kisasa, security 24hrs.", '["water","electricity","parking","security","wifi"]'),
            ("Bedsitter Mikocheni", "bedsitter", "Dar es Salaam", "Mikocheni", 280000, 1, 1,
             "Mfanyakazi wa ofisi", "Bedsitter safi, maji na umeme.", '["water","electricity","kitchen"]'),
        ]:
            lid = str(uuid.uuid4())
            c.execute("""INSERT INTO listings
                (id,owner_id,title,type,region,mtaa,price,rooms,owner_lives_there,tenant_criteria,description,amenities,photos,status,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (lid, owner_id, title, typ, region, mtaa, price, rooms, lives, criteria, desc, amens, "[]", "available", now))
            # Notify renter
            nid = str(uuid.uuid4())
            c.execute("INSERT INTO notifications VALUES (?,?,?,?,?,?)",
                      (nid, renter_id, f"Nyumba mpya: {title}", f"{region} - {mtaa} · TZS {price:,}", 0, now))
        conn.commit()
        print("✅ Database seeded with admin, demo users & sample listings")
    conn.close()

def hash_password(pw):
    return hashlib.sha256(pw.encode()).hexdigest()

def row_to_dict(row):
    if row is None:
        return None
    return dict(row)

# ---------- Request Handler ----------
class JumbaHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {args[0]}")

    def send_json(self, data, status=200):
        body = json.dumps(data, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", len(body))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, message, status=400):
        self.send_json({"error": message}, status)

    def read_json(self):
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def get_auth_user(self):
        auth = self.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return None
        token = auth[7:]
        # Simple token = user_id (for demo). In production use JWT.
        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE id = ?", (token,)).fetchone()
        conn.close()
        return row_to_dict(user) if user else None

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        # Static files
        if path == "/" or path == "/index.html":
            return self.serve_file(BASE_DIR / "index.html", "text/html")
        if path == "/admin" or path == "/admin.html":
            return self.serve_file(BASE_DIR / "admin.html", "text/html")
        for prefix, folder in STATIC_DIRS.items():
            if path.startswith(prefix):
                rel = path[len(prefix):]
                fpath = folder / rel
                if fpath.is_file() and folder in fpath.resolve().parents or fpath.resolve().parent == folder.resolve():
                    mime = mimetypes.guess_type(str(fpath))[0] or "application/octet-stream"
                    return self.serve_file(fpath, mime)
                break
        if path.startswith("/uploads/"):
            fpath = UPLOAD_DIR / path[9:]
            if fpath.is_file():
                mime = mimetypes.guess_type(str(fpath))[0] or "application/octet-stream"
                return self.serve_file(fpath, mime)

        # API
        if path == "/api/health":
            return self.send_json({"status": "ok", "app": "Jumba", "mpesa": MPESA_NUMBER})

        if path == "/api/listings":
            return self.api_list_listings(parsed)

        if path.startswith("/api/listings/"):
            lid = path.split("/")[-1]
            return self.api_get_listing(lid)

        if path == "/api/me":
            user = self.get_auth_user()
            if not user:
                return self.send_error_json("Unauthorized", 401)
            user.pop("password_hash", None)
            return self.send_json(user)

        if path == "/api/notifications":
            return self.api_notifications()

        if path == "/api/admin/stats":
            return self.api_admin_stats()

        if path == "/api/admin/users":
            return self.api_admin_users()

        if path == "/api/admin/listings":
            return self.api_admin_listings()

        if path == "/api/admin/reports":
            return self.api_admin_reports()

        if path == "/api/mpesa-info":
            return self.send_json({
                "number": MPESA_NUMBER,
                "name": "Jumba App Support",
                "note": "Changia kwa hiari. Baadaye tutaunganisha STK Push halisi."
            })

        self.send_error_json("Not found", 404)

    def do_POST(self):
        path = urlparse(self.path).path

        if path == "/api/register":
            return self.api_register()
        if path == "/api/login":
            return self.api_login()
        if path == "/api/listings":
            return self.api_create_listing()
        if path == "/api/report":
            return self.api_report()
        if path == "/api/contribute":
            return self.api_contribute()
        if path == "/api/upload":
            return self.api_upload()

        self.send_error_json("Not found", 404)

    def do_PUT(self):
        path = urlparse(self.path).path
        if path.startswith("/api/listings/"):
            lid = path.split("/")[-1]
            return self.api_update_listing(lid)
        if path.startswith("/api/notifications/") and path.endswith("/read"):
            nid = path.split("/")[-2]
            return self.api_mark_read(nid)
        self.send_error_json("Not found", 404)

    def do_DELETE(self):
        path = urlparse(self.path).path
        if path.startswith("/api/listings/"):
            lid = path.split("/")[-1]
            return self.api_delete_listing(lid)
        self.send_error_json("Not found", 404)

    def serve_file(self, fpath, content_type):
        try:
            data = fpath.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", len(data))
            self.end_headers()
            self.wfile.write(data)
        except Exception:
            self.send_error_json("File not found", 404)

    # ---------- API Methods ----------
    def api_register(self):
        data = self.read_json()
        email = (data.get("email") or "").strip().lower()
        password = data.get("password") or ""
        name = (data.get("name") or "").strip()
        phone = (data.get("phone") or "").strip()
        role = data.get("role") or "renter"
        preferred = data.get("preferredAreas") or []

        if not email or not password or not name:
            return self.send_error_json("Fill all required fields")
        if role not in ("owner", "renter"):
            role = "renter"
        if len(password) < 6:
            return self.send_error_json("Password must be at least 6 characters")

        conn = get_db()
        try:
            uid = str(uuid.uuid4())
            now = datetime.utcnow().isoformat()
            conn.execute(
                "INSERT INTO users (id,email,password_hash,name,phone,role,preferred_areas,created_at) VALUES (?,?,?,?,?,?,?,?)",
                (uid, email, hash_password(password), name, phone, role, json.dumps(preferred), now)
            )
            conn.commit()
            user = {"id": uid, "email": email, "name": name, "phone": phone, "role": role, "preferredAreas": preferred}
            self.send_json({"token": uid, "user": user})
        except sqlite3.IntegrityError:
            self.send_error_json("Email already registered", 409)
        finally:
            conn.close()

    def api_login(self):
        data = self.read_json()
        email = (data.get("email") or "").strip().lower()
        password = data.get("password") or ""
        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        conn.close()
        if not user or user["password_hash"] != hash_password(password):
            return self.send_error_json("Invalid email or password", 401)
        u = row_to_dict(user)
        u.pop("password_hash", None)
        u["preferredAreas"] = json.loads(u.get("preferred_areas") or "[]")
        del u["preferred_areas"]
        self.send_json({"token": u["id"], "user": u})

    def api_list_listings(self, parsed):
        qs = parse_qs(parsed.query)
        conn = get_db()
        sql = "SELECT l.*, u.name as owner_name, u.phone as owner_phone FROM listings l JOIN users u ON l.owner_id = u.id WHERE 1=1"
        params = []
        if qs.get("region"):
            sql += " AND l.region = ?"
            params.append(qs["region"][0])
        if qs.get("type"):
            sql += " AND l.type = ?"
            params.append(qs["type"][0])
        if qs.get("status"):
            sql += " AND l.status = ?"
            params.append(qs["status"][0])
        else:
            sql += " AND l.status != 'rented'"  # default hide rented unless asked
        if qs.get("minPrice"):
            sql += " AND l.price >= ?"
            params.append(int(qs["minPrice"][0]))
        if qs.get("maxPrice"):
            sql += " AND l.price <= ?"
            params.append(int(qs["maxPrice"][0]))
        if qs.get("rooms"):
            sql += " AND l.rooms >= ?"
            params.append(int(qs["rooms"][0]))
        if qs.get("q"):
            q = f"%{qs['q'][0]}%"
            sql += " AND (l.title LIKE ? OR l.mtaa LIKE ? OR l.region LIKE ? OR l.description LIKE ?)"
            params.extend([q, q, q, q])
        if qs.get("ownerId"):
            sql += " AND l.owner_id = ?"
            params.append(qs["ownerId"][0])
        sql += " ORDER BY l.created_at DESC"
        rows = conn.execute(sql, params).fetchall()
        conn.close()
        result = []
        for r in rows:
            d = row_to_dict(r)
            d["amenities"] = json.loads(d.get("amenities") or "[]")
            d["photos"] = json.loads(d.get("photos") or "[]")
            d["ownerLivesThere"] = bool(d.get("owner_lives_there"))
            d["ownerId"] = d.get("owner_id")
            result.append(d)
        self.send_json(result)

    def api_get_listing(self, lid):
        conn = get_db()
        r = conn.execute(
            "SELECT l.*, u.name as owner_name, u.phone as owner_phone FROM listings l JOIN users u ON l.owner_id = u.id WHERE l.id = ?",
            (lid,)
        ).fetchone()
        conn.close()
        if not r:
            return self.send_error_json("Listing not found", 404)
        d = row_to_dict(r)
        d["amenities"] = json.loads(d.get("amenities") or "[]")
        d["photos"] = json.loads(d.get("photos") or "[]")
        d["ownerLivesThere"] = bool(d.get("owner_lives_there"))
        d["ownerId"] = d.get("owner_id")
        self.send_json(d)

    def api_create_listing(self):
        user = self.get_auth_user()
        if not user or user["role"] not in ("owner", "admin"):
            return self.send_error_json("Only owners can post", 403)
        data = self.read_json()
        required = ["title", "type", "region", "mtaa", "price"]
        for f in required:
            if not data.get(f):
                return self.send_error_json(f"Missing {f}")
        lid = str(uuid.uuid4())
        now = datetime.utcnow().isoformat()
        photos = data.get("photos") or []
        amenities = data.get("amenities") or []
        conn = get_db()
        conn.execute("""INSERT INTO listings
            (id,owner_id,title,type,region,mtaa,price,rooms,owner_lives_there,tenant_criteria,description,amenities,photos,status,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (lid, user["id"], data["title"], data["type"], data["region"], data["mtaa"],
             int(data["price"]), int(data.get("rooms") or 1), 1 if data.get("ownerLivesThere") else 0,
             data.get("tenantCriteria") or "", data.get("description") or "",
             json.dumps(amenities), json.dumps(photos), data.get("status") or "available", now))
        # Notify renters who preferred this region
        renters = conn.execute(
            "SELECT id, preferred_areas FROM users WHERE role = 'renter'"
        ).fetchall()
        for r in renters:
            prefs = json.loads(r["preferred_areas"] or "[]")
            if data["region"] in prefs:
                nid = str(uuid.uuid4())
                conn.execute("INSERT INTO notifications VALUES (?,?,?,?,?,?)",
                             (nid, r["id"], f"Nyumba mpya: {data['title']}",
                              f"{data['region']} - {data['mtaa']} · TZS {int(data['price']):,}", 0, now))
        conn.commit()
        conn.close()
        self.send_json({"id": lid, "message": "Listing created"}, 201)

    def api_update_listing(self, lid):
        user = self.get_auth_user()
        if not user:
            return self.send_error_json("Unauthorized", 401)
        conn = get_db()
        listing = conn.execute("SELECT * FROM listings WHERE id = ?", (lid,)).fetchone()
        if not listing:
            conn.close()
            return self.send_error_json("Not found", 404)
        if listing["owner_id"] != user["id"] and user["role"] != "admin":
            conn.close()
            return self.send_error_json("Forbidden", 403)
        data = self.read_json()
        fields = []
        params = []
        mapping = {
            "title": "title", "type": "type", "region": "region", "mtaa": "mtaa",
            "price": "price", "rooms": "rooms", "tenantCriteria": "tenant_criteria",
            "description": "description", "status": "status"
        }
        for k, col in mapping.items():
            if k in data:
                fields.append(f"{col} = ?")
                params.append(data[k])
        if "ownerLivesThere" in data:
            fields.append("owner_lives_there = ?")
            params.append(1 if data["ownerLivesThere"] else 0)
        if "amenities" in data:
            fields.append("amenities = ?")
            params.append(json.dumps(data["amenities"]))
        if "photos" in data:
            fields.append("photos = ?")
            params.append(json.dumps(data["photos"]))
        if not fields:
            conn.close()
            return self.send_error_json("No fields to update")
        params.append(lid)
        conn.execute(f"UPDATE listings SET {', '.join(fields)} WHERE id = ?", params)
        conn.commit()
        conn.close()
        self.send_json({"message": "Updated"})

    def api_delete_listing(self, lid):
        user = self.get_auth_user()
        if not user:
            return self.send_error_json("Unauthorized", 401)
        conn = get_db()
        listing = conn.execute("SELECT * FROM listings WHERE id = ?", (lid,)).fetchone()
        if not listing:
            conn.close()
            return self.send_error_json("Not found", 404)
        if listing["owner_id"] != user["id"] and user["role"] != "admin":
            conn.close()
            return self.send_error_json("Forbidden", 403)
        conn.execute("DELETE FROM reports WHERE listing_id = ?", (lid,))
        conn.execute("DELETE FROM listings WHERE id = ?", (lid,))
        conn.commit()
        conn.close()
        self.send_json({"message": "Deleted"})

    def api_report(self):
        user = self.get_auth_user()
        data = self.read_json()
        lid = data.get("listingId")
        reason = data.get("reason") or ""
        if not lid:
            return self.send_error_json("listingId required")
        rid = str(uuid.uuid4())
        now = datetime.utcnow().isoformat()
        conn = get_db()
        conn.execute("INSERT INTO reports VALUES (?,?,?,?,?)",
                     (rid, lid, user["id"] if user else None, reason, now))
        conn.commit()
        conn.close()
        self.send_json({"message": "Reported. Thank you."})

    def api_contribute(self):
        user = self.get_auth_user()
        data = self.read_json()
        amount = int(data.get("amount") or 0)
        phone = data.get("phone") or (user["phone"] if user else "")
        if amount < 500:
            return self.send_error_json("Minimum contribution is TZS 500")
        cid = str(uuid.uuid4())
        now = datetime.utcnow().isoformat()
        conn = get_db()
        conn.execute("INSERT INTO contributions VALUES (?,?,?,?,?,?)",
                     (cid, user["id"] if user else None, amount, phone, "pending", now))
        conn.commit()
        conn.close()
        # Simulated M-Pesa response
        self.send_json({
            "message": "Asante! Ombi la malipo limetumwa.",
            "mpesaNumber": MPESA_NUMBER,
            "amount": amount,
            "instructions": f"Tuma TZS {amount:,} kwenda namba {MPESA_NUMBER} (Jumba App). Baadaye tutaunganisha STK Push otomatiki.",
            "status": "pending",
            "contributionId": cid
        })

    def api_upload(self):
        """Accept base64 image and save to disk, return URL"""
        user = self.get_auth_user()
        if not user:
            return self.send_error_json("Unauthorized", 401)
        data = self.read_json()
        b64 = data.get("image") or ""
        if not b64.startswith("data:image"):
            return self.send_error_json("Invalid image data")
        # data:image/jpeg;base64,....
        match = re.match(r"data:image/(\w+);base64,(.+)", b64, re.DOTALL)
        if not match:
            return self.send_error_json("Invalid base64 image")
        ext = match.group(1).lower()
        if ext == "jpeg":
            ext = "jpg"
        if ext not in ("jpg", "png", "gif", "webp"):
            return self.send_error_json("Unsupported format")
        import base64
        try:
            raw = base64.b64decode(match.group(2))
        except Exception:
            return self.send_error_json("Invalid base64")
        if len(raw) > 5 * 1024 * 1024:
            return self.send_error_json("Image too large (max 5MB)")
        fname = f"{uuid.uuid4().hex}.{ext}"
        fpath = UPLOAD_DIR / fname
        fpath.write_bytes(raw)
        url = f"/uploads/{fname}"
        self.send_json({"url": url})

    def api_notifications(self):
        user = self.get_auth_user()
        if not user:
            return self.send_error_json("Unauthorized", 401)
        conn = get_db()
        rows = conn.execute(
            "SELECT * FROM notifications WHERE user_id = ? ORDER BY created_at DESC LIMIT 50",
            (user["id"],)
        ).fetchall()
        conn.close()
        result = [row_to_dict(r) for r in rows]
        for r in result:
            r["isRead"] = bool(r.get("is_read"))
        self.send_json(result)

    def api_mark_read(self, nid):
        user = self.get_auth_user()
        if not user:
            return self.send_error_json("Unauthorized", 401)
        conn = get_db()
        conn.execute("UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?", (nid, user["id"]))
        conn.commit()
        conn.close()
        self.send_json({"message": "ok"})

    def api_admin_stats(self):
        user = self.get_auth_user()
        if not user or user["role"] != "admin":
            return self.send_error_json("Admin only", 403)
        conn = get_db()
        stats = {
            "users": conn.execute("SELECT COUNT(*) FROM users").fetchone()[0],
            "owners": conn.execute("SELECT COUNT(*) FROM users WHERE role='owner'").fetchone()[0],
            "renters": conn.execute("SELECT COUNT(*) FROM users WHERE role='renter'").fetchone()[0],
            "listings": conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0],
            "available": conn.execute("SELECT COUNT(*) FROM listings WHERE status='available'").fetchone()[0],
            "reports": conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0],
            "contributions": conn.execute("SELECT COUNT(*) FROM contributions").fetchone()[0],
            "contributionTotal": conn.execute("SELECT COALESCE(SUM(amount),0) FROM contributions").fetchone()[0],
        }
        conn.close()
        self.send_json(stats)

    def api_admin_users(self):
        user = self.get_auth_user()
        if not user or user["role"] != "admin":
            return self.send_error_json("Admin only", 403)
        conn = get_db()
        rows = conn.execute("SELECT id,email,name,phone,role,created_at FROM users ORDER BY created_at DESC").fetchall()
        conn.close()
        self.send_json([row_to_dict(r) for r in rows])

    def api_admin_listings(self):
        user = self.get_auth_user()
        if not user or user["role"] != "admin":
            return self.send_error_json("Admin only", 403)
        conn = get_db()
        rows = conn.execute(
            "SELECT l.*, u.name as owner_name FROM listings l JOIN users u ON l.owner_id = u.id ORDER BY l.created_at DESC"
        ).fetchall()
        conn.close()
        result = []
        for r in rows:
            d = row_to_dict(r)
            d["amenities"] = json.loads(d.get("amenities") or "[]")
            d["photos"] = json.loads(d.get("photos") or "[]")
            result.append(d)
        self.send_json(result)

    def api_admin_reports(self):
        user = self.get_auth_user()
        if not user or user["role"] != "admin":
            return self.send_error_json("Admin only", 403)
        conn = get_db()
        rows = conn.execute("""
            SELECT r.*, l.title as listing_title, u.name as reporter_name
            FROM reports r
            LEFT JOIN listings l ON r.listing_id = l.id
            LEFT JOIN users u ON r.user_id = u.id
            ORDER BY r.created_at DESC
        """).fetchall()
        conn.close()
        self.send_json([row_to_dict(r) for r in rows])


def main():
    init_db()
    server = HTTPServer(("0.0.0.0", PORT), JumbaHandler)
    print(f"""
╔══════════════════════════════════════════════╗
║           🏠  JUMBA APP SERVER               ║
╠══════════════════════════════════════════════╣
║  Open in browser:  http://localhost:{PORT}     ║
║  Admin panel:      http://localhost:{PORT}/admin║
║  M-Pesa number:    {MPESA_NUMBER}              ║
║                                              ║
║  Demo accounts:                              ║
║    owner@demo.tz  / demo123                  ║
║    renter@demo.tz / demo123                  ║
║    admin@jumba.tz / admin123                 ║
╚══════════════════════════════════════════════╝
""")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
        server.server_close()

if __name__ == "__main__":
    main()
