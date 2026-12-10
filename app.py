import os
import io
import base64
import binascii
import pickle
import sqlite3
import uuid
import re
import numpy as np
import cv2
from datetime import datetime, timedelta
from flask import Flask, abort, render_template, request, redirect, url_for, session, jsonify, send_file, flash
from werkzeug.security import generate_password_hash, check_password_hash
import face_recognition
from config import (
    SECRET_KEY, DEBUG, TOLERANCE, NUMBER_OF_TIMES_TO_UP_SAMPLE,
    LATE_THRESHOLD_HOUR, LATE_THRESHOLD_MINUTE, EARLY_EXIT_HOUR, EARLY_EXIT_MINUTE,
    FACE_IMAGES_FOLDER
)
from database import get_db_connection, init_db, row_to_dict, row_to_dicts
import pandas as pd
from reporting import (
    ReportFilterError,
    ReportNotFoundError,
    build_report_data,
    create_csv_report,
    create_excel_report,
    create_pdf_report,
    get_report_filter_options,
)

# Create Flask app
app = Flask(__name__)
app.secret_key = SECRET_KEY

# Create face images folder if not exists
os.makedirs(FACE_IMAGES_FOLDER, exist_ok=True)

# Initialize database on startup
init_db()


# ==================== AUTHENTICATION ROUTES ====================

@app.route('/')
def index():
    """Redirect to login or dashboard"""
    if 'admin_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    """Admin login"""
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        
        if not username or not password:
            flash('Please enter username and password', 'error')
            return render_template('login.html')
        
        conn = get_db_connection()
        admin = conn.execute('SELECT * FROM admin WHERE username = ?', (username,)).fetchone()
        
        # Check password - support both hashed and plain text for testing
        password_valid = False
        if admin:
            # Try hashed password first
            if check_password_hash(admin['password'], password):
                password_valid = True
            # Also accept plain text password for testing
            elif admin['password'] == password:
                password_valid = True
        
        if admin and password_valid:
            session['admin_id'] = admin['id']
            session['username'] = admin['username']
            flash('Login successful!', 'success')
            conn.close()
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid username or password', 'error')
        
        conn.close()
    
    return render_template('login.html')


@app.route('/logout')
def logout():
    """Admin logout"""
    session.clear()
    flash('You have been logged out', 'success')
    return redirect(url_for('login'))


def login_required(f):
    """Decorator to require login"""
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'admin_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function


# ==================== DASHBOARD ROUTES ====================

@app.route('/dashboard')
@login_required
def dashboard():
    """Admin dashboard with statistics"""
    conn = get_db_connection()
    
    # Get total students
    total_students = conn.execute('SELECT COUNT(*) as count FROM students WHERE status = ?', ('active',)).fetchone()['count']
    
    # Get today's date
    today = datetime.now().strftime('%Y-%m-%d')
    
    # Get today's attendance
    today_attendance = conn.execute('''
        SELECT COUNT(*) as count, status FROM attendance 
        WHERE date = ? GROUP BY status
    ''', (today,)).fetchall()
    
    present_today = 0
    late_today = 0
    early_leave_today = 0
    for row in today_attendance:
        if row['status'] == 'Present':
            present_today = row['count']
        elif row['status'] == 'Late':
            late_today = row['count']
        elif row['status'] == 'Early Leave':
            early_leave_today = row['count']
    
    absent_today = total_students - present_today - late_today - early_leave_today
    
    # Get monthly statistics
    first_day_of_month = datetime.now().replace(day=1).strftime('%Y-%m-%d')
    monthly_attendance = conn.execute('''
        SELECT COUNT(DISTINCT date) as days FROM attendance 
        WHERE date >= ?
    ''', (first_day_of_month,)).fetchone()['days']
    
    # Calculate monthly attendance percentage
    if total_students > 0 and monthly_attendance > 0:
        monthly_present = conn.execute('''
            SELECT COUNT(*) as count FROM attendance 
            WHERE date >= ? AND status != 'Early Leave'
        ''', (first_day_of_month,)).fetchone()['count']
        monthly_percentage = round((monthly_present / (total_students * monthly_attendance)) * 100, 1)
    else:
        monthly_percentage = 0
    
    # Get recent activity
    recent_attendance = conn.execute('''
        SELECT a.*, s.name, s.roll_number 
        FROM attendance a 
        JOIN students s ON a.student_id = s.id 
        ORDER BY a.created_at DESC LIMIT 10
    ''').fetchall()
    
    # Get recent students
    recent_students = conn.execute('''
        SELECT * FROM students ORDER BY created_at DESC LIMIT 5
    ''').fetchall()
    
    conn.close()
    
    return render_template('dashboard.html',
                         total_students=total_students,
                         present_today=present_today,
                         absent_today=absent_today,
                         late_today=late_today,
                         early_leave_today=early_leave_today,
                         monthly_days=monthly_attendance,
                         monthly_percentage=monthly_percentage,
                         recent_attendance=row_to_dicts(recent_attendance),
                         recent_students=row_to_dicts(recent_students))


# ==================== STUDENT MANAGEMENT ROUTES ====================

@app.route('/students')
@login_required
def students():
    """List all students"""
    conn = get_db_connection()
    students_list = conn.execute('SELECT * FROM students WHERE status = ? ORDER BY created_at DESC', ('active',)).fetchall()
    conn.close()
    return render_template('students.html', students=row_to_dicts(students_list))


@app.route('/view-student/<int:student_id>')
@login_required
def view_student(student_id):
    """Display a student's profile"""
    conn = get_db_connection()
    student = conn.execute(
        'SELECT * FROM students WHERE id = ?',
        (student_id,)
    ).fetchone()
    conn.close()

    if not student:
        flash('Student not found', 'error')
        return redirect(url_for('students'))

    student_data = row_to_dict(student)
    photo_url = None
    image_path = student_data.get('image_path')
    if image_path:
        relative_image_path = os.path.normpath(image_path)
        static_root = os.path.realpath(app.static_folder)
        photo_path = os.path.realpath(os.path.join(static_root, relative_image_path))
        try:
            is_inside_static = os.path.commonpath((static_root, photo_path)) == static_root
        except ValueError:
            is_inside_static = False

        if is_inside_static and os.path.isfile(photo_path):
            photo_url = url_for(
                'static',
                filename=relative_image_path.replace(os.sep, '/')
            )

    return render_template(
        'student_profile.html',
        student=student_data,
        photo_url=photo_url
    )


def render_registration_form():
    return render_template('register_student.html')


@app.route('/register-student', methods=['GET', 'POST'])
@login_required
def register_student():
    """Register new student with face capture"""
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        roll_number = request.form.get('roll_number', '').strip()
        date_of_birth = request.form.get('date_of_birth', '').strip()
        gender = request.form.get('gender', '').strip()
        mobile = request.form.get('mobile', '').strip()
        email = request.form.get('email', '').strip()
        address = request.form.get('address', '').strip()
        prn_number = request.form.get('prn_number', '').strip()
        course = request.form.get('course', '').strip()
        academic_year = request.form.get('academic_year', '').strip()
        division = request.form.get('division', '').strip()
        
        required_fields = {
            'Full Name': name,
            'Date of Birth': date_of_birth,
            'Gender': gender,
            'Mobile Number': mobile,
            'Email ID': email,
            'Address': address,
            'Roll Number': roll_number,
            'PRN Number': prn_number,
            'Course': course,
            'Academic Year': academic_year,
            'Division': division,
        }
        missing_fields = [label for label, value in required_fields.items() if not value]
        if missing_fields:
            flash('Please complete all required fields: ' + ', '.join(missing_fields), 'error')
            return render_registration_form()

        try:
            birth_date = datetime.strptime(date_of_birth, '%Y-%m-%d').date()
        except ValueError:
            flash('Enter a valid Date of Birth.', 'error')
            return render_registration_form()
        if birth_date > datetime.now().date():
            flash('Date of Birth cannot be in the future.', 'error')
            return render_registration_form()

        normalized_mobile = re.sub(r'[\s()-]', '', mobile)
        if not re.fullmatch(r'\+?[0-9]{10,15}', normalized_mobile):
            flash('Enter a valid mobile number with 10 to 15 digits.', 'error')
            return render_registration_form()
        if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email):
            flash('Enter a valid email address.', 'error')
            return render_registration_form()
        if gender not in {'Male', 'Female', 'Other'}:
            flash('Select a valid gender.', 'error')
            return render_registration_form()
        
        conn = get_db_connection()
        student_folder = None
        saved_image_paths = []
        registration_committed = False
        try:
            existing = conn.execute(
                'SELECT 1 FROM students WHERE roll_number = ?',
                (roll_number,)
            ).fetchone()
            if existing:
                flash('Roll number already exists', 'error')
                return render_registration_form()

            existing = conn.execute(
                'SELECT 1 FROM students WHERE prn_number = ? COLLATE NOCASE',
                (prn_number,)
            ).fetchone()
            if existing:
                flash('PRN number already exists', 'error')
                return render_registration_form()

            img_data = request.form.get('face_image', '').strip()
            if not img_data:
                raise ValueError('Capture a webcam photo with one detectable face before saving.')
            header, separator, payload = img_data.partition(',')
            if not separator or not header.lower().startswith('data:image/jpeg;base64'):
                raise ValueError('The captured photo is not a valid webcam image.')
            try:
                img_bytes = base64.b64decode(payload, validate=True)
            except (binascii.Error, ValueError) as error:
                raise ValueError('The captured photo is not valid image data.') from error

            img_array = np.frombuffer(img_bytes, dtype=np.uint8)
            img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
            if img is None:
                raise ValueError('The captured photo could not be decoded.')

            rgb_img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            encodings = face_recognition.face_encodings(rgb_img)
            if len(encodings) != 1:
                raise ValueError(
                    'The captured photo must contain exactly one detectable face; '
                    f'found {len(encodings)}.'
                )

            final_encoding = encodings[0]
            encoding_blob = pickle.dumps(final_encoding)

            existing_students = conn.execute('SELECT * FROM students WHERE face_encoding IS NOT NULL AND status = ?', ('active',)).fetchall()
            for existing_student in existing_students:
                existing_encoding = pickle.loads(existing_student['face_encoding'])
                distance = face_recognition.face_distance([existing_encoding], final_encoding)[0]
                if distance < TOLERANCE:
                    flash(f'Duplicate face detected! This face is already registered for {existing_student["name"]}', 'error')
                    return render_registration_form()

            os.makedirs(FACE_IMAGES_FOLDER, exist_ok=True)
            student_folder = os.path.join(FACE_IMAGES_FOLDER, uuid.uuid4().hex)
            os.makedirs(student_folder)
            image_path = os.path.join(student_folder, 'photo.jpg')
            saved_image_paths.append(image_path)
            with open(image_path, 'wb') as image_file:
                image_file.write(img_bytes)

            sample_image_path = os.path.relpath(
                image_path,
                os.path.dirname(FACE_IMAGES_FOLDER)
            ).replace(os.sep, '/')
            cursor = conn.execute('''
                INSERT INTO students (
                    name, roll_number, class_name, mobile, email, gender, address,
                    date_of_birth, prn_number, course, academic_year, division,
                    face_encoding, image_path
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                name, roll_number, course, mobile, email, gender, address,
                date_of_birth, prn_number, course, academic_year, division,
                encoding_blob, sample_image_path
            ))
            conn.commit()
            registration_committed = True
            flash(
                f'Student {name} registered successfully! Student ID: {cursor.lastrowid}',
                'success'
            )
            return redirect(url_for('students'))

        except ValueError as error:
            conn.rollback()
            flash(str(error), 'error')
            return render_registration_form()
        except sqlite3.IntegrityError as error:
            conn.rollback()
            if 'roll_number' in str(error):
                flash('Roll number already exists', 'error')
            elif 'prn_number' in str(error) or 'idx_students_prn_number' in str(error):
                flash('PRN number already exists', 'error')
            else:
                app.logger.exception('Student registration failed due to a database constraint')
                flash('Student registration failed because of a database constraint.', 'error')
            return render_registration_form()
        except Exception as e:
            conn.rollback()
            app.logger.exception('Student registration failed')
            flash(f'Error during registration: {str(e)}', 'error')
            return render_registration_form()
        finally:
            if not registration_committed:
                for image_path in saved_image_paths:
                    try:
                        os.remove(image_path)
                    except FileNotFoundError:
                        pass
                    except OSError:
                        app.logger.exception('Could not remove an unregistered face image')
                if student_folder:
                    try:
                        os.rmdir(student_folder)
                    except FileNotFoundError:
                        pass
                    except OSError:
                        app.logger.exception('Could not remove an unregistered student image folder')
            conn.close()

    return render_registration_form()


@app.route('/edit-student/<int:student_id>', methods=['GET', 'POST'])
@login_required
def edit_student(student_id):
    """Edit student details"""
    conn = get_db_connection()
    student = conn.execute('SELECT * FROM students WHERE id = ?', (student_id,)).fetchone()
    
    if not student:
        conn.close()
        flash('Student not found', 'error')
        return redirect(url_for('students'))
    
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        roll_number = request.form.get('roll_number', '').strip()
        class_name = request.form.get('class_name', '').strip()
        mobile = request.form.get('mobile', '').strip()
        email = request.form.get('email', '').strip()
        gender = request.form.get('gender', '').strip()
        address = request.form.get('address', '').strip()
        
        if not name or not roll_number or not class_name:
            flash('Name, Roll Number and Class are required', 'error')
            conn.close()
            return render_template('edit_student.html', student=row_to_dict(student))
        
        # Check for duplicate roll number (excluding current student)
        existing = conn.execute(
            'SELECT 1 FROM students WHERE roll_number = ? AND id != ?',
            (roll_number, student_id)
        ).fetchone()
        if existing:
            flash('Roll number already exists', 'error')
            conn.close()
            return render_template('edit_student.html', student=row_to_dict(student))
        
        conn.execute('''
            UPDATE students SET name = ?, roll_number = ?, class_name = ?, 
            mobile = ?, email = ?, gender = ?, address = ?
            WHERE id = ?
        ''', (name, roll_number, class_name, mobile, email, gender, address, student_id))
        
        conn.commit()
        conn.close()
        
        flash('Student updated successfully!', 'success')
        return redirect(url_for('students'))
    
    conn.close()
    return render_template('edit_student.html', student=row_to_dict(student))


@app.route('/delete-student/<int:student_id>', methods=['POST'])
@login_required
def delete_student(student_id):
    """Delete (soft) student"""
    conn = get_db_connection()
    student = conn.execute('SELECT * FROM students WHERE id = ?', (student_id,)).fetchone()
    
    if not student:
        conn.close()
        return jsonify({'success': False, 'message': 'Student not found'})
    
    # Soft delete - just change status
    conn.execute('UPDATE students SET status = ? WHERE id = ?', ('inactive', student_id))
    conn.commit()
    conn.close()
    
    return jsonify({'success': True, 'message': 'Student deleted successfully'})


# ==================== ATTENDANCE ROUTES ====================

@app.route('/attendance')
@login_required
def attendance():
    """Attendance marking page"""
    return render_template('attendance.html')


@app.route('/mark-attendance', methods=['POST'])
@login_required
def mark_attendance():
    """Mark attendance using face recognition"""
    try:
        # Get image from request
        image_data = request.form.get('image', '')
        
        if not image_data:
            return jsonify({'success': False, 'message': 'No image provided'})
        
        # Remove data URL prefix
        if ',' in image_data:
            image_data = image_data.split(',')[1]
        
        # Decode base64 image
        img_bytes = base64.b64decode(image_data)
        img_array = np.frombuffer(img_bytes, dtype=np.uint8)
        img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
        
        # Convert to RGB for face_recognition
        rgb_img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        
        # Detect faces
        face_locations = face_recognition.face_locations(rgb_img, number_of_times_to_upsample=NUMBER_OF_TIMES_TO_UP_SAMPLE)
        
        if not face_locations:
            return jsonify({'success': False, 'message': 'No face detected. Please position your face in front of the camera.'})
        
        if len(face_locations) > 1:
            return jsonify({'success': False, 'message': 'Multiple faces detected. Only one person should be in front of the camera.'})
        
        # Get face encoding
        face_encodings = face_recognition.face_encodings(rgb_img, face_locations)
        
        if not face_encodings:
            return jsonify({'success': False, 'message': 'Could not encode face. Please try again.'})
        
        input_encoding = face_encodings[0]
        
        # Get all students from database
        conn = get_db_connection()
        students = conn.execute('SELECT * FROM students WHERE status = ? AND face_encoding IS NOT NULL', ('active',)).fetchall()
        
        if not students:
            conn.close()
            return jsonify({'success': False, 'message': 'No registered students found'})
        
        # Compare with stored encodings
        matched_student = None
        min_distance = float('inf')
        
        for student in students:
            stored_encoding = pickle.loads(student['face_encoding'])
            distances = face_recognition.face_distance([stored_encoding], input_encoding)
            distance = distances[0]
            
            if distance < TOLERANCE and distance < min_distance:
                min_distance = distance
                matched_student = student
        
        if not matched_student:
            conn.close()
            return jsonify({'success': False, 'message': 'Unknown face. Please register first.'})
        
        # Get today's attendance for this student
        today = datetime.now().strftime('%Y-%m-%d')
        current_time = datetime.now()
        
        attendance = conn.execute('''
            SELECT * FROM attendance WHERE student_id = ? AND date = ?
        ''', (matched_student['id'], today)).fetchone()
        
        if attendance:
            # Student already marked - check for exit
            if attendance['exit_time']:
                conn.close()
                return jsonify({'success': False, 'message': f'Attendance already marked for {matched_student["name"]} (Entry: {attendance["entry_time"]}, Exit: {attendance["exit_time"]})'})
            
            # Mark exit time
            exit_time = current_time.strftime('%H:%M:%S')
            exit_hour = current_time.hour
            exit_minute = current_time.minute
            
            # Check for early exit
            status = attendance['status']
            if exit_hour < EARLY_EXIT_HOUR or (exit_hour == EARLY_EXIT_HOUR and exit_minute < EARLY_EXIT_MINUTE):
                status = 'Early Leave'
            
            conn.execute('''
                UPDATE attendance SET exit_time = ?, status = ? WHERE id = ?
            ''', (exit_time, status, attendance['id']))
            
            conn.commit()
            conn.close()
            
            return jsonify({
                'success': True, 
                'message': f'Exit marked for {matched_student["name"]}',
                'student': {
                    'name': matched_student['name'],
                    'roll_number': matched_student['roll_number'],
                    'class_name': matched_student['class_name'],
                    'type': 'exit',
                    'time': exit_time
                }
            })
        
        # Mark entry
        entry_time = current_time.strftime('%H:%M:%S')
        entry_hour = current_time.hour
        entry_minute = current_time.minute
        
        # Check for late entry
        if entry_hour > LATE_THRESHOLD_HOUR or (entry_hour == LATE_THRESHOLD_HOUR and entry_minute > LATE_THRESHOLD_MINUTE):
            status = 'Late'
        else:
            status = 'Present'
        
        conn.execute('''
            INSERT INTO attendance (student_id, date, entry_time, status)
            VALUES (?, ?, ?, ?)
        ''', (matched_student['id'], today, entry_time, status))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'success': True, 
            'message': f'Attendance marked for {matched_student["name"]}',
            'student': {
                'name': matched_student['name'],
                'roll_number': matched_student['roll_number'],
                'class_name': matched_student['class_name'],
                'type': 'entry',
                'time': entry_time,
                'status': status
            }
        })
        
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error: {str(e)}'})


@app.route('/get-today-attendance')
@login_required
def get_today_attendance():
    """Get today's attendance records"""
    today = datetime.now().strftime('%Y-%m-%d')
    conn = get_db_connection()
    attendance = conn.execute('''
        SELECT a.*, s.name, s.roll_number, s.class_name 
        FROM attendance a 
        JOIN students s ON a.student_id = s.id 
        WHERE a.date = ?
        ORDER BY a.entry_time DESC
    ''', (today,)).fetchall()
    conn.close()
    
    return jsonify(row_to_dicts(attendance))


# ==================== REPORTS ROUTES ====================

@app.route('/reports')
@login_required
def reports():
    """Attendance reports page"""
    return render_template('reports.html')


def _report_photo_url(image_path):
    if not image_path:
        return None
    relative_path = os.path.normpath(image_path)
    static_root = os.path.realpath(app.static_folder)
    photo_path = os.path.realpath(os.path.join(static_root, relative_path))
    try:
        is_inside_static = os.path.commonpath((static_root, photo_path)) == static_root
    except ValueError:
        return None
    if not is_inside_static or not os.path.isfile(photo_path):
        return None
    return url_for('static', filename=relative_path.replace(os.sep, '/'))


def _report_page_args():
    try:
        page = int(request.args.get('page', '1'))
        page_size = int(request.args.get('page_size', '25'))
    except ValueError as error:
        raise ReportFilterError('Page and page size must be integers.') from error
    return page, page_size


@app.route('/api/reports/options')
@login_required
def report_filter_options():
    return jsonify(get_report_filter_options())


@app.route('/api/reports/dashboard')
@login_required
def report_dashboard_data():
    try:
        page, page_size = _report_page_args()
        data = build_report_data(
            request.args,
            page=page,
            page_size=page_size
        )
    except ReportFilterError as error:
        return jsonify({'error': str(error)}), 400

    for student in data['students']:
        student['photo_url'] = _report_photo_url(student['image_path'])
    for record in data['records']:
        record['photo_url'] = _report_photo_url(record['image_path'])
    return jsonify(data)


@app.route('/api/reports/student/<int:student_id>')
@login_required
def individual_report_data(student_id):
    filters = {
        key: request.args.get(key, '')
        for key in ('date_from', 'date_to')
    }
    try:
        data = build_report_data(
            filters,
            student_id=student_id,
            page=1,
            page_size=None
        )
    except ReportFilterError as error:
        return jsonify({'error': str(error)}), 400

    if not data['students']:
        return jsonify({'error': 'Student not found.'}), 404

    student = data['students'][0]
    student['photo_url'] = _report_photo_url(student['image_path'])
    monthly = {}
    for record in data['records']:
        month = record['date'][:7]
        counts = monthly.setdefault(month, {'present': 0, 'absent': 0, 'late': 0})
        if record['is_attended']:
            counts['present'] += 1
            if record['status'].casefold() == 'late':
                counts['late'] += 1
        else:
            counts['absent'] += 1
    return jsonify({
        'student': student,
        'stats': data['stats'],
        'history': data['records'],
        'monthly': {
            'labels': sorted(monthly),
            'present': [monthly[month]['present'] for month in sorted(monthly)],
            'absent': [monthly[month]['absent'] for month in sorted(monthly)],
        },
    })


@app.route('/get-attendance-report')
@login_required
def get_attendance_report():
    """Get attendance report with filters"""
    try:
        data = build_report_data(request.args, page=1, page_size=None)
    except ReportFilterError as error:
        return jsonify({'error': str(error)}), 400
    return jsonify(data['records'])


@app.route('/get-classes')
@login_required
def get_classes():
    """Get all unique classes"""
    conn = get_db_connection()
    classes = conn.execute('SELECT DISTINCT class_name FROM students WHERE status = ? ORDER BY class_name', ('active',)).fetchall()
    conn.close()
    
    return jsonify([c['class_name'] for c in classes])


@app.route('/get-students-list')
@login_required
def get_students_list():
    """Get all students for dropdown"""
    conn = get_db_connection()
    students = conn.execute('SELECT id, name, roll_number, class_name FROM students WHERE status = ? ORDER BY name', ('active',)).fetchall()
    conn.close()
    
    return jsonify(row_to_dicts(students))


def _send_report_export(file_format, scope, args, student_id=None):
    allowed_scopes = {
        'csv': {'overall', 'mca', 'mba', 'student-wise'},
        'excel': {'overall', 'mca', 'mba', 'student-wise'},
        'pdf': {'overall', 'mca', 'mba'},
    }
    if file_format not in allowed_scopes or scope not in allowed_scopes[file_format]:
        abort(404)

    course_scope = scope.upper() if scope in {'mca', 'mba'} else None
    try:
        if file_format == 'csv':
            output = create_csv_report(args, scope, student_id)
            mimetype = 'text/csv; charset=utf-8'
        elif file_format == 'excel':
            output = create_excel_report(args, course_scope, student_id)
            mimetype = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        else:
            output = create_pdf_report(args, course_scope, student_id)
            mimetype = 'application/pdf'
    except ReportFilterError as error:
        abort(400, description=str(error))
    except ReportNotFoundError as error:
        abort(404, description=str(error))

    if student_id is not None:
        filename = f'Student_{student_id}_Attendance_Report'
    elif file_format == 'csv':
        filename = {
            'overall': 'Overall_Attendance_Report',
            'mca': 'MCA_Attendance_Report',
            'mba': 'MBA_Attendance_Report',
            'student-wise': 'Student_Wise_Report',
        }[scope]
    else:
        filename = {
            'overall': 'Overall_Attendance_Report',
            'mca': 'MCA_Attendance_Report',
            'mba': 'MBA_Attendance_Report',
            'student-wise': 'Student_Wise_Attendance_Report',
        }[scope]

    extension = {'csv': 'csv', 'excel': 'xlsx', 'pdf': 'pdf'}[file_format]
    return send_file(
        output,
        mimetype=mimetype,
        as_attachment=True,
        download_name=f'{filename}.{extension}'
    )


@app.route('/reports/export/<file_format>/<scope>')
@login_required
def reports_export(file_format, scope):
    return _send_report_export(file_format, scope, request.args)


@app.route('/reports/export/student/<int:student_id>/<file_format>')
@login_required
def individual_report_export(student_id, file_format):
    if file_format not in {'excel', 'pdf'}:
        abort(404)
    return _send_report_export(
        file_format,
        'overall',
        request.args,
        student_id=student_id
    )


@app.route('/export-csv')
@login_required
def export_csv():
    """Export attendance to CSV"""
    return _send_report_export('csv', 'overall', request.args)


@app.route('/export-excel')
@login_required
def export_excel():
    """Export attendance to Excel"""
    return _send_report_export('excel', 'overall', request.args)


@app.route('/attendance-percentage')
@login_required
def attendance_percentage():
    """Get attendance percentage for students"""
    student_id = request.args.get('student_id', '')
    
    conn = get_db_connection()
    
    if student_id:
        # Get percentage for specific student
        total_days = conn.execute('SELECT COUNT(DISTINCT date) as count FROM attendance').fetchone()['count']
        present_days = conn.execute('SELECT COUNT(DISTINCT date) as count FROM attendance WHERE student_id = ? AND status != ?', 
                                   (student_id, 'Early Leave')).fetchone()['count']
        
        if total_days > 0:
            percentage = (present_days / total_days) * 100
        else:
            percentage = 0
        
        conn.close()
        return jsonify({'percentage': round(percentage, 2)})
    
    # Get all students percentages
    students = conn.execute('SELECT * FROM students WHERE status = ?', ('active',)).fetchall()
    total_days = conn.execute('SELECT COUNT(DISTINCT date) as count FROM attendance').fetchone()['count']
    
    percentages = []
    for student in students:
        present_days = conn.execute('SELECT COUNT(DISTINCT date) as count FROM attendance WHERE student_id = ? AND status != ?', 
                                   (student['id'], 'Early Leave')).fetchone()['count']
        
        if total_days > 0:
            percentage = (present_days / total_days) * 100
        else:
            percentage = 0
        
        percentages.append({
            'student_id': student['id'],
            'name': student['name'],
            'roll_number': student['roll_number'],
            'class_name': student['class_name'],
            'percentage': round(percentage, 2)
        })
    
    conn.close()
    return jsonify(percentages)


# ==================== API ROUTES ====================

@app.route('/api/stats')
@login_required
def api_stats():
    """Get dashboard statistics as JSON"""
    conn = get_db_connection()
    
    total_students = conn.execute('SELECT COUNT(*) as count FROM students WHERE status = ?', ('active',)).fetchone()['count']
    
    today = datetime.now().strftime('%Y-%m-%d')
    present_today = conn.execute('SELECT COUNT(*) as count FROM attendance WHERE date = ?', (today,)).fetchone()['count']
    
    absent_today = total_students - present_today
    
    conn.close()
    
    return jsonify({
        'total_students': total_students,
        'present_today': present_today,
        'absent_today': absent_today
    })


@app.route('/api/dashboard-analytics')
@login_required
def dashboard_analytics():
    """Get advanced dashboard analytics for charts"""
    conn = get_db_connection()
    
    # Get total students
    total_students = conn.execute('SELECT COUNT(*) as count FROM students WHERE status = ?', ('active',)).fetchone()['count']
    
    # Get today's date
    today = datetime.now().strftime('%Y-%m-%d')
    
    # Get today's attendance breakdown
    today_attendance = conn.execute('''
        SELECT COUNT(*) as count, status FROM attendance 
        WHERE date = ? GROUP BY status
    ''', (today,)).fetchall()
    
    present_today = 0
    late_today = 0
    early_leave_today = 0
    for row in today_attendance:
        if row['status'] == 'Present':
            present_today = row['count']
        elif row['status'] == 'Late':
            late_today = row['count']
        elif row['status'] == 'Early Leave':
            early_leave_today = row['count']
    
    absent_today = total_students - present_today - late_today - early_leave_today
    
    # Get weekly attendance (last 7 days)
    weekly_data = []
    for i in range(6, -1, -1):
        date = (datetime.now() - timedelta(days=i)).strftime('%Y-%m-%d')
        day_name = (datetime.now() - timedelta(days=i)).strftime('%a')
        
        stats = conn.execute('''
            SELECT COUNT(*) as total, 
                   SUM(CASE WHEN status = 'Present' THEN 1 ELSE 0 END) as present,
                   SUM(CASE WHEN status = 'Late' THEN 1 ELSE 0 END) as late
            FROM attendance WHERE date = ?
        ''', (date,)).fetchone()
        
        weekly_data.append({
            'day': day_name,
            'date': date,
            'total': stats['total'] or 0,
            'present': stats['present'] or 0,
            'late': stats['late'] or 0
        })
    
    # Get monthly attendance data (last 30 days)
    monthly_data = []
    for i in range(29, -1, -1):
        date = (datetime.now() - timedelta(days=i)).strftime('%Y-%m-%d')
        
        stats = conn.execute('''
            SELECT COUNT(*) as total FROM attendance WHERE date = ?
        ''', (date,)).fetchone()
        
        monthly_data.append({
            'date': date,
            'count': stats['total'] or 0
        })
    
    # Get class-wise attendance
    class_wise = conn.execute('''
        SELECT s.class_name, 
               COUNT(DISTINCT s.id) as total_students,
               COUNT(DISTINCT a.student_id) as present_today
        FROM students s
        LEFT JOIN attendance a ON s.id = a.student_id AND a.date = ?
        WHERE s.status = 'active'
        GROUP BY s.class_name
    ''', (today,)).fetchall()
    
    class_data = []
    for row in class_wise:
        class_data.append({
            'class_name': row['class_name'],
            'total_students': row['total_students'],
            'present_today': row['present_today'] or 0,
            'absent_today': row['total_students'] - (row['present_today'] or 0)
        })
    
    # Get monthly attendance percentage
    first_day_of_month = datetime.now().replace(day=1).strftime('%Y-%m-%d')
    monthly_stats = conn.execute('''
        SELECT COUNT(DISTINCT date) as working_days,
               COUNT(*) as total_records
        FROM attendance WHERE date >= ?
    ''', (first_day_of_month,)).fetchone()
    
    working_days = monthly_stats['working_days'] or 0
    total_records = monthly_stats['total_records'] or 0
    
    if total_students > 0 and working_days > 0:
        monthly_percentage = round((total_records / (total_students * working_days)) * 100, 1)
    else:
        monthly_percentage = 0
    
    conn.close()
    
    return jsonify({
        'total_students': total_students,
        'present_today': present_today,
        'absent_today': absent_today,
        'late_today': late_today,
        'early_leave_today': early_leave_today,
        'monthly_percentage': monthly_percentage,
        'weekly_data': weekly_data,
        'monthly_data': monthly_data,
        'class_data': class_data
    })


@app.route('/api/attendance-heatmap')
@login_required
def attendance_heatmap():
    """Get attendance heatmap data for the month"""
    conn = get_db_connection()
    
    # Get current month dates
    today = datetime.now()
    first_day = today.replace(day=1)
    last_day = today.replace(day=28) + timedelta(days=4)
    last_day = last_day.replace(day=1) - timedelta(days=1)
    
    heatmap_data = []
    
    for day in range(1, last_day.day + 1):
        date = today.replace(day=day).strftime('%Y-%m-%d')
        
        stats = conn.execute('''
            SELECT COUNT(*) as count FROM attendance WHERE date = ?
        ''', (date,)).fetchone()
        
        total_students = conn.execute('SELECT COUNT(*) as count FROM students WHERE status = ?', ('active',)).fetchone()['count']
        
        count = stats['count'] or 0
        percentage = (count / total_students * 100) if total_students > 0 else 0
        
        heatmap_data.append({
            'date': date,
            'day': day,
            'count': count,
            'percentage': round(percentage, 1)
        })
    
    conn.close()
    
    return jsonify(heatmap_data)


@app.route('/api/ai-prediction')
@login_required
def ai_prediction():
    """AI-based attendance prediction and risk analysis"""
    conn = get_db_connection()
    
    students = conn.execute('SELECT * FROM students WHERE status = ?', ('active',)).fetchall()
    
    predictions = []
    at_risk_students = []
    
    # Get last 30 days attendance for trend analysis
    thirty_days_ago = (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d')
    
    for student in students:
        # Get attendance records for last 30 days
        attendance = conn.execute('''
            SELECT date, status FROM attendance 
            WHERE student_id = ? AND date >= ?
            ORDER BY date DESC
        ''', (student['id'], thirty_days_ago)).fetchall()
        
        total_days = len(attendance)
        present_days = sum(1 for a in attendance if a['status'] in ['Present', 'Late'])
        
        if total_days > 0:
            percentage = (present_days / total_days) * 100
        else:
            percentage = 0
        
        # Calculate trend (last 7 days vs previous 7 days)
        last_7_days = sum(1 for a in attendance[:7] if a['status'] in ['Present', 'Late'])
        prev_7_days = sum(1 for a in attendance[7:14] if a['status'] in ['Present', 'Late'])
        
        if prev_7_days > 0:
            trend = ((last_7_days - prev_7_days) / prev_7_days) * 100
        elif last_7_days > 0:
            trend = 100
        else:
            trend = 0
        
        # Determine risk level
        if percentage < 75:
            risk_level = 'high'
            status = 'At Risk'
        elif percentage < 85:
            risk_level = 'medium'
            status = 'Warning'
        else:
            risk_level = 'low'
            status = 'Good'
        
        predictions.append({
            'student_id': student['id'],
            'name': student['name'],
            'roll_number': student['roll_number'],
            'class_name': student['class_name'],
            'attendance_percentage': round(percentage, 1),
            'total_days': total_days,
            'present_days': present_days,
            'trend': round(trend, 1),
            'risk_level': risk_level,
            'status': status
        })
        
        # Add to at-risk list
        if risk_level in ['high', 'medium']:
            at_risk_students.append({
                'student_id': student['id'],
                'name': student['name'],
                'roll_number': student['roll_number'],
                'class_name': student['class_name'],
                'attendance_percentage': round(percentage, 1),
                'risk_level': risk_level
            })
    
    conn.close()
    
    # Sort by attendance percentage
    predictions.sort(key=lambda x: x['attendance_percentage'])
    at_risk_students.sort(key=lambda x: x['attendance_percentage'])
    
    return jsonify({
        'predictions': predictions,
        'at_risk_students': at_risk_students,
        'total_at_risk': len(at_risk_students)
    })


if __name__ == '__main__':
    app.run(debug=DEBUG, host='0.0.0.0', port=5000)
