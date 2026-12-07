"""One-time migration into an empty MySQL database; retains the SQLite source."""
import argparse
import sqlite3
from database import mysql_connection, init_mysql
from security_features import init_security_tables
from admin_features import init_admin_tables
from mail_features import init_mail_tables
from content_features import init_content_tables
from github_features import init_github_tables
from timeline_features import init_timeline_tables, DEFAULTS
from course_type_features import init_course_type_tables, DEFAULT_TYPES
from course_library import init_course_library

TABLES = ('users','courses','assignments','batches','enrollments','submissions','progress','homework_files','events','account_security','user_profiles','admin_users','course_memberships','teacher_students','smtp_settings','course_media','editor_settings','github_settings','timeline_options','course_timelines','course_type_options','course_types','batch_details','assignment_courses','course_lessons','course_lesson_progress')

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sqlite_file', help='Path to the existing SQLite database')
    args = parser.parse_args()
    source = sqlite3.connect('file:' + args.sqlite_file + '?mode=ro', uri=True)
    target = mysql_connection()
    try:
        init_mysql(target)
        init_security_tables(target, True)
        init_admin_tables(target, True)
        init_mail_tables(target, True)
        init_content_tables(target, True)
        init_github_tables(target, True)
        init_timeline_tables(target, True, seed=False)
        init_course_type_tables(target, True, seed=False)
        init_course_library(target, True, migrate=False)
        for table in TABLES:
            count = target.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]
            if count and not (table == 'github_settings' and count == 1 and dict(target.execute('SELECT repository,branch,token FROM github_settings WHERE id=1').fetchone()) == {'repository':'Nillduke/future-access-lms','branch':'main','token':None}) and not (table == 'courses' and count == 1 and target.execute("SELECT title FROM courses WHERE id=1").fetchone() and target.execute("SELECT title FROM courses WHERE id=1").fetchone()['title'] == 'Python, Full-Stack Web Development and AI Engineering'):
                raise RuntimeError('Target is not empty: ' + table)
        target.execute('DELETE FROM github_settings')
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
        if 'assignment_courses' not in source_tables:
            target.execute('INSERT INTO assignment_courses(assignment_id,course_id) SELECT id,1 FROM assignments')
        if 'course_type_options' not in source_tables:
            for name in DEFAULT_TYPES: target.execute('INSERT INTO course_type_options(name) VALUES(?)',(name,))
        if 'timeline_options' not in source_tables:
            for qty,unit in DEFAULTS: target.execute('INSERT INTO timeline_options(quantity,unit) VALUES(?,?)',(qty,unit))
        if 'github_settings' not in source_tables:
            target.execute("INSERT INTO github_settings(id,repository,branch) VALUES(1,'Nillduke/future-access-lms','main')")
        if 'admin_users' not in source_tables:
            target.execute("INSERT OR IGNORE INTO admin_users(user_id) SELECT id FROM users WHERE role='teacher' ORDER BY id LIMIT 1")
        if 'course_memberships' not in source_tables:
            target.execute('INSERT OR IGNORE INTO course_memberships(course_id,user_id) SELECT 1,id FROM users')
        target.commit()
    except Exception:
        target.rollback()
        raise
    finally:
        source.close(); target.close()

if __name__ == '__main__': main()
