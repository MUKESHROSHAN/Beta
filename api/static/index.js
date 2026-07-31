document.addEventListener('DOMContentLoaded', () => {
    // --- Global State ---
    function parseUTCDate(dateStr) {
        if (!dateStr) return null;
        const normalized = /Z|[+-]\d{2}:?\d{2}$/.test(dateStr) ? dateStr : dateStr + 'Z';
        return new Date(normalized);
    }
    let logPollInterval = null;
    let statusPollInterval = null;
    let lastLogId = 0;
    let currentConsoleUserId = null;
    let hasResume = false;
    let allJobs = [];
    let activeJobFilter = 'all';
    
    // --- Auth Check & Toggles ---
    const loginOverlay = document.getElementById('login-overlay');
    const loginForm = document.getElementById('login-form');
    const registerForm = document.getElementById('register-form');
    
    const loginUsernameInput = document.getElementById('login-username');
    const loginPasswordInput = document.getElementById('login-password');
    const loginError = document.getElementById('login-error');
    
    const registerUsernameInput = document.getElementById('register-username');
    const registerPasswordInput = document.getElementById('register-password');
    const registerError = document.getElementById('register-error');
    
    const toggleToRegister = document.getElementById('toggle-to-register');
    const toggleToLogin = document.getElementById('toggle-to-login');
    
    const menuLogout = document.getElementById('menu-logout');
    const appUsernameDisplay = document.getElementById('app-username-display');
    const btnDeleteAccount = document.getElementById('btn-delete-account');

    // Google Sign-In Elements
    const googleOfficialBtnContainer = document.getElementById('google-official-btn-container');
    const btnGoogleFallback = document.getElementById('btn-google-fallback');
    const googleConfigModal = document.getElementById('google-config-modal');
    const btnCloseGoogleConfig = document.getElementById('btn-close-google-config');
    const btnCancelGoogleDemo = document.getElementById('btn-cancel-google-demo');
    const btnSubmitGoogleDemo = document.getElementById('btn-submit-google-demo');
    const googleDemoEmail = document.getElementById('google-demo-email');
    const googleDemoError = document.getElementById('google-demo-error');

    // Initialize Flatpickr custom dark calendar
    if (typeof flatpickr !== 'undefined') {
        flatpickr("#prof-dob", {
            dateFormat: "Y-m-d",
            allowInput: true
        });
    }

    // --- Google Sign-In Logic ---
    let googleClientId = "";

    // Fetch auth config
    fetch('/api/auth/config')
        .then(res => res.json())
        .then(data => {
            googleClientId = data.google_client_id;
            if (googleClientId) {
                initGoogleSignIn(googleClientId);
            } else {
                console.log("Google Sign-In is running in simulation/fallback mode. Configure GOOGLE_CLIENT_ID in your .env file to enable live sign-in.");
            }
        })
        .catch(err => console.error("Error fetching auth config:", err));

    function initGoogleSignIn(clientId) {
        if (window.google) {
            google.accounts.id.initialize({
                client_id: clientId,
                callback: handleGoogleCredentialResponse
            });
            
            if (googleOfficialBtnContainer) {
                google.accounts.id.renderButton(
                    googleOfficialBtnContainer,
                    { theme: "outline", size: "large", width: 340 }
                );
                googleOfficialBtnContainer.classList.remove('hidden');
                
                if (btnGoogleFallback) {
                    btnGoogleFallback.classList.add('hidden');
                }
            }
        } else {
            // Retry in 100ms
            setTimeout(() => initGoogleSignIn(clientId), 100);
        }
    }

    function handleGoogleCredentialResponse(response) {
        const credential = response.credential;
        fetch('/api/auth/google', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ credential })
        })
        .then(res => {
            if (!res.ok) throw new Error("Google login verification failed.");
            return res.json();
        })
        .then(data => {
            localStorage.setItem('isAuthenticated', 'true');
            localStorage.setItem('userId', data.user_id);
            localStorage.setItem('username', data.username);
            loginError.classList.add('hidden');
            checkAuth();
        })
        .catch(err => {
            loginError.textContent = err.message;
            loginError.classList.remove('hidden');
        });
    }

    // Fallback/Simulation Modal Event Listeners
    if (btnGoogleFallback) {
        btnGoogleFallback.addEventListener('click', () => {
            if (googleConfigModal) {
                googleConfigModal.classList.remove('hidden');
                if (googleDemoError) {
                    googleDemoError.classList.add('hidden');
                }
            }
        });
    }

    if (btnCloseGoogleConfig) {
        btnCloseGoogleConfig.addEventListener('click', () => {
            if (googleConfigModal) {
                googleConfigModal.classList.add('hidden');
            }
        });
    }

    if (btnCancelGoogleDemo) {
        btnCancelGoogleDemo.addEventListener('click', () => {
            if (googleConfigModal) {
                googleConfigModal.classList.add('hidden');
            }
        });
    }

    if (btnSubmitGoogleDemo) {
        btnSubmitGoogleDemo.addEventListener('click', () => {
            const email = googleDemoEmail.value.trim();
            if (!email || !email.includes('@')) {
                if (googleDemoError) {
                    googleDemoError.textContent = "Please enter a valid email address.";
                    googleDemoError.classList.remove('hidden');
                }
                return;
            }

            btnSubmitGoogleDemo.disabled = true;
            btnSubmitGoogleDemo.textContent = "Logging in...";

            fetch('/api/auth/google-demo', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ email })
            })
            .then(res => {
                if (!res.ok) throw new Error("Demo login simulation failed.");
                return res.json();
            })
            .then(data => {
                localStorage.setItem('isAuthenticated', 'true');
                localStorage.setItem('userId', data.user_id);
                localStorage.setItem('username', data.username);
                
                if (googleConfigModal) {
                    googleConfigModal.classList.add('hidden');
                }
                checkAuth();
            })
            .catch(err => {
                if (googleDemoError) {
                    googleDemoError.textContent = err.message;
                    googleDemoError.classList.remove('hidden');
                }
            })
            .finally(() => {
                btnSubmitGoogleDemo.disabled = false;
                btnSubmitGoogleDemo.textContent = "Proceed to Login";
            });
        });
    }

    // Toggle Forms
    toggleToRegister.addEventListener('click', () => {
        loginForm.classList.add('hidden');
        if (registerSuccessView) registerSuccessView.classList.add('hidden');
        registerForm.classList.remove('hidden');
        loginError.classList.add('hidden');
    });

    toggleToLogin.addEventListener('click', () => {
        registerForm.classList.add('hidden');
        if (registerSuccessView) registerSuccessView.classList.add('hidden');
        loginForm.classList.remove('hidden');
        registerError.classList.add('hidden');
    });

    function checkAuth() {
        const isAuth = localStorage.getItem('isAuthenticated') === 'true';
        const userId = localStorage.getItem('userId');
        console.log('[Auth Audit] Checking Auth status. isAuthenticated:', isAuth, 'userId:', userId);

        if (isAuth && userId) {
            console.log('[Auth Audit] Valid session detected. Hiding login overlay and initializing dashboard.');
            loginOverlay.classList.add('hidden');
            appUsernameDisplay.textContent = localStorage.getItem('username') || 'User';
            initialize();
        } else {
            console.log('[Auth Audit] No active session. Showing login overlay.');
            loginOverlay.classList.remove('hidden');
            appUsernameDisplay.textContent = 'Guest';
            cleanupPolls();
        }
    }

    function cleanupPolls() {
        if (statusPollInterval) clearInterval(statusPollInterval);
        if (logPollInterval) clearInterval(logPollInterval);
    }

    // Login Submission
    loginForm.addEventListener('submit', (e) => {
        e.preventDefault();
        const username = loginUsernameInput.value.trim();
        const password = loginPasswordInput.value.trim();

        console.log('[Auth Audit] Login form submitted for username:', username);

        fetch('/api/auth/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, password })
        })
        .then(async res => {
            const data = await res.json().catch(() => ({}));
            if (!res.ok) {
                const errMsg = data.detail || "Invalid username or password";
                console.warn('[Auth Audit] Login endpoint returned error status:', res.status, errMsg);
                throw new Error(errMsg);
            }
            return data;
        })
        .then(data => {
            console.log('[Auth Audit] Login successful for:', data.username, 'Assigned Token:', data.user_id);
            localStorage.setItem('isAuthenticated', 'true');
            localStorage.setItem('userId', data.user_id);
            localStorage.setItem('username', data.username);
            loginError.classList.add('hidden');
            loginUsernameInput.value = '';
            loginPasswordInput.value = '';
            checkAuth();
        })
        .catch(err => {
            console.error('[Auth Audit] Login error:', err.message);
            loginError.textContent = err.message;
            loginError.classList.remove('hidden');
        });
    });

    const registerSuccessView = document.getElementById('register-success-view');
    const displayBetaCode = document.getElementById('display-beta-code');
    const btnBetaToLogin = document.getElementById('btn-beta-to-login');

    if (btnBetaToLogin) {
        btnBetaToLogin.onclick = () => {
            if (registerSuccessView) registerSuccessView.classList.add('hidden');
            if (registerForm) registerForm.classList.add('hidden');
            if (loginForm) loginForm.classList.remove('hidden');
        };
    }

    function updatePwRule(elementId, isMet, labelText) {
        const el = document.getElementById(elementId);
        if (!el) return;
        if (isMet) {
            el.style.color = '#10b981';
            el.innerHTML = `<i class="ri-checkbox-circle-fill"></i> ${labelText}`;
        } else {
            el.style.color = '#6b7280';
            el.innerHTML = `<i class="ri-close-circle-line"></i> ${labelText}`;
        }
    }

    if (registerPasswordInput) {
        registerPasswordInput.addEventListener('input', () => {
            const val = registerPasswordInput.value;
            const hasLen = val.length >= 8;
            const hasUpper = /[A-Z]/.test(val);
            const hasLower = /[a-z]/.test(val);
            const hasDigit = /[0-9]/.test(val);
            const hasSpecial = /[!@#$%^&*()_+\-=\[\]{}|;:,.<>?]/.test(val);

            updatePwRule('pw-rule-length', hasLen, '8+ characters long');
            updatePwRule('pw-rule-upper', hasUpper, 'At least 1 uppercase letter (A-Z)');
            updatePwRule('pw-rule-lower', hasLower, 'At least 1 lowercase letter (a-z)');
            updatePwRule('pw-rule-digit', hasDigit, 'At least 1 number (0-9)');
            updatePwRule('pw-rule-special', hasSpecial, 'At least 1 special char (!@#$%^&*)');
        });
    }

    // Register Submission
    registerForm.addEventListener('submit', (e) => {
        e.preventDefault();
        const username = registerUsernameInput.value.trim();
        const password = registerPasswordInput.value.trim();

        console.log('[Auth Audit] Register form submitted for username:', username);

        fetch('/api/auth/register', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, password })
        })
        .then(async res => {
            const data = await res.json().catch(() => ({}));
            if (!res.ok) {
                const errMsg = data.detail || "Username already taken or invalid details";
                console.warn('[Auth Audit] Register endpoint returned error status:', res.status, errMsg);
                throw new Error(errMsg);
            }
            return data;
        })
        .then(data => {
            console.log('[Auth Audit] Registration submitted. Beta Code:', data.beta_code, 'Status:', data.status);
            registerError.classList.add('hidden');
            registerUsernameInput.value = '';
            registerPasswordInput.value = '';
            
            // Show Beta Approval Code success view
            if (registerForm) registerForm.classList.add('hidden');
            if (displayBetaCode) displayBetaCode.textContent = data.beta_code || 'BETA-ACC-APPROVED';
            if (registerSuccessView) registerSuccessView.classList.remove('hidden');
        })
        .catch(err => {
            console.error('[Auth Audit] Register error:', err.message);
            registerError.textContent = err.message;
            registerError.classList.remove('hidden');
        });
    });

    menuLogout.addEventListener('click', (e) => {
        e.preventDefault();
        localStorage.removeItem('isAuthenticated');
        localStorage.removeItem('userId');
        localStorage.removeItem('username');
        
        // Reset logs console state on logout
        lastLogId = 0;
        if (liveConsole) {
            liveConsole.innerHTML = '<div class="terminal-line system-msg">> System ready. Configure profile and credentials to run automation.</div>';
        }
        
        checkAuth();
    });

    if (btnDeleteAccount) {
        btnDeleteAccount.addEventListener('click', () => {
            const confirmed = confirm(
                "Are you sure you want to permanently delete your account?\n\n" +
                "This will erase all your profile data, settings, platform credentials, job application history, and uploaded resume files from our system. This action cannot be undone."
            );
            if (!confirmed) return;
            
            btnDeleteAccount.disabled = true;
            btnDeleteAccount.innerHTML = '<i class="ri-loader-4-line ri-spin"></i> Deleting...';
            
            authFetch('/api/auth/delete', { method: 'POST' })
                .then(res => {
                    if (!res.ok) {
                        return res.json().then(err => { throw new Error(err.detail || 'Failed to delete account'); });
                    }
                    return res.json();
                })
                .then(data => {
                    alert("Your account has been deleted successfully.");
                    localStorage.removeItem('isAuthenticated');
                    localStorage.removeItem('userId');
                    localStorage.removeItem('username');
                    checkAuth();
                })
                .catch(err => {
                    alert("Error: " + err.message);
                    btnDeleteAccount.disabled = false;
                    btnDeleteAccount.innerHTML = '<i class="ri-delete-bin-line"></i> Delete Account Permanently';
                });
        });
    }

    // --- Authenticated API Fetch Wrapper ---
    function authFetch(url, options = {}) {
        const userId = localStorage.getItem('userId');
        if (!options.headers) {
            options.headers = {};
        }
        if (userId) {
            options.headers['X-User-Id'] = userId;
        }
        return fetch(url, options).then(res => {
            if (res.status === 401 && !url.includes('/api/auth/')) {
                console.warn('[Auth Guard] 401 Unauthorized on:', url, '- Invalidating session and redirecting to Login overlay.');
                localStorage.removeItem('isAuthenticated');
                localStorage.removeItem('userId');
                localStorage.removeItem('username');
                if (loginError) {
                    loginError.textContent = "Session expired or invalid token. Please sign in again.";
                    loginError.classList.remove('hidden');
                }
                checkAuth();
            }
            return res;
        });
    }
    
    // --- Page Elements ---
    const menuDash = document.getElementById('menu-dash');
    const menuProfile = document.getElementById('menu-profile');
    const menuSettings = document.getElementById('menu-settings');
    const menuJobs = document.getElementById('menu-jobs');
    
    const sectDash = document.getElementById('sect-dashboard');
    const sectProfile = document.getElementById('sect-profile');
    const sectSettings = document.getElementById('sect-settings');
    const sectJobs = document.getElementById('sect-jobs');
    const pageHeading = document.getElementById('page-title-heading');
    
    // Status Badge
    const statusBadge = document.getElementById('status-badge');
    const naukriAccountDisplay = document.getElementById('naukri-account-display');
    const linkedinAccountDisplay = document.getElementById('linkedin-account-display');
    
    // Stats Counter
    const statScraped = document.getElementById('stat-scraped');
    const statMatched = document.getElementById('stat-matched');
    const statApplied = document.getElementById('stat-applied');
    const statFailed = document.getElementById('stat-failed');
    
    // Controls
    const btnStartRun = document.getElementById('btn-start-run');
    const btnStopRun = document.getElementById('btn-stop-run');
    const btnClearTerminal = document.getElementById('btn-clear-terminal');
    const btnCopyTerminal = document.getElementById('btn-copy-terminal');
    const liveConsole = document.getElementById('live-console');
    const terminalCardContainer = document.getElementById('terminal-card-container');
    
    // Resume Manager
    const resumeFileInput = document.getElementById('resume-file-input');
    const btnSelectResume = document.getElementById('btn-select-resume');
    const btnSyncNaukri = document.getElementById('btn-sync-profile') || document.getElementById('btn-sync-naukri');
    const resumeBadge = document.getElementById('resume-badge');
    
    // Interactive Terminal Elements
    const terminalInput = document.getElementById('terminal-input');
    const btnSendTerminal = document.getElementById('btn-send-terminal');
    const terminalSearchInput = document.getElementById('terminal-search-input');
    const terminalScrollLockBadge = document.getElementById('terminal-scroll-lock-badge');
    const terminalQuickOptionsContainer = document.getElementById('terminal-quick-options-container');
    const terminalFiltersRow = document.getElementById('terminal-filters-row');
    
    // Forms
    const profileForm = document.getElementById('profile-form');
    const settingsForm = document.getElementById('settings-form');
    const credsForm = document.getElementById('creds-form');
    
    // Work Experience Card Container and Button
    const experiencesContainer = document.getElementById('experiences-container');
    const btnAddExperience = document.getElementById('btn-add-experience');
    
    // Domain Container, Modal, and Button
    const domainsContainer = document.getElementById('domains-container');
    const btnAddDomain = document.getElementById('btn-add-domain');
    
    // Domain Modal Elements
    const domainModal = document.getElementById('domain-modal');
    const btnCloseDomain = document.getElementById('btn-close-domain');
    const btnCancelDomain = document.getElementById('btn-cancel-domain');
    const btnSaveDomain = document.getElementById('btn-save-domain');
    const domainModalTitle = document.getElementById('domain-modal-title');
    const modalDomainName = document.getElementById('modal-domain-name');
    const modalDomainYears = document.getElementById('modal-domain-years');
    
    // Job Experience Modal Elements
    const experienceModal = document.getElementById('experience-modal');
    const btnCloseExperience = document.getElementById('btn-close-experience');
    const btnCancelExperience = document.getElementById('btn-cancel-experience');
    const btnSaveExperience = document.getElementById('btn-save-experience');
    const expModalTitle = document.getElementById('experience-modal-title');
    const expEndContainer = document.getElementById('modal-exp-end-container');
    
    // Jobs Table & Modal
    const jobsTableBodyEasy = document.getElementById('jobs-table-body-easy');
    const jobsTableBodyComp = document.getElementById('jobs-table-body-comp');
    const screenshotModal = document.getElementById('screenshot-modal');
    const screenshotViewer = document.getElementById('screenshot-viewer');
    const btnCloseScreenshot = document.getElementById('btn-close-screenshot');

    // --- Sidebar Menu Router ---
    const menuTemplates = document.getElementById('menu-templates');
    const sectTemplates = document.getElementById('sect-templates');
    const menuAnalytics = document.getElementById('menu-analytics');
    const menuIntegrations = document.getElementById('menu-integrations');
    const menuLogs = document.getElementById('menu-logs');

    const menuMap = [
        { btn: menuDash, sect: sectDash, title: 'Mission Control' },
        { btn: menuProfile, sect: sectProfile, title: 'Identity Forge Configuration' },
        { btn: menuSettings, sect: sectSettings, title: 'Forge Settings' },
        { btn: menuJobs, sect: sectJobs, title: 'Quest Log' }
    ];

    const pageSubtitle = document.getElementById('page-title-subtitle');

    if (menuTemplates && sectTemplates) {
        menuMap.push({ btn: menuTemplates, sect: sectTemplates, title: 'Resume Forge' });
    }

    const selectJobFilter = document.getElementById('select-job-filter');

    function navigateToSection(targetHash) {
        const hash = targetHash || window.location.hash || '#dashboard';
        const matchingItem = menuMap.find(item => item.btn && item.btn.getAttribute('href') === hash) || menuMap[0];
        
        // Hide all main sections & deactivate all sidebar items
        document.querySelectorAll('.content-scroll-container > section').forEach(s => s.classList.remove('active'));
        document.querySelectorAll('.sidebar-menu .menu-item').forEach(m => m.classList.remove('active'));

        if (matchingItem) {
            if (matchingItem.btn) matchingItem.btn.classList.add('active');
            if (matchingItem.sect) matchingItem.sect.classList.add('active');
            if (pageHeading) pageHeading.textContent = matchingItem.title;

            // Always scroll page container back to the top now that the active section is visible
            const scrollContainer = document.querySelector('.content-scroll-container');
            if (scrollContainer) {
                scrollContainer.scrollTop = 0;
            }

            if (matchingItem.scrollTo) {
                setTimeout(() => {
                    const el = document.getElementById(matchingItem.scrollTo);
                    if (el) el.scrollIntoView({ behavior: 'smooth' });
                }, 100);
            }

            if (matchingItem.btn === menuTemplates) {
                if (pageSubtitle) {
                    pageSubtitle.textContent = 'Create ATS-friendly resumes, optimize them for every job description, generate cover letters, and export professional documents.';
                    pageSubtitle.style.display = 'block';
                }
                initResumeForgeUI();
            } else {
                if (pageSubtitle) pageSubtitle.style.display = 'none';
            }

            if (matchingItem.btn === menuJobs) {
                if (selectJobFilter) selectJobFilter.value = activeJobFilter;
                fetchJobs();
            }
        }
    }

    menuMap.forEach(item => {
        if (!item.btn) return;
        item.btn.addEventListener('click', (e) => {
            const href = item.btn.getAttribute('href');
            if (href && href.startsWith('#')) {
                e.preventDefault();
                window.location.hash = href;
                navigateToSection(href);
            }
        });
    });


    // ==========================================
    // QUEST SCHEDULER & LIVE CLOCK MODULE
    // ==========================================
    let use24HourClockFormat = false;

    function updateHeaderClock() {
        const dateElem = document.getElementById('clock-date-display');
        const timeElem = document.getElementById('clock-time-display');
        const formatBadge = document.getElementById('clock-format-badge');
        if (!dateElem || !timeElem) return;

        const now = new Date();
        const days = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
        const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

        const dayName = days[now.getDay()];
        const dateNum = now.getDate();
        const monthName = months[now.getMonth()];
        const year = now.getFullYear();

        dateElem.textContent = `${dayName} ${dateNum} ${monthName} ${year}`;

        let hours = now.getHours();
        const minutes = String(now.getMinutes()).padStart(2, '0');
        const seconds = String(now.getSeconds()).padStart(2, '0');

        if (use24HourClockFormat) {
            const hrsStr = String(hours).padStart(2, '0');
            timeElem.innerHTML = `${hrsStr}:${minutes}:${seconds} <span id="clock-tz-display" style="color: var(--text-secondary); font-size: 10px;">Asia/Kolkata</span>`;
            if (formatBadge) formatBadge.textContent = '24H';
        } else {
            const ampm = hours >= 12 ? 'PM' : 'AM';
            hours = hours % 12;
            hours = hours ? hours : 12;
            const hrsStr = String(hours).padStart(2, '0');
            timeElem.innerHTML = `${hrsStr}:${minutes}:${seconds} ${ampm} <span id="clock-tz-display" style="color: var(--text-secondary); font-size: 10px;">Asia/Kolkata</span>`;
            if (formatBadge) formatBadge.textContent = '12H';
        }
    }

    const clockWidget = document.getElementById('header-datetime-widget');
    if (clockWidget) {
        clockWidget.onclick = () => {
            use24HourClockFormat = !use24HourClockFormat;
            updateHeaderClock();
        };
    }
    setInterval(updateHeaderClock, 1000);
    updateHeaderClock();

    function showToastNotification(msg, type = 'info') {
        let container = document.getElementById('toast-notification-container');
        if (!container) {
            container = document.createElement('div');
            container.id = 'toast-notification-container';
            container.style.cssText = 'position: fixed; top: 20px; right: 20px; z-index: 9999; display: flex; flex-direction: column; gap: 10px; pointer-events: none;';
            document.body.appendChild(container);
        }

        const toast = document.createElement('div');
        const bg = type === 'error' ? 'rgba(239, 68, 68, 0.9)' : type === 'success' ? 'rgba(16, 185, 129, 0.9)' : 'rgba(124, 58, 237, 0.9)';
        toast.style.cssText = `background: ${bg}; color: #ffffff; padding: 12px 20px; border-radius: 8px; font-size: 13px; font-weight: 600; box-shadow: 0 10px 25px rgba(0,0,0,0.3); backdrop-filter: blur(8px); transition: all 300ms ease; opacity: 0; transform: translateY(-10px); pointer-events: auto;`;
        toast.innerHTML = `<i class="ri-information-line" style="margin-right: 6px;"></i> ${msg}`;

        container.appendChild(toast);
        setTimeout(() => {
            toast.style.opacity = '1';
            toast.style.transform = 'translateY(0)';
        }, 10);

        setTimeout(() => {
            toast.style.opacity = '0';
            toast.style.transform = 'translateY(-10px)';
            setTimeout(() => toast.remove(), 300);
        }, 4000);
    }

    function updateSchedulerDashboardCard(config) {
        const badge = document.getElementById('sched-dash-status-badge');
        const statusElem = document.getElementById('sched-dash-status');
        const nextElem = document.getElementById('sched-dash-next');
        const lastElem = document.getElementById('sched-dash-last');
        const recurringElem = document.getElementById('sched-dash-recurring');

        if (!config) return;

        const isEnabled = config.enabled;
        const statusText = isEnabled ? 'Scheduled Mode is ON' : 'Manual Control';

        if (badge) {
            badge.textContent = statusText;
            if (isEnabled) {
                badge.style.background = 'rgba(16, 185, 129, 0.15)';
                badge.style.color = '#10b981';
                badge.style.borderColor = 'rgba(16, 185, 129, 0.3)';
            } else {
                badge.style.background = 'rgba(239, 68, 68, 0.15)';
                badge.style.color = '#ef4444';
                badge.style.borderColor = 'rgba(239, 68, 68, 0.3)';
            }
        }

        if (statusElem) statusElem.textContent = statusText;

        if (nextElem) {
            if (isEnabled && config.next_run) {
                const dt = parseUTCDate(config.next_run);
                nextElem.textContent = dt ? dt.toLocaleString() : 'Manual Mode';
            } else {
                nextElem.textContent = 'Manual Mode';
            }
        }

        if (lastElem) {
            if (config.last_run) {
                const dt = parseUTCDate(config.last_run);
                lastElem.textContent = dt ? dt.toLocaleString() : 'Never';
            } else {
                lastElem.textContent = 'Never';
            }
        }

        if (recurringElem) {
            const st = (config.schedule_type || 'manual').toUpperCase();
            recurringElem.textContent = st;
        }
    }

    function fetchSchedulerConfig() {
        authFetch('/api/scheduler/config')
            .then(res => {
                if (!res.ok) throw new Error(`HTTP error ${res.status}`);
                return res.json();
            })
            .then(config => {
                window.currentSchedulerConfig = config;
                
                const enableToggle = document.getElementById('sched-enable-toggle');
                if (enableToggle) enableToggle.checked = config.enabled || false;

                const typeSelect = document.getElementById('sched-type-select');
                if (typeSelect) typeSelect.value = config.schedule_type || 'manual';

                const runDate = document.getElementById('sched-run-date');
                if (runDate && config.run_date) runDate.value = config.run_date;

                const runTime = document.getElementById('sched-run-time');
                if (runTime && config.run_time) runTime.value = config.run_time;

                const tzSelect = document.getElementById('sched-timezone-select');
                if (tzSelect && config.timezone) tzSelect.value = config.timezone;

                const retryEnable = document.getElementById('sched-retry-enable');
                if (retryEnable) retryEnable.checked = config.retry_enabled || false;

                const retryCount = document.getElementById('sched-retry-count');
                if (retryCount) retryCount.value = config.retry_count || 3;

                const retryDelay = document.getElementById('sched-retry-delay');
                if (retryDelay) retryDelay.value = config.retry_delay || 5;

                const optHeadless = document.getElementById('sched-opt-headless');
                if (optHeadless) optHeadless.checked = config.run_headless ?? true;

                const optResumeSync = document.getElementById('sched-opt-resume-sync');
                if (optResumeSync) optResumeSync.checked = config.resume_sync || false;

                const optIdentity = document.getElementById('sched-opt-identity-refresh');
                if (optIdentity) optIdentity.checked = config.identity_refresh || false;

                const optResumeGen = document.getElementById('sched-opt-resume-gen');
                if (optResumeGen) optResumeGen.checked = config.resume_generation || false;

                const optCoverGen = document.getElementById('sched-opt-cover-gen');
                if (optCoverGen) optCoverGen.checked = config.cover_letter_generation || false;

                const optPortalSync = document.getElementById('sched-opt-portal-sync');
                if (optPortalSync) optPortalSync.checked = config.portal_sync || false;

                const optAiMatching = document.getElementById('sched-opt-ai-matching');
                if (optAiMatching) optAiMatching.checked = config.ai_matching ?? true;

                const optAutoApply = document.getElementById('sched-opt-auto-apply');
                if (optAutoApply) optAutoApply.checked = config.auto_apply ?? true;

                const optNotifications = document.getElementById('sched-opt-notifications');
                if (optNotifications) optNotifications.checked = config.notifications ?? true;

                const behLogin = document.getElementById('sched-beh-login-run');
                if (behLogin) behLogin.checked = config.run_immediately_after_login || false;

                const behPreventDups = document.getElementById('sched-beh-prevent-dups');
                if (behPreventDups) behPreventDups.checked = config.prevent_duplicate_runs ?? true;

                const behSkipRunning = document.getElementById('sched-beh-skip-running');
                if (behSkipRunning) behSkipRunning.checked = config.skip_if_running ?? true;

                updateSchedulerDashboardCard(config);
            })
            .catch(err => console.error('Failed to load scheduler config:', err));
    }

    function saveSchedulerConfig(e) {
        if (e) e.preventDefault();
        const payload = {
            enabled: document.getElementById('sched-enable-toggle')?.checked || false,
            schedule_type: document.getElementById('sched-type-select')?.value || 'manual',
            run_date: document.getElementById('sched-run-date')?.value || null,
            run_time: document.getElementById('sched-run-time')?.value || '20:30',
            timezone: document.getElementById('sched-timezone-select')?.value || 'Asia/Kolkata',
            time_format: use24HourClockFormat ? '24h' : '12h',
            retry_enabled: document.getElementById('sched-retry-enable')?.checked || false,
            retry_count: parseInt(document.getElementById('sched-retry-count')?.value || '3'),
            retry_delay: parseInt(document.getElementById('sched-retry-delay')?.value || '5'),
            run_headless: document.getElementById('sched-opt-headless')?.checked ?? true,
            resume_sync: document.getElementById('sched-opt-resume-sync')?.checked || false,
            identity_refresh: document.getElementById('sched-opt-identity-refresh')?.checked || false,
            resume_generation: document.getElementById('sched-opt-resume-gen')?.checked || false,
            cover_letter_generation: document.getElementById('sched-opt-cover-gen')?.checked || false,
            portal_sync: document.getElementById('sched-opt-portal-sync')?.checked || false,
            ai_matching: document.getElementById('sched-opt-ai-matching')?.checked ?? true,
            auto_apply: document.getElementById('sched-opt-auto-apply')?.checked ?? true,
            notifications: document.getElementById('sched-opt-notifications')?.checked ?? true,
            run_immediately_after_login: document.getElementById('sched-beh-login-run')?.checked || false,
            prevent_duplicate_runs: document.getElementById('sched-beh-prevent-dups')?.checked ?? true,
            skip_if_running: document.getElementById('sched-beh-skip-running')?.checked ?? true
        };

        authFetch('/api/scheduler/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        })
        .then(res => res.json())
        .then(updatedConfig => {
            window.currentSchedulerConfig = updatedConfig;
            updateSchedulerDashboardCard(updatedConfig);
            showToastNotification('Quest Scheduler settings saved successfully!', 'success');
            fetchSchedulerHistory();
        })
        .catch(err => {
            console.error(err);
            showToastNotification('Failed to save Quest Scheduler settings.', 'error');
        });
    }

    function fetchSchedulerHistory() {
        const tbody = document.getElementById('sched-history-tbody');
        if (!tbody) return;

        authFetch('/api/scheduler/history')
            .then(res => {
                if (!res.ok) throw new Error(`HTTP error ${res.status}`);
                return res.json();
            })
            .then(logs => {
                if (!logs || !Array.isArray(logs) || logs.length === 0) {
                    tbody.innerHTML = '<tr><td colspan="7" style="text-align: center; color: var(--text-secondary); padding: 20px;">No execution history recorded yet.</td></tr>';
                    return;
                }
                tbody.innerHTML = logs.map(l => {
                    const startedDt = parseUTCDate(l.started_at);
                    const started = startedDt ? startedDt.toLocaleString() : '--';
                    const statusColor = l.status === 'Completed' ? '#10b981' : l.status === 'Running' ? '#a855f7' : '#ef4444';
                    return `
                        <tr>
                            <td><span style="font-weight: 600; color: var(--accent-light);">${l.trigger_type}</span></td>
                            <td style="font-size: 12px;">${started}</td>
                            <td style="font-family: monospace; font-size: 12px;">${l.duration || '--'}</td>
                            <td>${l.jobs_found}</td>
                            <td>${l.jobs_matched}</td>
                            <td>${l.jobs_applied}</td>
                            <td><span style="color: ${statusColor}; font-weight: 600;">${l.status}</span></td>
                        </tr>
                    `;
                }).join('');
            })
            .catch(err => console.error('Failed to load scheduler history:', err));
    }

    const questSchedForm = document.getElementById('quest-scheduler-form');
    if (questSchedForm) {
        questSchedForm.onsubmit = saveSchedulerConfig;
    }
    const btnCancelSched = document.getElementById('btn-cancel-sched-config');
    if (btnCancelSched) {
        btnCancelSched.onclick = fetchSchedulerConfig;
    }
    const btnRefreshSchedHist = document.getElementById('btn-refresh-sched-history');
    if (btnRefreshSchedHist) {
        btnRefreshSchedHist.onclick = fetchSchedulerHistory;
    }
    const btnGotoSchedSettings = document.getElementById('btn-goto-scheduler-settings');
    if (btnGotoSchedSettings) {
        btnGotoSchedSettings.onclick = () => {
            const menuSettings = document.getElementById('menu-settings');
            if (menuSettings) menuSettings.click();
            setTimeout(() => {
                const targetCard = document.getElementById('card-quest-scheduler-settings');
                if (targetCard) targetCard.scrollIntoView({ behavior: 'smooth' });
            }, 100);
        };
    }

    const toggleEnableSched = document.getElementById('sched-enable-toggle');
    if (toggleEnableSched) {
        toggleEnableSched.onchange = (e) => {
            authFetch('/api/scheduler/toggle', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ enabled: e.target.checked })
            })
            .then(res => res.json())
            .then(updated => {
                updateSchedulerDashboardCard(updated);
                showToastNotification(`Quest Scheduler ${updated.enabled ? 'Enabled' : 'Disabled'}.`, 'info');
            });
        };
    }

    // Hash-based routing synchronization
    function handleHashRoute() {
        navigateToSection(window.location.hash);
    }
    window.addEventListener('hashchange', handleHashRoute);
    
    // Execute first Auth Verification
    checkAuth();
    navigateToSection(window.location.hash);
    fetchSchedulerConfig();
    fetchSchedulerHistory();

    // Stats Cards & Dropdown Filter Elements
    const cardScraped = document.getElementById('card-scraped');
    const cardMatched = document.getElementById('card-matched');
    const cardApplied = document.getElementById('card-applied');
    const cardFailed = document.getElementById('card-failed');

    // Helper to programmatically navigate to a section
    function navigateToTab(targetBtn) {
        const targetItem = menuMap.find(i => i.btn === targetBtn);
        if (targetItem && targetItem.btn) {
            const href = targetItem.btn.getAttribute('href');
            if (href) {
                window.location.hash = href;
                navigateToSection(href);
            }
        }
    }

    if (cardScraped) {
        cardScraped.addEventListener('click', () => {
            activeJobFilter = 'all';
            if (selectJobFilter) selectJobFilter.value = 'all';
            navigateToTab(menuJobs);
            fetchJobs();
        });
    }
    if (cardMatched) {
        cardMatched.addEventListener('click', () => {
            activeJobFilter = 'matched';
            if (selectJobFilter) selectJobFilter.value = 'matched';
            navigateToTab(menuJobs);
            fetchJobs();
        });
    }
    if (cardApplied) {
        cardApplied.addEventListener('click', () => {
            activeJobFilter = 'applied';
            if (selectJobFilter) selectJobFilter.value = 'applied';
            navigateToTab(menuJobs);
            fetchJobs();
        });
    }
    if (cardFailed) {
        cardFailed.addEventListener('click', () => {
            activeJobFilter = 'failed';
            if (selectJobFilter) selectJobFilter.value = 'failed';
            navigateToTab(menuJobs);
            fetchJobs();
        });
    }

    if (selectJobFilter) {
        selectJobFilter.addEventListener('change', (e) => {
            activeJobFilter = e.target.value;
            renderJobsTable();
        });
    }

    const selectPublishFilterEasy = document.getElementById('select-publish-filter-easy');
    const selectAppliedFilterEasy = document.getElementById('select-applied-filter-easy');
    const selectPublishFilterComp = document.getElementById('select-publish-filter-comp');
    const btnClearHistory = document.getElementById('btn-clear-history');
    const btnRefreshJobsEasy = document.getElementById('btn-refresh-jobs-easy');
    const btnRefreshJobsComp = document.getElementById('btn-refresh-jobs-comp');
    const selectTableView = document.getElementById('select-table-view');
    const easyApplyCard = document.getElementById('easy-apply-card');
    const companySiteCard = document.getElementById('company-site-card');

    if (selectPublishFilterEasy) selectPublishFilterEasy.addEventListener('change', renderEasyApplyJobs);
    if (selectAppliedFilterEasy) selectAppliedFilterEasy.addEventListener('change', renderEasyApplyJobs);
    if (selectPublishFilterComp) selectPublishFilterComp.addEventListener('change', renderCompanySiteJobs);

    if (btnRefreshJobsEasy) btnRefreshJobsEasy.addEventListener('click', fetchJobs);
    if (btnRefreshJobsComp) btnRefreshJobsComp.addEventListener('click', fetchJobs);

    if (selectTableView) {
        selectTableView.addEventListener('change', (e) => {
            const val = e.target.value;
            if (val === 'easy' || val === 'linkedin_easy') {
                if (easyApplyCard) easyApplyCard.style.display = 'block';
                if (companySiteCard) companySiteCard.style.display = 'none';
                renderEasyApplyJobs();
            } else {
                if (easyApplyCard) easyApplyCard.style.display = 'none';
                if (companySiteCard) companySiteCard.style.display = 'block';
                renderCompanySiteJobs();
            }
        });
    }

    if (btnClearHistory) {
        btnClearHistory.addEventListener('click', () => {
            const confirmed = confirm(
                "Are you sure you want to permanently clear all scraped jobs and application history?\n\n" +
                "This action cannot be undone."
            );
            if (!confirmed) return;

            btnClearHistory.disabled = true;
            btnClearHistory.innerHTML = '<i class="ri-loader-4-line ri-spin"></i> Clearing...';

            authFetch('/api/jobs/clear', { method: 'POST' })
                .then(res => {
                    if (!res.ok) {
                        return res.json().then(err => { throw new Error(err.detail || 'Failed to clear history'); });
                    }
                    return res.json();
                })
                .then(data => {
                    alert("Jobs history cleared successfully.");
                    fetchJobs();
                })
                .catch(err => {
                    alert("Error: " + err.message);
                })
                .finally(() => {
                    btnClearHistory.disabled = false;
                    btnClearHistory.innerHTML = '<i class="ri-delete-bin-3-line"></i> Clear History';
                });
        });
    }

    // --- Log Terminal Clears ---
    btnClearTerminal.addEventListener('click', () => {
        liveConsole.innerHTML = '<div class="terminal-line system-msg">> Terminal cleared. Ready.</div>';
    });

    // --- Dynamic Work Experience List and Modal Management ---
    let workExperiencesData = [];
    let currentEditingIndex = -1;

    // --- Dynamic Domain List and Modal Management ---
    let domainsData = [];
    let currentEditingDomainIndex = -1;

    // Dynamically populate year dropdowns
    function populateYearSelects() {
        const startYearSelect = document.getElementById('modal-exp-join-year');
        const endYearSelect = document.getElementById('modal-exp-end-year');
        
        startYearSelect.innerHTML = '<option value="" disabled selected>Select Year</option>';
        endYearSelect.innerHTML = '<option value="" disabled selected>Select Year</option>';
        
        const currentYear = new Date().getFullYear();
        for (let y = currentYear; y >= 1980; y--) {
            const opt = document.createElement('option');
            opt.value = y;
            opt.textContent = y;
            startYearSelect.appendChild(opt.cloneNode(true));
            endYearSelect.appendChild(opt);
        }
    }
    populateYearSelects();

    // Toggle worked till (end date) container visibility based on is_current radio buttons
    const expCurrentRadios = document.getElementsByName('modal-exp-current');
    expCurrentRadios.forEach(radio => {
        radio.addEventListener('change', (e) => {
            const noticeSelect = document.getElementById('modal-exp-notice');
            const noticeFieldGroup = noticeSelect.closest('.form-group');
            if (e.target.value === 'yes') {
                expEndContainer.style.display = 'none';
                noticeSelect.disabled = false;
                noticeSelect.required = true;
                if (noticeFieldGroup) noticeFieldGroup.classList.remove('disabled-field');
            } else {
                expEndContainer.style.display = 'block';
                noticeSelect.disabled = true;
                noticeSelect.required = false;
                noticeSelect.value = '';
                if (noticeFieldGroup) noticeFieldGroup.classList.add('disabled-field');
            }
        });
    });

    // Render the summary list of domains
    function renderDomainsList() {
        domainsContainer.innerHTML = '';
        if (domainsData.length === 0) {
            domainsContainer.innerHTML = '<div style="color: var(--text-muted); font-size: 13px; font-style: italic; padding: 10px 0; text-align: center;">No domain experience records added yet. Click "+ Add Domain" to add one.</div>';
            return;
        }

        domainsData.forEach((dom, idx) => {
            const card = document.createElement('div');
            card.className = 'experience-summary-card'; // Reuse the experience card style
            
            card.innerHTML = `
                <div class="experience-summary-info">
                    <div class="experience-summary-title">${dom.domain_name || 'N/A'}</div>
                    <div class="experience-summary-duration"><i class="ri-briefcase-line"></i> ${dom.years_of_experience} Years Experience</div>
                </div>
                <div class="experience-summary-actions">
                    <button type="button" class="btn btn-secondary btn-small edit-dom-btn" style="padding: 4px 10px;"><i class="ri-edit-line"></i> Edit</button>
                    <button type="button" class="btn btn-secondary btn-small delete-dom-btn" style="padding: 4px 10px; border-color: rgba(239, 68, 68, 0.2); color: var(--danger);"><i class="ri-delete-bin-line"></i> Delete</button>
                </div>
            `;
            
            card.querySelector('.edit-dom-btn').addEventListener('click', () => {
                openDomainModal(idx);
            });
            
            card.querySelector('.delete-dom-btn').addEventListener('click', () => {
                domainsData.splice(idx, 1);
                renderDomainsList();
            });
            
            domainsContainer.appendChild(card);
        });
    }

    // Open Domain Modal
    function openDomainModal(index = -1) {
        currentEditingDomainIndex = index;
        
        // Reset/populate form
        if (index === -1) {
            domainModalTitle.textContent = "Add Domain";
            modalDomainName.value = '';
            modalDomainYears.value = '';
        } else {
            domainModalTitle.textContent = "Edit Domain";
            const dom = domainsData[index];
            modalDomainName.value = dom.domain_name || '';
            let yrsVal = dom.years_of_experience;
            if (yrsVal === Math.floor(yrsVal)) yrsVal = Math.floor(yrsVal);
            modalDomainYears.value = String(yrsVal);
        }
        
        domainModal.classList.remove('hidden');
    }

    function closeDomainModal() {
        domainModal.classList.add('hidden');
    }

    btnAddDomain.addEventListener('click', () => {
        openDomainModal();
    });

    btnCloseDomain.addEventListener('click', closeDomainModal);
    btnCancelDomain.addEventListener('click', closeDomainModal);

    btnSaveDomain.addEventListener('click', () => {
        const domainNameVal = modalDomainName.value.trim();
        const yearsVal = parseFloat(modalDomainYears.value);

        if (!domainNameVal || isNaN(yearsVal)) {
            alert('Please specify the domain name and years of experience.');
            return;
        }

        const domData = {
            domain_name: domainNameVal,
            years_of_experience: yearsVal
        };

        if (currentEditingDomainIndex === -1) {
            domainsData.push(domData);
        } else {
            domainsData[currentEditingDomainIndex] = domData;
        }

        renderDomainsList();
        closeDomainModal();
    });

    // Helper to parse date string (e.g. "Jan 2022") into month and year
    function parseDateString(dateStr) {
        if (!dateStr || dateStr.toLowerCase() === 'present') {
            return { month: '', year: '' };
        }
        const parts = dateStr.split(' ');
        if (parts.length >= 2) {
            return { month: parts[0], year: parts[1] };
        }
        return { month: '', year: '' };
    }

    // Helper to combine month and year selects into string
    function combineDate(month, year) {
        if (!month || !year) return '';
        return `${month} ${year}`;
    }

    // Render the summary list of work experiences
    function renderWorkExperiencesList() {
        experiencesContainer.innerHTML = '';
        if (workExperiencesData.length === 0) {
            experiencesContainer.innerHTML = '<div style="color: var(--text-muted); font-size: 13px; font-style: italic; padding: 10px 0; text-align: center;">No work experience records added yet. Click "+ Add Experience" to add one.</div>';
            return;
        }

        workExperiencesData.forEach((exp, idx) => {
            const card = document.createElement('div');
            card.className = 'experience-summary-card';
            
            const isCurrent = exp.is_current || exp.end_date === 'Present';
            const duration = `${exp.join_date} - ${isCurrent ? 'Present' : (exp.end_date || 'Present')}`;
            
            card.innerHTML = `
                <div class="experience-summary-info">
                    <div class="experience-summary-title">${exp.job_title || 'N/A'}</div>
                    <div class="experience-summary-company">${exp.company_name || 'N/A'} <span style="color: var(--text-muted); font-size: 12px; font-weight: normal; margin-left: 6px;">(${exp.employment_type || 'Full-time'})</span></div>
                    <div class="experience-summary-duration"><i class="ri-calendar-line"></i> ${duration}</div>
                </div>
                <div class="experience-summary-actions">
                    <button type="button" class="btn btn-secondary btn-small edit-exp-btn" style="padding: 4px 10px;"><i class="ri-edit-line"></i> Edit</button>
                    <button type="button" class="btn btn-secondary btn-small delete-exp-btn" style="padding: 4px 10px; border-color: rgba(239, 68, 68, 0.2); color: var(--danger);"><i class="ri-delete-bin-line"></i> Delete</button>
                </div>
            `;
            
            card.querySelector('.edit-exp-btn').addEventListener('click', () => {
                openExperienceModal(idx);
            });
            
            card.querySelector('.delete-exp-btn').addEventListener('click', () => {
                workExperiencesData.splice(idx, 1);
                renderWorkExperiencesList();
            });
            
            experiencesContainer.appendChild(card);
        });
    }

    // Open Modal function
    function openExperienceModal(index = -1) {
        currentEditingIndex = index;
        const noticeSelect = document.getElementById('modal-exp-notice');
        
        // Reset/populate form
        if (index === -1) {
            // Creation mode
            expModalTitle.textContent = "Add Employment";
            document.querySelector('input[name="modal-exp-current"][value="yes"]').checked = true;
            document.querySelector('input[name="modal-exp-type"][value="Full-time"]').checked = true;
            document.getElementById('modal-exp-title').value = '';
            document.getElementById('modal-exp-company').value = '';
            document.getElementById('modal-exp-client').value = '';
            document.getElementById('modal-exp-domain').value = '';
            document.getElementById('modal-exp-join-month').value = '';
            document.getElementById('modal-exp-join-year').value = '';
            document.getElementById('modal-exp-end-month').value = '';
            document.getElementById('modal-exp-end-year').value = '';
            document.getElementById('modal-exp-salary-currency').value = '₹';
            document.getElementById('modal-exp-salary').value = '';
            document.getElementById('modal-exp-skills').value = '';
            document.getElementById('modal-exp-details').value = '';
            noticeSelect.value = '';
            noticeSelect.disabled = false;
            noticeSelect.required = true;
            const noticeFieldGroup = noticeSelect.closest('.form-group');
            if (noticeFieldGroup) noticeFieldGroup.classList.remove('disabled-field');
            
            expEndContainer.style.display = 'none';
        } else {
            // Edit mode
            expModalTitle.textContent = "Edit Employment";
            const exp = workExperiencesData[index];
            
            const isCurrent = exp.is_current || exp.end_date === 'Present';
            document.querySelector(`input[name="modal-exp-current"][value="${isCurrent ? 'yes' : 'no'}"]`).checked = true;
            document.querySelector(`input[name="modal-exp-type"][value="${exp.employment_type || 'Full-time'}"]`).checked = true;
            
            document.getElementById('modal-exp-title').value = exp.job_title || '';
            document.getElementById('modal-exp-company').value = exp.company_name || '';
            document.getElementById('modal-exp-client').value = exp.client_name || '';
            document.getElementById('modal-exp-domain').value = exp.domain_name || '';
            
            const joinParsed = parseDateString(exp.join_date);
            document.getElementById('modal-exp-join-month').value = joinParsed.month || '';
            document.getElementById('modal-exp-join-year').value = joinParsed.year || '';
            
            const noticeFieldGroup = noticeSelect.closest('.form-group');
            if (isCurrent) {
                expEndContainer.style.display = 'none';
                document.getElementById('modal-exp-end-month').value = '';
                document.getElementById('modal-exp-end-year').value = '';
                noticeSelect.disabled = false;
                noticeSelect.required = true;
                if (noticeFieldGroup) noticeFieldGroup.classList.remove('disabled-field');
            } else {
                expEndContainer.style.display = 'block';
                const endParsed = parseDateString(exp.end_date);
                document.getElementById('modal-exp-end-month').value = endParsed.month || '';
                document.getElementById('modal-exp-end-year').value = endParsed.year || '';
                noticeSelect.disabled = true;
                noticeSelect.required = false;
                noticeSelect.value = '';
                if (noticeFieldGroup) noticeFieldGroup.classList.add('disabled-field');
            }
            
            // Salary splitting
            const salStr = exp.salary || '';
            if (salStr.startsWith('$')) {
                document.getElementById('modal-exp-salary-currency').value = '$';
                document.getElementById('modal-exp-salary').value = salStr.slice(1).trim();
            } else if (salStr.startsWith('₹')) {
                document.getElementById('modal-exp-salary-currency').value = '₹';
                document.getElementById('modal-exp-salary').value = salStr.slice(1).trim();
            } else {
                document.getElementById('modal-exp-salary-currency').value = '₹';
                document.getElementById('modal-exp-salary').value = salStr;
            }
            
            document.getElementById('modal-exp-skills').value = exp.skills_used || '';
            document.getElementById('modal-exp-details').value = exp.project_details || '';
            noticeSelect.value = exp.notice_period || '';
        }
        
        experienceModal.classList.remove('hidden');
    }

    function closeExperienceModal() {
        experienceModal.classList.add('hidden');
    }

    btnAddExperience.addEventListener('click', () => {
        openExperienceModal();
    });

    btnCloseExperience.addEventListener('click', closeExperienceModal);
    btnCancelExperience.addEventListener('click', closeExperienceModal);

    btnSaveExperience.addEventListener('click', () => {
        const isCurrent = document.querySelector('input[name="modal-exp-current"]:checked').value === 'yes';
        const type = document.querySelector('input[name="modal-exp-type"]:checked').value;
        const jobTitle = document.getElementById('modal-exp-title').value.trim();
        const companyName = document.getElementById('modal-exp-company').value.trim();
        const clientName = document.getElementById('modal-exp-client').value.trim();
        const domainName = document.getElementById('modal-exp-domain').value.trim();
        const joinMonth = document.getElementById('modal-exp-join-month').value;
        const joinYear = document.getElementById('modal-exp-join-year').value;
        const endMonth = document.getElementById('modal-exp-end-month').value;
        const endYear = document.getElementById('modal-exp-end-year').value;
        const salaryCurrency = document.getElementById('modal-exp-salary-currency').value;
        const salaryVal = document.getElementById('modal-exp-salary').value.trim();
        const skills = document.getElementById('modal-exp-skills').value.trim();
        const details = document.getElementById('modal-exp-details').value.trim();
        const notice = document.getElementById('modal-exp-notice').value;

        if (!jobTitle || !companyName || !joinMonth || !joinYear || !salaryVal || !skills || !details || (isCurrent && !notice)) {
            alert('Please fill in all the required fields marked with *');
            return;
        }

        if (!isCurrent && (!endMonth || !endYear)) {
            alert('Please select the end date month and year.');
            return;
        }

        const expData = {
            is_current: isCurrent,
            employment_type: type,
            company_name: companyName,
            client_name: clientName,
            domain_name: domainName,
            job_title: jobTitle,
            join_date: combineDate(joinMonth, joinYear),
            end_date: isCurrent ? 'Present' : combineDate(endMonth, endYear),
            salary: `${salaryCurrency} ${salaryVal}`,
            skills_used: skills,
            project_details: details,
            notice_period: isCurrent ? notice : ''
        };

        if (currentEditingIndex === -1) {
            workExperiencesData.push(expData);
        } else {
            workExperiencesData[currentEditingIndex] = expData;
        }

        renderWorkExperiencesList();
        closeExperienceModal();
    });

    // --- Interactive Live Execution Terminal Inputs ---
    const terminalHistory = [];
    let terminalHistoryIdx = -1;

    function sendTerminalResponse() {
        const text = terminalInput.value.trim();
        if (!text) return;
        
        terminalInput.disabled = true;
        btnSendTerminal.disabled = true;
        
        showTerminalMsg(`Submitting: "${text}"`, "info");

        // Record in command history
        if (terminalHistory.length === 0 || terminalHistory[terminalHistory.length - 1] !== text) {
            terminalHistory.push(text);
        }
        terminalHistoryIdx = terminalHistory.length;
        
        authFetch('/api/automation/respond', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ response: text })
        })
        .then(res => res.json())
        .then(data => {
            terminalInput.value = '';
            showTerminalMsg("Response successfully transmitted to apply process.", "success");
            terminalInput.disabled = false;
            btnSendTerminal.disabled = false;
        })
        .catch(err => {
            showTerminalMsg(`Submission error: ${err.message}`, "error");
            terminalInput.disabled = false;
            btnSendTerminal.disabled = false;
        });
    }

    btnSendTerminal.addEventListener('click', sendTerminalResponse);
    terminalInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            sendTerminalResponse();
        } else if (e.key === 'ArrowUp') {
            e.preventDefault();
            if (terminalHistory.length > 0) {
                if (terminalHistoryIdx > 0) {
                    terminalHistoryIdx--;
                }
                terminalInput.value = terminalHistory[terminalHistoryIdx];
            }
        } else if (e.key === 'ArrowDown') {
            e.preventDefault();
            if (terminalHistoryIdx < terminalHistory.length - 1) {
                terminalHistoryIdx++;
                terminalInput.value = terminalHistory[terminalHistoryIdx];
            } else {
                terminalHistoryIdx = terminalHistory.length;
                terminalInput.value = '';
            }
        }
    });

    // --- API Data Loading ---
    function initialize() {
        // Reset logs console state when initializing a new user session
        lastLogId = 0;
        if (liveConsole) {
            liveConsole.innerHTML = '<div class="terminal-line system-msg">> Terminal ready. Logs synchronized.</div>';
        }

        fetchProfile();
        fetchSettings();
        fetchCredentials();
        fetchStatus();
        fetchJobs();
        fetchResumeStatus();
        
        // Start polling state
        cleanupPolls();
        statusPollInterval = setInterval(fetchStatus, 3000);
        logPollInterval = setInterval(fetchLogs, 2000);
    }

    let skillCategoriesData = [];
    let languagesData = [];
    let certificationsData = [];
    let educationData = [];

    const skillCategoriesContainer = document.getElementById('skill-categories-container');
    const btnAddSkillCategory = document.getElementById('btn-add-skill-category');
    const languagesContainer = document.getElementById('languages-container');
    const btnAddLanguageRow = document.getElementById('btn-add-language-row');
    const certificationsContainer = document.getElementById('certifications-container');
    const btnAddCertificationRow = document.getElementById('btn-add-certification-row');
    const educationContainer = document.getElementById('education-container');
    const btnAddEducationRow = document.getElementById('btn-add-education-row');

    function renderSkillCategories() {
        if (!skillCategoriesContainer) return;
        skillCategoriesContainer.innerHTML = '';
        if (skillCategoriesData.length === 0) {
            skillCategoriesContainer.innerHTML = '<div style="color: var(--text-muted); font-size: 13px; font-style: italic; padding: 10px 0; text-align: center;">No skill categories added. Click "+ Add Category" to structure tools.</div>';
            return;
        }

        skillCategoriesData.forEach((cat, idx) => {
            const row = document.createElement('div');
            row.style.cssText = 'display: flex; gap: 12px; align-items: center; background: rgba(255,255,255,0.01); border: 1px solid var(--border-color); padding: 12px; border-radius: var(--radius-sm);';
            row.innerHTML = `
                <input type="text" placeholder="Category Name (e.g. Automation Tools)" class="form-input cat-name-input" value="${cat.category_name || ''}" style="flex: 1; min-width: 150px; background: var(--bg-surface); border: 1px solid var(--border-color); color: #fff; padding: 8px 12px; border-radius: var(--radius-sm);">
                <input type="text" placeholder="Skills (comma separated, e.g. Playwright, Java)" class="form-input cat-skills-input" value="${cat.skills || ''}" style="flex: 2; min-width: 250px; background: var(--bg-surface); border: 1px solid var(--border-color); color: #fff; padding: 8px 12px; border-radius: var(--radius-sm);">
                <button type="button" class="btn btn-secondary btn-small del-cat-btn" style="padding: 8px 10px; color: var(--danger); border-color: rgba(239, 68, 68, 0.2);"><i class="ri-delete-bin-line"></i></button>
            `;
            row.querySelector('.cat-name-input').addEventListener('input', (e) => {
                skillCategoriesData[idx].category_name = e.target.value;
            });
            row.querySelector('.cat-skills-input').addEventListener('input', (e) => {
                skillCategoriesData[idx].skills = e.target.value;
            });
            row.querySelector('.del-cat-btn').onclick = () => {
                skillCategoriesData.splice(idx, 1);
                renderSkillCategories();
            };
            skillCategoriesContainer.appendChild(row);
        });
    }

    if (btnAddSkillCategory) {
        btnAddSkillCategory.onclick = () => {
            skillCategoriesData.push({ category_name: '', skills: '' });
            renderSkillCategories();
        };
    }

    function renderLanguagesListUI() {
        if (!languagesContainer) return;
        languagesContainer.innerHTML = '';
        if (languagesData.length === 0) {
            languagesContainer.innerHTML = '<div style="color: var(--text-muted); font-size: 13px; font-style: italic; padding: 10px 0; text-align: center;">No languages configured. Click "+ Add Language" to configure.</div>';
            return;
        }

        languagesData.forEach((lang, idx) => {
            const row = document.createElement('div');
            row.style.cssText = 'display: flex; gap: 12px; align-items: center; background: rgba(255,255,255,0.01); border: 1px solid var(--border-color); padding: 12px; border-radius: var(--radius-sm);';
            row.innerHTML = `
                <input type="text" placeholder="Language (e.g. English)" class="form-input lang-name-input" value="${lang.language || ''}" style="flex: 1; background: var(--bg-surface); border: 1px solid var(--border-color); color: #fff; padding: 8px 12px; border-radius: var(--radius-sm);">
                <select class="form-input lang-prof-select" style="flex: 1; background: var(--bg-surface); border: 1px solid var(--border-color); color: #fff; padding: 8px 12px; border-radius: var(--radius-sm);">
                    <option value="Native" ${lang.proficiency === 'Native' ? 'selected' : ''}>Native / Mother Tongue</option>
                    <option value="Professional Fluent" ${lang.proficiency === 'Professional Fluent' ? 'selected' : ''}>Professional Fluent</option>
                    <option value="Conversational" ${lang.proficiency === 'Conversational' ? 'selected' : ''}>Conversational</option>
                    <option value="Elementary" ${lang.proficiency === 'Elementary' ? 'selected' : ''}>Elementary</option>
                </select>
                <button type="button" class="btn btn-secondary btn-small del-lang-btn" style="padding: 8px 10px; color: var(--danger); border-color: rgba(239, 68, 68, 0.2);"><i class="ri-delete-bin-line"></i></button>
            `;
            row.querySelector('.lang-name-input').addEventListener('input', (e) => {
                languagesData[idx].language = e.target.value;
            });
            row.querySelector('.lang-prof-select').addEventListener('change', (e) => {
                languagesData[idx].proficiency = e.target.value;
            });
            row.querySelector('.del-lang-btn').onclick = () => {
                languagesData.splice(idx, 1);
                renderLanguagesListUI();
            };
            languagesContainer.appendChild(row);
        });
    }

    if (btnAddLanguageRow) {
        btnAddLanguageRow.onclick = () => {
            languagesData.push({ language: '', proficiency: 'Professional Fluent' });
            renderLanguagesListUI();
        };
    }

    function renderCertificationsUI() {
        if (!certificationsContainer) return;
        certificationsContainer.innerHTML = '';
        if (certificationsData.length === 0) {
            certificationsContainer.innerHTML = '<div style="color: var(--text-muted); font-size: 13px; font-style: italic; padding: 10px 0; text-align: center;">No certifications added. Click "+ Add Certification" to add credential.</div>';
            return;
        }

        certificationsData.forEach((cert, idx) => {
            const row = document.createElement('div');
            row.style.cssText = 'display: flex; gap: 12px; align-items: center; background: rgba(255,255,255,0.01); border: 1px solid var(--border-color); padding: 12px; border-radius: var(--radius-sm);';
            row.innerHTML = `
                <input type="text" placeholder="Certification Name (e.g. ISTQB Automation Specialist)" class="form-input cert-name-input" value="${cert.name || ''}" style="flex: 2; min-width: 200px; background: var(--bg-surface); border: 1px solid var(--border-color); color: #fff; padding: 8px 12px; border-radius: var(--radius-sm);">
                <input type="text" placeholder="Issuer / Organization (e.g. ISTQB / AWS)" class="form-input cert-issuer-input" value="${cert.issuer || ''}" style="flex: 1; min-width: 140px; background: var(--bg-surface); border: 1px solid var(--border-color); color: #fff; padding: 8px 12px; border-radius: var(--radius-sm);">
                <input type="text" placeholder="Year / Date (e.g. 2023)" class="form-input cert-year-input" value="${cert.year || ''}" style="flex: 1; max-width: 120px; background: var(--bg-surface); border: 1px solid var(--border-color); color: #fff; padding: 8px 12px; border-radius: var(--radius-sm);">
                <button type="button" class="btn btn-secondary btn-small del-cert-btn" style="padding: 8px 10px; color: var(--danger); border-color: rgba(239, 68, 68, 0.2);"><i class="ri-delete-bin-line"></i></button>
            `;
            row.querySelector('.cert-name-input').addEventListener('input', (e) => {
                certificationsData[idx].name = e.target.value;
            });
            row.querySelector('.cert-issuer-input').addEventListener('input', (e) => {
                certificationsData[idx].issuer = e.target.value;
            });
            row.querySelector('.cert-year-input').addEventListener('input', (e) => {
                certificationsData[idx].year = e.target.value;
            });
            row.querySelector('.del-cert-btn').onclick = () => {
                certificationsData.splice(idx, 1);
                renderCertificationsUI();
            };
            certificationsContainer.appendChild(row);
        });
    }

    if (btnAddCertificationRow) {
        btnAddCertificationRow.onclick = () => {
            certificationsData.push({ name: '', issuer: '', year: '' });
            renderCertificationsUI();
        };
    }

    function renderEducationUI() {
        if (!educationContainer) return;
        educationContainer.innerHTML = '';
        if (educationData.length === 0) {
            educationData.innerHTML = '<div style="color: var(--text-muted); font-size: 13px; font-style: italic; padding: 10px 0; text-align: center;">No education details added. Click "+ Add Education" to configure degree.</div>';
            return;
        }

        educationData.forEach((edu, idx) => {
            const row = document.createElement('div');
            row.style.cssText = 'display: flex; gap: 12px; align-items: center; background: rgba(255,255,255,0.01); border: 1px solid var(--border-color); padding: 12px; border-radius: var(--radius-sm); flex-wrap: wrap;';
            row.innerHTML = `
                <input type="text" placeholder="Degree (e.g. Bachelor of Engineering)" class="form-input edu-degree-input" value="${edu.degree || ''}" style="flex: 1; min-width: 160px; background: var(--bg-surface); border: 1px solid var(--border-color); color: #fff; padding: 8px 12px; border-radius: var(--radius-sm);">
                <input type="text" placeholder="Stream / Specialization (e.g. IT / CS)" class="form-input edu-stream-input" value="${edu.stream || ''}" style="flex: 1; min-width: 140px; background: var(--bg-surface); border: 1px solid var(--border-color); color: #fff; padding: 8px 12px; border-radius: var(--radius-sm);">
                <input type="text" placeholder="College / Institution" class="form-input edu-inst-input" value="${edu.institution || ''}" style="flex: 2; min-width: 200px; background: var(--bg-surface); border: 1px solid var(--border-color); color: #fff; padding: 8px 12px; border-radius: var(--radius-sm);">
                <input type="text" placeholder="Duration (e.g. 2018 - 2022)" class="form-input edu-dur-input" value="${edu.duration || ''}" style="flex: 1; min-width: 130px; background: var(--bg-surface); border: 1px solid var(--border-color); color: #fff; padding: 8px 12px; border-radius: var(--radius-sm);">
                <button type="button" class="btn btn-secondary btn-small del-edu-btn" style="padding: 8px 10px; color: var(--danger); border-color: rgba(239, 68, 68, 0.2);"><i class="ri-delete-bin-line"></i></button>
            `;
            row.querySelector('.edu-degree-input').addEventListener('input', (e) => {
                educationData[idx].degree = e.target.value;
            });
            row.querySelector('.edu-stream-input').addEventListener('input', (e) => {
                educationData[idx].stream = e.target.value;
            });
            row.querySelector('.edu-inst-input').addEventListener('input', (e) => {
                educationData[idx].institution = e.target.value;
            });
            row.querySelector('.edu-dur-input').addEventListener('input', (e) => {
                educationData[idx].duration = e.target.value;
            });
            row.querySelector('.del-edu-btn').onclick = () => {
                educationData.splice(idx, 1);
                renderEducationUI();
            };
            educationContainer.appendChild(row);
        });
    }

    if (btnAddEducationRow) {
        btnAddEducationRow.onclick = () => {
            educationData.push({ degree: '', stream: '', institution: '', duration: '', score: '' });
            renderEducationUI();
        };
    }

    // --- Fetch / Save Profile Details ---
    function fetchProfile() {
        authFetch('/api/profile')
            .then(res => {
                if (res.status === 401) {
                    localStorage.removeItem('isAuthenticated');
                    checkAuth();
                    return;
                }
                return res.json();
            })
            .then(data => {
                if (!data) return;
                // Populate forms
                document.getElementById('prof-fname').value = data.personal?.first_name || '';
                document.getElementById('prof-lname').value = data.personal?.last_name || '';
                document.getElementById('prof-email').value = data.personal?.email || '';
                document.getElementById('prof-mobile').value = data.personal?.mobile || '';
                document.getElementById('prof-location').value = data.personal?.current_location || '';
                document.getElementById('prof-summary').value = data.personal?.personal_summary || '';
                updateSummaryCounter();
                document.getElementById('prof-dob').value = data.personal?.dob || '';
                document.getElementById('prof-gender').value = data.personal?.gender || '';

                const socialLinks = data.social_links || {};
                if (document.getElementById('prof-link-linkedin')) document.getElementById('prof-link-linkedin').value = socialLinks.linkedin || '';
                if (document.getElementById('prof-link-github')) document.getElementById('prof-link-github').value = socialLinks.github || '';
                if (document.getElementById('prof-link-portfolio')) document.getElementById('prof-link-portfolio').value = socialLinks.portfolio || '';
                
                document.getElementById('prof-years').value = data.experience?.years || 0;
                document.getElementById('prof-notice').value = data.experience?.notice_period_days || 30;
                document.getElementById('prof-current-ctc').value = data.experience?.current_ctc_lpa || 0.0;
                document.getElementById('prof-expected-ctc').value = data.experience?.expected_ctc_lpa || 0.0;
                document.getElementById('prof-company').value = data.experience?.current_company || '';
                
                document.getElementById('prof-pref-roles').value = data.job_preferences?.roles?.join(', ') || '';
                document.getElementById('prof-pref-locations').value = data.job_preferences?.locations?.join(', ') || '';
                document.getElementById('prof-notes').value = data.notes || '';

                // Populate dynamic categories and languages
                skillCategoriesData = data.skill_categories || [];
                renderSkillCategories();

                languagesData = data.languages || [];
                renderLanguagesListUI();

                certificationsData = data.certifications_list || [];
                renderCertificationsUI();

                educationData = data.education_list || [];
                renderEducationUI();

                // Populate and render experiences summary cards
                workExperiencesData = data.work_experiences || [];
                renderWorkExperiencesList();

                // Populate domains
                domainsData = data.domains || [];
                renderDomainsList();
            })
            .catch(err => console.error("Error fetching resume profile:", err));
    }

    profileForm.addEventListener('submit', (e) => {
        e.preventDefault();
        
        const profileData = {
            personal: {
                first_name: document.getElementById('prof-fname').value,
                last_name: document.getElementById('prof-lname').value,
                email: document.getElementById('prof-email').value,
                mobile: document.getElementById('prof-mobile').value,
                current_location: document.getElementById('prof-location').value,
                personal_summary: document.getElementById('prof-summary').value,
                dob: document.getElementById('prof-dob').value,
                gender: document.getElementById('prof-gender').value
            },
            social_links: {
                linkedin: document.getElementById('prof-link-linkedin') ? document.getElementById('prof-link-linkedin').value.trim() : '',
                github: document.getElementById('prof-link-github') ? document.getElementById('prof-link-github').value.trim() : '',
                portfolio: document.getElementById('prof-link-portfolio') ? document.getElementById('prof-link-portfolio').value.trim() : ''
            },
            experience: {
                years: parseFloat(document.getElementById('prof-years').value) || 0,
                notice_period_days: parseInt(document.getElementById('prof-notice').value) || 30,
                current_ctc_lpa: parseFloat(document.getElementById('prof-current-ctc').value) || 0,
                expected_ctc_lpa: parseFloat(document.getElementById('prof-expected-ctc').value) || 0,
                current_company: document.getElementById('prof-company').value
            },
            skills: skillCategoriesData.map(c => c.skills).join(', ').split(',').map(s => s.trim()).filter(s => s),
            skill_categories: skillCategoriesData,
            languages: languagesData,
            certifications_list: certificationsData,
            education_list: educationData,
            notes: document.getElementById('prof-notes').value,
            job_preferences: {
                roles: document.getElementById('prof-pref-roles').value.split(',').map(s => s.trim()).filter(s => s),
                locations: document.getElementById('prof-pref-locations').value.split(',').map(s => s.trim()).filter(s => s),
                minimum_salary_lpa: parseInt(document.getElementById('prof-expected-ctc').value) || 0,
                experience_filter: parseFloat(document.getElementById('prof-years').value) || 0,
                work_modes: ["Remote", "Hybrid", "Work From Office"],
                freshness_days: 3,
                max_pages: 5
            },
            work_experiences: workExperiencesData,
            domains: domainsData
        };

        authFetch('/api/profile', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ profile: profileData })
        })
        .then(res => res.json())
        .then(data => {
            showTerminalMsg("Profile details and work experience records saved.", "success");
            alert("Profile details saved successfully!");
        })
        .catch(err => console.error("Error saving profile:", err));
    });

    const profSummary = document.getElementById('prof-summary');
    const profSummaryCounter = document.getElementById('prof-summary-counter');
    function updateSummaryCounter() {
        if (profSummary && profSummaryCounter) {
            const count = profSummary.value.length;
            profSummaryCounter.textContent = `${count} / 1000 characters`;
            if (count > 1000) {
                profSummaryCounter.style.color = '#ef4444';
            } else {
                profSummaryCounter.style.color = 'var(--text-muted)';
            }
        }
    }
    if (profSummary) {
        profSummary.addEventListener('input', updateSummaryCounter);
    }

    // --- Fetch / Save Configurations ---
    const setAiMatcher = document.getElementById('set-aimatcher');
    const aiKeysGroup = document.getElementById('ai-keys-group');
    const setGeminiKey = document.getElementById('set-gemini-key');
    const setOpenAiKey = document.getElementById('set-openai-key');

    function toggleAiKeysVisibility() {
        if (!setAiMatcher || !aiKeysGroup) return;
        if (setAiMatcher.checked) {
            aiKeysGroup.classList.remove('hidden');
            aiKeysGroup.style.display = 'block';
        } else {
            aiKeysGroup.classList.add('hidden');
            aiKeysGroup.style.display = 'none';
        }
    }

    setAiMatcher.addEventListener('change', toggleAiKeysVisibility);
    // Run once immediately so the section matches the checkbox's initial state
    toggleAiKeysVisibility();

    function fetchSettings() {
        authFetch('/api/settings')
            .then(res => res.json())
            .then(data => {
                const timeoutEl = document.getElementById('set-timeout');
                if (timeoutEl) timeoutEl.value = data.timeout || 30000;
                const maxjobsEl = document.getElementById('set-maxjobs');
                if (maxjobsEl) maxjobsEl.value = data.max_jobs_per_role || 20;
                
                document.getElementById('set-minscore').value = data.min_score_to_apply || 50;
                const maxDailyAppliesEl = document.getElementById('set-max-daily-applies');
                if (maxDailyAppliesEl) maxDailyAppliesEl.value = data.max_applies_per_day || 25;
                
                setAiMatcher.checked = data.ai_matcher === true;
                document.getElementById('set-easyapply').checked = data.enable_easy_apply !== false;
                document.getElementById('set-ignored-companies').value = data.ignored_companies || '';
                const proxyUrlEl = document.getElementById('set-proxy-url');
                if (proxyUrlEl) proxyUrlEl.value = data.proxy_url || '';
                
                // Show/hide key fields immediately after setting the checkbox
                toggleAiKeysVisibility();

                // Fetch credentials to populate API key fields
                return authFetch('/api/credentials');
            })
            .then(res => res.json())
            .then(data => {
                if (data.gemini_api_key) setGeminiKey.value = data.gemini_api_key;
                if (data.openai_api_key) setOpenAiKey.value = data.openai_api_key;
            })
            .catch(err => {
                console.error("Error loading settings:", err);
                // Still honour the checkbox state even if fetch fails
                toggleAiKeysVisibility();
            });
    }

    settingsForm.addEventListener('submit', (e) => {
        e.preventDefault();
        
        const geminiKey = setGeminiKey.value.trim();
        const openaiKey = setOpenAiKey.value.trim();

        // Auto-detect provider: OpenAI if only OAI key given, else Gemini
        let aiProvider = 'gemini';
        let aiModel = 'gemini-3.5-flash';
        if (openaiKey && !geminiKey) {
            aiProvider = 'openai';
            aiModel = 'gpt-4o-mini';
        }

        const timeoutEl = document.getElementById('set-timeout');
        const maxjobsEl = document.getElementById('set-maxjobs');
        const maxDailyAppliesEl = document.getElementById('set-max-daily-applies');

        const settingsData = {
            timeout: timeoutEl ? (parseInt(timeoutEl.value) || 30000) : 30000,
            max_jobs_per_role: maxjobsEl ? (parseInt(maxjobsEl.value) || 20) : 20,
            max_applies_per_day: maxDailyAppliesEl ? (parseInt(maxDailyAppliesEl.value) || 25) : 25,
            min_score_to_apply: parseInt(document.getElementById('set-minscore').value) || 50,
            ai_matcher: setAiMatcher.checked,
            ai_provider: aiProvider,
            ai_model: aiModel,
            enable_easy_apply: document.getElementById('set-easyapply').checked,
            enable_notifications: false,
            gemini_api_key: geminiKey,
            openai_api_key: openaiKey,
            ignored_companies: document.getElementById('set-ignored-companies').value.trim(),
            proxy_url: (document.getElementById('set-proxy-url')?.value || '').trim(),
            naukri_enable: naukriEnable.checked,
            linkedin_enable: linkedinEnable.checked
        };

        authFetch('/api/settings', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ settings: settingsData })
        })
        .then(res => res.json())
        .then(data => {
            showTerminalMsg("Automation configurations saved to database successfully.", "success");
            alert("Configurations saved successfully!");
        })
        .catch(err => console.error("Error saving settings:", err));
    });

    // --- Fetch / Save Credentials ---
    const naukriEnable = document.getElementById('creds-naukri-enable');
    const naukriUser = document.getElementById('creds-naukri-username');
    const naukriPass = document.getElementById('creds-naukri-password');

    const linkedinEnable = document.getElementById('creds-linkedin-enable');
    const linkedinUser = document.getElementById('creds-linkedin-username');
    const linkedinPass = document.getElementById('creds-linkedin-password');

    const indeedEnable = document.getElementById('creds-indeed-enable');
    const indeedUser = document.getElementById('creds-indeed-username');
    const indeedPass = document.getElementById('creds-indeed-password');

    function toggleInputStates() {
        naukriUser.disabled = !naukriEnable.checked;
        naukriPass.disabled = !naukriEnable.checked;
        linkedinUser.disabled = !linkedinEnable.checked;
        linkedinPass.disabled = !linkedinEnable.checked;
        indeedUser.disabled = !indeedEnable.checked;
        indeedPass.disabled = !indeedEnable.checked;
    }

    naukriEnable.addEventListener('change', toggleInputStates);
    linkedinEnable.addEventListener('change', toggleInputStates);
    indeedEnable.addEventListener('change', toggleInputStates);

    function fetchCredentials() {
        // Fetch credentials and integration status directly from credentials endpoint
        authFetch('/api/credentials')
            .then(res => res.json())
            .then(data => {
                naukriEnable.checked = data.naukri_enable !== false;
                linkedinEnable.checked = data.linkedin_enable !== false;
                indeedEnable.checked = false;

                naukriUser.value = data.naukri_username || '';
                linkedinUser.value = data.linkedin_username || '';
                indeedUser.value = '';
                
                naukriPass.placeholder = data.naukri_has_password ? "•••••••• (Saved)" : "Enter password";
                linkedinPass.placeholder = data.linkedin_has_password ? "•••••••• (Saved)" : "Enter password";
                indeedPass.placeholder = "Enter password";
                
                // Update Naukri Badge
                const naukriBadge = document.getElementById('naukri-badge');
                if (naukriBadge) {
                    naukriBadge.style.display = 'none';
                }

                // Update LinkedIn Badge
                const linkedinBadge = document.getElementById('linkedin-badge');
                if (linkedinBadge) {
                    linkedinBadge.style.display = 'none';
                }
                
                toggleInputStates();
            })
            .catch(err => console.error("Error loading credentials:", err));
    }

    credsForm.addEventListener('submit', (e) => {
        e.preventDefault();
        
        const credentialsData = {
            naukri_enable: naukriEnable.checked,
            naukri_username: naukriUser.value.trim(),
            naukri_password: naukriPass.value,
            linkedin_enable: linkedinEnable.checked,
            linkedin_username: linkedinUser.value.trim(),
            linkedin_password: linkedinPass.value,
            indeed_enable: false,
            indeed_username: "",
            indeed_password: ""
        };

        authFetch('/api/credentials', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(credentialsData)
        })
        .then(res => res.json())
        .then(data => {
            showTerminalMsg("Platform credentials saved to database.", "success");
            fetchCredentials();
            naukriPass.value = "";
            linkedinPass.value = "";
            indeedPass.value = "";
            
            naukriPass.placeholder = credentialsData.naukri_username ? "•••••••• (Saved)" : "Enter password";
            linkedinPass.placeholder = credentialsData.linkedin_username ? "•••••••• (Saved)" : "Enter password";
            
            alert("Credentials updated successfully!");
        })
        .catch(err => console.error("Error saving credentials:", err));
    });

    // --- Status and Counter Polling ---
    // --- Status and Counter Polling ---
    const btnCancelApply = document.getElementById('btn-cancel-apply');

    function fetchStatus() {
        authFetch('/api/automation/status')
            .then(res => res.json())
            .then(data => {
                // Update runner badge
                if (data.is_running) {
                    statusBadge.className = 'status-indicator running';
                    statusBadge.querySelector('.status-label').textContent = 'Automation Running';
                    btnStartRun.disabled = true;
                    btnStopRun.disabled = false;
                    btnSyncNaukri.disabled = true;
                    btnSelectResume.disabled = true;
                    // Show Cancel Auto-Apply only if apply is still active (not yet cancelled)
                    if (btnCancelApply) {
                        btnCancelApply.style.display = data.cancel_auto_apply ? 'none' : 'inline-flex';
                        btnCancelApply.disabled = data.cancel_auto_apply;
                    }
                } else {
                    statusBadge.className = 'status-indicator';
                    statusBadge.querySelector('.status-label').textContent = 'System Idle';
                    btnStartRun.disabled = false;
                    btnStopRun.disabled = false;
                    btnSyncNaukri.disabled = !hasResume;
                    btnSelectResume.disabled = false;
                    // Hide Cancel Auto-Apply when not running
                    if (btnCancelApply) {
                        btnCancelApply.style.display = 'none';
                        btnCancelApply.disabled = true;
                    }
                }

                // Manage Terminal Prompt states dynamically & Action Required glow
                terminalInput.disabled = false;
                btnSendTerminal.disabled = false;
                
                if (data.waiting_for_input) {
                    // Apply neon warning pulse glow
                    if (terminalCardContainer) {
                        terminalCardContainer.classList.add('input-required-glow');
                    }

                    // Dynamically generate quick choice buttons if options exist
                    if (data.input_options && data.input_options.length > 0) {
                        if (terminalQuickOptionsContainer) {
                            terminalQuickOptionsContainer.innerHTML = '<span style="color: var(--warning); font-size: 11px; font-weight: bold; margin-right: 8px;">Select option:</span>';
                            data.input_options.forEach((opt, idx) => {
                                const btn = document.createElement('button');
                                btn.type = 'button';
                                btn.className = 'terminal-option-btn';
                                btn.textContent = `${idx + 1}: ${opt}`;
                                btn.addEventListener('click', () => {
                                    terminalInput.value = (idx + 1).toString();
                                    sendTerminalResponse();
                                });
                                terminalQuickOptionsContainer.appendChild(btn);
                            });
                            terminalQuickOptionsContainer.style.display = 'flex';
                        }
                        
                        const optLabels = data.input_options.map((o, idx) => `'${idx + 1}' for ${o}`).join(", ");
                        terminalInput.placeholder = `ANSWER NEEDED: Select option (Type ${optLabels}) and press Enter...`;
                    } else {
                        if (terminalQuickOptionsContainer) {
                            terminalQuickOptionsContainer.style.display = 'none';
                        }
                        terminalInput.placeholder = "ANSWER NEEDED: Type your response here and press Enter...";
                    }
                    
                    if (document.activeElement !== terminalInput) {
                        terminalInput.focus();
                    }
                } else {
                    // Remove glow and hide option buttons
                    if (terminalCardContainer) {
                        terminalCardContainer.classList.remove('input-required-glow');
                    }
                    if (terminalQuickOptionsContainer) {
                        terminalQuickOptionsContainer.style.display = 'none';
                    }
                    terminalInput.placeholder = "Type response or command for live terminal...";
                }

                // Update counters
                statScraped.textContent = data.stats?.scraped || 0;
                statMatched.textContent = data.stats?.matched || 0;
                statApplied.textContent = data.stats?.applied || 0;
                statFailed.textContent = data.stats?.failed || 0;
            })
            .catch(err => console.error("Error loading status:", err));
    }

    // --- Live Logs Streams ---
    let isUserScrolledUp = false;
    let currentFilterType = 'all';
    let currentSearchQuery = '';

    if (liveConsole) {
        liveConsole.addEventListener('scroll', () => {
            const threshold = 25;
            const distanceToBottom = liveConsole.scrollHeight - liveConsole.scrollTop - liveConsole.clientHeight;
            isUserScrolledUp = distanceToBottom > threshold;
            if (isUserScrolledUp) {
                if (terminalScrollLockBadge) terminalScrollLockBadge.style.display = 'flex';
            } else {
                if (terminalScrollLockBadge) terminalScrollLockBadge.style.display = 'none';
            }
        });
    }

    if (terminalScrollLockBadge) {
        terminalScrollLockBadge.addEventListener('click', () => {
            liveConsole.scrollTop = liveConsole.scrollHeight;
            terminalScrollLockBadge.style.display = 'none';
            isUserScrolledUp = false;
        });
    }

    function fetchLogs() {
        const activeUserId = localStorage.getItem('userId');
        if (activeUserId !== currentConsoleUserId) {
            liveConsole.innerHTML = '<div class="terminal-line system-msg">> Terminal loaded.</div>';
            lastLogId = 0;
            currentConsoleUserId = activeUserId;
        }

        authFetch(`/api/logs?last_id=${lastLogId}`)
            .then(res => res.json())
            .then(data => {
                if (data.reset) {
                    liveConsole.innerHTML = "";
                    lastLogId = 0;
                }
                const logs = data.logs || [];
                
                if (logs.length > 0) {
                    // Append new lines
                    logs.forEach(log => {
                        const lineText = (log && typeof log === 'object') ? log.message : (log || "");
                        const logId = (log && typeof log === 'object' && log.id !== undefined) ? log.id : 0;
                        const lineDiv = document.createElement('div');
                        
                        // Parse status message colors
                        let logType = 'info';
                        if (lineText.includes("Error") || lineText.includes("failed") || lineText.includes("Exception")) {
                            lineDiv.className = 'terminal-line error-msg';
                            logType = 'error';
                        } else if (lineText.includes("Successfully") || lineText.includes("saved") || lineText.includes("verified")) {
                            lineDiv.className = 'terminal-line success-msg';
                            logType = 'success';
                        } else if (lineText.includes("Initializing") || lineText.includes("Starting") || lineText.includes("Pipeline")) {
                            lineDiv.className = 'terminal-line system-msg';
                            logType = 'system';
                        } else if (lineText.includes("[INPUT_REQUIRED]") || lineText.includes("[ACTION REQUIRED]") || lineText.includes("[QUESTIONNAIRE]") || /^\s*\d+\./.test(lineText)) {
                            lineDiv.className = 'terminal-line warning-msg';
                            lineDiv.style.color = 'var(--warning)';
                            lineDiv.style.fontWeight = 'bold';
                            logType = 'warning';
                        } else {
                            lineDiv.className = 'terminal-line info-msg';
                        }
                        
                        lineDiv.dataset.logType = logType;
                        lineDiv.dataset.rawText = lineText.toLowerCase();

                        // Filter out verbose/unimportant info logs but keep important progress logs
                        const isImportantProgress = 
                            logType === 'error' || 
                            logType === 'success' || 
                            logType === 'warning' ||
                            lineText.toLowerCase().includes('already processed') ||
                            lineText.toLowerCase().includes('applying') ||
                            lineText.toLowerCase().includes('chatbot') ||
                            lineText.toLowerCase().includes('question');

                        if (!isImportantProgress) {
                            if (logId > lastLogId) {
                                lastLogId = logId;
                            }
                            return;
                        }

                        // Add timestamp
                        const now = new Date();
                        const timeStr = now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
                        const timestampSpan = document.createElement('span');
                        timestampSpan.className = 'log-timestamp';
                        timestampSpan.textContent = `[${timeStr}]`;
                        lineDiv.appendChild(timestampSpan);

                        // Add text span
                        const textSpan = document.createElement('span');
                        textSpan.className = 'log-text-span';
                        textSpan.textContent = `> ${lineText}`;
                        lineDiv.appendChild(textSpan);
                        
                        liveConsole.appendChild(lineDiv);
                        
                        if (logId > lastLogId) {
                            lastLogId = logId;
                        }
                    });
                    
                    // Prune DOM lines if they exceed 300 to keep console lightweight and prevent memory bloating
                    const maxTerminalLines = 300;
                    while (liveConsole.children.length > maxTerminalLines) {
                        liveConsole.removeChild(liveConsole.firstChild);
                    }

                    // Apply filters & search to newly added lines
                    applyTerminalFilterAndSearch();
                    
                    // Auto-scroll terminal if user hasn't scrolled up
                    if (!isUserScrolledUp) {
                        liveConsole.scrollTop = liveConsole.scrollHeight;
                    }
                }
            })
            .catch(err => console.error("Error loading logs:", err));
    }

    function showTerminalMsg(text, type = "info") {
        const lineDiv = document.createElement('div');
        lineDiv.className = `terminal-line ${type}-msg`;
        
        lineDiv.dataset.logType = type;
        lineDiv.dataset.rawText = `[local web ui] ${text}`.toLowerCase();

        // Add timestamp
        const now = new Date();
        const timeStr = now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
        const timestampSpan = document.createElement('span');
        timestampSpan.className = 'log-timestamp';
        timestampSpan.textContent = `[${timeStr}]`;
        lineDiv.appendChild(timestampSpan);

        const textSpan = document.createElement('span');
        textSpan.className = 'log-text-span';
        textSpan.textContent = `> [Local Web UI] ${text}`;
        lineDiv.appendChild(textSpan);

        liveConsole.appendChild(lineDiv);

        applyTerminalFilterAndSearch();

        if (!isUserScrolledUp) {
            liveConsole.scrollTop = liveConsole.scrollHeight;
        }
    }

    // --- Search & Filter Local logic ---
    function applyTerminalFilterAndSearch() {
        const lines = liveConsole.querySelectorAll('.terminal-line');
        lines.forEach(line => {
            const matchesFilter = (currentFilterType === 'all') || 
                                 (currentFilterType === 'info' && line.dataset.logType === 'info') ||
                                 (currentFilterType === 'success' && line.dataset.logType === 'success') ||
                                 (currentFilterType === 'warning' && line.dataset.logType === 'warning') ||
                                 (currentFilterType === 'error' && line.dataset.logType === 'error');
            
            const rawText = line.dataset.rawText || '';
            const matchesSearch = !currentSearchQuery || rawText.includes(currentSearchQuery);

            if (matchesFilter && matchesSearch) {
                line.style.display = 'block';
                // Highlight matches
                const textSpan = line.querySelector('.log-text-span');
                if (textSpan) {
                    const original = textSpan.textContent;
                    // Always clear previous highlights first
                    if (original.includes('>') || original.startsWith('>')) {
                        textSpan.textContent = original;
                    }
                    if (currentSearchQuery) {
                        const cleanQuery = escapeRegExp(currentSearchQuery);
                        const regex = new RegExp(`(${cleanQuery})`, 'gi');
                        textSpan.innerHTML = textSpan.textContent.replace(regex, '<mark>$1</mark>');
                    }
                }
            } else {
                line.style.display = 'none';
            }
        });
    }

    function escapeRegExp(string) {
        return string.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    }

    if (terminalSearchInput) {
        terminalSearchInput.addEventListener('input', (e) => {
            currentSearchQuery = e.target.value.toLowerCase().trim();
            applyTerminalFilterAndSearch();
        });
    }

    if (terminalFiltersRow) {
        terminalFiltersRow.querySelectorAll('.term-filter-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                terminalFiltersRow.querySelectorAll('.term-filter-btn').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
                currentFilterType = btn.dataset.type;
                applyTerminalFilterAndSearch();
            });
        });
    }

    // --- Copy Terminal Logs ---
    if (btnCopyTerminal) {
        btnCopyTerminal.addEventListener('click', () => {
            const lines = Array.from(liveConsole.querySelectorAll('.terminal-line'))
                .filter(l => l.style.display !== 'none')
                .map(line => line.textContent.trim())
                .join('\n');
            
            navigator.clipboard.writeText(lines)
                .then(() => {
                    const originalHTML = btnCopyTerminal.innerHTML;
                    btnCopyTerminal.innerHTML = '<i class="ri-check-line" style="color: var(--success);"></i>';
                    setTimeout(() => {
                        btnCopyTerminal.innerHTML = originalHTML;
                    }, 2000);
                })
                .catch(err => {
                    alert("Failed to copy logs: " + err);
                });
        });
    }

    // --- Pipeline Triggers ---
    btnStartRun.addEventListener('click', () => {
        showTerminalMsg("Starting Unified Scrape-Match-Apply automation run...", "system");
        authFetch('/api/automation/start', { method: 'POST' })
            .then(res => res.json())
            .then(data => {
                showTerminalMsg(data.message, "success");
                fetchStatus();
            })
            .catch(err => {
                showTerminalMsg(`Start error: ${err.message}`, "error");
            });
    });

    btnStopRun.addEventListener('click', () => {
        showTerminalMsg("Stopping active automation execution...", "system");
        authFetch('/api/automation/stop', { method: 'POST' })
            .then(res => res.json())
            .then(data => {
                if (data.status === 'not_running') {
                    showTerminalMsg("No active automation to stop. (Quest is already idle.)", "warning");
                } else {
                    showTerminalMsg(data.message, "error");
                }
                fetchStatus();
            })
            .catch(err => {
                showTerminalMsg(`Stop error: ${err.message}`, "error");
            });
    });

    if (btnCancelApply) {
        btnCancelApply.addEventListener('click', () => {
            if (!confirm('Cancel the auto-apply phase? The Quest will continue scraping & matching but will NOT submit any more applications this run.')) return;
            showTerminalMsg("User requested cancel of auto-apply phase. Future job applications will be skipped this run.", "warning");
            btnCancelApply.disabled = true;
            btnCancelApply.textContent = '⛔ Apply Cancelled';
            authFetch('/api/automation/cancel-apply', { method: 'POST' })
                .then(res => res.json())
                .then(data => {
                    showTerminalMsg(data.message, "warning");
                    fetchStatus();
                })
                .catch(err => {
                    showTerminalMsg(`Cancel apply error: ${err.message}`, "error");
                    fetchStatus();
                });
        });
    }

    if (btnClearTerminal) {
        btnClearTerminal.addEventListener('click', () => {
            liveConsole.innerHTML = '<div class="terminal-line system-msg">> Terminal console cleared by user.</div>';
            authFetch('/api/logs/clear', { method: 'POST' })
                .then(res => res.json())
                .then(data => {
                    lastLogId = 0;
                })
                .catch(err => console.error("Error clearing logs:", err));
        });
    }

    // --- Resume Management Functions & Event Listeners ---
    function fetchResumeStatus() {
        authFetch('/api/resume/status')
            .then(res => {
                if (res.status === 401) return;
                return res.json();
            })
            .then(data => {
                if (!data) return;
                hasResume = data.has_resume;
                if (hasResume) {
                    const uploadedDt = parseUTCDate(data.uploaded_at);
                    const uploadedDate = uploadedDt ? uploadedDt.toLocaleString() : '--';
                    resumeBadge.textContent = `Active: ${data.filename} (Uploaded: ${uploadedDate})`;
                    resumeBadge.style.backgroundColor = 'rgba(46, 204, 113, 0.15)';
                    resumeBadge.style.borderColor = '#2ecc71';
                    resumeBadge.style.color = '#2ecc71';
                    btnSyncNaukri.disabled = false;
                } else {
                    resumeBadge.textContent = 'No resume uploaded';
                    resumeBadge.style.backgroundColor = 'var(--bg-surface-elevated)';
                    resumeBadge.style.borderColor = 'var(--border-color)';
                    resumeBadge.style.color = 'var(--text-secondary)';
                    btnSyncNaukri.disabled = true;
                }
            })
            .catch(err => console.error("Error fetching resume status:", err));
    }



    resumeFileInput.addEventListener('change', () => {
        if (!resumeFileInput.files || resumeFileInput.files.length === 0) return;
        const file = resumeFileInput.files[0];
        
        // Show indicator in badge
        resumeBadge.textContent = `Uploading ${file.name}...`;
        resumeBadge.style.color = 'var(--primary)';
        
        const formData = new FormData();
        formData.append('file', file);
        
        authFetch('/api/resume/upload', {
            method: 'POST',
            body: formData
        })
        .then(res => {
            if (!res.ok) {
                return res.json().then(err => { throw new Error(err.detail || 'Upload failed'); });
            }
            return res.json();
        })
        .then(data => {
            showTerminalMsg(`Resume "${file.name}" uploaded successfully and stored on server.`, "success");
            if (data.warning) {
                showTerminalMsg(data.warning, "warning");
            }
            fetchResumeStatus();
            // Also refresh profile in case it was auto-parsed
            fetchProfile();
        })
        .catch(err => {
            console.error("Upload error:", err);
            showTerminalMsg(`Resume upload failed: ${err.message}`, "error");
            fetchResumeStatus();
        });
    });

    if (btnSyncNaukri) {
        btnSyncNaukri.addEventListener('click', () => {
            showTerminalMsg("Triggering resume sync to Naukri portal and internal profile configuration...", "system");
            btnSyncNaukri.disabled = true;
            
            authFetch('/api/naukri/sync-resume', { method: 'POST' })
                .then(res => {
                    if (!res.ok) {
                        return res.json().then(err => { throw new Error(err.detail || 'Sync failed'); });
                    }
                    return res.json();
                })
                .then(data => {
                    showTerminalMsg("Resume sync successfully updated internal profile DB and queued Naukri portal automation.", "success");
                    // Refresh profile GUI immediately so all parsed fields populate in the form
                    fetchProfile();
                })
                .catch(err => {
                    console.error("Resume sync error:", err);
                    showTerminalMsg(`Resume sync trigger failed: ${err.message}`, "error");
                    btnSyncNaukri.disabled = false;
                });
        });
    }

    // --- Scraped Jobs List ---
    function updateViewDropdownTexts() {
        const selectView = document.getElementById('select-table-view');
        if (!selectView) return;
        
        const easyCount = allJobs.filter(job => job.platform === 'naukri' && job.status === 'applied').length;
        const linkedinEasyCount = allJobs.filter(job => job.platform === 'linkedin' && job.status === 'applied').length;
        const compCount = allJobs.filter(job => job.status !== 'applied').length;
        
        const easyOpt = selectView.querySelector('option[value="easy"]');
        if (easyOpt) easyOpt.textContent = `Auto Applied (Easy Apply) - [${easyCount}]`;
        
        const linkedinOpt = selectView.querySelector('option[value="linkedin_easy"]');
        if (linkedinOpt) linkedinOpt.textContent = `Auto Applied (LinkedIn Easy Apply) - [${linkedinEasyCount}]`;
        
        const compOpt = selectView.querySelector('option[value="comp"]');
        if (compOpt) compOpt.textContent = `Scraped (Apply on Company Site) [${compCount}]`;
    }

    function fetchJobs() {
        authFetch('/api/jobs')
            .then(res => res.json())
            .then(data => {
                allJobs = data || [];
                renderEasyApplyJobs();
                renderCompanySiteJobs();
                updateViewDropdownTexts();
            })
            .catch(err => console.error("Error loading jobs history list:", err));
    }

    function getPublishAgeInDays(publishStr) {
        if (!publishStr) return 999;
        const str = publishStr.toLowerCase();
        if (str.includes('today') || str.includes('just now') || str.includes('now') || str.includes('hour') || str.includes('minute') || str.includes('second')) return 0;
        const dayMatch = str.match(/(\d+)\s+day/);
        if (dayMatch) return parseInt(dayMatch[1]);
        const weekMatch = str.match(/(\d+)\s+week/);
        if (weekMatch) return parseInt(weekMatch[1]) * 7;
        const monthMatch = str.match(/(\d+)\s+month/);
        if (monthMatch) return parseInt(monthMatch[1]) * 30;
        return 999;
    }

    function getAppliedAgeInDays(appliedStr) {
        if (!appliedStr || appliedStr === 'N/A') return 999;
        try {
            const appliedDate = new Date(appliedStr);
            if (isNaN(appliedDate.getTime())) return 999;
            const diffTime = new Date() - appliedDate;
            const diffDays = Math.floor(diffTime / (1000 * 60 * 60 * 24));
            return diffDays >= 0 ? diffDays : 0;
        } catch (e) {
            return 999;
        }
    }

    function renderEasyApplyJobs() {
        if (!jobsTableBodyEasy) return;

        const selectView = document.getElementById('select-table-view');
        const viewVal = selectView ? selectView.value : 'easy';

        let filteredJobs = [];
        if (viewVal === 'easy') {
            filteredJobs = allJobs.filter(job => job.platform === 'naukri' && job.status === 'applied');
        } else if (viewVal === 'linkedin_easy') {
            filteredJobs = allJobs.filter(job => job.platform === 'linkedin' && job.status === 'applied');
        } else {
            filteredJobs = allJobs.filter(job => job.status === 'applied');
        }

        // Dynamically update card title
        const cardHeaderTitle = document.querySelector('#easy-apply-card h3');
        if (cardHeaderTitle) {
            if (viewVal === 'easy') {
                cardHeaderTitle.innerHTML = `<i class="ri-checkbox-circle-line" style="color: #10b981; margin-right: 8px;"></i> Auto Applied (Easy Apply) - <span id="easy-apply-count">0</span> Jobs`;
            } else {
                cardHeaderTitle.innerHTML = `<i class="ri-checkbox-circle-line" style="color: #10b981; margin-right: 8px;"></i> Auto Applied (LinkedIn Easy Apply) - <span id="easy-apply-count">0</span> Jobs`;
            }
        }

        const totalCount = filteredJobs.length;

        const publishVal = selectPublishFilterEasy ? selectPublishFilterEasy.value : 'all';
        const appliedVal = selectAppliedFilterEasy ? selectAppliedFilterEasy.value : 'all';

        if (publishVal !== 'all') {
            filteredJobs = filteredJobs.filter(job => {
                const age = getPublishAgeInDays(job.date_of_publish || job.posted_date);
                if (publishVal === 'today') return age === 0;
                if (publishVal === '1day') return age <= 1;
                if (publishVal === 'week') return age <= 7;
                if (publishVal === 'month') return age <= 30;
                return true;
            });
        }

        if (appliedVal !== 'all') {
            filteredJobs = filteredJobs.filter(job => {
                const rawApplied = job.date_of_applied || job.applied_at;
                if (!rawApplied) return false;
                const age = getAppliedAgeInDays(rawApplied);
                if (appliedVal === 'today') return age === 0;
                if (appliedVal === 'yesterday') return age <= 1;
                if (appliedVal === 'week') return age <= 7;
                return true;
            });
        }
        const countSpan = document.getElementById('easy-apply-count');
        if (countSpan) {
            if (publishVal !== 'all' || appliedVal !== 'all') {
                countSpan.textContent = `${filteredJobs.length} of ${totalCount}`;
            } else {
                countSpan.textContent = totalCount;
            }
        }

        if (filteredJobs.length === 0) {
            jobsTableBodyEasy.innerHTML = `<tr><td colspan="9" class="empty-table">No easy-apply applications logged yet.</td></tr>`;
            return;
        }

        jobsTableBodyEasy.innerHTML = '';
        filteredJobs.forEach(job => {
            const tr = document.createElement('tr');
            
            const score = job.match_score || 0;
            let scoreClass = 'low';
            if (score >= 80) scoreClass = 'high';
            else if (score >= 50) scoreClass = 'mid';
            
            const status = job.status || 'new';
            const statusClass = `badge-${status}`;
            
            const dateOfPublish = job.date_of_publish || job.posted_date || 'N/A';
            let dateOfApplied = 'N/A';
            const rawApplied = job.date_of_applied || job.applied_at;
            if (rawApplied) {
                const parsedDate = new Date(rawApplied);
                dateOfApplied = isNaN(parsedDate.getTime()) ? rawApplied.split(' ')[0] : parsedDate.toLocaleDateString();
            }
            
            let actionCellHtml = '';
            if (status === 'applied') {
                const appliedDate = dateOfApplied !== 'N/A' ? dateOfApplied : 'Yes';
                actionCellHtml = `<span class="badge" style="background-color: rgba(16, 185, 129, 0.1); color: #34d399; font-weight: 600; text-transform: none; display: inline-flex; align-items: center; gap: 4px;"><i class="ri-calendar-check-line"></i> Applied: ${appliedDate}</span>`;
            } else if (job.job_url) {
                actionCellHtml = `<a href="${job.job_url}" target="_blank" class="btn btn-secondary btn-small"><i class="ri-external-link-line"></i> View</a>`;
            } else {
                actionCellHtml = `<span class="text-muted">-</span>`;
            }

            tr.innerHTML = `
                <td><strong>${job.title || 'N/A'}</strong></td>
                <td>${job.company || 'N/A'}</td>
                <td>${job.location || 'N/A'}</td>
                <td>${job.experience || 'N/A'}</td>
                <td>${dateOfPublish}</td>
                <td>${dateOfApplied}</td>
                <td><span class="score-text ${scoreClass}">${score}%</span></td>
                <td><span class="badge ${statusClass}">${status}</span></td>
                <td>${actionCellHtml}</td>
            `;
            
            jobsTableBodyEasy.appendChild(tr);
        });
    }

    function renderCompanySiteJobs() {
        if (!jobsTableBodyComp) return;

        let filteredJobs = allJobs.filter(job => job.status !== 'applied');
        const totalCount = filteredJobs.length;

        const publishVal = selectPublishFilterComp ? selectPublishFilterComp.value : 'all';

        if (publishVal !== 'all') {
            filteredJobs = filteredJobs.filter(job => {
                const age = getPublishAgeInDays(job.date_of_publish || job.posted_date);
                if (publishVal === 'today') return age === 0;
                if (publishVal === '1day') return age <= 1;
                if (publishVal === 'week') return age <= 7;
                if (publishVal === 'month') return age <= 30;
                return true;
            });
        }
        const countSpan = document.getElementById('company-site-count');
        if (countSpan) {
            if (publishVal !== 'all') {
                countSpan.textContent = `${filteredJobs.length} of ${totalCount}`;
            } else {
                countSpan.textContent = totalCount;
            }
        }

        if (filteredJobs.length === 0) {
            jobsTableBodyComp.innerHTML = `<tr><td colspan="9" class="empty-table">No external company site listings logged yet.</td></tr>`;
            return;
        }

        jobsTableBodyComp.innerHTML = '';
        filteredJobs.forEach(job => {
            const tr = document.createElement('tr');
            
            const score = job.match_score || 0;
            let scoreClass = 'low';
            if (score >= 80) scoreClass = 'high';
            else if (score >= 50) scoreClass = 'mid';
            
            const status = job.status || 'new';
            const statusClass = `badge-${status}`;
            
            const dateOfPublish = job.date_of_publish || job.posted_date || 'N/A';
            
            let actionCellHtml = '';
            if (job.job_url) {
                actionCellHtml = `<a href="${job.job_url}" target="_blank" class="btn btn-secondary btn-small"><i class="ri-external-link-line"></i> View</a>`;
            } else {
                actionCellHtml = `<span class="text-muted">-</span>`;
            }

            let platformName = 'Naukri';
            if (job.platform) {
                const plat = job.platform.toLowerCase();
                if (plat === 'linkedin') platformName = 'LinkedIn';
                else if (plat === 'indeed') platformName = 'Indeed';
                else platformName = job.platform.charAt(0).toUpperCase() + job.platform.slice(1);
            }

            tr.innerHTML = `
                <td><strong>${job.title || 'N/A'}</strong></td>
                <td>${job.company || 'N/A'}</td>
                <td>${job.location || 'N/A'}</td>
                <td>${job.experience || 'N/A'}</td>
                <td>${dateOfPublish}</td>
                <td><span style="background: rgba(255,255,255,0.05); border: 1px solid var(--border-color); padding: 2px 8px; border-radius: 4px; font-size: 11px; font-weight: 500;">${platformName}</span></td>
                <td><span class="score-text ${scoreClass}">${score}%</span></td>
                <td><span class="badge ${statusClass}">${status}</span></td>
                <td>${actionCellHtml}</td>
            `;
            
            jobsTableBodyComp.appendChild(tr);
        });
    }
    // Toggle Password Visibility (Event Delegation)
    document.addEventListener('click', function(e) {
        const toggleIcon = e.target.closest('.toggle-password');
        if (toggleIcon) {
            const targetId = toggleIcon.getAttribute('data-target');
            const targetInput = document.getElementById(targetId);
            if (targetInput) {
                if (targetInput.type === 'password') {
                    targetInput.type = 'text';
                    toggleIcon.classList.remove('ri-eye-line');
                    toggleIcon.classList.add('ri-eye-off-line');
                } else {
                    targetInput.type = 'password';
                    toggleIcon.classList.remove('ri-eye-off-line');
                    toggleIcon.classList.add('ri-eye-line');
                }
            }
        }
    });

    // --- RESUME FORGE FRONTEND LOGIC ---
    let masterResumeState = null;
    let tempOptimizedState = null;
    let generatedCoverLetterText = null;
    let selectedResumeTemplateId = 'professional';
    let selectedCoverLetterTemplateId = 'professional';

    let currentPreviewType = 'resume'; // 'resume' or 'coverletter'
    let currentPreviewMode = 'desktop'; // 'desktop', 'print', or 'ats'
    let currentPreviewResumeData = null; // Stored resume JSON
    let currentPreviewCoverLetterText = ""; // Stored cover letter text
    let currentPreviewCompany = "";
    let currentPreviewJobTitle = "";
    let currentObjectUrl = null;

    function loadLivePreview(templateId, type, resumeData, coverLetterText = "", company = "", jobTitle = "") {
        selectedResumeTemplateId = templateId;
        currentPreviewType = type;
        currentPreviewResumeData = resumeData;
        currentPreviewCoverLetterText = coverLetterText;
        currentPreviewCompany = company;
        currentPreviewJobTitle = jobTitle;
        
        const modalTitle = document.getElementById('preview-modal-title');
        if (modalTitle) {
            modalTitle.textContent = (type === 'coverletter') ? 'Coverletter Live Preview' : 'Resume Live Preview';
        }

        // Set the dropdown value
        const dropdown = document.getElementById('preview-template-select');
        if (dropdown) dropdown.value = templateId;
        
        // Open the modal
        const modal = document.getElementById('preview-modal');
        if (modal) modal.classList.remove('hidden');
        
        // Reset tab view to desktop
        setPreviewMode('desktop');
    }
    window.loadLivePreview = loadLivePreview;

    function setPreviewMode(mode) {
        currentPreviewMode = mode;
        
        // Update tab buttons active classes
        document.querySelectorAll('.preview-mode-tab').forEach(btn => {
            btn.classList.remove('active');
            btn.style.background = 'transparent';
            btn.style.color = 'var(--text-secondary)';
        });
        
        const activeBtn = document.getElementById(`tab-preview-${mode}`);
        if (activeBtn) {
            activeBtn.classList.add('active');
            activeBtn.style.background = 'var(--primary)';
            activeBtn.style.color = '#ffffff';
        }
        
        // Render content
        renderPreviewContent();
    }

    function renderPreviewContent() {
        const iframe = document.getElementById('preview-iframe');
        const atsContainer = document.getElementById('preview-ats-container');
        const atsText = document.getElementById('preview-ats-text');
        
        if (!iframe || !atsContainer || !atsText) return;

        if (currentPreviewMode === 'ats') {
            iframe.classList.add('hidden');
            atsContainer.classList.remove('hidden');
            
            atsText.textContent = "Loading ATS plain text extraction...";
            authFetch('/api/resume-forge/export', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    format: 'ats-text',
                    resume: currentPreviewResumeData,
                    cover_letter_text: currentPreviewCoverLetterText,
                    company_name: currentPreviewCompany,
                    job_title: currentPreviewJobTitle,
                    template_id: selectedResumeTemplateId,
                    type: currentPreviewType
                })
            })
            .then(res => {
                if (!res.ok) throw new Error("Failed to fetch ATS text");
                return res.json();
            })
            .then(data => {
                atsText.textContent = data.text || "";
            })
            .catch(err => {
                console.error(err);
                atsText.textContent = "Error parsing plain text for ATS.";
            });
        } else {
            iframe.classList.remove('hidden');
            atsContainer.classList.add('hidden');
            
            if (currentPreviewMode === 'print') {
                iframe.style.filter = "grayscale(100%) contrast(1.2)";
            } else {
                iframe.style.filter = "none";
            }
            
            authFetch('/api/resume-forge/export', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    format: 'pdf',
                    resume: currentPreviewResumeData,
                    cover_letter_text: currentPreviewCoverLetterText,
                    company_name: currentPreviewCompany,
                    job_title: currentPreviewJobTitle,
                    template_id: selectedResumeTemplateId,
                    type: currentPreviewType
                })
            })
            .then(res => {
                if (!res.ok) throw new Error('PDF compilation failed');
                return res.blob();
            })
            .then(blob => {
                if (currentObjectUrl) {
                    window.URL.revokeObjectURL(currentObjectUrl);
                }
                currentObjectUrl = window.URL.createObjectURL(blob);
                iframe.src = currentObjectUrl + '#toolbar=1&navpanes=0&scrollbar=1&view=FitH';
            })
            .catch(err => {
                console.error(err);
                iframe.srcdoc = "<div style='color: red; padding: 20px; font-family: sans-serif;'>Failed to compile PDF preview.</div>";
            });
        }
    }


    function initResumeForgeUI() {
        fetchMasterResume();
        fetchResumeVersions();
        fetchAIUsageStats();
        setupForgeTabSwitching();
    }

    function setupForgeTabSwitching() {
        const tabBtns = document.querySelectorAll('.forge-tab-btn');
        tabBtns.forEach(btn => {
            btn.onclick = () => {
                const target = btn.getAttribute('data-tab');
                tabBtns.forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
                
                document.querySelectorAll('.forge-tab-content').forEach(c => c.style.display = 'none');
                const targetContent = document.getElementById(`forge-tab-${target}`);
                if (targetContent) targetContent.style.display = 'block';
            };
        });
    }

    function loadTemplatesGrid() {
        const container = document.getElementById('templates-cards-container');
        if (!container) return;
        
        authFetch('/api/resume-forge/templates')
            .then(res => res.json())
            .then(templates => {
                container.innerHTML = '';
                templates.forEach(t => {
                    const card = document.createElement('div');
                    card.className = 'card template-card';
                    card.style.cssText = 'padding: 20px; background: var(--bg-surface); border: 1px solid var(--border-color); border-radius: var(--radius-md); display: flex; flex-direction: column; justify-content: space-between; position: relative; overflow: hidden; transition: all 200ms ease; cursor: pointer;';
                    card.onmouseenter = () => {
                        card.style.borderColor = 'var(--primary)';
                        card.style.transform = 'translateY(-2px)';
                        card.style.boxShadow = '0 8px 24px rgba(124, 58, 237, 0.25)';
                    };
                    card.onmouseleave = () => {
                        card.style.borderColor = 'var(--border-color)';
                        card.style.transform = 'none';
                        card.style.boxShadow = 'none';
                    };
                    card.innerHTML = `
                        <div style="position: absolute; top: 12px; right: 12px; background: rgba(168,85,247,0.15); color: var(--primary); font-size: 10px; font-weight: 700; padding: 2px 8px; border-radius: 4px; text-transform: uppercase;">${t.badge}</div>
                        <div>
                            <h4 style="font-size: 16px; font-weight: 700; margin-bottom: 6px; color: var(--text-primary);">${t.name}</h4>
                            <p style="font-size: 12px; color: var(--text-secondary); line-height: 1.5; margin-bottom: 16px;">${t.desc}</p>
                        </div>
                        <div style="display: flex; gap: 8px; margin-top: auto;">
                            <button class="btn btn-primary btn-small btn-use-template" style="flex: 1; padding: 6px 12px;"><i class="ri-file-add-line"></i> Generate Resume</button>
                            <button class="btn btn-secondary btn-small btn-fav-template" style="padding: 6px 10px;"><i class="${t.favorite ? 'ri-star-fill' : 'ri-star-line'}" style="color: #f59e0b;"></i></button>
                        </div>
                    `;
                    card.querySelector('.btn-use-template').onclick = (e) => {
                        e.stopPropagation();
                        const btn = card.querySelector('.btn-use-template');
                        const originalText = btn.innerHTML;
                        btn.disabled = true;
                        btn.innerHTML = '<i class="ri-loader-4-line ri-spin"></i> Generating...';

                        authFetch('/api/resume-forge/resume')
                            .then(res => res.json())
                            .then(resumeData => {
                                loadLivePreview(t.id, 'resume', resumeData);
                            })
                            .catch(err => {
                                console.error(err);
                                alert('Failed to fetch resume profile details.');
                            })
                            .finally(() => {
                                btn.disabled = false;
                                btn.innerHTML = originalText;
                            });
                    };
                    container.appendChild(card);
                });
            });
    }

    function fetchMasterResume() {
        authFetch('/api/resume-forge/resume')
            .then(res => res.json())
            .then(data => {
                masterResumeState = data;
                
                return authFetch('/api/profile')
                    .then(res => res.json())
                    .then(profileData => {
                        const fname = profileData.personal?.first_name || 'User';
                        const lname = profileData.personal?.last_name || '';
                        const nameElem = document.getElementById('overview-name');
                        if (nameElem) nameElem.textContent = `${fname} ${lname}`;
                        
                        const roleElem = document.getElementById('overview-role');
                        const currentRole = profileData.work_experiences?.[0]?.job_title || 'Software QA Engineer';
                        const currentComp = profileData.experience?.current_company || 'QuestForge';
                        if (roleElem) roleElem.textContent = `${currentRole} at ${currentComp}`;
                        
                        const expElem = document.getElementById('overview-experience');
                        const yearsVal = profileData.experience?.years || 0.0;
                        if (expElem) expElem.textContent = `${yearsVal} Years`;
                        
                        const domainsElem = document.getElementById('overview-domains');
                        const domsList = (profileData.domains || []).map(d => `${d.domain_name} (${d.years_of_experience} yrs)`).join(', ');
                        if (domainsElem) domainsElem.textContent = domsList || 'None configured';
                        
                        const skillsCount = document.getElementById('overview-skills-count');
                        if (skillsCount) skillsCount.textContent = (profileData.skills || []).length;
                        
                        const projectsCount = document.getElementById('overview-projects-count');
                        const projNum = (profileData.work_experiences || []).filter(we => we.project_details).length || 1;
                        if (projectsCount) projectsCount.textContent = projNum;
                        
                        const certsCount = document.getElementById('overview-certs-count');
                        if (certsCount) certsCount.textContent = (data.certifications || []).length;
                        
                        return authFetch('/api/resume-forge/health-check', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify(data)
                        })
                        .then(r => r.json())
                        .then(health => {
                            const healthScore = document.getElementById('overview-health-score');
                            if (healthScore) {
                                healthScore.textContent = `${health.health_score}%`;
                                if (health.health_score >= 80) {
                                    healthScore.style.color = 'var(--success)';
                                } else if (health.health_score >= 50) {
                                    healthScore.style.color = 'var(--warning)';
                                } else {
                                    healthScore.style.color = 'var(--danger)';
                                }
                            }
                            
                            const scoreElem = document.getElementById('forge-health-score');
                            const statusElem = document.getElementById('forge-health-status');
                            if (scoreElem) scoreElem.textContent = `${health.health_score}%`;
                            if (statusElem) statusElem.textContent = health.is_ready ? 'Ready for ATS Check' : 'Quality Warnings Detected';
                        });
                    });
            });
    }


    function fetchResumeVersions() {
        const container = document.getElementById('versions-list-container');
        if (!container) return;
        authFetch('/api/resume-forge/versions')
            .then(res => res.json())
            .then(versions => {
                container.innerHTML = '';
                if (versions.length === 0) {
                    container.innerHTML = '<div style="color: var(--text-secondary); font-size: 13px;">No custom loadouts saved yet. Run resume enchantment to create targeted loadouts (e.g., Master Loadout, Google Loadout, Amazon Loadout, Microsoft Loadout, Oracle Loadout, LinkedIn Loadout).</div>';
                    return;
                }
                versions.forEach(v => {
                    const row = document.createElement('div');
                    row.style.cssText = 'padding: 14px 18px; background: rgba(255,255,255,0.02); border: 1px solid var(--border-color); border-radius: 8px; display: flex; justify-content: space-between; align-items: center;';
                    row.innerHTML = `
                        <div>
                            <strong style="font-size: 14px; color: var(--text-primary);">${v.version_name}</strong>
                            <span style="font-size: 11px; margin-left: 10px; background: rgba(34,197,94,0.15); color: var(--success); padding: 2px 6px; border-radius: 4px;">ATS ${v.ats_score || 85}%</span>
                            <div style="font-size: 11px; color: var(--text-secondary); margin-top: 4px;">Target Role: ${v.target_role || 'General'} | Created: ${(() => { const dt = parseUTCDate(v.created_at); return dt ? dt.toLocaleDateString() : '--'; })()}</div>
                        </div>
                        <div style="display: flex; gap: 8px;">
                            <button class="btn btn-secondary btn-small btn-clone-version"><i class="ri-file-copy-line"></i> Clone</button>
                            <button class="btn btn-danger btn-small btn-del-version"><i class="ri-delete-bin-line"></i></button>
                        </div>
                    `;
                    row.querySelector('.btn-clone-version').onclick = () => {
                        authFetch('/api/resume-forge/clone', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ version_id: v.id })
                        }).then(() => fetchResumeVersions());
                    };
                    row.querySelector('.btn-del-version').onclick = () => {
                        authFetch(`/api/resume-forge/versions/${v.id}`, { method: 'DELETE' })
                            .then(() => fetchResumeVersions());
                    };
                    container.appendChild(row);
                });
            });
    }

    function fetchAIUsageStats() {
        authFetch('/api/resume-forge/ai-usage')
            .then(res => res.json())
            .then(data => {
                const costElem = document.getElementById('forge-ai-cost');
                const tokensElem = document.getElementById('forge-ai-tokens');
                if (costElem) costElem.textContent = `$${data.total_cost_usd}`;
                if (tokensElem) tokensElem.textContent = data.total_tokens.toLocaleString();
            });
    }

    // Navigate to profile edit tab on click
    const btnGotoProfileEdit = document.getElementById('btn-goto-profile-edit');
    if (btnGotoProfileEdit) {
        btnGotoProfileEdit.onclick = () => {
            const menuProfile = document.getElementById('menu-profile');
            if (menuProfile) menuProfile.click();
        };
    }

    // Live Resume Preview Modal actions
    const btnClosePreview = document.getElementById('btn-close-preview');
    if (btnClosePreview) {
        btnClosePreview.onclick = () => {
            const modal = document.getElementById('preview-modal');
            if (modal) modal.classList.add('hidden');
            if (currentObjectUrl) {
                window.URL.revokeObjectURL(currentObjectUrl);
                currentObjectUrl = null;
            }
        };
    }

    const previewTemplateSelect = document.getElementById('preview-template-select');
    if (previewTemplateSelect) {
        previewTemplateSelect.onchange = (e) => {
            selectedResumeTemplateId = e.target.value;
            selectedCoverLetterTemplateId = e.target.value;
            renderPreviewContent();
        };
    }

    const tabPreviewDesktop = document.getElementById('tab-preview-desktop');
    if (tabPreviewDesktop) {
        tabPreviewDesktop.onclick = () => setPreviewMode('desktop');
    }
    const tabPreviewPrint = document.getElementById('tab-preview-print');
    if (tabPreviewPrint) {
        tabPreviewPrint.onclick = () => setPreviewMode('print');
    }
    const tabPreviewAts = document.getElementById('tab-preview-ats');
    if (tabPreviewAts) {
        tabPreviewAts.onclick = () => setPreviewMode('ats');
    }

    const btnPreviewDlPdf = document.getElementById('btn-preview-dl-pdf');
    if (btnPreviewDlPdf) {
        btnPreviewDlPdf.onclick = () => {
            btnPreviewDlPdf.disabled = true;
            btnPreviewDlPdf.innerHTML = '<i class="ri-loader-4-line ri-spin"></i> Downloading...';
            authFetch('/api/resume-forge/export', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    format: 'pdf',
                    resume: currentPreviewResumeData,
                    cover_letter_text: currentPreviewCoverLetterText,
                    company_name: currentPreviewCompany,
                    job_title: currentPreviewJobTitle,
                    template_id: selectedResumeTemplateId,
                    type: currentPreviewType
                })
            })
            .then(res => res.blob())
            .then(blob => {
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = `${currentPreviewType === 'resume' ? 'Resume' : 'Cover_Letter'}_${selectedResumeTemplateId}.pdf`;
                a.click();
            })
            .finally(() => {
                btnPreviewDlPdf.disabled = false;
                btnPreviewDlPdf.innerHTML = '<i class="ri-file-pdf-line"></i> Download PDF';
            });
        };
    }

    const btnPreviewDlDocx = document.getElementById('btn-preview-dl-docx');
    if (btnPreviewDlDocx) {
        btnPreviewDlDocx.onclick = () => {
            btnPreviewDlDocx.disabled = true;
            btnPreviewDlDocx.innerHTML = '<i class="ri-loader-4-line ri-spin"></i> Downloading...';
            authFetch('/api/resume-forge/export', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    format: 'docx',
                    resume: currentPreviewResumeData,
                    cover_letter_text: currentPreviewCoverLetterText,
                    company_name: currentPreviewCompany,
                    job_title: currentPreviewJobTitle,
                    template_id: selectedResumeTemplateId,
                    type: currentPreviewType
                })
            })
            .then(res => res.blob())
            .then(blob => {
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = `${currentPreviewType === 'resume' ? 'Resume' : 'Cover_Letter'}_${selectedResumeTemplateId}.docx`;
                a.click();
            })
            .finally(() => {
                btnPreviewDlDocx.disabled = false;
                btnPreviewDlDocx.innerHTML = '<i class="ri-file-word-line"></i> Download DOCX';
            });
        };
    }


    // Optimization Trigger
    const btnRunOpt = document.getElementById('btn-run-optimization');
    if (btnRunOpt) {
        btnRunOpt.onclick = () => {
            const jd = document.getElementById('optimizer-jd-input').value.trim();
            if (!jd) {
                alert('Please paste a job description first.');
                return;
            }
            btnRunOpt.disabled = true;
            btnRunOpt.innerHTML = '<i class="ri-loader-4-line ri-spin"></i> Running Optimization...';

            authFetch('/api/resume-forge/optimize', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ job_description: jd, template_id: selectedResumeTemplateId })
            })
            .then(async res => {
                if (!res.ok) {
                    const errData = await res.json().catch(() => ({}));
                    throw new Error(errData.detail || `HTTP ${res.status} error during resume optimization.`);
                }
                return res.json();
            })
            .then(data => {
                tempOptimizedState = data.temporary_resume;
                
                // Show Diff Viewer with Full HTML & LaTeX Code Preview
                const diffContainer = document.getElementById('optimizer-diff-container');
                if (diffContainer) diffContainer.style.display = 'block';
                
                const masterEl = document.getElementById('diff-master-summary');
                const optEl = document.getElementById('diff-optimized-summary');
                
                if (masterEl) masterEl.innerHTML = formatResumeToHTML(data.master_resume, null);
                if (optEl) optEl.innerHTML = formatResumeToHTML(data.temporary_resume, data.latex_code);
                
                // Update ATS tab displays
                const ats = data.ats_analysis;
                document.getElementById('ats-overall-score-display').textContent = `${ats.overall_ats_score}%`;
                document.getElementById('ats-kw-score').textContent = `${ats.keyword_match}%`;
                document.getElementById('ats-skills-score').textContent = `${ats.skills_match}%`;
                document.getElementById('ats-exp-score').textContent = `${ats.experience_match}%`;
                
                const matchedList = document.getElementById('ats-matched-list');
                const missingList = document.getElementById('ats-missing-list');
                if (matchedList) matchedList.innerHTML = ats.matched_keywords.map(k => `<span style="background: rgba(34,197,94,0.15); color: var(--success); padding: 3px 8px; border-radius: 4px; font-size: 11px;">${k}</span>`).join('');
                if (missingList) missingList.innerHTML = ats.missing_keywords.map(k => `<span style="background: rgba(239,68,68,0.15); color: var(--danger); padding: 3px 8px; border-radius: 4px; font-size: 11px;">${k}</span>`).join('');

                // Also trigger Cover Letter & Interview Prep in background
                authFetch('/api/resume-forge/cover-letter', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        company_name: "Target Company",
                        job_title: "QA Automation Engineer",
                        job_description: jd,
                        resume: tempOptimizedState,
                        template_id: selectedResumeTemplateId
                    })
                })
                .then(r => r.json())
                .then(cl => {
                    generatedCoverLetterText = cl.cover_letter;
                    const clBox = document.getElementById('cover-letter-preview-box');
                    if (clBox) clBox.textContent = cl.cover_letter;
                    
                    const dlCard = document.getElementById('optimizer-downloads-card');
                    if (dlCard) dlCard.style.display = 'block';
                });

                authFetch('/api/resume-forge/interview-prep', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        job_title: "QA Automation Engineer",
                        job_description: jd,
                        resume: tempOptimizedState
                    })
                })
                .then(r => r.json())
                .then(ip => {
                    const ipBox = document.getElementById('interview-questions-container');
                    if (ipBox && ip.questions) {
                        ipBox.innerHTML = '';
                        Object.keys(ip.questions).forEach(cat => {
                            let catLabel = cat;
                            const cLower = cat.toLowerCase();
                            if (cLower.includes('technical')) catLabel = 'Technical Challenge';
                            else if (cLower.includes('behavioral')) catLabel = 'Behavioral Challenge';
                            else if (cLower.includes('project')) catLabel = 'Project Challenge';
                            else if (cLower.includes('hr')) catLabel = 'HR Challenge';
                            else if (cLower.includes('coding')) catLabel = 'Coding Challenge';
                            else catLabel = `${cat} Challenge`;

                            const catBox = document.createElement('div');
                            catBox.style.cssText = 'background: rgba(0,0,0,0.2); padding: 16px; border-radius: 8px; border: 1px solid var(--border-color);';
                            catBox.innerHTML = `<h4 style="font-size: 14px; text-transform: uppercase; color: var(--primary); margin-bottom: 8px;"><i class="ri-sword-line"></i> ${catLabel}</h4><ul>${ip.questions[cat].map(q => `<li style="font-size: 13px; margin-bottom: 6px; color: var(--text-primary);">${q}</li>`).join('')}</ul>`;
                            ipBox.appendChild(catBox);
                        });
                    }
                });

                alert('✨ Resume Enchanted! Diff, ATS analysis, cover letter, and Training Arena challenges generated.');
            })
            .catch(err => {
                console.error("Resume Optimization Error:", err);
                alert(`⚠️ Optimization Error: ${err.message}`);
            })
            .finally(() => {
                btnRunOpt.disabled = false;
                btnRunOpt.innerHTML = '<i class="ri-sparkling-fill"></i> ✨ Enchant & Generate Diff';
            });
        };
    }

    // Save as Version Button
    const btnSaveVer = document.getElementById('btn-save-as-version');
    if (btnSaveVer) {
        btnSaveVer.onclick = () => {
            if (!tempOptimizedState) return;
            const vName = prompt('Enter a name for this resume version:', 'Target Role Resume');
            if (!vName) return;
            
            authFetch('/api/resume-forge/versions/save', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    version_name: vName,
                    target_role: "Target Role",
                    content: tempOptimizedState,
                    ats_score: 90
                })
            })
            .then(r => r.json())
            .then(() => {
                alert(`Saved version '${vName}'. Master Resume remains untouched.`);
                fetchResumeVersions();
            });
        };
    }

    // Export Handlers
    const btnPdf = document.getElementById('btn-export-pdf');
    if (btnPdf) {
        btnPdf.onclick = () => {
            const targetResume = tempOptimizedState || masterResumeState;
            if (!targetResume) return;
            authFetch('/api/resume-forge/export', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ format: 'pdf', resume: targetResume, template_id: selectedResumeTemplateId, type: 'resume' })
            })
            .then(res => res.blob())
            .then(blob => {
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = 'Resume_Forge.pdf';
                a.click();
            });
        };
    }

    const btnDocx = document.getElementById('btn-export-docx');
    if (btnDocx) {
        btnDocx.onclick = () => {
            const targetResume = tempOptimizedState || masterResumeState;
            if (!targetResume) return;
            authFetch('/api/resume-forge/export', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ format: 'docx', resume: targetResume, template_id: selectedResumeTemplateId, type: 'resume' })
            })
            .then(res => res.blob())
            .then(blob => {
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = 'Resume_Forge.docx';
                a.click();
            });
        };
    }

    const btnJson = document.getElementById('btn-export-json');
    if (btnJson) {
        btnJson.onclick = () => {
            const targetResume = tempOptimizedState || masterResumeState;
            if (!targetResume) return;
            const str = JSON.stringify(targetResume, null, 2);
            const blob = new Blob([str], { type: 'application/json' });
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = 'Resume_Forge.json';
            a.click();
        };
    }

    const btnMd = document.getElementById('btn-export-md');
    if (btnMd) {
        btnMd.onclick = () => {
            const targetResume = tempOptimizedState || masterResumeState;
            if (!targetResume) return;
            authFetch('/api/resume-forge/export', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ format: 'markdown', resume: targetResume })
            })
            .then(r => r.json())
            .then(data => {
                navigator.clipboard.writeText(data.markdown);
                alert('Resume Markdown copied to clipboard!');
            });
        };
    }

    // Quick custom downloads inside Optimizer tab
    const btnOptDlResumePdf = document.getElementById('btn-opt-dl-resume-pdf');
    if (btnOptDlResumePdf) {
        btnOptDlResumePdf.onclick = () => {
            if (!tempOptimizedState) return;
            loadLivePreview(selectedResumeTemplateId, 'resume', tempOptimizedState);
        };
    }

    const btnOptDlResumeDocx = document.getElementById('btn-opt-dl-resume-docx');
    if (btnOptDlResumeDocx) {
        btnOptDlResumeDocx.onclick = () => {
            if (!tempOptimizedState) return;
            authFetch('/api/resume-forge/export', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    format: 'docx',
                    resume: tempOptimizedState,
                    template_id: selectedResumeTemplateId,
                    type: 'resume'
                })
            })
            .then(res => res.blob())
            .then(blob => {
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = 'Customized_Resume.docx';
                a.click();
            });
        };
    }

    const btnOptDlClPdf = document.getElementById('btn-opt-dl-cl-pdf');
    if (btnOptDlClPdf) {
        btnOptDlClPdf.onclick = () => {
            if (!generatedCoverLetterText) return;
            const targetResume = tempOptimizedState || masterResumeState;
            loadLivePreview(selectedCoverLetterTemplateId, 'coverletter', targetResume, generatedCoverLetterText, "Target Company", "QA Automation Engineer");
        };
    }

    const btnOptDlClDocx = document.getElementById('btn-opt-dl-cl-docx');
    if (btnOptDlClDocx) {
        btnOptDlClDocx.onclick = () => {
            if (!generatedCoverLetterText) return;
            authFetch('/api/resume-forge/export', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    format: 'docx',
                    resume: tempOptimizedState,
                    cover_letter_text: generatedCoverLetterText,
                    company_name: "Target Company",
                    job_title: "QA Automation Engineer",
                    template_id: selectedCoverLetterTemplateId,
                    type: 'coverletter'
                })
            })
            .then(res => res.blob())
            .then(blob => {
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = 'Customized_Cover_Letter.docx';
                a.click();
            });
        };
    }

    // LaTeX Export Handlers
    const btnExportLatex = document.getElementById('btn-export-latex');
    if (btnExportLatex) {
        btnExportLatex.onclick = () => {
            const targetResume = tempOptimizedState || masterResumeState;
            if (!targetResume) return;
            authFetch('/api/resume-forge/export', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ format: 'latex', resume: targetResume, template_id: selectedResumeTemplateId, type: 'resume' })
            })
            .then(res => res.blob())
            .then(blob => {
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = 'Resume_Forge.tex';
                a.click();
            });
        };
    }

    const btnExportCoverLatex = document.getElementById('btn-export-cover-latex');
    if (btnExportCoverLatex) {
        btnExportCoverLatex.onclick = () => {
            if (!generatedCoverLetterText) return;
            const targetResume = tempOptimizedState || masterResumeState;
            authFetch('/api/resume-forge/export', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    format: 'latex',
                    resume: targetResume,
                    cover_letter_text: generatedCoverLetterText,
                    company_name: "Target Company",
                    job_title: "QA Automation Engineer",
                    template_id: selectedCoverLetterTemplateId,
                    type: 'coverletter'
                })
            })
            .then(res => res.blob())
            .then(blob => {
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = 'Cover_Letter.tex';
                a.click();
            });
        };
    }

    const btnOptDlResumeLatex = document.getElementById('btn-opt-dl-resume-latex');
    if (btnOptDlResumeLatex) {
        btnOptDlResumeLatex.onclick = () => {
            if (!tempOptimizedState) return;
            authFetch('/api/resume-forge/export', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ format: 'latex', resume: tempOptimizedState, template_id: selectedResumeTemplateId, type: 'resume' })
            })
            .then(res => res.blob())
            .then(blob => {
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = 'Customized_Resume.tex';
                a.click();
            });
        };
    }

    const btnOptDlClLatex = document.getElementById('btn-opt-dl-cl-latex');
    if (btnOptDlClLatex) {
        btnOptDlClLatex.onclick = () => {
            if (!generatedCoverLetterText) return;
            authFetch('/api/resume-forge/export', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    format: 'latex',
                    resume: tempOptimizedState,
                    cover_letter_text: generatedCoverLetterText,
                    company_name: "Target Company",
                    job_title: "QA Automation Engineer",
                    template_id: selectedCoverLetterTemplateId,
                    type: 'coverletter'
                })
            })
            .then(res => res.blob())
            .then(blob => {
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = 'Customized_Cover_Letter.tex';
                a.click();
            });
        };
    }
});

function formatResumeToHTML(resume, latexCode) {
    if (!resume) return '<div style="color: var(--text-secondary); font-style: italic;">No resume data available.</div>';
    
    const p = resume.personal || {};
    const skills = resume.skills || [];
    const exp = resume.experience || [];
    const edu = resume.education || [];
    
    let html = `
        <div style="font-family: inherit; line-height: 1.5;">
            <div style="margin-bottom: 12px; border-bottom: 1px solid rgba(255,255,255,0.1); padding-bottom: 8px;">
                <div style="font-weight: 700; font-size: 15px; color: var(--primary);">${p.full_name || p.name || 'Candidate Name'}</div>
                <div style="font-size: 12px; color: var(--text-secondary);">${p.headline || p.target_role || ''}</div>
                <div style="font-size: 11px; color: var(--text-muted); margin-top: 4px;">
                    ${[p.email, p.phone, p.location, p.linkedin].filter(Boolean).join(' • ')}
                </div>
            </div>
    `;

    if (p.summary) {
        html += `
            <div style="margin-bottom: 12px;">
                <div style="font-weight: 600; font-size: 12px; text-transform: uppercase; color: var(--primary); margin-bottom: 4px;">Professional Summary</div>
                <p style="margin: 0; font-size: 12px; color: var(--text-primary); line-height: 1.5;">${p.summary}</p>
            </div>
        `;
    }

    if (skills.length > 0) {
        const skillsText = typeof skills[0] === 'object' 
            ? skills.map(s => `<strong>${s.category || 'Skills'}:</strong> ${Array.isArray(s.skills) ? s.skills.join(', ') : s.skills}`).join('<br>')
            : skills.join(', ');
        html += `
            <div style="margin-bottom: 12px;">
                <div style="font-weight: 600; font-size: 12px; text-transform: uppercase; color: var(--primary); margin-bottom: 4px;">Technical Skills</div>
                <div style="font-size: 12px; color: var(--text-primary);">${skillsText}</div>
            </div>
        `;
    }

    if (exp.length > 0) {
        html += `
            <div style="margin-bottom: 12px;">
                <div style="font-weight: 600; font-size: 12px; text-transform: uppercase; color: var(--primary); margin-bottom: 6px;">Work Experience</div>
        `;
        exp.forEach(e => {
            const title = e.title || e.position || '';
            const company = e.company || '';
            const dates = [e.start_date || e.dates, e.end_date].filter(Boolean).join(' - ');
            const highlights = e.highlights || e.bullets || (e.description ? [e.description] : []);
            
            html += `
                <div style="margin-bottom: 8px;">
                    <div style="display: flex; justify-content: space-between; font-size: 12px; font-weight: 600; color: var(--text-primary);">
                        <span>${title} ${company ? '@ ' + company : ''}</span>
                        <span style="font-size: 11px; color: var(--text-muted);">${dates}</span>
                    </div>
                    ${highlights.length > 0 ? `<ul style="margin: 4px 0 0 16px; padding: 0; font-size: 11.5px; color: var(--text-secondary);">${highlights.map(h => `<li style="margin-bottom: 3px;">${h}</li>`).join('')}</ul>` : ''}
                </div>
            `;
        });
        html += `</div>`;
    }

    if (edu.length > 0) {
        html += `
            <div style="margin-bottom: 12px;">
                <div style="font-weight: 600; font-size: 12px; text-transform: uppercase; color: var(--primary); margin-bottom: 4px;">Education</div>
                ${edu.map(ed => `<div style="font-size: 11.5px; color: var(--text-secondary);">${ed.degree || ''} ${ed.institution ? ' - ' + ed.institution : ''} (${ed.year || ed.dates || ''})</div>`).join('')}
            </div>
        `;
    }

    html += `</div>`;
    return html;
}



