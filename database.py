import sqlite3
import os
from werkzeug.security import generate_password_hash
from config import DATABASE

def get_db_connection():
    """Get database connection"""
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    """Initialize database with tables"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Create admin table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS admin (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Create students table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            roll_number TEXT UNIQUE NOT NULL,
            class_name TEXT NOT NULL,
            mobile TEXT,
            email TEXT,
            gender TEXT,
            address TEXT,
            date_of_birth TEXT,
            prn_number TEXT,
            course TEXT,
            academic_year TEXT,
            division TEXT,
            face_encoding BLOB,
            image_path TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            status TEXT DEFAULT 'active'
        )
    ''')

    student_columns = {
        row['name'] for row in cursor.execute('PRAGMA table_info(students)')
    }
    new_student_columns = {
        'date_of_birth': 'TEXT',
        'prn_number': 'TEXT',
        'course': 'TEXT',
        'academic_year': 'TEXT',
        'division': 'TEXT',
    }
    for column_name, column_type in new_student_columns.items():
        if column_name not in student_columns:
            cursor.execute(
                f'ALTER TABLE students ADD COLUMN {column_name} {column_type}'
            )

    cursor.execute('''
        CREATE UNIQUE INDEX IF NOT EXISTS idx_students_prn_number
        ON students (prn_number COLLATE NOCASE)
        WHERE prn_number IS NOT NULL AND prn_number != ''
    ''')
    cursor.execute('''
        UPDATE students SET course = class_name
        WHERE course IS NULL OR course = ''
    ''')
    
    # Create attendance table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            entry_time TEXT,
            exit_time TEXT,
            status TEXT DEFAULT 'Present',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (student_id) REFERENCES students (id),
            UNIQUE(student_id, date)
        )
    ''')
    
    # Create settings table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS settings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key TEXT UNIQUE NOT NULL,
            value TEXT NOT NULL
        )
    ''')
    
    conn.commit()
    
    # Create default admin if not exists
    cursor.execute('SELECT * FROM admin WHERE username = ?', ('admin',))
    if not cursor.fetchone():
        # Default admin: username=admin, password=admin123
        hashed_password = generate_password_hash('admin123')
        cursor.execute('INSERT INTO admin (username, password) VALUES (?, ?)', 
                       ('admin', hashed_password))
    
    # Insert default settings
    settings_defaults = [
        ('late_threshold_hour', '9'),
        ('late_threshold_minute', '0'),
        ('early_exit_hour', '17'),
        ('early_exit_minute', '0')
    ]
    
    for key, value in settings_defaults:
        cursor.execute('INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)', (key, value))
    
    conn.commit()
    conn.close()
    print("Database initialized successfully!")

def row_to_dict(row):
    """Convert sqlite3 row to dictionary"""
    if row:
        return dict(row)
    return None

def row_to_dicts(rows):
    """Convert multiple rows to list of dictionaries"""
    return [row_to_dict(row) for row in rows]
