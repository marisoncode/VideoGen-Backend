import os
import json
import time
import uuid
import secrets
import sqlite3
from typing import Dict, Any, List, Optional
import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from app.core.config import settings

SAAS_DB_PATH = os.path.join(settings.STORAGE_DIR, "saas.db")
JWT_SECRET_FILE = os.path.join(settings.STORAGE_DIR, ".jwt_secret")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_SECONDS = 60 * 60 * 24 * 7  # 7 days

security_scheme = HTTPBearer(auto_error=False)


def _get_jwt_secret() -> str:
    env_sec = os.getenv("JWT_SECRET", "").strip()
    if env_sec:
        return env_sec
    os.makedirs(settings.STORAGE_DIR, exist_ok=True)
    if os.path.exists(JWT_SECRET_FILE):
        with open(JWT_SECRET_FILE, "r", encoding="utf-8") as f:
            sec = f.read().strip()
            if sec:
                return sec
    sec = secrets.token_urlsafe(48)
    with open(JWT_SECRET_FILE, "w", encoding="utf-8") as f:
        f.write(sec)
    return sec


class AuthDBService:
    """
    Multi-tenant SaaS persistence & authentication service:
    - Automatically uses MongoDB Atlas when MONGODB_URI is configured (recommended for Render/cloud).
    - Falls back to local SQLite (saas.db) when MONGODB_URI is not set.
    - Stores users (admin/user roles), OTP verification codes, per-user projects, and video metadata.
    """

    def __init__(self, db_path: str = SAAS_DB_PATH, mongo_uri: Optional[str] = None, db_name: Optional[str] = None):
        from dotenv import load_dotenv
        load_dotenv(os.path.join(settings.BASE_DIR, ".env"), override=False)

        self.db_path = db_path
        resolved_uri = (mongo_uri if mongo_uri is not None else os.getenv("MONGODB_URI", "")).strip()
        resolved_db_name = (db_name if db_name is not None else os.getenv("MONGODB_DB_NAME", "videogen_saas")).strip() or "videogen_saas"

        self.use_mongo = False
        self.mongo_client = None
        self.mdb = None

        if resolved_uri:
            try:
                from pymongo import MongoClient, DESCENDING
                self.mongo_client = MongoClient(resolved_uri, serverSelectionTimeoutMS=10000)
                self.mdb = self.mongo_client[resolved_db_name]
                # Ensure indexes cleanly
                self.mdb.users.create_index("email", unique=True)
                self.mdb.users.create_index("id", unique=True)
                self.mdb.projects.create_index([("user_id", 1), ("updated_at", DESCENDING)])
                self.mdb.projects.create_index("id", unique=True)
                self.mdb.videos.create_index([("user_id", 1), ("created_at", DESCENDING)])
                self.mdb.verification_codes.create_index([("email", 1), ("purpose", 1), ("created_at", DESCENDING)])
                self.use_mongo = True
                print(f"[AuthDBService] Connected to MongoDB Atlas database '{resolved_db_name}'.")
            except Exception as e:
                print(f"[AuthDBService] MongoDB connection notice ({e}) — falling back to local SQLite.")
                self.use_mongo = False

        if not self.use_mongo:
            os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
            self._init_sqlite_schema()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_sqlite_schema(self):
        with self._conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user',
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    config_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id)
                );
                CREATE INDEX IF NOT EXISTS idx_projects_user ON projects(user_id, updated_at DESC);
                CREATE TABLE IF NOT EXISTS videos (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    project_id TEXT,
                    filename TEXT NOT NULL,
                    title TEXT NOT NULL,
                    scene_count INTEGER,
                    size_bytes INTEGER,
                    created_at REAL NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id)
                );
                CREATE INDEX IF NOT EXISTS idx_videos_user ON videos(user_id, created_at DESC);
                CREATE TABLE IF NOT EXISTS verification_codes (
                    id TEXT PRIMARY KEY,
                    email TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    code TEXT NOT NULL,
                    expires_at REAL NOT NULL,
                    used INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_verif_email_purpose ON verification_codes(email, purpose, created_at DESC);
                """
            )

    @staticmethod
    def hash_password(password: str) -> str:
        return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

    @staticmethod
    def verify_password(password: str, password_hash: str) -> bool:
        try:
            return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
        except Exception:
            return False

    def create_access_token(self, user: Dict[str, Any]) -> str:
        now = int(time.time())
        payload = {
            "sub": user["id"],
            "email": user["email"],
            "name": user["name"],
            "role": user["role"],
            "iat": now,
            "exp": now + JWT_EXPIRE_SECONDS,
        }
        return jwt.encode(payload, _get_jwt_secret(), algorithm=JWT_ALGORITHM)

    def decode_token(self, token: str) -> Dict[str, Any]:
        return jwt.decode(token, _get_jwt_secret(), algorithms=[JWT_ALGORITHM])

    def register_user(self, email: str, name: str, password: str) -> Dict[str, Any]:
        clean_email = email.strip().lower()
        clean_name = name.strip() or clean_email.split("@")[0]
        if not clean_email or "@" not in clean_email:
            raise ValueError("Please enter a valid email address.")
        if len(password or "") < 6:
            raise ValueError("Password must be at least 6 characters.")

        if self.use_mongo:
            if self.mdb.users.find_one({"email": clean_email}):
                raise ValueError("An account with this email already exists.")
            role = "admin" if self.mdb.users.count_documents({}) == 0 else "user"
            uid = f"usr_{uuid.uuid4().hex[:12]}"
            now = time.time()
            self.mdb.users.insert_one({
                "id": uid,
                "email": clean_email,
                "name": clean_name,
                "password_hash": self.hash_password(password),
                "role": role,
                "created_at": now,
            })
            return {"id": uid, "email": clean_email, "name": clean_name, "role": role, "created_at": now}

        with self._conn() as conn:
            existing = conn.execute("SELECT id FROM users WHERE email = ?", (clean_email,)).fetchone()
            if existing:
                raise ValueError("An account with this email already exists.")
            count_row = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()
            role = "admin" if (count_row["cnt"] == 0) else "user"
            uid = f"usr_{uuid.uuid4().hex[:12]}"
            now = time.time()
            conn.execute(
                "INSERT INTO users (id, email, name, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (uid, clean_email, clean_name, self.hash_password(password), role, now),
            )
            return {"id": uid, "email": clean_email, "name": clean_name, "role": role, "created_at": now}

    def authenticate_user(self, email: str, password: str) -> Optional[Dict[str, Any]]:
        clean_email = email.strip().lower()
        if self.use_mongo:
            row = self.mdb.users.find_one({"email": clean_email}, {"_id": 0})
            if not row or not self.verify_password(password, row.get("password_hash", "")):
                return None
            return {
                "id": row["id"],
                "email": row["email"],
                "name": row["name"],
                "role": row["role"],
                "created_at": row["created_at"],
            }

        with self._conn() as conn:
            row = conn.execute(
                "SELECT id, email, name, password_hash, role, created_at FROM users WHERE email = ?",
                (clean_email,),
            ).fetchone()
            if not row or not self.verify_password(password, row["password_hash"]):
                return None
            return {
                "id": row["id"],
                "email": row["email"],
                "name": row["name"],
                "role": row["role"],
                "created_at": row["created_at"],
            }

    def get_user_by_id(self, user_id: str) -> Optional[Dict[str, Any]]:
        if self.use_mongo:
            return self.mdb.users.find_one({"id": user_id}, {"_id": 0, "password_hash": 0})
        with self._conn() as conn:
            row = conn.execute(
                "SELECT id, email, name, role, created_at FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            return dict(row) if row else None

    def get_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        clean_email = email.strip().lower()
        if self.use_mongo:
            return self.mdb.users.find_one({"email": clean_email}, {"_id": 0, "password_hash": 0})
        with self._conn() as conn:
            row = conn.execute(
                "SELECT id, email, name, role, created_at FROM users WHERE email = ?",
                (clean_email,),
            ).fetchone()
            return dict(row) if row else None

    def create_verification_code(self, email: str, purpose: str, ttl_seconds: int = 180) -> str:
        clean_email = email.strip().lower()
        if not clean_email or "@" not in clean_email:
            raise ValueError("Please enter a valid email address.")
        code = f"{secrets.randbelow(900000) + 100000}"
        now = time.time()
        vid = f"otp_{uuid.uuid4().hex[:12]}"

        if self.use_mongo:
            self.mdb.verification_codes.update_many(
                {"email": clean_email, "purpose": purpose, "used": 0},
                {"$set": {"used": 1}},
            )
            self.mdb.verification_codes.insert_one({
                "id": vid,
                "email": clean_email,
                "purpose": purpose,
                "code": code,
                "expires_at": now + ttl_seconds,
                "used": 0,
                "created_at": now,
            })
            return code

        with self._conn() as conn:
            conn.execute(
                "UPDATE verification_codes SET used = 1 WHERE email = ? AND purpose = ? AND used = 0",
                (clean_email, purpose),
            )
            conn.execute(
                "INSERT INTO verification_codes (id, email, purpose, code, expires_at, used, created_at) VALUES (?, ?, ?, ?, ?, 0, ?)",
                (vid, clean_email, purpose, code, now + ttl_seconds, now),
            )
        return code

    def verify_code(self, email: str, purpose: str, code: str) -> bool:
        clean_email = email.strip().lower()
        clean_code = (code or "").strip()
        if not clean_code:
            return False
        now = time.time()

        if self.use_mongo:
            row = self.mdb.verification_codes.find_one(
                {"email": clean_email, "purpose": purpose, "used": 0},
                sort=[("created_at", -1)],
            )
            if not row or row["expires_at"] < now or row["code"] != clean_code:
                return False
            self.mdb.verification_codes.update_one({"id": row["id"]}, {"$set": {"used": 1}})
            return True

        with self._conn() as conn:
            row = conn.execute(
                "SELECT id, code, expires_at FROM verification_codes WHERE email = ? AND purpose = ? AND used = 0 ORDER BY created_at DESC LIMIT 1",
                (clean_email, purpose),
            ).fetchone()
            if not row:
                return False
            if row["expires_at"] < now or row["code"] != clean_code:
                return False
            conn.execute("UPDATE verification_codes SET used = 1 WHERE id = ?", (row["id"],))
            return True

    def reset_password(self, email: str, new_password: str) -> bool:
        clean_email = email.strip().lower()
        if len(new_password or "") < 6:
            raise ValueError("Password must be at least 6 characters.")
        if self.use_mongo:
            res = self.mdb.users.update_one(
                {"email": clean_email},
                {"$set": {"password_hash": self.hash_password(new_password)}},
            )
            return res.matched_count > 0
        with self._conn() as conn:
            cur = conn.execute(
                "UPDATE users SET password_hash = ? WHERE email = ?",
                (self.hash_password(new_password), clean_email),
            )
            return cur.rowcount > 0

    # --- Per-User Project Persistence ---
    def save_project(
        self,
        user_id: str,
        config: Dict[str, Any],
        project_id: Optional[str] = None
    ) -> Dict[str, Any]:
        pid = (project_id or config.get("project_id") or "").strip() or f"prj_{uuid.uuid4().hex[:12]}"
        title = str(config.get("title") or "Untitled Video Project").strip()
        config_copy = dict(config)
        config_copy["project_id"] = pid
        now = time.time()

        if self.use_mongo:
            existing = self.mdb.projects.find_one({"id": pid}, {"user_id": 1})
            if existing:
                if existing["user_id"] != user_id:
                    raise HTTPException(status_code=403, detail="You do not have access to this project.")
                self.mdb.projects.update_one(
                    {"id": pid, "user_id": user_id},
                    {"$set": {"title": title, "config": config_copy, "updated_at": now}},
                )
            else:
                self.mdb.projects.insert_one({
                    "id": pid,
                    "user_id": user_id,
                    "title": title,
                    "config": config_copy,
                    "created_at": now,
                    "updated_at": now,
                })
            return config_copy

        with self._conn() as conn:
            existing = conn.execute(
                "SELECT id, user_id FROM projects WHERE id = ?", (pid,)
            ).fetchone()
            if existing:
                if existing["user_id"] != user_id:
                    raise HTTPException(status_code=403, detail="You do not have access to this project.")
                conn.execute(
                    "UPDATE projects SET title = ?, config_json = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                    (title, json.dumps(config_copy), now, pid, user_id),
                )
            else:
                conn.execute(
                    "INSERT INTO projects (id, user_id, title, config_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (pid, user_id, title, json.dumps(config_copy), now, now),
                )
        return config_copy

    def get_latest_project(self, user_id: str) -> Optional[Dict[str, Any]]:
        if self.use_mongo:
            row = self.mdb.projects.find_one({"user_id": user_id}, sort=[("updated_at", -1)])
            return row.get("config") if row else None
        with self._conn() as conn:
            row = conn.execute(
                "SELECT config_json FROM projects WHERE user_id = ? ORDER BY updated_at DESC LIMIT 1",
                (user_id,),
            ).fetchone()
            if not row:
                return None
            return json.loads(row["config_json"])

    def get_project(self, user_id: str, project_id: str) -> Optional[Dict[str, Any]]:
        if self.use_mongo:
            row = self.mdb.projects.find_one({"id": project_id, "user_id": user_id})
            return row.get("config") if row else None
        with self._conn() as conn:
            row = conn.execute(
                "SELECT config_json FROM projects WHERE id = ? AND user_id = ?",
                (project_id, user_id),
            ).fetchone()
            return json.loads(row["config_json"]) if row else None

    def list_projects(self, user_id: str) -> List[Dict[str, Any]]:
        if self.use_mongo:
            cursor = self.mdb.projects.find(
                {"user_id": user_id},
                {"_id": 0, "id": 1, "title": 1, "created_at": 1, "updated_at": 1},
            ).sort("updated_at", -1)
            return list(cursor)
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT id, title, created_at, updated_at FROM projects WHERE user_id = ? ORDER BY updated_at DESC",
                (user_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def delete_project(self, user_id: str, project_id: str) -> bool:
        if self.use_mongo:
            res = self.mdb.projects.delete_one({"id": project_id, "user_id": user_id})
            return res.deleted_count > 0
        with self._conn() as conn:
            cur = conn.execute(
                "DELETE FROM projects WHERE id = ? AND user_id = ?",
                (project_id, user_id),
            )
            return cur.rowcount > 0

    # --- Per-User Rendered Videos ---
    def record_video(
        self,
        user_id: str,
        filename: str,
        title: str,
        scene_count: Optional[int] = None,
        size_bytes: Optional[int] = None,
        project_id: Optional[str] = None,
    ):
        vid = f"vid_{uuid.uuid4().hex[:12]}"
        now = time.time()
        if self.use_mongo:
            self.mdb.videos.insert_one({
                "id": vid,
                "user_id": user_id,
                "project_id": project_id,
                "filename": filename,
                "title": title,
                "scene_count": scene_count,
                "size_bytes": size_bytes,
                "created_at": now,
            })
            return
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO videos (id, user_id, project_id, filename, title, scene_count, size_bytes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (vid, user_id, project_id, filename, title, scene_count, size_bytes, now),
            )

    def list_user_videos(self, user_id: str) -> List[Dict[str, Any]]:
        if self.use_mongo:
            cursor = self.mdb.videos.find(
                {"user_id": user_id},
                {"_id": 0, "filename": 1, "title": 1, "scene_count": 1, "size_bytes": 1, "project_id": 1, "created_at": 1},
            ).sort("created_at", -1)
            return list(cursor)
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT filename, title, scene_count, size_bytes, project_id, created_at FROM videos WHERE user_id = ? ORDER BY created_at DESC",
                (user_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def user_owns_video(self, user_id: str, filename: str, role: str = "user") -> bool:
        if role == "admin":
            return True
        if self.use_mongo:
            return self.mdb.videos.find_one({"user_id": user_id, "filename": filename}) is not None
        with self._conn() as conn:
            row = conn.execute(
                "SELECT id FROM videos WHERE user_id = ? AND filename = ?",
                (user_id, filename),
            ).fetchone()
            return row is not None

    def delete_user_video(self, user_id: str, filename: str, role: str = "user"):
        if self.use_mongo:
            if role == "admin":
                self.mdb.videos.delete_many({"filename": filename})
            else:
                self.mdb.videos.delete_many({"user_id": user_id, "filename": filename})
            return
        with self._conn() as conn:
            if role == "admin":
                conn.execute("DELETE FROM videos WHERE filename = ?", (filename,))
            else:
                conn.execute("DELETE FROM videos WHERE user_id = ? AND filename = ?", (user_id, filename))


auth_db_service = AuthDBService()


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
) -> Dict[str, Any]:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in.",
        )
    try:
        payload = auth_db_service.decode_token(credentials.credentials)
        user = auth_db_service.get_user_by_id(payload.get("sub", ""))
        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session.")
        return user
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired. Please sign in again.")
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication token.")


def require_admin(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    if user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required for server API key settings.",
        )
    return user
