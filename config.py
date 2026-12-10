import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

# Flask Configuration
SECRET_KEY = 'face-attendance-system-secret-key-2024'
DEBUG = True

# Database Configuration
DATABASE = os.path.join(BASE_DIR, 'attendance.db')

# Face Recognition Configuration
TOLERANCE = 0.6  # Lower = more strict face matching
NUMBER_OF_TIMES_TO_UP_SAMPLE = 1

# Attendance Configuration
LATE_THRESHOLD_HOUR = 9  # 9:00 AM
LATE_THRESHOLD_MINUTE = 0
EARLY_EXIT_HOUR = 17  # 5:00 PM
EARLY_EXIT_MINUTE = 0

# Image Configuration
FACE_IMAGES_FOLDER = os.path.join(BASE_DIR, 'static', 'face_images')
MIN_FACE_IMAGES = 1  # Minimum images to capture for enrollment
MAX_FACE_IMAGES = 10  # Maximum images captured during enrollment

# Session Configuration
SESSION_LIFETIME = 3600  # 1 hour in seconds

# Geo-Location Configuration (Campus Location)
CAMPUS_LATITUDE = 0.0  # Replace with actual campus latitude
CAMPUS_LONGITUDE = 0.0  # Replace with actual campus longitude
CAMPUS_RADIUS_KM = 0.5  # Allow attendance within 500m radius

# Email Configuration
SMTP_SERVER = 'smtp.gmail.com'
SMTP_PORT = 587
SMTP_USERNAME = ''  # Your email
SMTP_PASSWORD = ''  # Your app password
EMAIL_FROM = 'noreply@attendance.com'
ADMIN_EMAIL = 'admin@example.com'

# Notification Sounds
ENABLE_SOUND_ALERTS = True

# Backup Configuration
BACKUP_FOLDER = 'backups'
AUTO_BACKUP_ENABLED = False
AUTO_BACKUP_DAYS = 7  # Backup every X days
