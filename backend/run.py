"""
Joitex Fiber IVM - Run Server
==============================
Start the app:   python run.py
Production:      gunicorn --bind 0.0.0.0:5002 run:app

Frontend + Backend both run on the SAME port.
"""

import os
from app import create_app, socketio

app = create_app()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print(f"""
    +--------------------------------------------------+
    |   Joitex Fiber IVM (WebSockets Enabled)          |
    |   Running on http://127.0.0.1:{port}/               |
    |   Frontend + Backend on single port {port}           |
    +--------------------------------------------------+
    """)
    socketio.run(app, host='0.0.0.0', port=port, debug=True, allow_unsafe_werkzeug=True) 
