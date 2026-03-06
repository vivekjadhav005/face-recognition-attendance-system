# Face Recognition Attendance System

An AI-based automatic attendance system that uses face recognition through a webcam to mark student attendance.

## Features

- **Admin Login System** - Secure username and password login with password hashing
- **Student Registration** - Register students with live face capture
- **Face Recognition** - Real-time face detection and recognition
- **Automatic Attendance** - Mark attendance automatically when face is recognized
- **Entry & Exit Tracking** - Track both entry and exit times
- **Late Entry Detection** - Automatically marks students as "Late" if they arrive after 9:00 AM
- **Early Exit Detection** - Marks students as "Early Leave" if they leave before 5:00 PM
- **Attendance Reports** - View and export attendance records
- **CSV/Excel Export** - Download attendance data in multiple formats

## Technology Stack

- **Backend**: Python + Flask
- **Database**: SQLite
- **Face Recognition**: OpenCV + face_recognition
- **Frontend**: HTML, CSS, JavaScript

## Installation

1. **Install Python Dependencies**:
   
```
bash
   pip install -r requirements.txt
   
```

   Note: On Windows, you may need to install dlib first:
   
```
bash
   pip install cmake
   pip install dlib
   pip install face-recognition
   
```

2. **Run the Application**:
   
```
bash
   python app.py
   
```

3. **Open Browser**:
   Navigate to `http://localhost:5000`

## Default Login Credentials

- **Username**: admin
- **Password**: admin123

## Usage Guide

### 1. Login
- Use the default credentials to login

### 2. Register Students
- Go to "Students" → "Add New Student"
- Fill in student details (Name, Roll Number, Class)
- Click "Start Camera" to activate webcam
- Capture at least 1 clear face image
- Click "Register Student"

### 3. Mark Attendance
- Go to "Attendance" page
- Click "Start Camera" to activate webcam
- Position your face in front of the camera
- Attendance will be marked automatically
- First scan = Entry time
- Second scan = Exit time

### 4. View Reports
- Go to "Reports" page
- Filter by date, student, or class
- Export to CSV or Excel

## Project Structure

```
.
├── app.py                 # Main Flask application
├── config.py              # Configuration settings
├── database.py            # Database connection and schema
├── requirements.txt       # Python dependencies
├── static/
│   ├── css/
│   │   └── style.css      # Styles
│   ├── js/
│   │   └── main.js        # JavaScript
│   └── face_images/       # Stored face images
└── templates/
    ├── base.html          # Base template
    ├── login.html         # Login page
    ├── dashboard.html     # Dashboard
    ├── students.html      # Student list
    ├── register_student.html  # Student registration
    ├── edit_student.html  # Edit student
    ├── attendance.html    # Attendance marking
    └── reports.html       # Reports page
```

## Configuration

Edit `config.py` to customize:

- `TOLERANCE` - Face matching strictness (lower = more strict)
- `LATE_THRESHOLD_HOUR` - Late entry threshold hour (default: 9)
- `EARLY_EXIT_HOUR` - Early exit threshold hour (default: 17)
- `MIN_FACE_IMAGES` - Minimum images for enrollment (default: 1)

## License

This project is for educational purposes.
