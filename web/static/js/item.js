/**
 * Item Entry Form JavaScript - EdgeCase Equalizer
 * Handles billable item creation/editing with three-way fee calculation.
 * File upload functions are in file-upload.js
 */

/**
 * Three-way fee calculation for item fees
 * @param {string} changedField - Which field was changed: 'base', 'tax', or 'total'
 */
function calculateItemFee(changedField) {
    calculateThreeWayFee(
        document.getElementById('base_price'),
        document.getElementById('tax_rate'),
        document.getElementById('fee'),
        changedField
    );
}

/**
 * Format input value to 2 decimal places
 * @param {HTMLInputElement} input - Input element to format
 */
function formatToTwoDecimals(input) {
    const value = parseFloat(input.value);
    if (!isNaN(value)) {
        input.value = value.toFixed(2);
    }
}

// Auto-expanding textarea
const contentTextarea = document.getElementById('content');
const maxHeight = 600;

/**
 * Auto-resize textarea to fit content up to maxHeight
 * (delegates to shared_utils.js)
 */
function autoResize() {
    autoResizeTextarea(contentTextarea, maxHeight);
}

// Run on page load (for edit mode with existing content)
autoResize();

// Run on input
if (contentTextarea) {
    contentTextarea.addEventListener('input', autoResize);
}

// ============================================================
// DATE/TIME PICKERS
// ============================================================

/**
 * Initialize date and time pickers for item form
 */
async function initItemPickers() {
    // Get time format setting
    const timeFormat = await getTimeFormatSetting();
    
    // Get initial values from hidden inputs
    const dateInput = document.getElementById('item_date');
    const timeInput = document.getElementById('item_time');
    
    // Initialize date picker
    const datePicker = initDatePicker('item-date-picker', {
        initialDate: dateInput.value ? parseDateString(dateInput.value) : new Date(),
        onSelect: (date) => {
            const year = date.getFullYear();
            const month = String(date.getMonth() + 1).padStart(2, '0');
            const day = String(date.getDate()).padStart(2, '0');
            dateInput.value = `${year}-${month}-${day}`;
        }
    });
    
    // Initialize time picker
    const timePicker = initTimePicker('item-time-picker', {
        minuteStep: 1,
        format: timeFormat,
        initialTime: timeInput.value || null,
        onSelect: (timeStr) => {
            timeInput.value = timeStr;
        }
    });
    
    // If no initial time and not in edit mode, populate with current time
    if (!timeInput.value) {
        timeInput.value = timePicker.formatTime();
    }
}

// Initialize pickers when DOM is ready
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initItemPickers);
} else {
    initItemPickers();
}


// ============================================================
// GUARDIAN SPLIT HANDLING
// ============================================================

// These will be set once DOM is ready
let hasTwoGuardians = false;
let isBilled = false;
let isEditMode = false;
let guardian1Percent = 50;
let guardian2Percent = 50;

/**
 * Initialize guardian data from DOM attributes
 */
function initGuardianData() {
    const itemData = document.getElementById('item-data');
    if (itemData) {
        hasTwoGuardians = itemData.dataset.hasTwoGuardians === 'true';
        isBilled = itemData.dataset.isBilled === 'true';
        isEditMode = itemData.dataset.isEdit === 'true';
        // 0 is a real share, so no "|| 50" here
        const share = parseFloat(itemData.dataset.guardian1Percent);
        guardian1Percent = isNaN(share) ? 50 : share;
        guardian2Percent = 100 - guardian1Percent;
    }
}

/**
 * Sync guardian amounts - when one changes, adjust the other to match total
 * @param {string} source - Which field was edited: 'g1' or 'g2'
 */
function syncGuardianAmounts(source) {
    if (!hasTwoGuardians || isBilled) return;
    
    const g1Input = document.getElementById('guardian1_amount');
    const g2Input = document.getElementById('guardian2_amount');
    const totalInput = document.getElementById('fee');
    
    if (!g1Input || !g2Input || !totalInput) return;
    
    const total = parseFloat(totalInput.value) || 0;
    const g1 = parseFloat(g1Input.value) || 0;
    const g2 = parseFloat(g2Input.value) || 0;
    
    if (source === 'g1') {
        // G1 was edited, adjust G2 to make up remainder
        const newG2 = total - g1;
        g2Input.value = newG2.toFixed(2);
    } else if (source === 'g2') {
        // G2 was edited, adjust G1 to make up remainder
        const newG1 = total - g2;
        g1Input.value = newG1.toFixed(2);
    }
}

/**
 * Auto-populate guardian split based on profile percentages when fee changes
 */
function autoPopulateGuardianSplit() {
    if (!hasTwoGuardians || isBilled) return;
    
    const g1Input = document.getElementById('guardian1_amount');
    const g2Input = document.getElementById('guardian2_amount');
    const totalInput = document.getElementById('fee');
    
    if (!g1Input || !g2Input || !totalInput) return;
    
    const total = parseFloat(totalInput.value) || 0;
    
    // Use profile percentages for split
    // Round g1 to 2 decimals, g2 gets remainder to ensure exact total
    const g1 = Math.round(total * guardian1Percent) / 100;
    const g2 = Math.round((total - g1) * 100) / 100;
    
    g1Input.value = g1.toFixed(2);
    g2Input.value = g2.toFixed(2);
}

// Hook into fee calculation to auto-populate guardian split
const originalCalculateItemFee = calculateItemFee;
calculateItemFee = function(changedField) {
    originalCalculateItemFee(changedField);
    // Only auto-populate on new items, not edits
    if (!isEditMode) {
        autoPopulateGuardianSplit();
    }
};

// Initialize on page load
document.addEventListener('DOMContentLoaded', function() {
    // Initialize guardian data from DOM first
    initGuardianData();
    
    // Auto-populate guardian split based on profile percentages for new items
    if (hasTwoGuardians && !isEditMode && !isBilled) {
        autoPopulateGuardianSplit();
    }
    
    // The guardians' shares must add up to the price. Repricing an item used
    // to leave the old split behind it, and bill more than the total.
    if (hasTwoGuardians && !isBilled) {
        const g1 = document.getElementById('guardian1_amount');
        const g2 = document.getElementById('guardian2_amount');
        g1.form.addEventListener('submit', function(e) {
            if (!g1.value && !g2.value) return;   // the profile's percentages apply
            const cents = (input) => Math.round((parseFloat(input.value) || 0) * 100);
            const fee = document.getElementById('fee');
            if (cents(g1) + cents(g2) !== cents(fee)) {
                e.preventDefault();
                showValidationModal('The guardians\' shares add up to '
                    + ((cents(g1) + cents(g2)) / 100).toFixed(2) + ', but the item is '
                    + (cents(fee) / 100).toFixed(2) + '. Please enter the split again.');
            }
        });
    }
    
    // Add form submission validation - fee must be non-zero (all items)
    if (!isEditMode && !isBilled) {
        const form = document.querySelector('form');
        if (form) {
            form.addEventListener('submit', function(e) {
                const totalInput = document.getElementById('fee');
                const total = parseFloat(totalInput.value) || 0;
                
                if (total === 0) {
                    e.preventDefault();
                    showValidationModal('Please enter a non-zero price.');
                    return;
                }
            });
        }
    }
});

/**
 * Show validation error modal
 * @param {string} message - Error message to display
 */
function showValidationModal(message) {
    document.getElementById('validation-message').textContent = message;
    document.getElementById('validation-modal').style.display = 'flex';
}

/**
 * Close validation modal
 */
function closeValidationModal() {
    document.getElementById('validation-modal').style.display = 'none';
}
