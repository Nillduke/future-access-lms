"""MySQL adapter for the LMS. Connections are request-scoped and never retried mid-transaction."""
import os
import sqlite3
import pymysql

IntegrityErrors = (sqlite3.IntegrityError, pymysql.IntegrityError)

class Row(dict):
    def __getitem__(self, key):
        if isinstance(key, int):
            return tuple(self.values())[key]
        return super().__getitem__(key)

class Cursor:
    def __init__(self, cursor): self.cursor = cursor
    @property
    def lastrowid(self): return self.cursor.lastrowid
    @property
    def rowcount(self): return self.cursor.rowcount
    def fetchone(self):
        row = self.cursor.fetchone()
        return Row(row) if row is not None else None
    def fetchall(self): return [Row(row) for row in self.cursor.fetchall()]
    def __iter__(self): return iter(self.fetchall())

class Connection:
    def __init__(self, connection): self.connection = connection
    def execute(self, sql, params=()):
        sql = sql.replace('INSERT OR IGNORE', 'INSERT IGNORE').replace(' COLLATE NOCASE', '')
        sql = sql.replace('ON CONFLICT(assignment_id,student_id) DO UPDATE SET answer=excluded.answer,submitted_at=CURRENT_TIMESTAMP,feedback=NULL,score=NULL', 'ON DUPLICATE KEY UPDATE answer=VALUES(answer),submitted_at=CURRENT_TIMESTAMP,feedback=NULL,score=NULL')
        sql = sql.replace('?', '%s')
        cursor = self.connection.cursor()
        cursor.execute(sql, params)
        return Cursor(cursor)
    def commit(self): self.connection.commit()
    def rollback(self): self.connection.rollback()
    def close(self): self.connection.close()

def mysql_connection():
    return Connection(pymysql.connect(host=os.environ.get('MYSQL_HOST','127.0.0.1'), port=int(os.environ.get('MYSQL_PORT','3306')), user=os.environ['MYSQL_USER'], password=os.environ['MYSQL_PASSWORD'], database=os.environ['MYSQL_DATABASE'], charset='utf8mb4', cursorclass=pymysql.cursors.DictCursor, connect_timeout=int(os.environ.get('MYSQL_CONNECT_TIMEOUT','10')), read_timeout=int(os.environ.get('MYSQL_READ_TIMEOUT','30')), write_timeout=int(os.environ.get('MYSQL_WRITE_TIMEOUT','30')), autocommit=False))

SCHEMA = [
"""CREATE TABLE IF NOT EXISTS users (id INT AUTO_INCREMENT PRIMARY KEY, name VARCHAR(100) NOT NULL, username VARCHAR(60) NOT NULL UNIQUE, password VARCHAR(255) NOT NULL, role ENUM('teacher','student') NOT NULL) ENGINE=InnoDB""",
"""CREATE TABLE IF NOT EXISTS assignments (id INT AUTO_INCREMENT PRIMARY KEY, title VARCHAR(255) NOT NULL, description TEXT NOT NULL, chapter INT NOT NULL, due_date VARCHAR(32), created_by INT NOT NULL, created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(created_by) REFERENCES users(id)) ENGINE=InnoDB""",
"""CREATE TABLE IF NOT EXISTS submissions (id INT AUTO_INCREMENT PRIMARY KEY, assignment_id INT NOT NULL, student_id INT NOT NULL, answer TEXT NOT NULL, submitted_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, feedback TEXT, score INT, UNIQUE KEY submission_user(assignment_id,student_id), FOREIGN KEY(assignment_id) REFERENCES assignments(id), FOREIGN KEY(student_id) REFERENCES users(id), CHECK(score BETWEEN 0 AND 100)) ENGINE=InnoDB""",
"""CREATE TABLE IF NOT EXISTS progress (user_id INT NOT NULL, chapter INT NOT NULL, completed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(user_id,chapter), FOREIGN KEY(user_id) REFERENCES users(id)) ENGINE=InnoDB""",
"""CREATE TABLE IF NOT EXISTS homework_files (id INT AUTO_INCREMENT PRIMARY KEY, submission_id INT NOT NULL, stored_name VARCHAR(255) NOT NULL UNIQUE, original_name VARCHAR(255) NOT NULL, size INT NOT NULL, uploaded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(submission_id) REFERENCES submissions(id)) ENGINE=InnoDB""",
"""CREATE TABLE IF NOT EXISTS courses (id INT AUTO_INCREMENT PRIMARY KEY, title VARCHAR(255) NOT NULL, description TEXT NOT NULL) ENGINE=InnoDB""",
"""CREATE TABLE IF NOT EXISTS batches (id INT AUTO_INCREMENT PRIMARY KEY, course_id INT NOT NULL, name VARCHAR(255) NOT NULL, description TEXT NOT NULL, FOREIGN KEY(course_id) REFERENCES courses(id)) ENGINE=InnoDB""",
"""CREATE TABLE IF NOT EXISTS enrollments (batch_id INT NOT NULL, student_id INT NOT NULL, PRIMARY KEY(batch_id,student_id), FOREIGN KEY(batch_id) REFERENCES batches(id), FOREIGN KEY(student_id) REFERENCES users(id)) ENGINE=InnoDB""",
"""CREATE TABLE IF NOT EXISTS events (id INT AUTO_INCREMENT PRIMARY KEY, title VARCHAR(150) NOT NULL, kind ENUM('class','event','webinar') NOT NULL, description TEXT NOT NULL, batch_id INT, start_utc VARCHAR(50) NOT NULL, timezone VARCHAR(100) NOT NULL, duration INT NOT NULL, provider ENUM('manual','zoom') NOT NULL, join_url TEXT, zoom_id VARCHAR(100), status ENUM('scheduled','cancelled') NOT NULL DEFAULT 'scheduled', created_by INT NOT NULL, FOREIGN KEY(batch_id) REFERENCES batches(id), FOREIGN KEY(created_by) REFERENCES users(id)) ENGINE=InnoDB"""
]
def init_mysql(db):
    for statement in SCHEMA: db.execute(statement)
    db.execute("INSERT IGNORE INTO courses(id,title,description) VALUES(1,'Python, Full-Stack Web Development and AI Engineering','Learn Python fundamentals and build practical applications.')")
    db.commit()
