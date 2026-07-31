import os
import shutil
import sqlite3
from utils.security import hash_password

workspace_dir = os.path.dirname(os.path.abspath(__file__))
db_path = os.path.join(workspace_dir, "data", "jobs.db")
superadmin_ids = []

print("Starting clean up...")

# 1. Database Wiping (preserving Super Admin credentials)
if os.path.exists(db_path):
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        # Check if the 'user' table exists
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='user'")
        user_table_exists = cursor.fetchone() is not None
        
        if user_table_exists:
            # Check if a Super Admin account already exists
            cursor.execute("SELECT id, username FROM user WHERE role='Super Admin'")
            superadmins = cursor.fetchall()
            
            if superadmins:
                print(f"Found existing Super Admin account(s): {[sa[1] for sa in superadmins]}")
                superadmin_ids = [sa[0] for sa in superadmins]
            else:
                # No Super Admin exists, seed default credentials so access is preserved
                print("No Super Admin found. Seeding default 'superadmin' account...")
                default_password = "superadmin"
                hashed_pw = hash_password(default_password)
                cursor.execute(
                    "INSERT INTO user (username, password, role, plan, status, country) VALUES (?, ?, ?, ?, ?, ?)",
                    ("superadmin", hashed_pw, "Super Admin", "Enterprise", "Active", "US")
                )
                conn.commit()
                superadmin_id = cursor.lastrowid
                superadmin_ids = [superadmin_id]
                print(f"Default Super Admin created -> Username: 'superadmin', Password: 'superadmin'")
        
        # Retrieve all tables
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        tables = [t[0] for t in cursor.fetchall()]
        
        for table in tables:
            # We preserve platformsettings to retain configured API keys, SMTP options, etc.
            if table == "platformsettings":
                print(f"Preserving system configuration settings in table: {table}")
                continue
                
            if table == "user":
                # Delete all users EXCEPT Super Admin
                placeholders = ",".join("?" for _ in superadmin_ids)
                cursor.execute(f"DELETE FROM user WHERE id NOT IN ({placeholders})", superadmin_ids)
                print("Cleaned user table (preserved Super Admin accounts)")
            elif table == "userrole":
                # Delete user role entries EXCEPT for Super Admin
                placeholders = ",".join("?" for _ in superadmin_ids)
                cursor.execute(f"DELETE FROM userrole WHERE user_id NOT IN ({placeholders})", superadmin_ids)
                print("Cleaned userrole table")
            else:
                # Check if the table contains user_id column
                cursor.execute(f"PRAGMA table_info({table})")
                columns = [col[1] for col in cursor.fetchall()]
                
                if "user_id" in columns:
                    # Delete rows belonging to non-SuperAdmin users
                    placeholders = ",".join("?" for _ in superadmin_ids)
                    cursor.execute(f"DELETE FROM {table} WHERE user_id NOT IN ({placeholders})", superadmin_ids)
                    print(f"Cleaned table {table} (deleted non-SuperAdmin data)")
                else:
                    # Wipe the table completely
                    cursor.execute(f"DELETE FROM {table}")
                    print(f"Wiped table {table} completely")
                    
        conn.commit()
        # Vacuum database to release disk space
        cursor.execute("VACUUM")
        conn.commit()
        conn.close()
        print("Database cleanup completed successfully.")
        
    except Exception as e:
        print(f"Database cleanup failed: {e}")
else:
    print("Database jobs.db not found. Initializing a new database via init_db...")
    from utils.database import init_db, Session, engine, User
    init_db()
    try:
        with Session(engine) as session:
            from sqlmodel import select
            super_usr = session.exec(select(User).where(User.role == "Super Admin")).first()
            if not super_usr:
                super_usr = User(username="superadmin", password=hash_password("superadmin"), role="Super Admin", plan="Enterprise", status="Active", country="US")
                session.add(super_usr)
                session.commit()
                print("Default Super Admin seeded -> Username: 'superadmin', Password: 'superadmin'")
            superadmin_ids = [super_usr.id]
    except Exception as se:
        print(f"Failed to seed default Super Admin user: {se}")

# 2. Delete backup/temp database files
files_to_delete = [
    os.path.join(workspace_dir, "jobs.db"), # legacy file if any
    os.path.join(workspace_dir, "data", "jobs.db-wal"),
    os.path.join(workspace_dir, "data", "jobs.db-shm"),
    os.path.join(workspace_dir, "data", "automation.db"),
    os.path.join(workspace_dir, "data", "automation.db-wal"),
    os.path.join(workspace_dir, "data", "automation.db-shm"),
]

for f in files_to_delete:
    if os.path.exists(f):
        try:
            os.remove(f)
            print(f"Deleted file: {f}")
        except Exception as e:
            print(f"Failed to delete {f}: {e}")

# Delete user-generated resume and cover letter directories
dirs_to_remove = [
    os.path.join(workspace_dir, "data", "resumes"),
]

# Dynamically find numeric user-id directories inside data/
data_dir = os.path.join(workspace_dir, "data")
if os.path.exists(data_dir):
    for item in os.listdir(data_dir):
        item_path = os.path.join(data_dir, item)
        if os.path.isdir(item_path) and item.isdigit():
            if int(item) in superadmin_ids:
                print(f"Preserving directory for Super Admin: {item_path}")
                continue
            dirs_to_remove.append(item_path)

for d in dirs_to_remove:
    if os.path.exists(d):
        try:
            shutil.rmtree(d)
            print(f"Removed directory: {d}")
        except Exception as e:
            print(f"Failed to remove directory {d}: {e}")

# 3. Reset JSON caches and logs
files_to_reset = {
    os.path.join(workspace_dir, "data", "qa_answers.json"): "{}",
    os.path.join(workspace_dir, "logs", "job_apply.log"): "",
    os.path.join(workspace_dir, "logs", "automation.log"): "",
}

for f, content in files_to_reset.items():
    if os.path.exists(f):
        try:
            with open(f, "w", encoding="utf-8") as file:
                file.write(content)
            print(f"Reset file: {f}")
        except Exception as e:
            print(f"Failed to reset {f}: {e}")

print("Clean up completed successfully!")
