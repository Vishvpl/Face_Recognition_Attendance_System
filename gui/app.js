// Smart Attendance System - Modern SPA Application

import { onDeleteAttendanceClick } from './assets/danger.js';

class SmartAttendanceApp {
  constructor() {
    this.currentPage = "home";
    this.navigationHistory = ["home"];
    this.theme = "dark";
    this.cameraStream = null;
    this.capturedPhoto = null;
    this.lastMarkTime = 0; // Track last successful attendance mark for debounce UI
    // Removed: selectedStatus and selectedStudent - fully automatic now

    // Live data (fetched from backend)
    this.students = [];
    this.studentLookup = {};
    this.attendanceRows = [];
    
    // Training state
    this.trainingStream = null;
    this.capturedImages = [];
    this.trainingInProgress = false;
    
    // Camera management state
    this.activeCameraStreams = new Set();
    this.cameraCleanupTimeout = null;
    
    // Connection health
    this.connectionHealthy = true;
    this.retryCount = 0;
    this.maxRetries = 3;
    this.retryDelay = 1000;
    
    // Face ID-style auto registration
    this.autoRegistrationActive = false;
    this.autoRegistrationInterval = null;
    this.lastCaptureTime = 0;
    this.targetFrames = 40;
    this.captureIntervalMs = 200; // ~5fps for 3fps effective rate
    this.qualityThresholds = {
      sharpness: 0,  // Disabled - was causing issues
      brightnessMin: 40,  // Lowered to be more permissive
      brightnessMax: 220,  // Raised to be more permissive
      minFaceSize: 50  // Lowered to be more permissive
    };
    this.isAdmin = false;
    this.adminToken = null;

    this.init();
  }

  navigateBack() {
    if (this.navigationHistory.length > 1) {
      // Remove current page from history
      this.navigationHistory.pop();

      // Get previous page
      const previousPage =
        this.navigationHistory[this.navigationHistory.length - 1];

      // Navigate without adding to history
      this.navigateToPageWithoutHistory(previousPage);
    }
  }

  navigateToPageWithoutHistory(page) {
    // Hide all pages
    document.querySelectorAll(".page").forEach((p) => {
      p.classList.remove("active");
    });

    // Show target page
    const targetPage = document.getElementById(`${page}-page`);
    if (targetPage) {
      targetPage.classList.add("active");
    }

    // Update navigation state
    document.querySelectorAll(".nav-link").forEach((link) => {
      link.classList.remove("active");
    });

    // Update home button state
    const homeBtn = document.querySelector(".nav-home-btn");
    if (homeBtn) {
      if (page === "home") {
        homeBtn.classList.add("active");
      } else {
        homeBtn.classList.remove("active");
      }
    }

    // Update regular nav links
    const activeNavLink = document.querySelector(`[data-page="${page}"]`);
    if (activeNavLink && activeNavLink.classList.contains("nav-link")) {
      activeNavLink.classList.add("active");
    }

    this.currentPage = page;

    // Update back button state
    this.updateBackButton();

    // Page-specific initialization
    if (page === "check") {
      this.renderAttendanceTable();
      this.updateStats();
    }
  }

  updateBackButton() {
    const backBtn = document.getElementById("backBtn");
    if (backBtn) {
      // Disable back button if we're on home or if there's no history
      const canGoBack =
        this.navigationHistory.length > 1 && this.currentPage !== "home";
      backBtn.disabled = !canGoBack;

      if (canGoBack) {
        const previousPage =
          this.navigationHistory[this.navigationHistory.length - 2];
        const pageNames = {
          home: "Home",
          register: "Register",
          mark: "Mark",
          check: "Records",
        };

        const backText = pageNames[previousPage] || "Back";
        const span = backBtn.querySelector("span");
        if (span) {
          span.textContent = `Back`; // Keep it simple for consistent UI
        }
      }
    }
  }

  init() {
    this.setupTheme();
    this.setupEventListeners();
    this.setupCurrentTime();
    this.refreshData();
    this.updateBackButton();

    // Show loading animation briefly for better UX
    this.showLoading();
    setTimeout(() => {
      this.hideLoading();
    }, 1000);
    
    // Set up periodic connection health check
    setInterval(() => {
      if (!this.connectionHealthy) {
        this.attemptReconnection();
      }
    }, 5000);
    
    // Clean up cameras on page unload or visibility change
    window.addEventListener('beforeunload', () => {
      this.releaseAllCameraStreams();
    });
    
    document.addEventListener('visibilitychange', () => {
      if (document.hidden) {
        this.releaseAllCameraStreams();
      }
    });
  }
  
  async attemptReconnection() {
    try {
      await this.apiGet("/stats");
      if (!this.connectionHealthy) {
        this.connectionHealthy = true;
        this.showToast("Connection restored!", "success");
        await this.refreshData();
      }
    } catch (e) {
      // Still disconnected, will retry later
    }
  }
  
  // Unified camera stream management
  async releaseAllCameraStreams() {
    console.log("Releasing all camera streams...");
    
    // Clear any cleanup timeout
    if (this.cameraCleanupTimeout) {
      clearTimeout(this.cameraCleanupTimeout);
      this.cameraCleanupTimeout = null;
    }
    
    // Stop all active streams
    const streamsToStop = [
      this.cameraStream,
      this.trainingStream,
      ...Array.from(this.activeCameraStreams)
    ].filter(Boolean);
    
    for (const stream of streamsToStop) {
      try {
        stream.getTracks().forEach(track => {
          track.stop();
          console.log(`Stopped track: ${track.label}`);
        });
      } catch (e) {
        console.error("Error stopping stream:", e);
      }
    }
    
    // Reset all camera references
    this.cameraStream = null;
    this.trainingStream = null;
    this.activeCameraStreams.clear();
    
    // Reset all video elements and ensure they're properly cleaned
    const videoElements = [
      document.getElementById("cameraVideo"),
      document.getElementById("modalCamera"),
      document.getElementById("trainingVideo")
    ];
    
    for (const video of videoElements) {
      if (video) {
        // Pause the video first
        video.pause();
        // Clear the source
        video.srcObject = null;
        // Reset the video element
        video.load();
        // Remove any event listeners that might be keeping references
        video.onloadedmetadata = null;
        video.oncanplay = null;
      }
    }
    
    // Add a longer delay to ensure complete cleanup at OS level
    await new Promise(resolve => setTimeout(resolve, 300));
    console.log("All camera streams released.");
  }
  
  async ensureCameraReleased() {
    // Release all existing streams before starting new ones
    await this.releaseAllCameraStreams();
  }

  get apiBase() {
    return "/web";
  }

  async apiGet(path, retryAttempt = 0) {
    try {
      const res = await fetch(`${this.apiBase}${path}`, {
        credentials: "same-origin",
        signal: AbortSignal.timeout(10000), // 10 second timeout
      });
      if (!res.ok) throw new Error(`GET ${path} failed: ${res.status}`);
      this.connectionHealthy = true;
      this.retryCount = 0;
      return res.json();
    } catch (error) {
      if (retryAttempt < this.maxRetries) {
        console.log(`Retrying API call ${path}, attempt ${retryAttempt + 1}`);
        await new Promise(resolve => setTimeout(resolve, this.retryDelay * Math.pow(2, retryAttempt)));
        return this.apiGet(path, retryAttempt + 1);
      }
      this.connectionHealthy = false;
      console.error(`API GET failed after ${this.maxRetries} retries:`, error);
      throw error;
    }
  }

  async apiPost(path, body, retryAttempt = 0) {
    try {
      const res = await fetch(`${this.apiBase}${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(15000), // 15 second timeout for POST
      });
      if (!res.ok) {
        let msg = "Request failed";
        try {
          const j = await res.json();
          msg = j.detail || msg;
        } catch {}
        throw new Error(msg);
      }
      this.connectionHealthy = true;
      this.retryCount = 0;
      return res.json();
    } catch (error) {
      if (retryAttempt < this.maxRetries) {
        console.log(`Retrying API POST ${path}, attempt ${retryAttempt + 1}`);
        await new Promise(resolve => setTimeout(resolve, this.retryDelay * Math.pow(2, retryAttempt)));
        return this.apiPost(path, body, retryAttempt + 1);
      }
      this.connectionHealthy = false;
      console.error(`API POST failed after ${this.maxRetries} retries:`, error);
      throw error;
    }
  }

  async refreshData() {
    try {
      const [students, records, stats] = await Promise.all([
        this.apiGet("/students").catch(() => []),
        this.apiGet("/records").catch(() => ({ rows: [] })),
        this.apiGet("/stats").catch(() => ({ total_students: 0, attendance_rate: 0, present_today: 0 })),
      ]);
      this.students = (students || []).map((s) => ({
        id: s.roll_no,
        name: s.name,
      }));
      this.studentLookup = {};
      this.students.forEach((s) => {
        this.studentLookup[s.id] = s;
      });
      this.attendanceRows = records && records.rows ? records.rows : [];
      this.updateHomeStats(stats);
      // Removed: updateStudentDropdown() - no longer needed (automatic recognition)

      // Update hero stats on Home
      const elTotal = document.getElementById("heroTotalStudents");
      const elRate = document.getElementById("heroAttendanceRate");
      const elPresent = document.getElementById("heroPresentToday");
      if (elTotal) elTotal.textContent = String(stats?.total_students ?? 0);
      if (elRate) elRate.textContent = `${String(stats?.attendance_rate ?? 0)}%`;
      if (elPresent) elPresent.textContent = String(stats?.present_today ?? 0);
      this.renderAttendanceTable();
      this.updateStats();
    } catch (e) {
      console.error("Failed to refresh data:", e);
      if (!this.connectionHealthy) {
        this.showToast("Connection to server lost. Please check if backend is running.", "warning", 5000);
      }
    }
  }

  updateHomeStats(stats) {
    try {
      const totalEl = document.querySelector(
        ".hero-stats .stat-card:nth-child(1) .stat-number"
      );
      const rateEl = document.querySelector(
        ".hero-stats .stat-card:nth-child(2) .stat-number"
      );
      const presentEl = document.querySelector(
        ".hero-stats .stat-card:nth-child(3) .stat-number"
      );
      if (totalEl && typeof stats?.total_students === "number")
        totalEl.textContent = String(stats.total_students);
      if (rateEl && typeof stats?.attendance_rate === "number")
        rateEl.textContent = `${stats.attendance_rate}%`;
      if (presentEl && typeof stats?.present_today === "number")
        presentEl.textContent = String(stats.present_today);
    } catch {}
  }

  setupTheme() {
    document.body.setAttribute("data-theme", this.theme);
    const themeIcon = document.querySelector("#themeToggle i");
    if (themeIcon) {
      themeIcon.className =
        this.theme === "dark" ? "fas fa-moon" : "fas fa-sun";
    }
  }

  setupEventListeners() {
    // Navigation
    document.querySelectorAll("[data-page]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        const page = e.currentTarget.getAttribute("data-page");
        this.navigateToPage(page);
      });
    });

    // Back button
    const backBtn = document.getElementById("backBtn");
    if (backBtn) {
      backBtn.addEventListener("click", () => {
        this.navigateBack();
      });
    }

    // Theme toggle
    const themeToggle = document.getElementById("themeToggle");
    if (themeToggle) {
      themeToggle.addEventListener("click", () => {
        this.toggleTheme();
      });
    }

    // Register form
    const registerForm = document.getElementById("registerForm");
    if (registerForm) {
      registerForm.addEventListener("submit", (e) => {
        e.preventDefault();
        this.handleRegisterStudent();
      });
    }

    // Admin login
    const adminLoginForm = document.getElementById("adminLoginForm");
    if (adminLoginForm) {
      adminLoginForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        await this.handleAdminLogin();
      });
    }
    const adminLogoutBtn = document.getElementById("adminLogoutBtn");
    if (adminLogoutBtn) {
      adminLogoutBtn.addEventListener("click", () => this.handleAdminLogout());
    }

    // Photo capture for register
    const capturePhotoBtn = document.getElementById("capturePhotoBtn");
    if (capturePhotoBtn) {
      capturePhotoBtn.addEventListener("click", () => {
        this.openCameraModal("register");
      });
    }

    // Camera controls for attendance
    const startCameraBtn = document.getElementById("startCameraBtn");
    if (startCameraBtn) {
      startCameraBtn.addEventListener("click", () => {
        this.startCamera();
      });
    }

    const captureBtn = document.getElementById("captureBtn");
    if (captureBtn) {
      captureBtn.addEventListener("click", () => {
        this.capturePhoto();
      });
    }

    const retakeBtn = document.getElementById("retakeBtn");
    if (retakeBtn) {
      retakeBtn.addEventListener("click", () => {
        this.retakePhoto();
      });
    }

    // Status selection - REMOVED (automatic "Present")
    // document.querySelectorAll(".status-btn").forEach((btn) => {
    //   btn.addEventListener("click", (e) => {
    //     this.selectStatus(e.currentTarget.getAttribute("data-status"));
    //   });
    // });

    // Mark attendance
    const markAttendanceBtn = document.getElementById("markAttendanceBtn");
    if (markAttendanceBtn) {
      markAttendanceBtn.addEventListener("click", () => {
        this.markAttendance();
      });
    }

    // Student selection - REMOVED (automatic recognition)
    // const attendanceStudent = document.getElementById("attendanceStudent");
    // if (attendanceStudent) {
    //   attendanceStudent.addEventListener("change", (e) => {
    //     this.selectedStudent = e.target.value;
    //     this.validateMarkAttendance();
    //   });
    // }

    // Training controls
    const startTrainingBtn = document.getElementById("startTrainingBtn");
    if (startTrainingBtn) {
      startTrainingBtn.addEventListener("click", () => {
        this.startFaceRegistration(); // Use new Face ID-style registration
      });
    }

    const manualCaptureBtn = document.getElementById("manualCaptureBtn");
    if (manualCaptureBtn) {
      manualCaptureBtn.addEventListener("click", () => {
        this.manualCapture();
      });
    }

    const stopTrainingBtn = document.getElementById("stopTrainingBtn");
    if (stopTrainingBtn) {
      stopTrainingBtn.addEventListener("click", () => {
        this.stopFaceRegistration(); // Use new stop method
      });
    }

    // Admin danger zone buttons
    const resetDatabaseBtn = document.getElementById("resetDatabaseBtn");
    if (resetDatabaseBtn) {
      resetDatabaseBtn.addEventListener("click", () => {
        this.resetDatabase();
      });
    }

    const deleteFacesBtn = document.getElementById("deleteFacesBtn");
    if (deleteFacesBtn) {
      deleteFacesBtn.addEventListener("click", () => {
        this.deleteAllFaces();
      });
    }

    const deleteAttendanceBtn = document.getElementById("deleteAttendanceBtn");
    if (deleteAttendanceBtn) {
      deleteAttendanceBtn.addEventListener("click", () => {
        this.deleteAttendanceRecords();
      });
    }

    // Search and filters
    const searchInput = document.getElementById("searchInput");
    if (searchInput) {
      searchInput.addEventListener("input", (e) => {
        this.filterAttendanceTable(e.target.value);
      });
    }

    const classFilter = document.getElementById("classFilter");
    if (classFilter) {
      classFilter.addEventListener("change", () => {
        this.filterAttendanceTable();
      });
    }

    const statusFilter = document.getElementById("statusFilter");
    if (statusFilter) {
      statusFilter.addEventListener("change", () => {
        this.filterAttendanceTable();
      });
    }

    // Export functionality
    const exportBtn = document.getElementById("exportBtn");
    if (exportBtn) {
      exportBtn.addEventListener("click", () => {
        this.exportData();
      });
    }

    // Camera modal
    const closeCameraModal = document.getElementById("closeCameraModal");
    if (closeCameraModal) {
      closeCameraModal.addEventListener("click", () => {
        this.closeCameraModal();
      });
    }

    const modalCaptureBtn = document.getElementById("modalCaptureBtn");
    if (modalCaptureBtn) {
      modalCaptureBtn.addEventListener("click", () => {
        this.captureModalPhoto();
      });
    }

    const modalCancelBtn = document.getElementById("modalCancelBtn");
    if (modalCancelBtn) {
      modalCancelBtn.addEventListener("click", () => {
        this.closeCameraModal();
      });
    }
  }

  async handleAdminLogin() {
    const email = document.getElementById("adminEmail")?.value?.trim();
    const password = document.getElementById("adminPassword")?.value || "";
    const statusEl = document.getElementById("adminStatus");
    
    if (!email || !password) {
      this.showToast("Enter email and password", "error");
      return;
    }
    
    const success = await this.adminLogin(email, password);
    if (success && statusEl) {
      statusEl.textContent = `Logged in as ${email}`;
    }
  }

  handleAdminLogout() {
    this.adminLogout();
  }

  setupCurrentTime() {
    const updateTime = () => {
      const now = new Date();
      const timeString = now.toLocaleString("en-US", {
        weekday: "long",
        year: "numeric",
        month: "long",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      });

      const currentTimeElement = document.getElementById("currentTime");
      if (currentTimeElement) {
        currentTimeElement.innerHTML = `<i class="fas fa-clock"></i> ${timeString}`;
      }
    };

    updateTime();
    setInterval(updateTime, 1000);
  }

  async navigateToPage(page) {
    // Clean up any active cameras when navigating away
    if (this.currentPage !== page) {
      // Release all camera streams when leaving camera-related pages
      if (this.currentPage === "mark" || this.currentPage === "register") {
        await this.releaseAllCameraStreams();
      }
    }
    
    // Add to navigation history if it's a new page
    if (this.currentPage !== page) {
      // Remove any forward history if we're navigating to a new page
      const currentIndex = this.navigationHistory.indexOf(this.currentPage);
      if (
        currentIndex !== -1 &&
        currentIndex < this.navigationHistory.length - 1
      ) {
        this.navigationHistory = this.navigationHistory.slice(
          0,
          currentIndex + 1
        );
      }

      // Add new page to history
      this.navigationHistory.push(page);

      // Limit history to prevent memory issues
      if (this.navigationHistory.length > 10) {
        this.navigationHistory = this.navigationHistory.slice(-10);
      }
    }

    // Hide all pages
    document.querySelectorAll(".page").forEach((p) => {
      p.classList.remove("active");
    });

    // Show target page
    const targetPage = document.getElementById(`${page}-page`);
    if (targetPage) {
      targetPage.classList.add("active");
    }

    // Update navigation state
    document.querySelectorAll(".nav-link").forEach((link) => {
      link.classList.remove("active");
    });

    // Update home button state
    const homeBtn = document.querySelector(".nav-home-btn");
    if (homeBtn) {
      if (page === "home") {
        homeBtn.classList.add("active");
      } else {
        homeBtn.classList.remove("active");
      }
    }

    // Update regular nav links
    const activeNavLink = document.querySelector(`[data-page="${page}"]`);
    if (activeNavLink && activeNavLink.classList.contains("nav-link")) {
      activeNavLink.classList.add("active");
    }

    this.currentPage = page;

    // Update back button state
    this.updateBackButton();

    // Page-specific initialization
    if (page === "check") {
      this.renderAttendanceTable();
      this.updateStats();
    } else if (page === "students") {
      this.loadStudentsList();
    } else if (page === "register") {
      // CRITICAL: Clear all captured data when entering registration page
      // But DON'T call resetPhotoCapture() as it destroys the training video element
      this.capturedPhoto = null;
      this.capturedImages = [];
    }
  }

  toggleTheme() {
    this.theme = this.theme === "dark" ? "light" : "dark";
    // Theme is stored in memory only
    this.setupTheme();
  }

  showLoading() {
    const loadingOverlay = document.getElementById("loadingOverlay");
    if (loadingOverlay) {
      loadingOverlay.classList.add("active");
    }
  }

  hideLoading() {
    const loadingOverlay = document.getElementById("loadingOverlay");
    if (loadingOverlay) {
      loadingOverlay.classList.remove("active");
    }
  }

  showToast(message, type = "success", duration = 3000) {
    const toastContainer = document.getElementById("toastContainer");
    if (!toastContainer) return;

    const toast = document.createElement("div");
    toast.className = `toast ${type}`;

    const icon =
      type === "success"
        ? "fa-check-circle"
        : type === "error"
        ? "fa-exclamation-circle"
        : type === "warning"
        ? "fa-exclamation-triangle"
        : "fa-info-circle";

    toast.innerHTML = `
            <i class="fas ${icon}"></i>
            <span>${message}</span>
        `;

    toastContainer.appendChild(toast);

    setTimeout(() => {
      toast.style.animation = "toastSlideOut 0.3s ease";
      setTimeout(() => {
        if (toast.parentNode) {
          toast.parentNode.removeChild(toast);
        }
      }, 300);
    }, duration);
  }

  async handleRegisterStudent() {
    const form = document.getElementById("registerForm");
    const formData = new FormData(form);

    const studentData = {
      id: formData.get("id"),
      name: formData.get("name"),
      class: formData.get("class"),
      email: formData.get("email"),
      photo: this.capturedPhoto,
    };

    // Validate required fields
    if (
      !studentData.id ||
      !studentData.name ||
      !studentData.class ||
      !studentData.email
    ) {
      this.showToast("Please fill in all required fields", "error");
      return;
    }

    try {
      // Check if we have multiple captured images (from face capture) or single photo
      if (Array.isArray(studentData.photo) && studentData.photo.length > 0) {
        // Multiple images from face capture - use batch endpoint
        this.showToast("Registering student with captured face images...", "info");
        
        const response = await fetch("/web/capture_50_images", {
          method: "POST",
          headers: { 
            "Content-Type": "application/json"
          },
          body: JSON.stringify({ 
            student_id: studentData.id,
            student_name: studentData.name,
            photos_base64: studentData.photo 
          }),
          signal: AbortSignal.timeout(30000)
        });
        
        if (response.ok) {
          const result = await response.json();
          if (result.ok) {
            this.showToast("Student registered successfully! Training in background.", "success");
          } else {
            this.showToast(`Registration issue: ${result.msg || 'Unknown error'}`, "warning");
          }
        } else {
          const errorData = await response.json().catch(() => ({}));
          throw new Error(errorData.detail || errorData.message || 'Registration failed');
        }
      } else {
        // Single photo - use regular endpoint
        await this.apiPost("/register_student", {
          id: studentData.id,
          name: studentData.name,
          email: studentData.email,
          class_name: studentData.class,
          photo_base64: studentData.photo || null,
        });
        this.showToast("Student registered successfully!", "success");
      }
      
      await this.refreshData();
      form.reset();
      this.resetPhotoCapture();
      this.capturedImages = []; // Clear captured images array
      this.capturedPhoto = null; // CRITICAL: Also clear capturedPhoto to prevent auto-registration
      setTimeout(() => {
        this.navigateToPage("students");
      }, 1000);
    } catch (e) {
      this.showToast(e.message || "Registration failed", "error");
    }
  }

  updateStudentDropdown() {
    // REMOVED - Student dropdown no longer exists (automatic recognition)
    // Face recognition automatically identifies the student
    console.log("Student dropdown removed - automatic face recognition active");
  }

  async openCameraModal(context) {
    const modal = document.getElementById("cameraModal");
    if (!modal) return;

    // Release any existing cameras first
    await this.ensureCameraReleased();
    
    modal.classList.add("active");

    try {
      this.cameraStream = await navigator.mediaDevices.getUserMedia({
        video: {
          width: { ideal: 640 },
          height: { ideal: 480 },
          facingMode: "user",
        },
      });
      
      // Track this stream
      this.activeCameraStreams.add(this.cameraStream);

      const video = document.getElementById("modalCamera");
      if (video) {
        video.srcObject = this.cameraStream;
      }
    } catch (error) {
      console.error("Error accessing camera:", error);
      this.showToast(
        "Unable to access camera. Please check permissions.",
        "error"
      );
      this.closeCameraModal();
    }
  }

  captureModalPhoto() {
    const video = document.getElementById("modalCamera");
    const canvas = document.getElementById("modalCanvas");

    if (!video || !canvas) return;

    const context = canvas.getContext("2d");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;

    context.drawImage(video, 0, 0, canvas.width, canvas.height);

    // Convert to base64
    this.capturedPhoto = canvas.toDataURL("image/jpeg", 0.8);

    // Update photo preview
    const photoPreview = document.getElementById("photoPreview");
    if (photoPreview) {
      photoPreview.innerHTML = `<img src="${this.capturedPhoto}" alt="Captured photo" />`;
    }

    // Show retake button
    const retakePhotoBtn = document.getElementById("retakePhotoBtn");
    if (retakePhotoBtn) {
      retakePhotoBtn.style.display = "inline-flex";
    }

    this.closeCameraModal();
    this.showToast("Photo captured successfully!", "success");
  }

  closeCameraModal() {
    const modal = document.getElementById("cameraModal");
    if (modal) {
      modal.classList.remove("active");
    }

    if (this.cameraStream) {
      this.cameraStream.getTracks().forEach((track) => {
        track.stop();
        console.log(`Stopped modal camera track: ${track.label}`);
      });
      this.activeCameraStreams.delete(this.cameraStream);
      this.cameraStream = null;
    }
    
    // Reset video element
    const video = document.getElementById("modalCamera");
    if (video) {
      video.srcObject = null;
      video.load();
    }
  }

  resetPhotoCapture() {
    // CRITICAL: Clear ALL photo-related state
    this.capturedPhoto = null;
    this.capturedImages = [];

    const photoPreview = document.getElementById("photoPreview");
    if (photoPreview) {
      // DON'T destroy the training video element - just reset the placeholder
      const trainingVideo = document.getElementById("trainingVideo");
      const qualityFeedback = document.getElementById("qualityFeedback");
      
      // Preserve training video and feedback elements
      photoPreview.innerHTML = `
                <video id="trainingVideo" autoplay playsinline muted style="display: none"></video>
                <div class="photo-placeholder">
                    <i class="fas fa-camera"></i>
                    <p>Start camera to begin training</p>
                </div>
                <div id="qualityFeedback" style="
                  position: absolute;
                  top: 10px;
                  left: 10px;
                  right: 10px;
                  background: rgba(0,0,0,0.7);
                  color: white;
                  padding: 10px;
                  border-radius: 5px;
                  text-align: center;
                  font-size: 14px;
                  font-weight: bold;
                  z-index: 10;
                  pointer-events: none;
                  display: none;
                ">Initializing...</div>
            `;
    }

    const retakePhotoBtn = document.getElementById("retakePhotoBtn");
    if (retakePhotoBtn) {
      retakePhotoBtn.style.display = "none";
    }
  }

  async startCamera() {
    try {
      // Release any existing cameras first
      await this.ensureCameraReleased();
      
      this.cameraStream = await navigator.mediaDevices.getUserMedia({
        video: {
          width: { ideal: 640 },
          height: { ideal: 480 },
          facingMode: "user",
        },
      });
      
      // Track this stream
      this.activeCameraStreams.add(this.cameraStream);

      const video = document.getElementById("cameraVideo");
      const placeholder = document.querySelector(".camera-placeholder");

      if (video && placeholder) {
        video.srcObject = this.cameraStream;
        video.style.display = "block";
        placeholder.style.display = "none";

        const captureBtn = document.getElementById("captureBtn");
        if (captureBtn) {
          captureBtn.disabled = false;
        }
      }

      this.showToast("Camera started successfully!", "success");
    } catch (error) {
      console.error("Error accessing camera:", error);
      this.showToast(
        "Unable to access camera. Please check permissions.",
        "error"
      );
    }
  }

  capturePhoto() {
    const video = document.getElementById("cameraVideo");
    const canvas = document.getElementById("cameraCanvas");

    if (!video || !canvas) return;

    const context = canvas.getContext("2d");
    
    // Set canvas size to match video dimensions
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    
    // Set canvas display size to fit the container while maintaining aspect ratio
    const container = canvas.parentElement;
    const containerWidth = container.clientWidth;
    const containerHeight = container.clientHeight;
    
    const aspectRatio = video.videoWidth / video.videoHeight;
    let displayWidth = containerWidth;
    let displayHeight = containerWidth / aspectRatio;
    
    if (displayHeight > containerHeight) {
      displayHeight = containerHeight;
      displayWidth = containerHeight * aspectRatio;
    }
    
    canvas.style.width = displayWidth + 'px';
    canvas.style.height = displayHeight + 'px';
    canvas.style.maxWidth = '100%';
    canvas.style.maxHeight = '100%';
    canvas.style.objectFit = 'contain';

    context.drawImage(video, 0, 0, canvas.width, canvas.height);

    // Convert to base64
    this.capturedPhoto = canvas.toDataURL("image/jpeg", 0.8);

    // Hide video and show captured image
    video.style.display = "none";
    canvas.style.display = "block";

    // Show retake button
    const retakeBtn = document.getElementById("retakeBtn");
    if (retakeBtn) {
      retakeBtn.style.display = "inline-flex";
    }

    // Hide capture button
    const captureBtn = document.getElementById("captureBtn");
    if (captureBtn) {
      captureBtn.style.display = "none";
    }

    this.validateMarkAttendance();
    this.showToast("Photo captured successfully!", "success");
  }

  async retakePhoto() {
    const video = document.getElementById("cameraVideo");
    const canvas = document.getElementById("cameraCanvas");
    const retakeBtn = document.getElementById("retakeBtn");
    const captureBtn = document.getElementById("captureBtn");

    // Clear captured photo
    this.capturedPhoto = null;
    this.validateMarkAttendance();
    
    // If video stream is still active, just show it again
    if (this.cameraStream && this.cameraStream.active) {
      if (video) video.style.display = "block";
      if (canvas) {
        canvas.style.display = "none";
        // Clear canvas
        const ctx = canvas.getContext('2d');
        if (ctx) ctx.clearRect(0, 0, canvas.width, canvas.height);
      }
      if (retakeBtn) retakeBtn.style.display = "none";
      if (captureBtn) {
        captureBtn.style.display = "inline-flex";
        captureBtn.disabled = false;
      }
      return;
    }
    
    // If stream is not active, restart camera completely
    try {
      // First, ensure complete cleanup
      await this.releaseAllCameraStreams();
      
      // Wait a bit for camera to be fully released at OS level
      await new Promise(resolve => setTimeout(resolve, 500));
      
      // Start fresh camera stream
      this.cameraStream = await navigator.mediaDevices.getUserMedia({
        video: {
          width: { ideal: 640 },
          height: { ideal: 480 },
          facingMode: "user",
        },
      });
      
      // Track this stream
      this.activeCameraStreams.add(this.cameraStream);

      const placeholder = document.querySelector(".camera-placeholder");

      if (video && placeholder) {
        video.srcObject = this.cameraStream;
        video.style.display = "block";
        placeholder.style.display = "none";
        
        // Wait for video to be ready before enabling capture
        await new Promise((resolve) => {
          if (video.readyState >= 2) return resolve();
          video.onloadedmetadata = () => resolve();
        });
      }
      
      if (canvas) {
        canvas.style.display = "none";
        // Clear canvas
        const ctx = canvas.getContext('2d');
        if (ctx) ctx.clearRect(0, 0, canvas.width, canvas.height);
      }
      if (retakeBtn) retakeBtn.style.display = "none";
      if (captureBtn) {
        captureBtn.style.display = "inline-flex";
        captureBtn.disabled = false;
      }

      this.showToast("Camera restarted successfully!", "success");
    } catch (error) {
      console.error("Error restarting camera:", error);
      this.showToast(
        "Unable to restart camera. Please refresh the page if issue persists.",
        "error"
      );
    }
  }

  selectStatus(status) {
    // REMOVED - Status selection no longer needed (automatic "Present")
    // Status is now automatically set to "Present" in backend
    console.log("Status selection removed - automatic 'Present' status");
  }

  validateMarkAttendance() {
    const markBtn = document.getElementById("markAttendanceBtn");
    if (!markBtn) return;

    // Simplified validation - only need captured photo now
    // Student recognition and status are automatic
    const isValid = this.capturedPhoto !== null;
    markBtn.disabled = !isValid;
    
    if (isValid) {
      markBtn.innerHTML = '<i class="fas fa-check-circle"></i> Mark My Attendance';
    }
  }

  async markAttendance() {
    // Simplified - no need to check student selection or status
    // Face recognition handles everything automatically
    if (!this.capturedPhoto) {
      this.showToast(
        "📸 Please capture your photo first",
        "error"
      );
      return;
    }
    
    // Show loading state
    const markBtn = document.getElementById("markAttendanceBtn");
    const originalText = markBtn ? markBtn.innerHTML : "";
    if (markBtn) {
      markBtn.disabled = true;
      markBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Recognizing your face...';
    }
    
    try {
      const res = await this.apiPost("/mark", {
        photo_base64: this.capturedPhoto,
      });
      
      console.log("[MARK ATTENDANCE] Response:", res);
      
      // Map backend status codes to user-friendly messages
      const statusMessages = {
        "ok": `✅ Welcome ${res.student_id || ""}! Attendance marked successfully.`,
        "no_face": "❌ No face detected. Please try again with better lighting.",
        "multi_face": "❌ Multiple faces detected. Please ensure you're alone in the frame.",
        "low_quality": "❌ Image quality too low. Please ensure good lighting and hold still.",
        "unknown": `❌ Face not recognized. Please ensure you are registered in the system.`,
        "Present": `✅ Welcome ${res.student_id || ""}! Your attendance has been marked.`,
        "Debounced": `⚠️ You just marked attendance! Please wait a moment before trying again.`,
        "already_marked": `ℹ️ Hi ${res.student_id || ""}! Your attendance was already marked today.`
      };
      
      // SUCCESS CASES: ok, Present, already_marked
      if (res.status === "ok" || res.status === "Present") {
        this.showToast(statusMessages[res.status] || `Success: ${res.student_id}`, "success", 3000);
        this.lastMarkTime = Date.now(); // Track last successful mark
        await this.refreshData();
        await this.resetAttendanceForm();
        setTimeout(() => {
          this.navigateToPage("check");
        }, 1500);
      } 
      // ALREADY MARKED TODAY: Show info but navigate to records
      else if (res.status === "already_marked") {
        this.showToast(statusMessages[res.status] || `Already marked for ${res.student_id}`, "info", 3000);
        await this.refreshData();
        await this.resetAttendanceForm();
        setTimeout(() => {
          this.navigateToPage("check");
        }, 1500);
      }
      // DEBOUNCED: User needs to wait (don't navigate, let them try again later)
      else if (res.status === "Debounced") {
        this.showToast(statusMessages[res.status] || `Please wait before marking again`, "warning", 4000);
        // Don't reset form - let them wait and try again
        if (markBtn) {
          markBtn.disabled = false;
          markBtn.innerHTML = originalText;
        }
      } 
      // ERROR CASES: no_face, multi_face, low_quality, unknown
      else {
        const message = statusMessages[res.status] || `Error: ${res.status}`;
        this.showToast(message, "error", 4000);
        // Don't reset form - let them retake photo
        if (markBtn) {
          markBtn.disabled = false;
          markBtn.innerHTML = originalText;
        }
      }
    } catch (e) {
      console.error("[MARK ATTENDANCE] Error:", e);
      this.showToast(e.message || "Failed to mark attendance. Please try again.", "error");
      // Restore button state on error
      if (markBtn) {
        markBtn.disabled = false;
        markBtn.innerHTML = originalText;
      }
    }
  }

  async resetAttendanceForm() {
    // Reset photo capture
    this.capturedPhoto = null;
    // Removed: selectedStudent and selectedStatus reset

    // Reset UI elements - removed student select and status buttons
    // const studentSelect = document.getElementById("attendanceStudent");
    // if (studentSelect) studentSelect.value = "";

    // document.querySelectorAll(".status-btn").forEach((btn) => {
    //   btn.classList.remove("selected");
    // });

    // Stop camera with proper cleanup
    if (this.cameraStream) {
      this.cameraStream.getTracks().forEach((track) => {
        track.stop();
        console.log(`Stopped attendance camera track: ${track.label}`);
      });
      this.activeCameraStreams.delete(this.cameraStream);
      this.cameraStream = null;
    }

    // Reset camera UI
    const video = document.getElementById("cameraVideo");
    const canvas = document.getElementById("cameraCanvas");
    const placeholder = document.querySelector(".camera-placeholder");
    const captureBtn = document.getElementById("captureBtn");
    const retakeBtn = document.getElementById("retakeBtn");

    if (video) {
      video.style.display = "none";
      video.srcObject = null;
      video.load();
    }
    if (canvas) {
      canvas.style.display = "none";
      // Clear canvas content
      const ctx = canvas.getContext('2d');
      if (ctx) ctx.clearRect(0, 0, canvas.width, canvas.height);
    }
    if (placeholder) placeholder.style.display = "flex";
    if (captureBtn) {
      captureBtn.style.display = "inline-flex";
      captureBtn.disabled = true;
    }
    if (retakeBtn) retakeBtn.style.display = "none";
    
    // Ensure complete cleanup
    await this.releaseAllCameraStreams();

    this.validateMarkAttendance();
  }

  renderAttendanceTable() {
    const tbody = document.getElementById("attendanceTableBody");
    if (!tbody) return;

    const filtered = this.getFilteredRecords();

    tbody.innerHTML = filtered
      .map((row, idx) => {
        const sid = row.person_id || "";
        const ts = row.timestamp || "";
        const dt = ts ? new Date(ts) : null;
        const dateStr = dt ? dt.toISOString().split("T")[0] : "";
        const timeStr = dt
          ? dt.toLocaleTimeString("en-US", {
              hour: "2-digit",
              minute: "2-digit",
            })
          : "";
        const stu = this.studentLookup[sid];
        const name = stu ? stu.name : sid || "Unknown";
        const cls = "";
        const status = row.status || "Present";
        return `
                <tr>
                    <td>
                        <div style="font-weight: 500;">${name}</div>
                        <div style="font-size: 0.75rem; color: var(--text-muted);">${sid}</div>
                    </td>
                    <td>${cls}</td>
                    <td>${dateStr}</td>
                    <td>${timeStr}</td>
                    <td>
                        <span class="status-badge ${status.toLowerCase()}">
                            <i class="fas ${this.getStatusIcon(status)}"></i>
                            ${status}
                        </span>
                    </td>
                    <td>
                        <button class="btn btn-outline" style="padding: 0.25rem 0.5rem; font-size: 0.75rem;" disabled>
                            <i class="fas fa-edit"></i>
                        </button>
                    </td>
                </tr>
            `;
      })
      .join("");
  }

  getStatusIcon(status) {
    switch (status.toLowerCase()) {
      case "present":
        return "fa-check-circle";
      case "late":
        return "fa-clock";
      default:
        return "fa-question-circle";
    }
  }

  getFilteredRecords() {
    let filtered = [...this.attendanceRows];
    const searchTerm =
      document.getElementById("searchInput")?.value.toLowerCase() || "";
    const classFilter = document.getElementById("classFilter")?.value || "";
    const statusFilter = document.getElementById("statusFilter")?.value || "";
    if (searchTerm) {
      filtered = filtered.filter((record) => {
        const sid = (record.person_id || "").toLowerCase();
        const name = (
          this.studentLookup[record.person_id]?.name || ""
        ).toLowerCase();
        return sid.includes(searchTerm) || name.includes(searchTerm);
      });
    }
    if (classFilter) {
      filtered = filtered.filter(() => true);
    }
    if (statusFilter) {
      filtered = filtered.filter(
        (record) =>
          (record.status || "").toLowerCase() === statusFilter.toLowerCase()
      );
    }
    return filtered;
  }

  filterAttendanceTable(searchTerm = "") {
    this.renderAttendanceTable();
  }

  updateStats() {
    const today = new Date().toISOString().split("T")[0];
    const todayRecords = this.attendanceRows.filter((row) =>
      (row.timestamp || "").startsWith(today)
    );
    const presentCount = todayRecords.filter(
      (r) => (r.status || "").toLowerCase() === "present"
    ).length;
    const lateCount = todayRecords.filter(
      (r) => (r.status || "").toLowerCase() === "late"
    ).length;
    const presentEl = document.getElementById("presentCount");
    const lateEl = document.getElementById("lateCount");
    if (presentEl) presentEl.textContent = presentCount;
    if (lateEl) lateEl.textContent = lateCount;
  }

  editRecord(recordId) {
    const record = this.attendanceRecords.find((r) => r.id === recordId);
    if (!record) return;

    this.showToast(
      `Editing record for ${record.student_name} (Feature coming soon)`,
      "info"
    );
  }

  exportData() {
    const filteredRecords = this.getFilteredRecords();
    const csvContent = this.convertToCSV(filteredRecords);

    // Simulate download
    this.showToast(
      `Exporting ${filteredRecords.length} records (Demo mode)`,
      "success"
    );

    // In a real application, you would create a downloadable file
    console.log("CSV Data:", csvContent);
  }

  convertToCSV(records) {
    const headers = [
      "Student Name",
      "Student ID",
      "Class",
      "Date",
      "Time",
      "Status",
      "Marked By",
    ];
    const rows = records.map((record) => [
      record.student_name,
      record.student_id,
      record.class,
      record.date,
      record.time,
      record.status,
      record.marked_by,
    ]);

    return [headers, ...rows]
      .map((row) => row.map((field) => `"${field}"`).join(","))
      .join("\n");
  }

  // Face ID-style Auto Registration
  async startFaceRegistration() {
    try {
      // Check for student ID first
      const studentIdInput = document.getElementById("studentId");
      const studentId = studentIdInput ? studentIdInput.value.trim() : "";
      
      if (!studentId) {
        this.showToast("Please enter Student ID first", "error");
        return;
      }
      
      // Release any existing cameras first and wait for complete cleanup
      await this.ensureCameraReleased();
      await new Promise(resolve => setTimeout(resolve, 500)); // Extra delay for OS-level cleanup
      
      this.showToast("Starting face registration...", "info");
      
      // Start camera for training
      this.trainingStream = await navigator.mediaDevices.getUserMedia({
        video: {
          width: { ideal: 640 },
          height: { ideal: 480 },
          facingMode: "user",
        },
      });
      
      // Track this stream
      this.activeCameraStreams.add(this.trainingStream);

      const video = document.getElementById("trainingVideo");
      const placeholder = document.querySelector("#photoPreview .photo-placeholder");
      if (video) {
        video.srcObject = this.trainingStream;
        video.style.display = "block";
        if (placeholder) placeholder.style.display = "none";
        
        // Wait for video to be ready
        await new Promise((resolve) => {
          if (video.readyState >= 2) return resolve();
          const onCanPlay = () => {
            video.removeEventListener("canplay", onCanPlay);
            resolve();
          };
          video.addEventListener("canplay", onCanPlay);
        });
      }

      const startBtn = document.getElementById("startTrainingBtn");
      const manualBtn = document.getElementById("manualCaptureBtn");
      const stopBtn = document.getElementById("stopTrainingBtn");

      if (startBtn) startBtn.style.display = "none";
      if (manualBtn) manualBtn.style.display = "none";
      if (stopBtn) stopBtn.style.display = "inline-flex";
      
      // Clear ALL previous captured data - both arrays
      this.capturedImages = [];
      this.capturedPhoto = null; // CRITICAL: Also clear capturedPhoto
      this.trainingInProgress = true;
      this.autoRegistrationActive = true;
      this.lastCaptureTime = 0;
      this.updateTrainingProgress();
      
      this.showToast("Position your face in the center. Capturing will start automatically.", "success");
      
      // Start automatic capture
      this.autoRegistrationInterval = setInterval(() => {
        if (!this.autoRegistrationActive) {
          clearInterval(this.autoRegistrationInterval);
          return;
        }
        
        const now = Date.now();
        if (now - this.lastCaptureTime < this.captureIntervalMs) {
          return;
        }
        
        this.autoCaptureFace();
      }, 500); // Check every 500ms to avoid overwhelming server
    } catch (error) {
      console.error("Error starting face registration:", error);
      
      // More specific error messages
      if (error.name === 'NotAllowedError') {
        this.showToast("Camera access denied. Please allow camera permissions in your browser.", "error");
      } else if (error.name === 'NotFoundError') {
        this.showToast("No camera found. Please connect a camera and try again.", "error");
      } else if (error.name === 'NotReadableError') {
        this.showToast("Camera is already in use or unavailable. Please close other apps using the camera and try again.", "error");
      } else {
        this.showToast("Unable to access camera. Please check permissions and try again.", "error");
      }
      
      await this.stopFaceRegistration();
    }
  }

  async autoCaptureFace() {
    const video = document.getElementById("trainingVideo");
    if (!video || video.readyState < 2 || video.videoWidth === 0 || video.videoHeight === 0) {
      return;
    }
    
    try {
      // Create canvas for face detection
      const canvas = document.createElement("canvas");
      const context = canvas.getContext("2d");
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      context.drawImage(video, 0, 0, canvas.width, canvas.height);
      
      const imageDataUrl = canvas.toDataURL("image/jpeg", 0.8);
      
      // Validate face presence with backend
      const validation = await this.validateFacePresence(imageDataUrl);
      
      // Update UI with feedback
      this.updateQualityFeedback(validation);
      
      // Log validation result for debugging
      console.log("Face validation result:", validation);
      
      // Only capture if face is detected
      if (validation.hasFace && validation.passesQualityGates) {
        this.capturedImages.push(imageDataUrl);
        this.lastCaptureTime = Date.now();
        
        this.updateTrainingProgress();
        
        // Check if we've captured enough frames
        if (this.capturedImages.length >= this.targetFrames) {
          await this.completeFaceRegistration();
        }
      }
      
    } catch (error) {
      console.error("Error in auto capture:", error);
    }
  }
  
  async validateFacePresence(imageBase64) {
    try {
      const response = await fetch("/web/validate_face", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ photo_base64: imageBase64 }),
        signal: AbortSignal.timeout(5000) // 5 second timeout
      });
      
      if (response.ok) {
        const result = await response.json();
        return {
          hasFace: result.face_detected,
          faceCount: result.face_count || 0,
          passesQualityGates: result.face_detected && result.face_count === 1,
          feedback: result.message || (result.face_detected ? "Good! Hold steady..." : "No face detected")
        };
      } else {
        console.warn("Face validation failed with status:", response.status);
        // Continue with local validation as fallback
        return this.localFaceValidation(imageBase64);
      }
    } catch (e) {
      console.error("Face validation error:", e);
      // If server is down, use local validation
      return this.localFaceValidation(imageBase64);
    }
  }
  
  localFaceValidation(imageBase64) {
    // Basic local validation as fallback when server is unavailable
    // This allows registration to continue even if validation endpoint is down
    return {
      hasFace: true, // Assume face is present to allow capturing
      faceCount: 1,
      passesQualityGates: true,
      feedback: "📷 Capturing (server validation offline)..."
    };
  }
  
  assessImageQuality(imageData, width, height) {
    const data = imageData.data;
    let totalBrightness = 0;
    let sharpnessScore = 0;
    
    // Calculate average brightness
    for (let i = 0; i < data.length; i += 4) {
      const r = data[i];
      const g = data[i + 1];
      const b = data[i + 2];
      totalBrightness += (r + g + b) / 3;
    }
    const avgBrightness = totalBrightness / (width * height);
    
    // Simple sharpness estimation using gradient magnitude
    for (let y = 1; y < height - 1; y++) {
      for (let x = 1; x < width - 1; x++) {
        const idx = (y * width + x) * 4;
        const current = (data[idx] + data[idx + 1] + data[idx + 2]) / 3;
        const right = (data[idx + 4] + data[idx + 5] + data[idx + 6]) / 3;
        const bottom = (data[idx + width * 4] + data[idx + width * 4 + 1] + data[idx + width * 4 + 2]) / 3;
        
        const gradX = Math.abs(current - right);
        const gradY = Math.abs(current - bottom);
        sharpnessScore += Math.sqrt(gradX * gradX + gradY * gradY);
      }
    }
    sharpnessScore = sharpnessScore / ((width - 2) * (height - 2));
    
    // Simple face detection (check for face-like region in center)
    const centerX = width / 2;
    const centerY = height / 2;
    const faceRegionSize = Math.min(width, height) * 0.3;
    
    let hasFace = false;
    let faceSize = 0;
    
    // Very basic face detection - look for darker regions (eyes) in upper center
    const eyeRegionY = centerY - faceRegionSize * 0.3;
    const eyeRegionSize = faceRegionSize * 0.6;
    
    if (eyeRegionY > 0 && eyeRegionY + eyeRegionSize < height) {
      let darkPixels = 0;
      let totalPixels = 0;
      
      for (let y = eyeRegionY; y < eyeRegionY + eyeRegionSize * 0.3; y++) {
        for (let x = centerX - eyeRegionSize / 2; x < centerX + eyeRegionSize / 2; x++) {
          if (x >= 0 && x < width) {
            const idx = (Math.floor(y) * width + Math.floor(x)) * 4;
            const brightness = (data[idx] + data[idx + 1] + data[idx + 2]) / 3;
            if (brightness < avgBrightness * 0.7) darkPixels++;
            totalPixels++;
          }
        }
      }
      
      if (totalPixels > 0 && darkPixels / totalPixels > 0.1) {
        hasFace = true;
        faceSize = faceRegionSize;
      }
    }
    
    const result = {
      brightness: avgBrightness,
      sharpness: sharpnessScore,
      hasFace: hasFace,
      faceSize: faceSize,
      passesQualityGates: (
        avgBrightness >= this.qualityThresholds.brightnessMin &&
        avgBrightness <= this.qualityThresholds.brightnessMax &&
        sharpnessScore >= this.qualityThresholds.sharpness &&
        hasFace &&
        faceSize >= this.qualityThresholds.minFaceSize
      ),
      feedback: this.generateQualityFeedback(avgBrightness, sharpnessScore, hasFace, faceSize)
    };
    
    // Debug logging
    console.log('Quality Assessment:', {
      brightness: avgBrightness.toFixed(2),
      sharpness: sharpnessScore.toFixed(2),
      hasFace,
      faceSize: faceSize.toFixed(2),
      passes: result.passesQualityGates
    });
    
    return result;
  }
  
  generateQualityFeedback(brightness, sharpness, hasFace, faceSize) {
    if (!hasFace) {
      return "Position your face in the center";
    }
    
    if (faceSize < this.qualityThresholds.minFaceSize) {
      return "Move closer to the camera";
    }
    
    if (brightness < this.qualityThresholds.brightnessMin) {
      return "Increase lighting or move to brighter area";
    }
    
    if (brightness > this.qualityThresholds.brightnessMax) {
      return "Reduce lighting or move away from bright light";
    }
    
    if (sharpness < this.qualityThresholds.sharpness) {
      return "Hold still and look directly at camera";
    }
    
    return "Perfect! Capturing...";
  }
  
  updateQualityFeedback(qualityResult) {
    // Update progress counter
    const countDisplay = document.getElementById("capturedCount");
    if (countDisplay) {
      countDisplay.textContent = this.capturedImages.length;
    }
    
    // Update quality feedback - element should exist in HTML
    const feedbackEl = document.getElementById("qualityFeedback");
    
    if (feedbackEl) {
      feedbackEl.textContent = `${qualityResult.feedback} (${this.capturedImages.length}/${this.targetFrames})`;
      feedbackEl.style.backgroundColor = qualityResult.passesQualityGates ? 
        "rgba(0,128,0,0.7)" : "rgba(255,0,0,0.8)";
      feedbackEl.style.display = "block";
      console.log("Feedback updated:", qualityResult.feedback);
    } else {
      console.error("Quality feedback element not found in DOM!");
      // Show toast as fallback
      this.showToast(qualityResult.feedback, qualityResult.passesQualityGates ? "success" : "error");
    }
  }
  
  async completeFaceRegistration() {
    // Stop auto-capture immediately
    this.autoRegistrationActive = false;
    
    if (this.autoRegistrationInterval) {
      clearInterval(this.autoRegistrationInterval);
      this.autoRegistrationInterval = null;
    }
    
    this.showToast(`Captured ${this.capturedImages.length} images! Now fill in other details and click Register Student.`, "success");
    
    // Store captured images for later submission
    const capturedImagesBackup = [...this.capturedImages];
    
    // Clean up camera
    await this.stopFaceRegistration();
    
    // CRITICAL: Add delay after cleanup to ensure camera device is fully released
    await new Promise(resolve => setTimeout(resolve, 500));
    
    // DON'T auto-submit - let user click "Register Student" button
    // Just store the images in memory for when they click the button
    this.capturedPhoto = capturedImagesBackup; // Store for form submission
    
    this.showToast("Please fill in Name, Email, Class and click 'Register Student' button", "info", 5000);
  }
  
  async stopFaceRegistration() {
    this.autoRegistrationActive = false;
    this.trainingInProgress = false;
    
    if (this.autoRegistrationInterval) {
      clearInterval(this.autoRegistrationInterval);
      this.autoRegistrationInterval = null;
    }
    
    // First, ensure complete camera cleanup using the unified method
    // This will handle all stream stopping and video element cleanup
    await this.releaseAllCameraStreams();
    
    // Then reset UI elements
    const startBtn = document.getElementById("startTrainingBtn");
    const manualBtn = document.getElementById("manualCaptureBtn");
    const stopBtn = document.getElementById("stopTrainingBtn");
    const video = document.getElementById("trainingVideo");
    const placeholder = document.querySelector("#photoPreview .photo-placeholder");
    const feedbackEl = document.getElementById("qualityFeedback");
    
    if (startBtn) startBtn.style.display = "inline-flex";
    if (manualBtn) manualBtn.style.display = "inline-flex";
    if (stopBtn) stopBtn.style.display = "none";
    if (video) {
      video.style.display = "none";
      // Video srcObject already cleared by releaseAllCameraStreams
    }
    if (placeholder) placeholder.style.display = "";
    if (feedbackEl) feedbackEl.style.display = "none";
    
    // DON'T clear capturedImages here - keep them for the progress display
    // They will be cleared after successful registration or when starting new capture
    // this.capturedImages = [];
    // this.updateTrainingProgress();
  }

  // Legacy Training functionality (kept for compatibility)
  async startTraining() {
    try {
      this.trainingStream = await navigator.mediaDevices.getUserMedia({
        video: {
          width: { ideal: 640 },
          height: { ideal: 480 },
          facingMode: "user",
        },
      });

      const video = document.getElementById("trainingVideo");
      const placeholder = document.querySelector("#photoPreview .photo-placeholder");
      if (video) {
        video.srcObject = this.trainingStream;
        video.style.display = "block";
        if (placeholder) placeholder.style.display = "none";

        // Wait for video to be ready
        await new Promise((resolve) => {
          if (video.readyState >= 2) return resolve();
          const onCanPlay = () => {
            video.removeEventListener("canplay", onCanPlay);
            resolve();
          };
          video.addEventListener("canplay", onCanPlay);
        });
      }

      const startBtn = document.getElementById("startTrainingBtn");
      const manualBtn = document.getElementById("manualCaptureBtn");
      const stopBtn = document.getElementById("stopTrainingBtn");

      if (startBtn) startBtn.style.display = "none";
      if (manualBtn) manualBtn.disabled = false;
      if (stopBtn) stopBtn.style.display = "inline-flex";

      this.trainingInProgress = true;
      this.showToast("Training camera started! Click 'Manual Capture' 50 times.", "success");
    } catch (error) {
      console.error("Error starting training camera:", error);
      this.showToast("Unable to access camera. Please check permissions.", "error");
    }
  }

  async manualCapture() {
    if (!this.trainingStream || this.capturedImages.length >= 50) {
      return;
    }

    try {
      const video = document.getElementById("trainingVideo");
      if (!video || video.readyState < 2 || video.videoWidth === 0 || video.videoHeight === 0) {
        this.showToast("Camera not ready. Please wait a moment and try again.", "error");
        return;
      }
      const canvas = document.createElement("canvas");
      const context = canvas.getContext("2d");

      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      context.drawImage(video, 0, 0, canvas.width, canvas.height);

      const imageData = canvas.toDataURL("image/jpeg", 0.8);
      this.capturedImages.push(imageData);

      this.updateTrainingProgress();

      if (this.capturedImages.length >= this.targetFrames) {
        await this.completeTraining();
      } else {
        this.showToast(`Captured ${this.capturedImages.length}/${this.targetFrames} images`, "success");
      }
    } catch (error) {
      console.error("Error capturing image:", error);
      this.showToast("Error capturing image. Please try again.", "error");
    }
  }

  updateTrainingProgress() {
    const progress = (this.capturedImages.length / this.targetFrames) * 100;
    const progressBar = document.getElementById("trainingProgress");
    const countDisplay = document.getElementById("capturedCount");

    if (progressBar) {
      progressBar.style.width = `${progress}%`;
    }
    if (countDisplay) {
      countDisplay.textContent = this.capturedImages.length;
    }
  }

  async completeTraining() {
    this.trainingInProgress = false;
    
    const startBtn = document.getElementById("startTrainingBtn");
    const manualBtn = document.getElementById("manualCaptureBtn");
    const stopBtn = document.getElementById("stopTrainingBtn");

    if (startBtn) startBtn.style.display = "inline-flex";
    if (manualBtn) manualBtn.disabled = true;
    if (stopBtn) stopBtn.style.display = "none";

    this.showToast(`Captured ${this.capturedImages.length} images! Now fill in other details and click Register Student.`, "success");
    
    // Store captured images for later submission (when Register Student is clicked)
    const capturedImagesBackup = [...this.capturedImages];
    this.capturedPhoto = capturedImagesBackup; // Store for form submission
    
    this.showToast("Please fill in Name, Email, Class and click 'Register Student' button", "info", 5000);
    
    // Stop the camera
    if (this.trainingStream) {
      this.trainingStream.getTracks().forEach(track => track.stop());
      this.trainingStream = null;
    }

    // Hide video
    const video = document.getElementById("trainingVideo");
    const placeholder = document.querySelector("#photoPreview .photo-placeholder");
    if (video) video.style.display = "none";
    if (placeholder) placeholder.style.display = "";
  }

  stopTraining() {
    this.trainingInProgress = false;
    this.capturedImages = [];

    const startBtn = document.getElementById("startTrainingBtn");
    const manualBtn = document.getElementById("manualCaptureBtn");
    const stopBtn = document.getElementById("stopTrainingBtn");

    if (startBtn) startBtn.style.display = "inline-flex";
    if (manualBtn) manualBtn.disabled = true;
    if (stopBtn) stopBtn.style.display = "none";

    if (this.trainingStream) {
      this.trainingStream.getTracks().forEach(track => track.stop());
      this.trainingStream = null;
    }

    const video = document.getElementById("trainingVideo");
    const placeholder = document.querySelector("#photoPreview .photo-placeholder");
    if (video) video.style.display = "none";
    if (placeholder) placeholder.style.display = "";

    this.updateTrainingProgress();
    this.showToast("Training stopped.", "info");
  }

  // Admin functionality
  async adminLogin(email, password) {
    try {
      const response = await fetch("/auth/login", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ username: email, password: password }),
        signal: AbortSignal.timeout(10000) // 10 second timeout
      });

      if (response.ok) {
        const data = await response.json();
        this.isAdmin = true;
        this.adminToken = data.access_token;
        this.showAdminDashboard();
        this.showToast("✅ Admin login successful!", "success");
        return true;
      } else {
        const errorData = await response.json().catch(() => ({}));
        if (response.status === 401) {
          this.showToast("❌ Invalid credentials. Use: admin@local / Admin@123", "error", 5000);
        } else if (response.status === 500) {
          this.showToast("⚠️ Server error. Please run 'python verify_admin.py' to reset admin user.", "error", 5000);
          this.connectionHealthy = false;
        } else {
          this.showToast(errorData.detail || "Login failed", "error");
        }
        return false;
      }
    } catch (error) {
      console.error("Admin login error:", error);
      if (error.name === 'AbortError') {
        this.showToast("⏱️ Login timeout. Server is not responding.", "error");
      } else if (error.message && error.message.includes('fetch')) {
        this.showToast("🔌 Cannot connect to server. Please ensure the API is running.", "error", 5000);
      } else {
        this.showToast("❌ Login failed. Default: admin@local / Admin@123", "error", 5000);
      }
      this.connectionHealthy = false;
      return false;
    }
  }

  showAdminDashboard() {
    const loginSection = document.getElementById("adminLoginSection");
    const dashboardSection = document.getElementById("adminDashboardSection");

    if (loginSection) loginSection.style.display = "none";
    if (dashboardSection) dashboardSection.style.display = "block";
    
    // Show admin-only elements
    document.querySelectorAll('.admin-only').forEach(el => {
      el.style.display = '';
    });
  }
  
  async loadStudentsList() {
    try {
      const students = await this.apiGet("/students");
      const container = document.getElementById("studentsListPage");
      
      if (!container) return;
      
      if (!students || students.length === 0) {
        container.innerHTML = '<p style="text-align: center; color: var(--text-muted); padding: 2rem;">No students registered yet.</p>';
        return;
      }
      
      container.innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>Student Name</th>
              <th>Student ID</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            ${students.map(student => `
              <tr>
                <td>
                  <div style="font-weight: 500;">${student.name || student.roll_no}</div>
                </td>
                <td>${student.roll_no}</td>
                <td>
                  <span class="status-badge status-present">
                    <i class="fas fa-check-circle"></i> Registered
                  </span>
                </td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      `;
    } catch (e) {
      console.error("Failed to load students:", e);
      const container = document.getElementById("studentsListPage");
      if (container) {
        container.innerHTML = '<p style="text-align: center; color: var(--color-red-500); padding: 2rem;">Failed to load students.</p>';
      }
    }
  }

  adminLogout() {
    this.isAdmin = false;
    this.adminToken = null;

    const loginSection = document.getElementById("adminLoginSection");
    const dashboardSection = document.getElementById("adminDashboardSection");

    if (loginSection) loginSection.style.display = "block";
    if (dashboardSection) dashboardSection.style.display = "none";
    
    // Hide admin-only elements
    document.querySelectorAll('.admin-only').forEach(el => {
      el.style.display = 'none';
    });

    this.showToast("Logged out successfully", "info");
  }

  async resetDatabase() {
    if (!confirm("Are you sure you want to reset the entire database? This action cannot be undone!")) {
      return;
    }

    try {
      const response = await fetch("/web/reset_database", {
        method: "POST",
        headers: {
          "Authorization": `Bearer ${this.adminToken}`,
          "Content-Type": "application/json",
        },
      });

      if (response.ok) {
        const data = await response.json();
        this.showToast("Database reset successfully!", "success");
        await this.refreshData();
      } else {
        const errorData = await response.json().catch(() => ({}));
        const msg = errorData?.detail || 'Failed to reset database';
        this.showToast(`Failed to reset database: ${msg}`, "error");
      }
    } catch (error) {
      console.error("Reset database error:", error);
      this.showToast("Error resetting database", "error");
    }
  }

  async deleteAllFaces() {
    if (!confirm("Are you sure you want to delete all enrolled faces? This will require retraining the model.")) {
      return;
    }

    try {
      const response = await fetch("/web/delete_faces", {
        method: "POST",
        headers: {
          "Authorization": `Bearer ${this.adminToken}`,
          "Content-Type": "application/json",
        },
      });

      if (response.ok) {
        const data = await response.json();
        this.showToast("All faces deleted successfully!", "success");
      } else {
        const errorData = await response.json().catch(() => ({}));
        const msg = errorData?.detail || 'Failed to delete faces';
        this.showToast(`Failed to delete faces: ${msg}`, "error");
      }
    } catch (error) {
      console.error("Delete faces error:", error);
      this.showToast("Error deleting faces", "error");
    }
  }

  async deleteAttendanceRecords() {
    if (!confirm("Are you sure you want to delete all attendance records?")) {
      return;
    }

    try {
      const response = await fetch("/web/delete_attendance", {
        method: "POST",
        headers: {
          "Authorization": `Bearer ${this.adminToken}`,
          "Content-Type": "application/json",
        },
      });

      if (response.ok) {
        const data = await response.json();
        this.showToast(data.message || "All attendance records deleted successfully!", "success");
        await this.refreshData();
      } else {
        const errorData = await response.json().catch(() => ({}));
        const msg = errorData?.detail || 'Failed to delete attendance records';
        this.showToast(`Failed to delete attendance records: ${msg}`, "error");
      }
    } catch (error) {
      console.error("Delete attendance records error:", error);
      this.showToast("Error deleting attendance records", "error");
    }
  }
}

// Initialize the application
const app = new SmartAttendanceApp();

// Add some nice hover effects and animations
document.addEventListener("DOMContentLoaded", () => {
  // Add floating animation to hero elements
  const heroElements = document.querySelectorAll(".hero-content > *");
  heroElements.forEach((el, index) => {
    el.style.animationDelay = `${index * 0.2}s`;
    el.classList.add("fade-in-up");
  });

  // Add stagger animation to navigation cards
  const navCards = document.querySelectorAll(".nav-card");
  navCards.forEach((card, index) => {
    card.style.animationDelay = `${index * 0.1}s`;
    card.classList.add("fade-in-up");
  });
});

// Clean up resources when page is closed or refreshed
window.addEventListener("beforeunload", () => {
  app.releaseAllCameraStreams();
});

// Handle visibility change to release cameras when tab is hidden
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    app.releaseAllCameraStreams();
  }
});

// CSS animations
const style = document.createElement("style");
style.textContent = `
    @keyframes fade-in-up {
        from {
            opacity: 0;
            transform: translateY(30px);
        }
        to {
            opacity: 1;
            transform: translateY(0);
        }
    }
    
    .fade-in-up {
        animation: fade-in-up 0.6s ease forwards;
    }
    
    @keyframes toastSlideOut {
        to {
            opacity: 0;
            transform: translateX(100%);
        }
    }
`;
document.head.appendChild(style);
