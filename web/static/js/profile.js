/**
 * Profile Entry Form JavaScript - EdgeCase Equalizer
 * Handles client profile creation/editing including guardian billing,
 * fee overrides, phone formatting, and form validation.
 */

/**
 * Display validation error modal with message
 * @param {string} message - HTML message to display
 */
function showValidationModal(message) {
    document.getElementById('validation-errors').innerHTML = message;
    document.getElementById('validation-modal').style.display = 'flex';
}

/**
 * Close the validation error modal
 */
function closeValidationModal() {
    document.getElementById('validation-modal').style.display = 'none';
}

/**
 * Format phone number for display (North American format)
 * @param {string} value - Raw phone input value
 * @returns {string} Formatted phone number or raw digits
 */
function formatPhoneNumber(value) {
    // An extension ("x12", "ext. 12") is kept apart from the number, as
    // " x12": this runs on every phone field when the Profile opens, and it
    // used to run a stored extension into the number's own digits.
    const m = value.match(PHONE_EXT);
    const ext = m ? ' x' + m[1].substring(0, 6) : '';
    const main = m ? value.slice(0, m.index) : value;
    // A leading + (an international number) stays
    const plus = main.trim().startsWith('+') ? '+' : '';
    const cleaned = main.replace(/\D/g, '').substring(0, PHONE_MAX_DIGITS);

    // Only format if exactly 10 digits (North American format)
    if (!plus && cleaned.length === 10) {
        return '(' + cleaned.substring(0, 3) + ') ' + cleaned.substring(3, 6) + '-' + cleaned.substring(6, 10) + ext;
    }

    // International or incomplete: the digits as they are
    return plus + cleaned + ext;
}

// The longest international number there is (E.164). Same limits as AirLock
// (core/airlock_import.py PHONE_MIN_DIGITS / PHONE_MAX_DIGITS).
const PHONE_MAX_DIGITS = 15;
const PHONE_EXT = /\s*(?:x|ext\.?)\s*(\d*)$/i;

/**
 * Validate phone number has 10-15 digits, not counting an extension
 * @param {string} phoneValue - Phone value to validate
 * @returns {boolean} True if valid or empty
 */
function validatePhone(phoneValue) {
    if (!phoneValue) return true; // Empty is okay
    const digitsOnly = phoneValue.replace(PHONE_EXT, '').replace(/\D/g, '');
    return digitsOnly.length >= 10 && digitsOnly.length <= PHONE_MAX_DIGITS;
}

// Add event listeners to all phone inputs (including guardian phones)
document.querySelectorAll('.phone-input').forEach(input => {
    if (input.value) {
        input.value = formatPhoneNumber(input.value);
    }
    
    input.addEventListener('input', function(e) {
        const cursorPos = this.selectionStart;
        const oldValue = this.value;
        const oldLength = oldValue.length;
        
        this.value = formatPhoneNumber(this.value);
        
        const newLength = this.value.length;
        if (newLength > oldLength) {
            this.setSelectionRange(cursorPos + (newLength - oldLength), cursorPos + (newLength - oldLength));
        } else {
            this.setSelectionRange(cursorPos, cursorPos);
        }
    });
});

// Fee Override toggle
const sessionFeeEnabled = document.getElementById('session_fee_enabled');
const feeOverrideFields = document.getElementById('fee-override-fields');

if (sessionFeeEnabled) {
    sessionFeeEnabled.addEventListener('change', function() {
        if (this.checked) {
            feeOverrideFields.style.display = 'block';
            // Auto-populate with type defaults if fields are empty
            const form = document.getElementById('profile-form');
            const baseInput = document.getElementById('session_base');
            const taxInput = document.getElementById('session_tax_rate');
            const totalInput = document.getElementById('session_total');
            
            if (!baseInput.value) {
                baseInput.value = form.dataset.typeBase;
            }
            if (!taxInput.value) {
                taxInput.value = form.dataset.typeTax;
            }
            if (!totalInput.value) {
                totalInput.value = form.dataset.typeTotal;
            }
            
        } else {
            feeOverrideFields.style.display = 'none';
            // Clear override fields when disabled
            document.getElementById('session_base').value = '';
            document.getElementById('session_tax_rate').value = '';
            document.getElementById('session_total').value = '';
        }
    });
}

// Three-way fee calculation (same logic as Client Type and Item)
const sessionBase = document.getElementById('session_base');
const sessionTax = document.getElementById('session_tax_rate');
const sessionTotal = document.getElementById('session_total');

let lastEditedFee = null;

/**
 * Calculate fee override using three-way calculation
 * Updates total from base+tax, or base from total-tax
 */
function calculateOverrideFee() {
    const result = calculateThreeWayFee(sessionBase, sessionTax, sessionTotal, lastEditedFee);
    if (result !== null) {
        updateGuardianFeeDisplay(result);
    }
}

/**
 * Update the guardian section's fee display and calculated amounts
 */
function updateGuardianFeeDisplay(total) {
    const feeDisplay = document.getElementById('guardian-fee-display');
    const amountsDisplay = document.getElementById('guardian-amounts-display');
    
    if (feeDisplay) {
        if (total && total > 0) {
            feeDisplay.textContent = window.CURRENCY_SYMBOL + total.toFixed(2);
        } else {
            feeDisplay.textContent = '(Not set - configure above)';
        }
    }
    
    updateGuardianAmountsDisplay();
}

/**
 * Calculate and display guardian payment amounts based on percentages
 * G1 gets exact percentage rounded to cents, G2 gets remainder (guarantees exact total)
 */
function updateGuardianAmountsDisplay() {
    const amountsDisplay = document.getElementById('guardian-amounts-display');
    if (!amountsDisplay) return;
    
    const sessionFee = parseFloat(document.getElementById('session_total').value) || 0;
    const guardian1Percent = parseInt(document.getElementById('guardian1_amount').value) || 0;
    const hasSecondGuardian = document.getElementById('has_guardian2') && document.getElementById('has_guardian2').checked;
    
    if (sessionFee <= 0) {
        amountsDisplay.innerHTML = '';
        return;
    }
    
    // G1 gets exact percentage, G2 gets remainder to ensure exact total
    const guardian1Amount = Math.round(sessionFee * guardian1Percent) / 100;
    
    let html = `<strong>Primary Guardian (${guardian1Percent}%):</strong> ${window.CURRENCY_SYMBOL}${guardian1Amount.toFixed(2)}`;
    
    if (hasSecondGuardian) {
        const guardian2Percent = parseInt(document.getElementById('guardian2_amount').value) || 0;
        const guardian2Amount = Math.round((sessionFee - guardian1Amount) * 100) / 100;
        html += `<br><strong>Second Guardian (${guardian2Percent}%):</strong> ${window.CURRENCY_SYMBOL}${guardian2Amount.toFixed(2)}`;
    }
    
    amountsDisplay.innerHTML = html;
}

if (sessionBase) {
    sessionBase.addEventListener('input', function() {
        lastEditedFee = 'base';
        calculateOverrideFee();
    });
    
    sessionBase.addEventListener('blur', function() {
        if (this.value) {
            this.value = parseFloat(this.value).toFixed(2);
        }
    });
}

if (sessionTax) {
    sessionTax.addEventListener('input', function() {
        lastEditedFee = 'tax';
        calculateOverrideFee();
    });
    
    sessionTax.addEventListener('blur', function() {
        if (this.value) {
            this.value = parseFloat(this.value).toFixed(2);
        }
    });
}

if (sessionTotal) {
    sessionTotal.addEventListener('input', function() {
        lastEditedFee = 'total';
        calculateOverrideFee();
    });
    
    sessionTotal.addEventListener('blur', function() {
        if (this.value) {
            this.value = parseFloat(this.value).toFixed(2);
        }
    });
}

// Wait list note toggle (the checkbox only exists for Inactive clients)
const onWaitlist = document.getElementById('on_waitlist');
if (onWaitlist) {
    onWaitlist.addEventListener('change', function() {
        document.getElementById('waitlist-fields').style.display =
            this.checked ? 'block' : 'none';
    });
}

// Guardian section toggle
const isMinor = document.getElementById('is_minor');
const guardianFields = document.getElementById('guardian-fields');

if (isMinor) {
    isMinor.addEventListener('change', function() {
        guardianFields.style.display = this.checked ? 'block' : 'none';
        
        // Disable all guardian inputs when hidden
        const guardian1Inputs = guardianFields.querySelectorAll('input, textarea');
        guardian1Inputs.forEach(input => {
            if (this.checked) {
                input.removeAttribute('disabled');
            } else {
                input.setAttribute('disabled', 'disabled');
            }
        });
    });
}

// Guardian 2 toggle
const hasGuardian2 = document.getElementById('has_guardian2');
const guardian2Fields = document.getElementById('guardian2-fields');

if (hasGuardian2) {
    hasGuardian2.addEventListener('change', function() {
        guardian2Fields.style.display = this.checked ? 'block' : 'none';
        
        // The "Pays (%)" field is only meaningful when there are two guardians.
        // Hide it (and the meaningless splittable percent) when G2 is off.
        const g1PercentField = document.getElementById('guardian1-percent-field');
        if (g1PercentField) {
            g1PercentField.style.display = this.checked ? 'block' : 'none';
        }
        
        // Disable all guardian 2 inputs when hidden
        const guardian2Inputs = guardian2Fields.querySelectorAll('input, textarea');
        guardian2Inputs.forEach(input => {
            if (this.checked) {
                input.removeAttribute('disabled');
            } else {
                input.setAttribute('disabled', 'disabled');
            }
        });
        
        if (!this.checked) {
            // Auto-set primary guardian to 100% when removing second guardian
            document.getElementById('guardian1_amount').value = '100';
        } else {
            // Adjust primary guardian when re-adding second guardian
            const g2Percent = parseInt(document.getElementById('guardian2_amount').value) || 0;
            if (g2Percent > 0) {
                document.getElementById('guardian1_amount').value = 100 - g2Percent;
            }
        }
        
        // Update the calculated amounts display
        updateGuardianAmountsDisplay();
    });
}

// Initialize disabled state on page load
document.addEventListener('DOMContentLoaded', function() {
    // Disable guardian fields if not a minor
    if (isMinor && !isMinor.checked) {
        const guardian1Inputs = guardianFields.querySelectorAll('input, textarea');
        guardian1Inputs.forEach(input => input.setAttribute('disabled', 'disabled'));
    }
    
    // Disable guardian 2 fields if not enabled
    if (hasGuardian2 && !hasGuardian2.checked) {
        const guardian2Inputs = guardian2Fields.querySelectorAll('input, textarea');
        guardian2Inputs.forEach(input => input.setAttribute('disabled', 'disabled'));
    }
    
    // Initialize guardian amounts display for existing profiles
    updateGuardianAmountsDisplay();
});

/**
 * Validate that guardian payment percentages add up to 100%
 * @returns {boolean} True if valid or not applicable
 */
function validateGuardianAmounts() {
    if (!isMinor || !isMinor.checked) {
        return true;
    }
    
    // One guardian pays everything. The percentage field is hidden then, and
    // blank on a new profile.
    if (!hasGuardian2 || !hasGuardian2.checked) {
        document.getElementById('guardian1_amount').value = '100';
        return true;
    }
    
    const guardian1Percent = parseInt(document.getElementById('guardian1_amount').value) || 0;
    const guardian2Percent = parseInt(document.getElementById('guardian2_amount').value) || 0;
    
    const total = guardian1Percent + guardian2Percent;
    
    // Must add up to exactly 100%
    return total === 100;
}

// Add formatting and amount display updates to guardian percentage inputs
const guardian1Amount = document.getElementById('guardian1_amount');
const guardian2Amount = document.getElementById('guardian2_amount');

if (guardian1Amount) {
    guardian1Amount.addEventListener('input', updateGuardianAmountsDisplay);
    guardian1Amount.addEventListener('blur', function() {
        if (this.value) {
            this.value = Math.round(parseFloat(this.value));
        }
        updateGuardianAmountsDisplay();
    });
}

if (guardian2Amount) {
    guardian2Amount.addEventListener('input', updateGuardianAmountsDisplay);
    guardian2Amount.addEventListener('blur', function() {
        if (this.value) {
            this.value = Math.round(parseFloat(this.value));
        }
        updateGuardianAmountsDisplay();
    });
}

// Form validation on submit
let validationPassed = false;

document.getElementById('profile-form').addEventListener('submit', function(e) {
    // If validation already passed, allow submission
    if (validationPassed) {
        validationPassed = false; // Reset for next time
        return true;
    }
    
    // Prevent default to validate first
    e.preventDefault();
    e.stopPropagation();
    
    const phoneInputs = [
        { element: document.getElementById('phone'), label: 'Cell' },
        { element: document.getElementById('home_phone'), label: 'Home Phone' },
        { element: document.getElementById('work_phone'), label: 'Work Phone' },
        { element: document.getElementById('emergency_contact_phone'), label: 'Emergency Contact Phone' },
        { element: document.getElementById('guardian1_phone'), label: 'Guardian 1 Phone' },
        { element: document.getElementById('guardian2_phone'), label: 'Guardian 2 Phone' }
    ];
    
    let errors = [];
    
    phoneInputs.forEach(input => {
        if (input.element && input.element.value && !validatePhone(input.element.value)) {
            errors.push('• ' + input.label + ' must be 10-15 digits');
            input.element.style.borderColor = '#e53e3e';
        } else if (input.element) {
            input.element.style.borderColor = '#e2e8f0';
        }
    });
    
    // Validate text number vs preferred contact method
    const textNumber = document.getElementById('text_number');
    const preferredContact = document.getElementById('preferred_contact');
    
    if (preferredContact.value === 'text' && (!textNumber.value || textNumber.value === 'none')) {
        errors.push('• Cannot select "Text Message" as preferred contact if Text Number is "None (no texting)"');
        preferredContact.style.borderColor = '#e53e3e';
        if (textNumber) textNumber.style.borderColor = '#e53e3e';
    } else {
        preferredContact.style.borderColor = '#e2e8f0';
        if (textNumber) textNumber.style.borderColor = '#e2e8f0';
    }
    
    // Validate guardian amounts if minor
    if (!validateGuardianAmounts()) {
        errors.push('• Guardian percentages must equal 100%');
    }
    
    if (errors.length > 0) {
        showValidationModal(errors.join('<br>'));
        return false;
    } else {
        // Validation passed, submit the form
        validationPassed = true;
        this.dispatchEvent(new Event('guard:release'));
        this.submit();
    }
});

// Date of birth dropdowns → hidden field
const dobYear = document.getElementById('dob_year');
const dobMonth = document.getElementById('dob_month');
const dobDay = document.getElementById('dob_day');
const dobHidden = document.getElementById('date_of_birth');

/**
 * Get the number of days in a given month/year
 * @param {number} year - Four digit year
 * @param {number} month - Month (1-12)
 * @returns {number} Number of days in that month
 */
function getDaysInMonth(year, month) {
    return new Date(year, month, 0).getDate();
}

/**
 * Get month name for user-friendly messages
 * @param {number} month - Month (1-12)
 * @returns {string} Month name
 */
function getMonthName(month) {
    const months = ['', 'January', 'February', 'March', 'April', 'May', 'June',
                    'July', 'August', 'September', 'October', 'November', 'December'];
    return months[month] || '';
}

/**
 * Update hidden date_of_birth field from dropdown selections
 * Also validates day against month/year
 */
function updateDOB() {
    const year = parseInt(dobYear.value);
    const month = parseInt(dobMonth.value);
    const day = parseInt(dobDay.value);
    
    // If all three are selected, validate
    if (year && month && day) {
        const maxDays = getDaysInMonth(year, month);
        if (day > maxDays) {
            // Invalid day for this month/year - reset day
            window.setChoicesValue('dob_day', '');
            dobHidden.value = '';
            
            // Show validation modal
            const errorsDiv = document.getElementById('validation-errors');
            errorsDiv.innerHTML = `<p>${getMonthName(month)} ${year} only has ${maxDays} days. Please select a valid day.</p>`;
            document.getElementById('validation-modal').style.display = 'flex';
            return;
        }
        dobHidden.value = `${dobYear.value}-${dobMonth.value}-${dobDay.value}`;
    } else {
        dobHidden.value = '';
    }
}

dobYear.addEventListener('change', updateDOB);
dobMonth.addEventListener('change', updateDOB);
dobDay.addEventListener('change', updateDOB);

// Auto-expanding textarea for Additional Information
const additionalInfoTextarea = document.getElementById('additional_info');
const maxHeight = 600; // About 30-35 lines

/**
 * Auto-resize textarea to fit content up to maxHeight
 * (delegates to shared_utils.js)
 */
function autoResize() {
    autoResizeTextarea(additionalInfoTextarea, maxHeight);
}

// Run on page load (for edit mode with existing content)
autoResize();

// Run on input
additionalInfoTextarea.addEventListener('input', autoResize);

/**
 * Toggle dropdown menu visibility
 * @param {string} dropdownId - ID of dropdown element to toggle
 */
function toggleDropdown(dropdownId) {
    const dropdown = document.getElementById(dropdownId);
    
    // Toggle this dropdown (check for both 'none' and empty string)
    if (dropdown.style.display === 'none' || dropdown.style.display === '') {
        dropdown.style.display = 'block';
    } else {
        dropdown.style.display = 'none';
    }
}

// Add click handler to type badge
const typeBadge = document.getElementById('profile-type-badge');
if (typeBadge) {
    typeBadge.addEventListener('click', function(e) {
        e.stopPropagation();
        toggleDropdown('type-dropdown');
    });
}

// Close dropdown when clicking outside
document.addEventListener('click', function(e) {
    if (!e.target.closest('.type-badge') && !e.target.closest('[id$="-dropdown"]')) {
        const dropdown = document.getElementById('type-dropdown');
        if (dropdown) dropdown.style.display = 'none';
    }
});
