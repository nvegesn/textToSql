import pytest
import json
from app import app as flask_app
import sqlite3
import os
import tempfile

@pytest.fixture
def app():
    # Create a temporary file for the test database
    db_fd, db_path = tempfile.mkstemp()
    
    # Configure the app to use the test database
    flask_app.config['TESTING'] = True
    os.environ["SQLITE_PATH"] = db_path
    
    # Create test schema and data
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.executescript("""
    CREATE TABLE test_table (
        id INTEGER PRIMARY KEY,
        name TEXT,
        value INTEGER
    );
    
    INSERT INTO test_table (name, value) VALUES ('test1', 100), ('test2', 200);
    """)
    conn.commit()
    conn.close()
    
    yield flask_app
    
    # Clean up
    os.close(db_fd)
    os.unlink(db_path)

@pytest.fixture
def client(app):
    return app.test_client()

def test_get_schema(client):
    response = client.get('/schema')
    assert response.status_code == 200
    data = json.loads(response.data)
    assert 'test_table' in data

def test_execute_sql(client):
    response = client.post('/execute_sql', json={'sql': 'SELECT * FROM test_table'})
    assert response.status_code == 200
    data = json.loads(response.data)
    assert 'data' in data
    assert len(data['data']) == 2

def test_execute_sql_invalid(client):
    response = client.post('/execute_sql', json={'sql': 'DROP TABLE test_table'})
    assert response.status_code == 403