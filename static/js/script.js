// ---------------- Profile Dropdown ----------------
document.addEventListener("DOMContentLoaded", () => {
    const profilePicBtn = document.getElementById("profile-pic-btn");
    const profileMenu = document.getElementById("profile-menu");

    // Function to toggle the dropdown's visibility
    function toggleDropdown() {
        if (profileMenu) {
            profileMenu.classList.toggle("show");
        }
    }

    // Add click listener to the profile picture to toggle the dropdown
    if (profilePicBtn) {
        profilePicBtn.addEventListener("click", function(event) {
            event.stopPropagation(); // Prevent the window click event from firing immediately
            toggleDropdown();
        });
    }

    // Close the dropdown if the user clicks outside of it
    window.onclick = function(event) {
        if (profileMenu && !event.target.matches('.profile-pic') && !profileMenu.contains(event.target)) {
            if (profileMenu.classList.contains('show')) {
                profileMenu.classList.remove('show');
            }
        }
    }
    
    // Initialize chatbot
    initializeChatbot();
    
    // Initialize trip planner if on trip planner page
    if (document.getElementById('tripForm')) {
        initializeTripPlanner();
    }
});

// ---------------- Enhanced Chatbot ----------------
let userLat = null;
let userLng = null;
let hasLocation = false;

function initializeChatbot() {
    // Get user location for chatbot
    if (navigator.geolocation) {
        navigator.geolocation.getCurrentPosition(
            (pos) => {
                userLat = pos.coords.latitude;
                userLng = pos.coords.longitude;
                hasLocation = true;
                console.log("📍 Location available for chatbot:", userLat, userLng);
            },
            (err) => {
                console.warn("⚠️ Geolocation not available for chatbot");
                hasLocation = false;
            }
        );
    }

    // Chatbot elements
    const chatbotBtn = document.getElementById("chatbot-btn");
    const chatbotPopup = document.getElementById("chatbot-popup");
    const closeBtn = document.getElementById("close-btn");
    const sendBtn = document.getElementById("send-btn");
    const userMessageInput = document.getElementById("user-message");

    if (chatbotBtn && chatbotPopup) {
        chatbotBtn.onclick = function () {
            chatbotPopup.style.display = "flex";
            userMessageInput.focus();
            
            // Add welcome message if chat is empty
            const chatBody = document.getElementById("chat-body");
            if (chatBody.innerHTML.trim() === "") {
                chatBody.innerHTML = `
                    <div class="bot-message">
                        <b>Travel Guide Bot:</b> Hello! 👋 I'm your travel assistant. 
                        Ask me about nearby places, restaurants, attractions, or get directions! 
                        Try: "What's near me?" or "Find good restaurants in Mangalore"
                    </div>
                `;
            }
        };
    }

    if (closeBtn && chatbotPopup) {
        closeBtn.onclick = function () {
            chatbotPopup.style.display = "none";
        };
    }

    if (sendBtn) {
        sendBtn.onclick = sendMessage;
    }

    if (userMessageInput) {
        userMessageInput.addEventListener("keypress", function (e) {
            if (e.key === "Enter") {
                sendMessage();
            }
        });
    }
}

async function sendMessage() {
    const input = document.getElementById("user-message");
    const message = input.value.trim();
    if (!message) return;

    const chatBody = document.getElementById("chat-body");
    
    // Add user message
    const userMessageDiv = document.createElement("div");
    userMessageDiv.className = "user-message";
    userMessageDiv.innerHTML = `<b>You:</b> ${message}`;
    chatBody.appendChild(userMessageDiv);
    
    input.value = "";
    chatBody.scrollTop = chatBody.scrollHeight;

    // Show typing indicator
    const typingDiv = document.createElement("div");
    typingDiv.className = "typing-indicator";
    typingDiv.innerHTML = "<b>Bot:</b> Typing...";
    chatBody.appendChild(typingDiv);
    chatBody.scrollTop = chatBody.scrollHeight;

    try {
        const response = await fetch("/chatbot", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                message: message,
                lat: hasLocation ? userLat : null,
                lng: hasLocation ? userLng : null
            })
        });

        // Remove typing indicator
        chatBody.removeChild(typingDiv);

        if (!response.ok) {
            throw new Error(`HTTP error! status: ${response.status}`);
        }

        const data = await response.json();
        
        // Add bot response
        const botMessageDiv = document.createElement("div");
        botMessageDiv.className = "bot-message";
        
        if (data.error) {
            botMessageDiv.innerHTML = `<b>Bot:</b> ${data.error}`;
        } else {
            // Format the response with line breaks
            const formattedReply = data.reply.replace(/\n/g, '<br>');
            botMessageDiv.innerHTML = `<b>Bot:</b> ${formattedReply}`;
        }
        
        chatBody.appendChild(botMessageDiv);
        chatBody.scrollTop = chatBody.scrollHeight;

    } catch (error) {
        console.error("Chatbot error:", error);
        // Remove typing indicator
        if (chatBody.contains(typingDiv)) {
            chatBody.removeChild(typingDiv);
        }
        
        const errorDiv = document.createElement("div");
        errorDiv.className = "bot-message error";
        errorDiv.innerHTML = `<b>Bot:</b> Sorry, I'm having trouble connecting. Please try again! 🤔`;
        chatBody.appendChild(errorDiv);
        chatBody.scrollTop = chatBody.scrollHeight;
    }
}

// ---------------- Trip Planner Functionality ----------------
let currentItinerary = null;
let currentTripId = null;
let customPreferences = [];

function initializeTripPlanner() {
    // Initialize custom preferences functionality
    const tripForm = document.getElementById('tripForm');
    if (tripForm) {
        tripForm.addEventListener('submit', handleTripFormSubmit);
    }
    
    // Initialize budget validation
    const budgetInput = document.getElementById('budget');
    if (budgetInput) {
        budgetInput.addEventListener('input', validateBudget);
    }
}

function addCustomPreference() {
    const input = document.getElementById('customPreference');
    const preference = input.value.trim().toLowerCase();
    
    if (preference && !customPreferences.includes(preference)) {
        customPreferences.push(preference);
        updateCustomTags();
        input.value = '';
    }
}

function removeCustomPreference(preference) {
    customPreferences = customPreferences.filter(p => p !== preference);
    updateCustomTags();
}

function updateCustomTags() {
    const container = document.getElementById('customTags');
    container.innerHTML = '';
    
    customPreferences.forEach(pref => {
        const tag = document.createElement('div');
        tag.className = 'tag';
        tag.innerHTML = `
            ${pref}
            <span class="tag-remove" onclick="removeCustomPreference('${pref}')">×</span>
        `;
        container.appendChild(tag);
    });
}

function validateBudget() {
    const budgetInput = document.getElementById('budget');
    const budget = parseInt(budgetInput.value);
    
    if (budget < 500) {
        budgetInput.setCustomValidity('Minimum budget is ₹500');
    } else {
        budgetInput.setCustomValidity('');
    }
}

async function handleTripFormSubmit(e) {
    e.preventDefault();

    const budget = document.getElementById('budget').value;
    const days = document.getElementById('days').value;
    const checkboxPreferences = Array.from(document.querySelectorAll('input[name="preferences"]:checked'))
        .map(cb => cb.value);

    // Combine checkbox preferences and custom preferences
    const allPreferences = [...checkboxPreferences, ...customPreferences];

    if (!budget || !days) {
        alert('Please fill in all required fields');
        return;
    }

    if (budget < 500) {
        alert('Minimum budget is ₹500');
        return;
    }

    if (allPreferences.length === 0) {
        alert('Please select at least one preference');
        return;
    }

    // Show loading state
    const itinerarySection = document.getElementById('itinerarySection');
    const submitBtn = e.target.querySelector('button[type="submit"]');
    const originalBtnText = submitBtn.innerHTML;
    
    itinerarySection.classList.add('active');
    submitBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Generating Your Trip Plan...';
    submitBtn.disabled = true;
    
    document.getElementById('itineraryContent').innerHTML = `
        <div class="loading">
            <div class="spinner"></div>
            <p>Creating your personalized trip plan...</p>
            <p>This may take a few moments as we find the best places for you.</p>
        </div>
    `;

    try {
        const response = await fetch('/generate_itinerary', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                budget: parseInt(budget),
                days: parseInt(days),
                preferences: allPreferences,
                lat: userLat || 12.9141,
                lng: userLng || 74.8560
            })
        });

        const data = await response.json();

        if (data.success) {
            currentItinerary = data.itinerary;
            currentTripId = data.trip_id;
            displayItinerary(data.itinerary);
            
            // Scroll to itinerary section
            itinerarySection.scrollIntoView({ behavior: 'smooth' });
        } else {
            document.getElementById('itineraryContent').innerHTML = `
                <div class="error-message">
                    <i class="fas fa-exclamation-triangle"></i>
                    <h4>Error Generating Itinerary</h4>
                    <p>${data.error || 'Failed to generate itinerary. Please try again.'}</p>
                </div>
            `;
        }
    } catch (error) {
        console.error('Error:', error);
        document.getElementById('itineraryContent').innerHTML = `
            <div class="error-message">
                <i class="fas fa-exclamation-triangle"></i>
                <h4>Connection Error</h4>
                <p>Failed to generate itinerary. Please check your connection and try again.</p>
            </div>
        `;
    } finally {
        // Restore button state
        submitBtn.innerHTML = originalBtnText;
        submitBtn.disabled = false;
    }
}

function displayItinerary(itinerary) {
    const content = document.getElementById('itineraryContent');
    const detailedDiv = document.getElementById('detailedItinerary');

    // Summary section
    let html = `
        <div class="success-message">
            <i class="fas fa-check-circle"></i> 
            <h4>Your ${itinerary.days}-Day Mangalore Trip Plan is Ready!</h4>
            <p>We've created a personalized itinerary based on your preferences and budget.</p>
        </div>
        <div class="budget-breakdown">
            <h4><i class="fas fa-wallet"></i> Budget Breakdown</h4>
            <div class="budget-item">
                <label>Total Budget:</label>
                <value>₹${itinerary.budget.toLocaleString()}</value>
            </div>
            <div class="budget-item">
                <label>Hotel (${Math.round((itinerary.budget_breakdown.hotel / itinerary.budget) * 100)}%):</label>
                <value>₹${Math.round(itinerary.budget_breakdown.hotel).toLocaleString()}</value>
            </div>
            <div class="budget-item">
                <label>Meals (${Math.round((itinerary.budget_breakdown.meals / itinerary.budget) * 100)}%):</label>
                <value>₹${Math.round(itinerary.budget_breakdown.meals).toLocaleString()}</value>
            </div>
            <div class="budget-item">
                <label>Activities (${Math.round((itinerary.budget_breakdown.activities / itinerary.budget) * 100)}%):</label>
                <value>₹${Math.round(itinerary.budget_breakdown.activities).toLocaleString()}</value>
            </div>
        </div>
    `;

    // Hotel section
    if (itinerary.hotel) {
        html += `
            <div class="hotel-section">
                <h3><i class="fas fa-hotel"></i> Your Recommended Hotel</h3>
                <div class="hotel-info">
                    <div class="hotel-info-item">
                        <strong>Name:</strong>
                        ${itinerary.hotel.name}
                    </div>
                    <div class="hotel-info-item">
                        <strong>Rating:</strong>
                        ⭐ ${itinerary.hotel.rating || 'N/A'}
                    </div>
                    <div class="hotel-info-item">
                        <strong>Address:</strong>
                        ${itinerary.hotel.address}
                    </div>
                    <div class="hotel-info-item">
                        <strong>Price/Night:</strong>
                        ₹${Math.round(itinerary.hotel.estimated_price_per_night || itinerary.hotel.estimated_price).toLocaleString()}
                    </div>
                    ${itinerary.hotel.phone && itinerary.hotel.phone !== 'N/A' ? `
                    <div class="hotel-info-item">
                        <strong>Phone:</strong>
                        ${itinerary.hotel.phone}
                    </div>
                    ` : ''}
                    ${itinerary.hotel.website ? `
                    <div class="hotel-info-item">
                        <strong>Website:</strong>
                        <a href="${itinerary.hotel.website}" target="_blank">Visit Website</a>
                    </div>
                    ` : ''}
                </div>
            </div>
        `;
    }

    content.innerHTML = html;

    // Detailed daily plans
    let detailedHtml = '<h2 style="color: white; text-align: center; margin: 30px 0;">📋 Day-by-Day Itinerary</h2>';

    itinerary.daily_plans.forEach((dayPlan, index) => {
        detailedHtml += `
        <div class="day-plan">
            <div class="day-header">
                <h3>Day ${dayPlan.day} - ${dayPlan.date}</h3>
                <div class="day-cost">₹${Math.round(dayPlan.total_cost).toLocaleString()}</div>
            </div>
            <div style="padding: 15px;">
        `;

        // Activities
        if (dayPlan.activities && dayPlan.activities.length > 0) {
            detailedHtml += '<h4 style="margin-top: 0; color: #4facfe; border-bottom: 2px solid #4facfe; padding-bottom: 8px;">🎯 Activities</h4>';
            dayPlan.activities.forEach(activity => {
                detailedHtml += `
                    <div class="activity-time">
                        <div class="time-badge">${activity.time}</div>
                        <div class="activity-details">
                            <h4>${activity.place}</h4>
                            <p><strong>Type:</strong> ${activity.type}</p>
                            <p><strong>Duration:</strong> ${activity.duration}</p>
                            <p><strong>Best Time:</strong> ${activity.best_time}</p>
                            <p><strong>Rating:</strong> ⭐ ${activity.rating || 'N/A'}</p>
                            <p><strong>Address:</strong> ${activity.address}</p>
                            ${activity.phone ? `<p><strong>Phone:</strong> ${activity.phone}</p>` : ''}
                            ${activity.website ? `<p><strong>Website:</strong> <a href="${activity.website}" target="_blank">Visit</a></p>` : ''}
                        </div>
                    </div>
                `;
            });
        }

        // Meals
        if (dayPlan.meals) {
            detailedHtml += '<h4 style="margin-top: 20px; color: #f57c00; border-bottom: 2px solid #f57c00; padding-bottom: 8px;">🍽️ Meals</h4>';
            
            if (dayPlan.meals.breakfast) {
                detailedHtml += `
                    <div class="meal-section">
                        <h5><i class="fas fa-sun"></i> Breakfast (${dayPlan.meals.breakfast.time})</h5>
                        <p><strong>${dayPlan.meals.breakfast.place.name}</strong></p>
                        <p><strong>Address:</strong> ${dayPlan.meals.breakfast.place.address || 'N/A'}</p>
                        <p><strong>Cost:</strong> ₹${dayPlan.meals.breakfast.cost}</p>
                        ${dayPlan.meals.breakfast.place.phone ? `<p><strong>Phone:</strong> ${dayPlan.meals.breakfast.place.phone}</p>` : ''}
                    </div>
                `;
            }

            if (dayPlan.meals.lunch) {
                detailedHtml += `
                    <div class="meal-section">
                        <h5><i class="fas fa-utensils"></i> Lunch (${dayPlan.meals.lunch.time})</h5>
                        <p><strong>${dayPlan.meals.lunch.place.name}</strong></p>
                        <p><strong>Address:</strong> ${dayPlan.meals.lunch.place.address || 'N/A'}</p>
                        <p><strong>Cost:</strong> ₹${dayPlan.meals.lunch.cost}</p>
                        ${dayPlan.meals.lunch.place.phone ? `<p><strong>Phone:</strong> ${dayPlan.meals.lunch.place.phone}</p>` : ''}
                    </div>
                `;
            }

            if (dayPlan.meals.dinner) {
                detailedHtml += `
                    <div class="meal-section">
                        <h5><i class="fas fa-moon"></i> Dinner (${dayPlan.meals.dinner.time})</h5>
                        <p><strong>${dayPlan.meals.dinner.place.name}</strong></p>
                        <p><strong>Address:</strong> ${dayPlan.meals.dinner.place.address || 'N/A'}</p>
                        <p><strong>Cost:</strong> ₹${dayPlan.meals.dinner.cost}</p>
                        ${dayPlan.meals.dinner.place.phone ? `<p><strong>Phone:</strong> ${dayPlan.meals.dinner.place.phone}</p>` : ''}
                    </div>
                `;
            }
        }

        detailedHtml += `
            </div>
        </div>
        `;
    });

    // Action buttons
    detailedHtml += `
        <div class="action-buttons">
            <button class="btn-download" onclick="downloadPDF()">
                <i class="fas fa-download"></i> Download as PDF
            </button>
            <button class="btn-save" onclick="saveToProfile()">
                <i class="fas fa-save"></i> Save to Profile
            </button>
            <button class="btn-secondary" onclick="resetPlanner()" style="background: #6c757d; color: white;">
                <i class="fas fa-redo"></i> Plan Another Trip
            </button>
        </div>
    `;

    detailedDiv.innerHTML = detailedHtml;
}

function downloadPDF() {
    if (!currentItinerary) {
        showNotification('No itinerary to download', 'error');
        return;
    }
    
    // Show loading state
    const downloadBtn = event.target;
    const originalText = downloadBtn.innerHTML;
    downloadBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Generating PDF...';
    downloadBtn.disabled = true;
    
    try {
        // If we have a trip ID, use it for download
        if (currentTripId) {
            // Create a hidden iframe for download
            const iframe = document.createElement('iframe');
            iframe.style.display = 'none';
            iframe.src = `/download_itinerary/${currentTripId}`;
            document.body.appendChild(iframe);
            
            // Remove iframe after download
            setTimeout(() => {
                if (iframe.parentNode) {
                    iframe.parentNode.removeChild(iframe);
                }
            }, 5000);
            
            showNotification('PDF download started!', 'success');
        } else {
            showNotification('Please save your trip first to download PDF', 'error');
        }
    } catch (error) {
        console.error('Download error:', error);
        showNotification('Error generating PDF. Please try again.', 'error');
    } finally {
        // Restore button state after a delay
        setTimeout(() => {
            downloadBtn.innerHTML = originalText;
            downloadBtn.disabled = false;
        }, 3000);
    }
}

function saveToProfile() {
    if (!currentItinerary) {
        alert('No itinerary to save');
        return;
    }
    
    const saveBtn = event.target;
    const originalText = saveBtn.innerHTML;
    saveBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Saving...';
    saveBtn.disabled = true;
    
    // The trip is already saved when generated, so just show success
    setTimeout(() => {
        saveBtn.innerHTML = originalText;
        saveBtn.disabled = false;
        
        // Show success message
        const successMsg = document.createElement('div');
        successMsg.className = 'success-message';
        successMsg.style.marginTop = '15px';
        successMsg.innerHTML = `
            <i class="fas fa-check-circle"></i>
            Trip saved to your profile! You can now download the PDF or view it in your saved trips.
        `;
        
        const actionButtons = document.querySelector('.action-buttons');
        if (actionButtons && !actionButtons.nextElementSibling?.classList?.contains('success-message')) {
            actionButtons.parentNode.insertBefore(successMsg, actionButtons.nextSibling);
        }
        
        // Auto-hide success message after 5 seconds
        setTimeout(() => {
            if (successMsg.parentNode) {
                successMsg.parentNode.removeChild(successMsg);
            }
        }, 5000);
        
    }, 1000);
}

function resetPlanner() {
    // Reset form
    document.getElementById('tripForm').reset();
    customPreferences = [];
    updateCustomTags();
    
    // Hide itinerary section
    document.getElementById('itinerarySection').classList.remove('active');
    document.getElementById('detailedItinerary').innerHTML = '';
    
    // Scroll to top
    window.scrollTo({ top: 0, behavior: 'smooth' });
}

// ---------------- Places Functionality (if needed on this page) ----------------
async function fetchPlaces() {
    const type = document.getElementById("place-type").value;
    const travelMode = document.getElementById("travel-mode").value;
    const customLocation = document.getElementById("custom-location").value.trim();

    let locationPayload = {};
    if (customLocation) {
        locationPayload = { custom_location: customLocation };
    } else if (hasLocation) {
        locationPayload = { lat: userLat, lng: userLng };
    } else {
        locationPayload = {};
    }

    try {
        const response = await fetch("/places", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                ...locationPayload,
                type: type,
                travel_mode: travelMode
            }),
        });

        const data = await response.json();

        // Display results
        const resultsDiv = document.getElementById("places-results");
        resultsDiv.innerHTML = "";
        if (data.places && data.places.length > 0) {
            data.places.forEach((p) => {
                resultsDiv.innerHTML += `
                    <div class="place-card">
                        <h3>${p.name}</h3>
                        <p>⭐ ${p.rating || "N/A"}</p>
                        <p>📍 Distance: ${p.distance || "N/A"}, ${p.duration || "N/A"}</p>
                    </div>
                `;
            });
        } else {
            resultsDiv.innerHTML = "<p>No places found.</p>";
        }
    } catch (err) {
        console.error("Error fetching places:", err);
        alert("Failed to fetch places.");
    }
}

// ---------------- Utility Functions ----------------
function formatCurrency(amount) {
    return '₹' + amount.toLocaleString('en-IN');
}

function showNotification(message, type = 'success') {
    const notification = document.createElement('div');
    notification.className = `notification ${type}`;
    notification.innerHTML = `
        <i class="fas fa-${type === 'success' ? 'check' : 'exclamation'}-circle"></i>
        ${message}
    `;
    
    notification.style.cssText = `
        position: fixed;
        top: 20px;
        right: 20px;
        padding: 15px 20px;
        background: ${type === 'success' ? '#4caf50' : '#f44336'};
        color: white;
        border-radius: 5px;
        z-index: 10000;
        box-shadow: 0 4px 12px rgba(0,0,0,0.15);
        animation: slideIn 0.3s ease-out;
    `;
    
    document.body.appendChild(notification);
    
    setTimeout(() => {
        notification.style.animation = 'slideOut 0.3s ease-in';
        setTimeout(() => {
            if (notification.parentNode) {
                notification.parentNode.removeChild(notification);
            }
        }, 300);
    }, 3000);
}

// Add CSS for notifications
const notificationStyles = `
@keyframes slideIn {
    from { transform: translateX(100%); opacity: 0; }
    to { transform: translateX(0); opacity: 1; }
}
@keyframes slideOut {
    from { transform: translateX(0); opacity: 1; }
    to { transform: translateX(100%); opacity: 0; }
}
`;

// Inject styles
if (!document.getElementById('notification-styles')) {
    const styleSheet = document.createElement('style');
    styleSheet.id = 'notification-styles';
    styleSheet.textContent = notificationStyles;
    document.head.appendChild(styleSheet);
}