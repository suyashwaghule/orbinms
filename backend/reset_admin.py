"""
Admin Password Reset Utility
=============================
Run this script on your Ubuntu server if you ever forget the Admin password:

Usage:
    PYTHONPATH=. python3 reset_admin.py [new_password]

Example:
    PYTHONPATH=. python3 reset_admin.py myNewSecurePass123
"""

import sys
import bcrypt
from app import create_app, db
from app.models import User

def reset_admin_password(new_password="admin123"):
    app = create_app()
    with app.app_context():
        admin = User.query.filter_by(email="admin@joitex.com").first()
        if not admin:
            # Create admin if missing
            hashed = bcrypt.hashpw(new_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
            admin = User(
                email="admin@joitex.com",
                password_hash=hashed,
                name="System Admin",
                role="admin",
                permissions=["all"],
                portals=["admin", "callcenter", "sales", "salesexec", "engineer", "inventory", "network", "finance"]
            )
            db.session.add(admin)
            print(f"[OK] Created admin@joitex.com with password: '{new_password}'")
        else:
            hashed = bcrypt.hashpw(new_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
            admin.password_hash = hashed
            print(f"[OK] Reset admin@joitex.com password to: '{new_password}'")
        
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            print(f"[ERROR] Failed to commit admin reset: {e}")
            sys.exit(1)

if __name__ == "__main__":
    new_pass = sys.argv[1] if len(sys.argv) > 1 else "admin123"
    reset_admin_password(new_pass)
