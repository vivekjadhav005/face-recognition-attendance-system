// ==================== MAIN JAVASCRIPT ====================

$(document).ready(function() {
    // Close flash messages
    $('.close-alert').on('click', function() {
        $(this).parent('.alert').fadeOut();
    });
    
    // Auto-hide flash messages after 5 seconds
    setTimeout(function() {
        $('.alert').fadeOut();
    }, 5000);
    
    // Sidebar active state
    $('.nav-menu li a').each(function() {
        const currentPage = window.location.pathname;
        const href = $(this).attr('href');
        
        if (currentPage === href) {
            $(this).parent('li').addClass('active');
        }
    });
});

// ==================== UTILITY FUNCTIONS ====================

/**
 * Format date to YYYY-MM-DD
 */
function formatDate(date) {
    const d = new Date(date);
    const year = d.getFullYear();
    const month = String(d.getMonth() + 1).padStart(2, '0');
    const day = String(d.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
}

/**
 * Format time to HH:MM:SS
 */
function formatTime(date) {
    const d = new Date(date);
    const hours = String(d.getHours()).padStart(2, '0');
    const minutes = String(d.getMinutes()).padStart(2, '0');
    const seconds = String(d.getSeconds()).padStart(2, '0');
    return `${hours}:${minutes}:${seconds}`;
}

/**
 * Format datetime to readable string
 */
function formatDateTime(dateString) {
    const date = new Date(dateString);
    return date.toLocaleString();
}

/**
 * Show notification
 */
function showNotification(message, type = 'info') {
    const notification = $(`<div class="alert alert-${type}">${message}</div>`);
    $('.flash-messages').append(notification);
    
    setTimeout(function() {
        notification.fadeOut();
    }, 5000);
}

/**
 * Validate email
 */
function isValidEmail(email) {
    const re = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
    return re.test(email);
}

/**
 * Validate phone number
 */
function isValidPhone(phone) {
    const re = /^[0-9]{10,15}$/;
    return re.test(phone.replace(/[^0-9]/g, ''));
}

// ==================== DATA TABLE FUNCTIONS ====================

/**
 * Sort table by column
 */
function sortTable(tableId, columnIndex, ascending = true) {
    const table = document.getElementById(tableId);
    const tbody = table.querySelector('tbody');
    const rows = Array.from(tbody.querySelectorAll('tr'));
    
    rows.sort(function(a, b) {
        const aText = a.cells[columnIndex].textContent.trim();
        const bText = b.cells[columnIndex].textContent.trim();
        
        if (ascending) {
            return aText.localeCompare(bText);
        } else {
            return bText.localeCompare(aText);
        }
    });
    
    rows.forEach(function(row) {
        tbody.appendChild(row);
    });
}

// ==================== AJAX HELPER ====================

/**
 * Make AJAX request
 */
function ajaxRequest(url, method = 'GET', data = null, successCallback = null, errorCallback = null) {
    $.ajax({
        url: url,
        type: method,
        data: data,
        success: function(response) {
            if (successCallback) {
                successCallback(response);
            }
        },
        error: function(xhr, status, error) {
            if (errorCallback) {
                errorCallback(xhr, status, error);
            } else {
                showNotification('An error occurred: ' + error, 'error');
            }
        }
    });
}

// ==================== EXPORT FUNCTIONS ====================

/**
 * Download file from URL
 */
function downloadFile(url) {
    const link = document.createElement('a');
    link.href = url;
    link.download = '';
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
}

/**
 * Print element
 */
function printElement(elementId) {
    const element = document.getElementById(elementId);
    const printWindow = window.open('', '', 'height=600,width=800');
    
    printWindow.document.write('<html><head><title>Print</title>');
    printWindow.document.write('<style>');
    printWindow.document.write('body { font-family: Arial, sans-serif; padding: 20px; }');
    printWindow.document.write('table { width: 100%; border-collapse: collapse; }');
    printWindow.document.write('th, td { border: 1px solid #ddd; padding: 8px; text-align: left; }');
    printWindow.document.write('th { background-color: #f2f2f2; }');
    printWindow.document.write('</style>');
    printWindow.document.write('</head><body>');
    printWindow.document.write(element.innerHTML);
    printWindow.document.write('</body></html>');
    
    printWindow.document.close();
    printWindow.print();
}

// ==================== LOCAL STORAGE ====================

/**
 * Save to local storage
 */
function saveToLocalStorage(key, value) {
    try {
        localStorage.setItem(key, JSON.stringify(value));
        return true;
    } catch (e) {
        console.error('Error saving to localStorage:', e);
        return false;
    }
}

/**
 * Get from local storage
 */
function getFromLocalStorage(key) {
    try {
        const value = localStorage.getItem(key);
        return value ? JSON.parse(value) : null;
    } catch (e) {
        console.error('Error getting from localStorage:', e);
        return null;
    }
}

/**
 * Remove from local storage
 */
function removeFromLocalStorage(key) {
    try {
        localStorage.removeItem(key);
        return true;
    } catch (e) {
        console.error('Error removing from localStorage:', e);
        return false;
    }
}

// ==================== SESSION MANAGEMENT ====================

/**
 * Check if user is logged in
 */
function isLoggedIn() {
    return getFromLocalStorage('admin_id') !== null;
}

/**
 * Get current user
 */
function getCurrentUser() {
    return getFromLocalStorage('user');
}

// ==================== FORM VALIDATION ====================

/**
 * Validate form fields
 */
function validateForm(formId) {
    const form = document.getElementById(formId);
    const inputs = form.querySelectorAll('input[required], select[required], textarea[required]');
    let isValid = true;
    
    inputs.forEach(function(input) {
        if (!input.value.trim()) {
            input.classList.add('error');
            isValid = false;
        } else {
            input.classList.remove('error');
        }
    });
    
    return isValid;
}

/**
 * Clear form
 */
function clearForm(formId) {
    const form = document.getElementById(formId);
    form.reset();
    
    const inputs = form.querySelectorAll('input, select, textarea');
    inputs.forEach(function(input) {
        input.classList.remove('error');
    });
}

// ==================== IMAGE HANDLING ====================

/**
 * Convert image to base64
 */
function imageToBase64(file, callback) {
    const reader = new FileReader();
    
    reader.onload = function(event) {
        callback(event.target.result);
    };
    
    reader.onerror = function(error) {
        console.error('Error reading file:', error);
        callback(null);
    };
    
    reader.readAsDataURL(file);
}

/**
 * Resize image
 */
function resizeImage(base64, maxWidth, maxHeight, callback) {
    const img = new Image();
    
    img.onload = function() {
        let width = img.width;
        let height = img.height;
        
        if (width > height) {
            if (width > maxWidth) {
                height *= maxWidth / width;
                width = maxWidth;
            }
        } else {
            if (height > maxHeight) {
                width *= maxHeight / height;
                height = maxHeight;
            }
        }
        
        const canvas = document.createElement('canvas');
        canvas.width = width;
        canvas.height = height;
        
        const ctx = canvas.getContext('2d');
        ctx.drawImage(img, 0, 0, width, height);
        
        callback(canvas.toDataURL('image/jpeg', 0.8));
    };
    
    img.src = base64;
}

// ==================== DATE & TIME HELPERS ====================

/**
 * Get today's date in YYYY-MM-DD format
 */
function getTodayDate() {
    return formatDate(new Date());
}

/**
 * Get first day of current month
 */
function getFirstDayOfMonth() {
    const date = new Date();
    return formatDate(new Date(date.getFullYear(), date.getMonth(), 1));
}

/**
 * Get last day of current month
 */
function getLastDayOfMonth() {
    const date = new Date();
    return formatDate(new Date(date.getFullYear(), date.getMonth() + 1, 0));
}

/**
 * Calculate time difference in minutes
 */
function getTimeDifference(time1, time2) {
    const date1 = new Date('1970-01-01 ' + time1);
    const date2 = new Date('1970-01-01 ' + time2);
    const diff = Math.abs(date2 - date1);
    return Math.floor(diff / 60000);
}

/**
 * Check if time is late
 */
function isLate(entryTime, thresholdHour = 9, thresholdMinute = 0) {
    const [hours, minutes] = entryTime.split(':').map(Number);
    return hours > thresholdHour || (hours === thresholdHour && minutes > thresholdMinute);
}

/**
 * Check if early exit
 */
function isEarlyExit(exitTime, thresholdHour = 17, thresholdMinute = 0) {
    const [hours, minutes] = exitTime.split(':').map(Number);
    return hours < thresholdHour || (hours === thresholdHour && minutes < thresholdMinute);
}

// ==================== KEYBOARD SHORTCUTS ====================

// Ctrl+F for search
$(document).on('keydown', function(e) {
    if (e.ctrlKey && e.key === 'f') {
        e.preventDefault();
        const searchBox = $('#searchStudent, #searchInput, .search-box input');
        if (searchBox.length) {
            searchBox.focus();
        }
    }
});

// Escape to close modals
$(document).on('keydown', function(e) {
    if (e.key === 'Escape') {
        $('.modal').fadeOut();
    }
});
