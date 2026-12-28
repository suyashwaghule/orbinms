"""Pytest fixtures for OrbiNMS standalone test suite."""

import os
import sys
import pytest

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app import create_app, db  # noqa: E402


@pytest.fixture()
def app(tmp_path):
    """Create a fresh Flask app backed by in-memory SQLite and isolated walk storage for each test."""
    flask_app = create_app({'TESTING': True, 'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:', 'SNMP_WALK_STORAGE_DIR': str(tmp_path / 'snmp_walks')})
    yield flask_app
    with flask_app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    """Return a Flask test client."""
    return app.test_client()


@pytest.fixture()
def admin_headers(client):
    """Authenticate as default admin and return Authorization header dict."""
    resp = client.post('/api/auth/login', json={
        'email': os.environ.get('ORBINMS_TEST_ADMIN_EMAIL', 'admin@joitex.com'),
        'password': os.environ.get('ORBINMS_TEST_ADMIN_PASSWORD', 'admin123'),
    })
    assert resp.status_code == 200
    data = resp.get_json()
    assert data['success'] is True
    return {'Authorization': f"Bearer {data['access_token']}"}
