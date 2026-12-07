"""One-time migration into an empty MySQL database; retains the SQLite source."""
import argparse
import sqlite3
from database import mysql_connection, init_mysql
from security_features import init_security_tables

TABLES = ('users','courses','assignments','batches','enrollments','submissions','progress','homework_files','events','account_security','user_profiles')

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sqlite_file', help='Path to the existing SQLite database')
    args = parser.parse_args()
    source = sqlite3.connect('file:' + args.sqlite_file + '?mode=ro', uri=True)
    target = mysql_connection()
    try:
        init_mysql(target)
        init_security_tables(target, True)
        for table in TABLES:
            count = target.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]
            if count and not (table == 'courses' and count == 1 and target.execute("SELECT title FROM courses WHERE id=1").fetchone() and target.execute("SELECT title FROM courses WHERE id=1").fetchone()['title'] == 'Python, Full-Stack Web Development and AI Engineering'):
                raise RuntimeError('Target is not empty: ' + table)
        target.execute('DELETE FROM courses')
        source_tables = {row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in TABLES:
            if table not in source_tables:
                print(table + ': not present in source'); continue
            cursor = source.execute('SELECT * FROM ' + table)
            columns = [item[0] for item in cursor.description]
            query = 'INSERT INTO ' + table + ' (' + ','.join(columns) + ') VALUES (' + ','.join('?' for _ in columns) + ')'
            count = 0
            for row in cursor:
                target.execute(query, row); count += 1
            print(table + ': ' + str(count))
        target.commit()
    except Exception:
        target.rollback()
        raise
    finally:
        source.close(); target.close()

if __name__ == '__main__': main()
