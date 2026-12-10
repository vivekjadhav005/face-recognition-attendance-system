import csv
import io
import os
from collections import Counter, defaultdict
from datetime import date, datetime
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from config import BASE_DIR
from database import get_db_connection


COURSE_EXPRESSION = (
    "COALESCE(NULLIF(TRIM(s.course), ''), NULLIF(TRIM(s.class_name), ''), '')"
)
INSTITUTE_NAME = os.environ.get('INSTITUTE_NAME', 'Face Attendance System')


class ReportFilterError(ValueError):
    """Raised when a report filter is not valid."""


class ReportNotFoundError(LookupError):
    """Raised when an individual student report has no matching student."""


def _clean(value):
    return str(value or '').strip()


def _parse_filters(args, course_scope=None, student_id=None):
    date_from = _clean(args.get('date_from'))
    date_to = _clean(args.get('date_to'))
    for label, value in (('Date From', date_from), ('Date To', date_to)):
        if value:
            try:
                date.fromisoformat(value)
            except ValueError as error:
                raise ReportFilterError(f'{label} must be a valid date.') from error
    if date_from and date_to and date_from > date_to:
        raise ReportFilterError('Date From must not be after Date To.')

    raw_student_id = student_id if student_id is not None else args.get('student_id')
    try:
        parsed_student_id = int(raw_student_id) if _clean(raw_student_id) else None
    except (TypeError, ValueError) as error:
        raise ReportFilterError('Student ID must be a valid integer.') from error
    if parsed_student_id is not None and parsed_student_id < 1:
        raise ReportFilterError('Student ID must be a positive integer.')

    course = course_scope
    if course is None:
        course = args.get('course')
        if course is None:
            course = args.get('class_name')

    return {
        'date_from': date_from,
        'date_to': date_to,
        'course': _clean(course),
        'academic_year': _clean(args.get('academic_year')),
        'division': _clean(args.get('division')),
        'student_name': _clean(args.get('student_name')),
        'roll_number': _clean(args.get('roll_number')),
        'prn_number': _clean(args.get('prn_number')),
        'student_id': parsed_student_id,
        'status': _clean(args.get('status')),
    }


def _student_conditions(filters, alias='s'):
    conditions = []
    params = []

    if filters['course']:
        conditions.append(f'LOWER({COURSE_EXPRESSION}) = LOWER(?)')
        params.append(filters['course'])
    if filters['academic_year']:
        conditions.append(f'LOWER(TRIM({alias}.academic_year)) = LOWER(?)')
        params.append(filters['academic_year'])
    if filters['division']:
        conditions.append(f'LOWER(TRIM({alias}.division)) = LOWER(?)')
        params.append(filters['division'])
    if filters['student_name']:
        conditions.append(f'INSTR(LOWER(COALESCE({alias}.name, "")), LOWER(?)) > 0')
        params.append(filters['student_name'])
    if filters['roll_number']:
        conditions.append(
            f'INSTR(LOWER(COALESCE({alias}.roll_number, "")), LOWER(?)) > 0'
        )
        params.append(filters['roll_number'])
    if filters['prn_number']:
        conditions.append(
            f'INSTR(LOWER(COALESCE({alias}.prn_number, "")), LOWER(?)) > 0'
        )
        params.append(filters['prn_number'])
    if filters['student_id'] is not None:
        conditions.append(f'{alias}.id = ?')
        params.append(filters['student_id'])

    return conditions, params


def get_report_filter_options():
    conn = get_db_connection()
    try:
        courses = [
            row['value']
            for row in conn.execute(f'''
                SELECT DISTINCT {COURSE_EXPRESSION} AS value
                FROM students s
                WHERE TRIM({COURSE_EXPRESSION}) != ''
                ORDER BY value COLLATE NOCASE
            ''')
        ]
        academic_years = [
            row['value']
            for row in conn.execute('''
                SELECT DISTINCT TRIM(academic_year) AS value
                FROM students
                WHERE academic_year IS NOT NULL AND TRIM(academic_year) != ''
                ORDER BY value COLLATE NOCASE
            ''')
        ]
        divisions = [
            row['value']
            for row in conn.execute('''
                SELECT DISTINCT TRIM(division) AS value
                FROM students
                WHERE division IS NOT NULL AND TRIM(division) != ''
                ORDER BY value COLLATE NOCASE
            ''')
        ]
        statuses = [
            row['value']
            for row in conn.execute('''
                SELECT DISTINCT TRIM(status) AS value
                FROM attendance
                WHERE status IS NOT NULL AND TRIM(status) != ''
                ORDER BY value COLLATE NOCASE
            ''')
        ]
        has_working_days = conn.execute(
            'SELECT 1 FROM attendance LIMIT 1'
        ).fetchone() is not None
        has_students = conn.execute(
            'SELECT 1 FROM students LIMIT 1'
        ).fetchone() is not None
        if has_working_days and has_students and not any(
            value.casefold() == 'absent' for value in statuses
        ):
            statuses.append('Absent')

        students = [
            dict(row)
            for row in conn.execute(f'''
                SELECT
                    s.id,
                    s.name,
                    s.roll_number,
                    s.prn_number,
                    {COURSE_EXPRESSION} AS course,
                    s.academic_year,
                    s.division
                FROM students s
                ORDER BY s.name COLLATE NOCASE, s.id
            ''')
        ]
        return {
            'courses': courses,
            'academic_years': academic_years,
            'divisions': divisions,
            'statuses': statuses,
            'students': students,
        }
    finally:
        conn.close()


def _as_attendance_row(student, day, attendance_row):
    status = _clean(attendance_row['status']) if attendance_row else 'Absent'
    if not status:
        status = 'Present'
    return {
        'attendance_id': attendance_row['attendance_id'] if attendance_row else None,
        'student_id': student['id'],
        'date': day,
        'entry_time': attendance_row['entry_time'] if attendance_row else None,
        'exit_time': attendance_row['exit_time'] if attendance_row else None,
        'status': status,
        'name': student['name'],
        'roll_number': student['roll_number'],
        'prn_number': student['prn_number'],
        'course': student['course'],
        'class_name': student['course'],
        'academic_year': student['academic_year'],
        'division': student['division'],
        'image_path': student['image_path'],
        'is_attended': status.upper() != 'ABSENT',
    }


def _student_summary(student, history, working_day_count):
    attended_days = sum(1 for row in history if row['is_attended'])
    late_days = sum(1 for row in history if row['status'].upper() == 'LATE')
    absent_days = max(working_day_count - attended_days, 0)
    percentage = (
        round(attended_days * 100 / working_day_count, 1)
        if working_day_count
        else None
    )
    return {
        **student,
        'total_working_days': working_day_count,
        'present_days': attended_days,
        'absent_days': absent_days,
        'late_days': late_days,
        'attendance_percentage': percentage,
    }


def _matches_status(row, selected_status):
    return not selected_status or row['status'].casefold() == selected_status.casefold()


def _course_summary(course, summaries, working_day_count):
    course_students = [
        student for student in summaries
        if student['course'].casefold() == course.casefold()
    ]
    attended = sum(student['present_days'] for student in course_students)
    absent = sum(student['absent_days'] for student in course_students)
    late = sum(student['late_days'] for student in course_students)
    expected = len(course_students) * working_day_count
    return {
        'course': course,
        'registered_students': len(course_students),
        'total_working_days': working_day_count,
        'present_days': attended,
        'absent_days': absent,
        'late_days': late,
        'attendance_percentage': round(attended * 100 / expected, 1) if expected else None,
    }


def build_report_data(args, course_scope=None, student_id=None, page=1, page_size=50):
    filters = _parse_filters(args, course_scope, student_id)
    conditions, student_params = _student_conditions(filters)
    student_where = ' AND '.join(conditions) if conditions else '1=1'
    date_conditions = []
    date_params = []
    if filters['date_from']:
        date_conditions.append('date >= ?')
        date_params.append(filters['date_from'])
    if filters['date_to']:
        date_conditions.append('date <= ?')
        date_params.append(filters['date_to'])
    date_where = ' AND '.join(date_conditions) if date_conditions else '1=1'

    conn = get_db_connection()
    try:
        students = [
            dict(row)
            for row in conn.execute(f'''
                SELECT
                    s.id, s.name, s.roll_number, s.prn_number, s.gender, s.mobile,
                    s.email, s.address, s.date_of_birth, s.academic_year, s.division,
                    s.image_path, s.status,
                    {COURSE_EXPRESSION} AS course,
                    {COURSE_EXPRESSION} AS class_name
                FROM students s
                WHERE {student_where}
                ORDER BY s.name COLLATE NOCASE, s.id
            ''', student_params)
        ]
        working_dates = [
            row['date']
            for row in conn.execute(
                f'SELECT DISTINCT date FROM attendance WHERE {date_where} ORDER BY date',
                date_params
            )
        ]
        attendance_rows = [
            dict(row)
            for row in conn.execute(f'''
                SELECT
                    a.id AS attendance_id, a.student_id, a.date, a.entry_time,
                    a.exit_time, a.status
                FROM attendance a
                JOIN students s ON s.id = a.student_id
                WHERE {student_where} AND {date_where}
                ORDER BY a.date DESC, a.id DESC
            ''', student_params + date_params)
        ]
    finally:
        conn.close()

    attendance_by_day = {}
    for row in attendance_rows:
        key = (row['student_id'], row['date'])
        attendance_by_day.setdefault(key, row)

    all_history_by_student = {}
    summaries = []
    for student in students:
        history = [
            _as_attendance_row(
                student,
                day,
                attendance_by_day.get((student['id'], day))
            )
            for day in working_dates
        ]
        all_history_by_student[student['id']] = history
        summaries.append(_student_summary(student, history, len(working_dates)))

    status_filter = filters['status']
    if status_filter:
        summaries = [
            summary for summary in summaries
            if any(
                _matches_status(row, status_filter)
                for row in all_history_by_student[summary['id']]
            )
        ]
    included_ids = {summary['id'] for summary in summaries}
    report_rows = [
        row
        for summary in summaries
        for row in all_history_by_student[summary['id']]
        if _matches_status(row, status_filter)
    ]
    report_rows.sort(
        key=lambda row: (row['date'], row['entry_time'] or '', row['student_id']),
        reverse=True
    )

    working_day_count = len(working_dates)
    expected_days = len(summaries) * working_day_count
    present_days = sum(summary['present_days'] for summary in summaries)
    absent_days = sum(summary['absent_days'] for summary in summaries)
    late_days = sum(summary['late_days'] for summary in summaries)
    actual_records = sum(
        1 for key in attendance_by_day
        if key[0] in included_ids
    )
    stats = {
        'total_registered_students': len(summaries),
        'total_attendance_records': actual_records,
        'present_records': present_days,
        'absent_records': absent_days,
        'late_records': late_days,
        'total_working_days': working_day_count,
        'expected_student_days': expected_days,
        'attendance_percentage': (
            round(present_days * 100 / expected_days, 1)
            if expected_days
            else None
        ),
    }
    course_summaries = {
        course: _course_summary(course, summaries, working_day_count)
        for course in ('MCA', 'MBA')
    }

    daily_present = Counter()
    daily_late = Counter()
    daily_attended = Counter()
    daily_absent = Counter()
    monthly_present = Counter()
    monthly_absent = Counter()
    monthly_late = Counter()
    distribution = Counter()
    for row in report_rows:
        day = row['date']
        month = day[:7]
        status = row['status']
        if row['is_attended']:
            daily_attended[day] += 1
            if status.upper() == 'LATE':
                daily_late[day] += 1
                monthly_late[month] += 1
            else:
                daily_present[day] += 1
                monthly_present[month] += 1
        else:
            daily_absent[day] += 1
            monthly_absent[month] += 1
        distribution[status] += 1

    chart_summaries = sorted(
        (summary for summary in summaries if summary['attendance_percentage'] is not None),
        key=lambda summary: (-summary['attendance_percentage'], summary['name'].casefold())
    )[:15]
    chart_course_stats = [
        course_summaries[course]
        for course in ('MCA', 'MBA')
    ]
    monthly_labels = sorted(
        set(monthly_present) | set(monthly_absent) | set(monthly_late)
    )
    charts = {
        'daily': {
            'labels': working_dates,
            'present': [daily_present[day] for day in working_dates],
            'late': [daily_late[day] for day in working_dates],
            'attended': [daily_attended[day] for day in working_dates],
            'absent': [daily_absent[day] for day in working_dates],
        },
        'monthly': {
            'labels': monthly_labels,
            'present': [monthly_present[month] for month in monthly_labels],
            'late': [monthly_late[month] for month in monthly_labels],
            'absent': [monthly_absent[month] for month in monthly_labels],
        },
        'present_absent': {
            'labels': ['Present (includes Late)', 'Absent'],
            'values': [sum(daily_attended.values()), sum(daily_absent.values())],
        },
        'course_comparison': {
            'labels': ['MCA', 'MBA'],
            'values': [
                course_summaries[course]['attendance_percentage'] or 0
                for course in ('MCA', 'MBA')
            ],
            'students': [
                course_summaries[course]['registered_students']
                for course in ('MCA', 'MBA')
            ],
        },
        'student_percentage': {
            'labels': [student['name'] for student in chart_summaries],
            'values': [
                student['attendance_percentage'] for student in chart_summaries
            ],
        },
        'distribution': {
            'labels': list(distribution.keys()),
            'values': list(distribution.values()),
        },
    }

    total_rows = len(report_rows)
    if page_size is None:
        selected_page = report_rows
        page_count = 1 if total_rows else 0
    else:
        if page < 1:
            raise ReportFilterError('Page must be a positive integer.')
        if page_size < 1 or page_size > 200:
            raise ReportFilterError('Page size must be between 1 and 200.')
        page_count = (total_rows + page_size - 1) // page_size
        start = (page - 1) * page_size
        selected_page = report_rows[start:start + page_size]

    return {
        'filters': filters,
        'stats': stats,
        'course_stats': course_summaries,
        'students': summaries,
        'records': selected_page,
        'charts': charts,
        'working_dates': working_dates,
        'pagination': {
            'page': page,
            'page_size': page_size,
            'total_records': total_rows,
            'total_pages': page_count,
        },
    }


def _export_data(args, course_scope=None, student_id=None):
    report_data = build_report_data(
        args,
        course_scope=course_scope,
        student_id=student_id,
        page=1,
        page_size=None
    )
    if student_id is not None and not report_data['students']:
        raise ReportNotFoundError('Student not found.')
    return report_data


def _format_filters(filters):
    selected = []
    for label, key in (
        ('From', 'date_from'),
        ('To', 'date_to'),
        ('Course', 'course'),
        ('Academic Year', 'academic_year'),
        ('Division', 'division'),
        ('Student', 'student_name'),
        ('Roll', 'roll_number'),
        ('PRN', 'prn_number'),
        ('Status', 'status'),
    ):
        if filters.get(key):
            selected.append(f'{label}: {filters[key]}')
    return '; '.join(selected) or 'All available records'


def _course_rows(report_data, course):
    return [
        student for student in report_data['students']
        if student['course'].casefold() == course.casefold()
    ]


def _excel_date(value):
    try:
        return datetime.strptime(value, '%Y-%m-%d')
    except (TypeError, ValueError):
        return value or ''


def _write_excel_sheet(workbook, name, title, headers, rows, filters):
    sheet = workbook.create_sheet(name)
    last_column = max(1, len(headers))
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last_column)
    title_cell = sheet.cell(row=1, column=1, value=title)
    title_cell.font = Font(name='Calibri', size=16, bold=True, color='FFFFFF')
    title_cell.fill = PatternFill('solid', fgColor='4F46E5')
    title_cell.alignment = Alignment(vertical='center')
    sheet.row_dimensions[1].height = 28
    sheet.cell(row=2, column=1, value=f'Generated: {datetime.now():%Y-%m-%d %H:%M}')
    sheet.cell(row=3, column=1, value=f'Filters: {_format_filters(filters)}')
    header_row = 5
    thin_gray = Side(style='thin', color='D1D5DB')
    for column, header in enumerate(headers, 1):
        cell = sheet.cell(row=header_row, column=column, value=header)
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='4F46E5')
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        cell.border = Border(left=thin_gray, right=thin_gray, top=thin_gray, bottom=thin_gray)

    for row_index, values in enumerate(rows, header_row + 1):
        for column, value in enumerate(values, 1):
            cell = sheet.cell(row=row_index, column=column, value=value)
            cell.border = Border(left=thin_gray, right=thin_gray, top=thin_gray, bottom=thin_gray)
            cell.alignment = Alignment(vertical='top', wrap_text=True)
            header = headers[column - 1].casefold()
            if 'percentage' in header:
                cell.number_format = '0.0%'
            elif header == 'date':
                cell.number_format = 'yyyy-mm-dd'
            elif 'time' in header:
                cell.number_format = 'hh:mm:ss'

    for column, header in enumerate(headers, 1):
        values = [str(header)]
        values.extend(
            str(sheet.cell(row=row, column=column).value or '')
            for row in range(header_row + 1, sheet.max_row + 1)
        )
        sheet.column_dimensions[get_column_letter(column)].width = min(
            max(max((len(value) for value in values), default=12) + 2, 12),
            42
        )
    sheet.freeze_panes = f'A{header_row + 1}'
    sheet.auto_filter.ref = f'A{header_row}:{get_column_letter(last_column)}{sheet.max_row}'
    return sheet


def create_excel_report(args, course_scope=None, student_id=None):
    data = _export_data(args, course_scope, student_id)
    workbook = Workbook()
    workbook.remove(workbook.active)
    stats = data['stats']
    overall_rows = []
    for label, summary in (
        ('Overall College', stats),
        ('MCA', data['course_stats']['MCA']),
        ('MBA', data['course_stats']['MBA']),
    ):
        overall_rows.append([
            label,
            summary.get('total_registered_students', summary.get('registered_students', 0)),
            summary['total_working_days'],
            summary.get('present_records', summary.get('present_days', 0)),
            summary.get('absent_records', summary.get('absent_days', 0)),
            summary.get('late_records', summary.get('late_days', 0)),
            (
                summary['attendance_percentage'] / 100
                if summary['attendance_percentage'] is not None
                else None
            ),
        ])
    _write_excel_sheet(
        workbook,
        'Overall Summary',
        'Overall Attendance Summary',
        ['Course', 'Registered Students', 'Working Days', 'Present Days', 'Absent Days', 'Late Days', 'Attendance Percentage'],
        overall_rows,
        data['filters']
    )

    student_headers = [
        'Student ID', 'Photograph Path', 'Student Name', 'Roll Number', 'PRN Number',
        'Course', 'Academic Year', 'Division', 'Total Working Days', 'Present Days',
        'Absent Days', 'Late Days', 'Attendance Percentage'
    ]

    def summary_rows(students):
        return [[
            student['id'], student['image_path'] or '', student['name'],
            student['roll_number'], student['prn_number'] or '', student['course'],
            student['academic_year'] or '', student['division'] or '',
            student['total_working_days'], student['present_days'],
            student['absent_days'], student['late_days'],
            (
                student['attendance_percentage'] / 100
                if student['attendance_percentage'] is not None
                else None
            ),
        ] for student in students]

    for course in ('MCA', 'MBA'):
        _write_excel_sheet(
            workbook,
            f'{course} Attendance',
            f'{course} Attendance Report',
            student_headers,
            summary_rows(_course_rows(data, course)),
            data['filters']
        )
    _write_excel_sheet(
        workbook,
        'Student-wise Summary',
        'Student-wise Attendance Summary',
        student_headers,
        summary_rows(data['students']),
        data['filters']
    )
    history_headers = [
        'Date', 'Student ID', 'Student Name', 'Roll Number', 'PRN Number',
        'Course', 'Academic Year', 'Division', 'Entry Time', 'Exit Time',
        'Attendance Status', 'Photograph Path'
    ]
    history_rows = [[
        _excel_date(row['date']), row['student_id'], row['name'],
        row['roll_number'], row['prn_number'] or '', row['course'],
        row['academic_year'] or '', row['division'] or '',
        row['entry_time'] or '', row['exit_time'] or '', row['status'],
        row['image_path'] or '',
    ] for row in data['records']]
    _write_excel_sheet(
        workbook,
        'Complete Attendance History',
        'Complete Attendance History',
        history_headers,
        history_rows,
        data['filters']
    )

    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    return output


def create_csv_report(args, scope='overall', student_id=None):
    course_scope = scope.upper() if scope in {'mca', 'mba'} else None
    data = _export_data(args, course_scope, student_id)
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    if scope == 'student-wise':
        writer.writerow([
            'Student ID', 'Photograph Path', 'Student Name', 'Roll Number',
            'PRN Number', 'Course', 'Academic Year', 'Division',
            'Total Working Days', 'Present Days', 'Absent Days', 'Late Days',
            'Attendance Percentage'
        ])
        for student in data['students']:
            writer.writerow([
                student['id'], student['image_path'] or '', student['name'],
                student['roll_number'], student['prn_number'] or '',
                student['course'], student['academic_year'] or '',
                student['division'] or '', student['total_working_days'],
                student['present_days'], student['absent_days'], student['late_days'],
                student['attendance_percentage'] if student['attendance_percentage'] is not None else '',
            ])
    else:
        writer.writerow([
            'Date', 'Student ID', 'Student Photograph Path', 'Student Name',
            'Roll Number', 'PRN Number', 'Course', 'Academic Year', 'Division',
            'Total Working Days', 'Present Days', 'Absent Days', 'Late Days',
            'Attendance Percentage', 'Entry Time', 'Exit Time', 'Attendance Status'
        ])
        summary_by_id = {student['id']: student for student in data['students']}
        for row in data['records']:
            summary = summary_by_id[row['student_id']]
            writer.writerow([
                row['date'], row['student_id'], row['image_path'] or '',
                row['name'], row['roll_number'], row['prn_number'] or '',
                row['course'], row['academic_year'] or '', row['division'] or '',
                summary['total_working_days'], summary['present_days'],
                summary['absent_days'], summary['late_days'],
                summary['attendance_percentage'] if summary['attendance_percentage'] is not None else '',
                row['entry_time'] or '', row['exit_time'] or '', row['status'],
            ])
    return io.BytesIO(output.getvalue().encode('utf-8-sig'))


def _resolve_photo_path(image_path):
    if not image_path:
        return None
    static_root = os.path.realpath(os.path.join(BASE_DIR, 'static'))
    photo_path = os.path.realpath(os.path.join(static_root, os.path.normpath(image_path)))
    try:
        is_inside_static = os.path.commonpath((static_root, photo_path)) == static_root
    except ValueError:
        return None
    return photo_path if is_inside_static and os.path.isfile(photo_path) else None


def _pdf_table(rows, widths, font_size=7):
    table = Table(rows, colWidths=widths, repeatRows=1, hAlign='LEFT')
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#4F46E5')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), font_size),
        ('LEADING', (0, 0), (-1, -1), font_size + 2),
        ('GRID', (0, 0), (-1, -1), 0.35, colors.HexColor('#D1D5DB')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F9FAFB')]),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    return table


def create_pdf_report(args, course_scope=None, student_id=None):
    data = _export_data(args, course_scope, student_id)
    individual = data['students'][0] if student_id is not None and data['students'] else None
    output = io.BytesIO()
    doc = SimpleDocTemplate(
        output,
        pagesize=landscape(A4),
        rightMargin=14 * mm,
        leftMargin=14 * mm,
        topMargin=24 * mm,
        bottomMargin=18 * mm,
        title='Attendance Report',
        author=INSTITUTE_NAME,
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name='ReportTitle',
        parent=styles['Title'],
        fontName='Helvetica-Bold',
        fontSize=20,
        leading=24,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#1F2937'),
        spaceAfter=8,
    ))
    styles.add(ParagraphStyle(
        name='SectionHeading',
        parent=styles['Heading2'],
        fontName='Helvetica-Bold',
        fontSize=12,
        textColor=colors.HexColor('#4338CA'),
        spaceBefore=12,
        spaceAfter=6,
    ))
    styles.add(ParagraphStyle(
        name='SmallCell',
        parent=styles['BodyText'],
        fontName='Helvetica',
        fontSize=7,
        leading=9,
    ))

    course_title = (
        individual['course'] if individual
        else course_scope or data['filters']['course'] or 'All Courses'
    )
    title = (
        f"Individual Attendance Report - {individual['name']}"
        if individual
        else f'{course_title} Attendance Report'
    )
    filter_text = _format_filters(data['filters'])
    story = [
        Paragraph(escape(INSTITUTE_NAME), styles['ReportTitle']),
        Paragraph(escape(title), styles['Heading1']),
        Paragraph(f'<b>Course:</b> {escape(course_title)}', styles['BodyText']),
        Paragraph(
            f'<b>Academic Year:</b> {escape(data["filters"]["academic_year"] or "All")}'
            f' &nbsp;&nbsp; <b>Division:</b> {escape(data["filters"]["division"] or "All")}',
            styles['BodyText']
        ),
        Paragraph(f'<b>Date Range:</b> {escape(filter_text)}', styles['BodyText']),
        Paragraph(
            f'<b>Generated:</b> {datetime.now():%Y-%m-%d %H:%M}',
            styles['BodyText']
        ),
    ]

    summary = data['stats']
    story.extend([
        Paragraph('Summary Statistics', styles['SectionHeading']),
        _pdf_table([
            ['Registered Students', 'Working Days', 'Present Days', 'Absent Days', 'Late Days', 'Attendance'],
            [
                str(summary['total_registered_students']),
                str(summary['total_working_days']),
                str(summary['present_records']),
                str(summary['absent_records']),
                str(summary['late_records']),
                (
                    f'{summary["attendance_percentage"]:.1f}%'
                    if summary['attendance_percentage'] is not None
                    else 'N/A'
                ),
            ],
        ], [42 * mm, 34 * mm, 34 * mm, 32 * mm, 28 * mm, 32 * mm], 8),
    ])

    if individual:
        image_path = _resolve_photo_path(individual['image_path'])
        if image_path:
            story.extend([
                Paragraph('Student Information', styles['SectionHeading']),
                Image(image_path, width=28 * mm, height=34 * mm, kind='proportional'),
            ])
        student_info = [
            ['Student ID', str(individual['id']), 'Full Name', individual['name']],
            ['Roll Number', individual['roll_number'], 'PRN Number', individual['prn_number'] or '-'],
            ['Course', individual['course'], 'Academic Year', individual['academic_year'] or '-'],
            ['Division', individual['division'] or '-', 'Date of Birth', individual['date_of_birth'] or '-'],
        ]
        story.append(_pdf_table(student_info, [30 * mm, 65 * mm, 34 * mm, 100 * mm], 8))
        month_counts = defaultdict(lambda: {'present': 0, 'absent': 0})
        for row in data['records']:
            month = row['date'][:7]
            month_counts[month]['present' if row['is_attended'] else 'absent'] += 1
        if month_counts:
            story.append(Paragraph('Monthly Attendance', styles['SectionHeading']))
            story.append(_pdf_table(
                [['Month', 'Working Days', 'Present Days', 'Absent Days', 'Attendance Percentage']]
                + [[
                    month,
                    month_counts[month]['present'] + month_counts[month]['absent'],
                    month_counts[month]['present'],
                    month_counts[month]['absent'],
                    (
                        f'{month_counts[month]["present"] * 100 / (month_counts[month]["present"] + month_counts[month]["absent"]):.1f}%'
                        if month_counts[month]['present'] + month_counts[month]['absent']
                        else 'N/A'
                    ),
                ] for month in sorted(month_counts)],
                [45 * mm, 43 * mm, 38 * mm, 38 * mm, 48 * mm],
                8
            ))
    else:
        story.append(Paragraph('Student-wise Attendance Summary', styles['SectionHeading']))
        summary_headers = [
            'ID', 'Student Name', 'Roll No.', 'PRN', 'Course', 'Year', 'Division',
            'Working', 'Present', 'Absent', 'Late', 'Attendance'
        ]
        summary_rows = [summary_headers]
        for student in data['students']:
            summary_rows.append([
                str(student['id']),
                Paragraph(escape(student['name'] or ''), styles['SmallCell']),
                Paragraph(escape(student['roll_number'] or ''), styles['SmallCell']),
                Paragraph(escape(student['prn_number'] or '-'), styles['SmallCell']),
                escape(student['course'] or ''),
                escape(student['academic_year'] or '-'),
                escape(student['division'] or '-'),
                str(student['total_working_days']),
                str(student['present_days']),
                str(student['absent_days']),
                str(student['late_days']),
                (
                    f'{student["attendance_percentage"]:.1f}%'
                    if student['attendance_percentage'] is not None
                    else 'N/A'
                ),
            ])
        if len(summary_rows) == 1:
            summary_rows.append([
                Paragraph('No registered students match the selected filters.', styles['SmallCell'])
            ] + [''] * (len(summary_headers) - 1))
        story.append(_pdf_table(
            summary_rows,
            [12 * mm, 39 * mm, 22 * mm, 26 * mm, 25 * mm, 22 * mm, 18 * mm, 18 * mm, 18 * mm, 18 * mm, 16 * mm, 22 * mm],
            6
        ))

    story.append(Paragraph('Attendance Records', styles['SectionHeading']))
    history_headers = [
        'Date', 'Student ID', 'Student Name', 'Roll No.', 'PRN', 'Course',
        'Academic Year', 'Division', 'Entry', 'Exit', 'Status'
    ]
    history_rows = [history_headers]
    if individual:
        history_rows.extend([[
            row['date'], str(row['student_id']),
            Paragraph(escape(row['name'] or ''), styles['SmallCell']),
            Paragraph(escape(row['roll_number'] or ''), styles['SmallCell']),
            Paragraph(escape(row['prn_number'] or '-'), styles['SmallCell']),
            escape(row['course'] or ''),
            escape(row['academic_year'] or '-'),
            escape(row['division'] or '-'),
            row['entry_time'] or '-', row['exit_time'] or '-', row['status'],
        ] for row in data['records']])
    else:
        history_rows.extend([[
            row['date'], str(row['student_id']),
            Paragraph(escape(row['name'] or ''), styles['SmallCell']),
            Paragraph(escape(row['roll_number'] or ''), styles['SmallCell']),
            Paragraph(escape(row['prn_number'] or '-'), styles['SmallCell']),
            escape(row['course'] or ''),
            escape(row['academic_year'] or '-'),
            escape(row['division'] or '-'),
            row['entry_time'] or '-', row['exit_time'] or '-', row['status'],
        ] for row in data['records']])
    if len(history_rows) == 1:
        history_rows.append([
            Paragraph('No attendance records match the selected filters.', styles['SmallCell'])
        ] + [''] * (len(history_headers) - 1))
    story.append(_pdf_table(
        history_rows,
        [24 * mm, 17 * mm, 38 * mm, 24 * mm, 26 * mm, 25 * mm, 25 * mm, 18 * mm, 20 * mm, 20 * mm, 24 * mm],
        6
    ))

    def draw_page(canvas, document):
        canvas.saveState()
        width, height = landscape(A4)
        canvas.setFillColor(colors.HexColor('#4F46E5'))
        canvas.rect(0, height - 14 * mm, width, 14 * mm, fill=1, stroke=0)
        canvas.setFillColor(colors.white)
        canvas.setFont('Helvetica-Bold', 9)
        canvas.drawString(14 * mm, height - 9 * mm, INSTITUTE_NAME[:90])
        canvas.setStrokeColor(colors.HexColor('#D1D5DB'))
        canvas.line(14 * mm, 12 * mm, width - 14 * mm, 12 * mm)
        canvas.setFillColor(colors.HexColor('#6B7280'))
        canvas.setFont('Helvetica', 8)
        canvas.drawString(14 * mm, 7 * mm, 'Attendance report generated from recorded working days.')
        canvas.drawRightString(width - 14 * mm, 7 * mm, f'Page {document.page}')
        canvas.restoreState()

    doc.build(story, onFirstPage=draw_page, onLaterPages=draw_page)
    output.seek(0)
    return output
