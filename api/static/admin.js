// QuestForge Admin Portal Main Controller Script

document.addEventListener('DOMContentLoaded', () => {
    // --- State Variables ---
    let currentAdmin = null;
    let charts = {};
    let usersData = [];
    let auditData = [];

    // --- DOM Elements ---
    const loginOverlay = document.getElementById('login-overlay');
    const loginForm = document.getElementById('login-form');
    const loginUsername = document.getElementById('login-username');
    const loginPassword = document.getElementById('login-password');
    const adminShell = document.getElementById('admin-shell');

    const pageHeading = document.getElementById('page-title-heading');
    const adminDisplayName = document.getElementById('admin-display-name');
    const adminRoleBadge = document.getElementById('admin-role-badge');
    const btnLogout = document.getElementById('btn-logout');

    const terminalMsg = document.getElementById('terminal-msg');

    // --- Tab Switching Config ---
    const navItems = document.querySelectorAll('.sidebar-menu .menu-item');
    const sections = document.querySelectorAll('.content-section');

    let refreshIntervalId = null;

    function startAutoRefresh(section) {
        if (refreshIntervalId) {
            clearInterval(refreshIntervalId);
        }
        refreshIntervalId = setInterval(() => {
            console.log(`[Admin Live Status] Running automatic 30s refresh for section: ${section}`);
            loadSectionData(section);
        }, 30000);
    }

    function navigateToSection(hash) {
        const sectionName = hash ? hash.replace('#', '') : 'dashboard';
        const targetSectionId = `sect-${sectionName}`;
        const targetSection = document.getElementById(targetSectionId);
        
        if (targetSection) {
            // Remove active classes
            sections.forEach(s => s.classList.remove('active'));
            navItems.forEach(n => n.classList.remove('active'));
            
            // Set active target section
            targetSection.classList.add('active');
            
            // Set active sidebar item
            const menuLink = document.getElementById(`menu-${sectionName}`) || document.getElementById('menu-dashboard');
            if (menuLink) {
                menuLink.classList.add('active');
                pageHeading.textContent = menuLink.textContent.trim();
            }
            
            // Trigger specific section data loader
            loadSectionData(sectionName);
            startAutoRefresh(sectionName);

            // Resize charts inside newly visible section
            setTimeout(() => {
                Object.keys(charts).forEach(ctxId => {
                    if (charts[ctxId]) {
                        charts[ctxId].resize();
                    }
                });
            }, 80);
        }
    }

    navItems.forEach(item => {
        item.addEventListener('click', (e) => {
            e.preventDefault();
            const href = item.getAttribute('href');
            window.location.hash = href;
            navigateToSection(href);
        });
    });

    function handleHashRoute() {
        if (localStorage.getItem('adminToken')) {
            navigateToSection(window.location.hash || '#dashboard');
        }
    }
    window.addEventListener('hashchange', handleHashRoute);

    // --- Authentication ---
    function showTerminalMsg(msg, type = 'system') {
        if (!terminalMsg) return;
        terminalMsg.textContent = `[${new Date().toLocaleTimeString()}] ${msg}`;
        terminalMsg.className = `terminal-msg ${type}`;
        terminalMsg.style.display = 'block';
        setTimeout(() => {
            terminalMsg.style.display = 'none';
        }, 5000);
    }

    function checkAuth() {
        const token = localStorage.getItem('adminToken');
        if (!token) {
            loginOverlay.style.display = 'flex';
            adminShell.style.display = 'none';
            return;
        }

        // Fetch Admin profile info
        fetch('/api/admin/profile', {
            headers: { 'X-User-Id': token }
        })
        .then(res => {
            if (res.status === 403 || res.status === 401) {
                localStorage.removeItem('adminToken');
                loginOverlay.style.display = 'flex';
                adminShell.style.display = 'none';
                alert("Access Denied. Admin authentication required.");
                return;
            }
            return res.json();
        })
        .then(data => {
            if (data) {
                currentAdmin = data;
                adminDisplayName.textContent = data.username;
                adminRoleBadge.textContent = data.role;
                
                // Hide Super Admin elements if they are only Admin
                if (data.role !== 'Super Admin') {
                    const superOnlyElements = document.querySelectorAll('.super-only');
                    superOnlyElements.forEach(el => el.style.display = 'none');
                    // Hide modal role updates
                    document.getElementById('modal-btn-role').style.display = 'none';
                    // Disable settings edits
                    const settingsForm = document.getElementById('settings-form');
                    if (settingsForm) {
                        settingsForm.querySelectorAll('input, textarea, select, button').forEach(el => el.disabled = true);
                    }
                } else {
                    document.getElementById('modal-btn-role').style.display = 'inline-block';
                }

                loginOverlay.style.display = 'none';
                adminShell.style.display = 'flex';
                navigateToSection(window.location.hash || '#dashboard');
            }
        })
        .catch(err => {
            console.error("Auth check failed:", err);
            localStorage.removeItem('adminToken');
            loginOverlay.style.display = 'flex';
            adminShell.style.display = 'none';
        });
    }

    if (loginForm) {
        loginForm.addEventListener('submit', (e) => {
            e.preventDefault();
            const username = loginUsername.value.trim();
            const password = loginPassword.value;

            fetch('/api/auth/login', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ username, password })
            })
            .then(res => {
                if (!res.ok) throw new Error("Invalid admin username or password.");
                return res.json();
            })
            .then(data => {
                // Set the token
                localStorage.setItem('adminToken', data.user_id);
                showTerminalMsg("Authentication handshake successful.", "success");
                checkAuth();
            })
            .catch(err => {
                alert(err.message);
            });
        });
    }

    if (btnLogout) {
        btnLogout.addEventListener('click', () => {
            if (refreshIntervalId) {
                clearInterval(refreshIntervalId);
            }
            localStorage.removeItem('adminToken');
            currentAdmin = null;
            checkAuth();
        });
    }

    // --- Charts Helper ---
    function createChart(ctxId, type, labels, data, datasetLabel, color) {
        const ctx = document.getElementById(ctxId);
        if (!ctx) return;
        
        // Destroy existing chart if present
        if (charts[ctxId]) {
            charts[ctxId].destroy();
        }

        const baseColor = color || '#a855f7';
        
        charts[ctxId] = new Chart(ctx, {
            type: type,
            data: {
                labels: labels,
                datasets: [{
                    label: datasetLabel,
                    data: data,
                    backgroundColor: type === 'doughnut' || type === 'pie' ? 
                        ['#a855f7', '#3b82f6', '#10b981', '#f59e0b', '#ef4444', '#6366f1'] : 
                        `${baseColor}20`,
                    borderColor: type === 'doughnut' || type === 'pie' ? '#0c1524' : baseColor,
                    borderWidth: 2,
                    fill: type === 'line',
                    tension: 0.3
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        display: type === 'doughnut' || type === 'pie',
                        labels: { color: '#94a3b8', font: { family: 'Inter' } }
                    }
                },
                scales: type === 'doughnut' || type === 'pie' ? {} : {
                    x: {
                        grid: { color: 'rgba(255, 255, 255, 0.03)' },
                        ticks: { color: '#64748b', font: { family: 'Inter' } }
                    },
                    y: {
                        grid: { color: 'rgba(255, 255, 255, 0.03)' },
                        ticks: { color: '#64748b', font: { family: 'Inter' } }
                    }
                }
            }
        });

        // Trigger initial resize once container reflows
        setTimeout(() => {
            if (charts[ctxId]) {
                charts[ctxId].resize();
            }
        }, 50);
    }

    function updatePendingBadgeCount() {
        const token = localStorage.getItem('adminToken');
        if (!token) return;

        fetch('/api/admin/users/pending', { headers: { 'X-User-Id': token } })
            .then(res => res.json())
            .then(pendingUsers => {
                if (!Array.isArray(pendingUsers)) return;
                const count = pendingUsers.length;
                const sidebarBadge = document.getElementById('menu-users-pending-badge');
                if (sidebarBadge) {
                    sidebarBadge.textContent = count;
                    sidebarBadge.style.display = count > 0 ? 'inline-block' : 'none';
                }
                const headerBadge = document.getElementById('pending-approvals-header-badge');
                const headerCount = document.getElementById('header-pending-count');
                if (headerBadge && headerCount) {
                    headerCount.textContent = count;
                    headerBadge.style.display = count > 0 ? 'flex' : 'none';
                }
            })
            .catch(err => console.error("Error updating pending badge count:", err));
    }

    // --- Dynamic Data Loaders ---
    function loadSectionData(section) {
        updatePendingBadgeCount();
        const token = localStorage.getItem('adminToken');
        if (!token) return;

        const headers = { 'X-User-Id': token };

        if (section === 'dashboard') {
            // Load KPIs
            fetch('/api/admin/dashboard/kpi', { headers })
                .then(res => res.json())
                .then(kpi => {
                    document.getElementById('kpi-total-users').textContent = kpi.total_users;
                    document.getElementById('kpi-active-users').textContent = kpi.active_users_today;
                    document.getElementById('kpi-monthly-rev').textContent = `$${kpi.monthly_revenue}`;
                    document.getElementById('kpi-ai-reqs').textContent = kpi.total_ai_requests;
                    
                    // Resource Progress Bars
                    document.getElementById('sys-cpu-val').textContent = `${kpi.cpu_usage}%`;
                    document.getElementById('sys-cpu-bar').style.width = `${kpi.cpu_usage}%`;
                    document.getElementById('sys-mem-val').textContent = `${kpi.memory_usage}%`;
                    document.getElementById('sys-mem-bar').style.width = `${kpi.memory_usage}%`;
                    document.getElementById('sys-disk-val').textContent = `${kpi.storage_usage}%`;
                    document.getElementById('sys-disk-bar').style.width = `${kpi.storage_usage}%`;
                });

            // Load Charts
            fetch('/api/admin/dashboard/charts', { headers })
                .then(res => res.json())
                .then(data => {
                    createChart('chart-signups', 'line', data.daily_signups.labels, data.daily_signups.data, 'Signups', '#3b82f6');
                    createChart('chart-revenue', 'bar', data.monthly_revenue.labels, data.monthly_revenue.data, 'Revenue (USD)', '#10b981');
                    createChart('chart-ai-usage', 'bar', data.ai_usage.labels, data.ai_usage.data, 'Tokens Executed', '#a855f7');
                    createChart('chart-quest-executions', 'line', data.job_applications.labels, data.job_applications.data, 'Applications', '#f59e0b');
                });
        }
        else if (section === 'users') {
            loadUsersTable();
        }
        else if (section === 'subscriptions') {
            fetch('/api/admin/subscriptions', { headers })
                .then(res => res.json())
                .then(data => {
                    document.getElementById('sub-starter-count').textContent = data.starter_count;
                    document.getElementById('sub-prof-count').textContent = data.professional_count;
                    document.getElementById('sub-enter-count').textContent = data.enterprise_count;
                    document.getElementById('sub-churn').textContent = data.churn_rate;

                    document.getElementById('sub-trial-val').textContent = data.trial_users;
                    document.getElementById('sub-expired-val').textContent = data.expired_users;
                    document.getElementById('sub-conv-val').textContent = data.conversion_rate;
                });

            fetch('/api/admin/dashboard/charts', { headers })
                .then(res => res.json())
                .then(data => {
                    createChart('chart-sub-growth', 'line', data.subscription_growth.labels, data.subscription_growth.data, 'Subscribers', '#a855f7');
                });
        }
        else if (section === 'revenue') {
            fetch('/api/admin/revenue', { headers })
                .then(res => res.json())
                .then(data => {
                    document.getElementById('rev-mrr').textContent = `$${data.mrr}`;
                    document.getElementById('rev-arr').textContent = `$${data.arr}`;
                    document.getElementById('rev-today').textContent = `$${data.today_revenue}`;
                    document.getElementById('rev-net').textContent = `$${data.net_revenue}`;

                    // Country Distribution Chart
                    const cLabels = Object.keys(data.countries);
                    const cVals = Object.values(data.countries).map(v => parseInt(v));
                    createChart('chart-rev-countries', 'doughnut', cLabels, cVals, 'Revenue % by Country');

                    // Plan Distribution Chart
                    const pLabels = Object.keys(data.plans);
                    const pVals = Object.values(data.plans).map(v => parseInt(v));
                    createChart('chart-rev-plans', 'pie', pLabels, pVals, 'Revenue % by Plan');
                });
        }
        else if (section === 'ai-analytics') {
            fetch('/api/admin/ai-analytics', { headers })
                .then(res => res.json())
                .then(data => {
                    const logs = data.logs || [];
                    const metrics = data.metrics || {};
                    const tbody = document.getElementById('ai-table-body');
                    tbody.innerHTML = '';
                    
                    logs.forEach(l => {
                        const tr = document.createElement('tr');
                        const cost = l.cost_usd ? `$${l.cost_usd.toFixed(5)}` : '$0.00000';
                        tr.innerHTML = `
                            <td>${l.id}</td>
                            <td style="font-weight:600; color:#fff;">User ID: ${l.user_id}</td>
                            <td><span class="badge" style="background:rgba(255,255,255,0.05); color:#fff;">${l.provider}</span></td>
                            <td><code>${l.model}</code></td>
                            <td>${l.feature_name || 'General'}</td>
                            <td>${l.tokens_used} (${l.prompt_tokens || 0} / ${l.completion_tokens || 0})</td>
                            <td style="color:#10b981;">${cost}</td>
                            <td>${l.latency_ms} ms</td>
                            <td style="color:${l.status === 'failed' ? 'var(--alert-error)' : 'var(--text-secondary)'};">${l.status === 'failed' ? 'Failed' : 'Success'}</td>
                            <td style="color:var(--text-secondary);">${new Date(l.timestamp).toLocaleString()}</td>
                        `;
                        tbody.appendChild(tr);
                    });

                    document.getElementById('ai-kpi-cost').textContent = metrics.avg_cost ? `$${metrics.avg_cost.toFixed(5)}` : '--';
                    document.getElementById('ai-kpi-latency').textContent = metrics.avg_latency ? `${Math.round(metrics.avg_latency)} ms` : '--';
                    
                    const kpiTotalReqs = document.getElementById('ai-kpi-total-requests');
                    if (kpiTotalReqs) kpiTotalReqs.textContent = metrics.total_requests || '0';
                    
                    const kpiSuccessRate = document.getElementById('ai-kpi-success-rate');
                    if (kpiSuccessRate) kpiSuccessRate.textContent = metrics.success_rate || '100.0%';
                    
                    const kpiTotalTokens = document.getElementById('ai-kpi-total-tokens');
                    if (kpiTotalTokens) kpiTotalTokens.textContent = metrics.total_tokens || '0';
                });
        }
        else if (section === 'resume-forge') {
            fetch('/api/admin/resume-analytics', { headers })
                .then(res => res.json())
                .then(data => {
                    document.getElementById('res-kpi-count').textContent = data.resumes_generated;
                    document.getElementById('res-kpi-ats').textContent = data.ats_checks;
                    document.getElementById('res-kpi-covers').textContent = data.cover_letters_generated;
                    document.getElementById('res-kpi-questions').textContent = data.interview_questions;

                    const tLabels = Object.keys(data.templates);
                    const tVals = Object.values(data.templates);
                    createChart('chart-res-templates', 'bar', tLabels, tVals, 'Resumes Generated', '#6366f1');
                });
        }
        else if (section === 'job-analytics') {
            fetch('/api/admin/job-analytics', { headers })
                .then(res => res.json())
                .then(data => {
                    document.getElementById('job-kpi-scraped').textContent = data.jobs_scraped;
                    document.getElementById('job-kpi-matched').textContent = data.jobs_matched;
                    document.getElementById('job-kpi-applied').textContent = data.jobs_applied;
                    document.getElementById('job-kpi-success').textContent = data.application_success_rate;

                    createChart('chart-job-portals', 'bar', 
                        ['Naukri Scraped', 'Naukri Applied', 'Resume Uploads', 'Quest Scraped', 'Quest Applied'], 
                        [
                            data.portal_breakdown.naukri.scraped, data.portal_breakdown.naukri.applied,
                            data.portal_breakdown.resume_upload.scraped,
                            data.portal_breakdown.quest.scraped, data.portal_breakdown.quest.applied
                        ], 
                        'Applications Count', '#f59e0b');
                });
        }
        else if (section === 'quest-scheduler') {
            fetch('/api/admin/scheduler', { headers })
                .then(res => res.json())
                .then(data => {
                    document.getElementById('sched-kpi-active').textContent = data.active_schedulers;
                    document.getElementById('sched-kpi-disabled').textContent = data.disabled_schedulers;
                    document.getElementById('sched-kpi-daemon').textContent = data.daemon_status || '--';
                    document.getElementById('sched-kpi-next-run').textContent = data.next_run !== 'None' ? new Date(data.next_run).toLocaleTimeString() : 'None';
                    document.getElementById('sched-kpi-avg-time').textContent = data.execution_time_seconds ? `${data.execution_time_seconds}s` : '0s';

                    const tbody = document.getElementById('sched-table-body');
                    tbody.innerHTML = '';
                    data.recent_executions.forEach(e => {
                        const tr = document.createElement('tr');
                        const duration = e.completed_at ? `${Math.round((new Date(e.completed_at) - new Date(e.started_at)) / 1000)}s` : 'Active';
                        const statusBadge = e.status === 'Completed' ? '<span class="badge badge-active">Completed</span>' : '<span class="badge badge-suspended">Failed</span>';
                        tr.innerHTML = `
                            <td>${e.id}</td>
                            <td>User ID: ${e.user_id}</td>
                            <td>${statusBadge}</td>
                            <td>${e.jobs_found}</td>
                            <td>${e.jobs_applied}</td>
                            <td style="color:#ef4444; max-width:200px; overflow:hidden; text-overflow:ellipsis;">${e.errors || 'None'}</td>
                            <td>${new Date(e.started_at).toLocaleString()}</td>
                            <td>${duration}</td>
                        `;
                        tbody.appendChild(tr);
                    });
                });
        }
        else if (section === 'portals') {
            fetch('/api/admin/portals', { headers })
                .then(res => res.json())
                .then(healths => {
                    const tbody = document.getElementById('portals-table-body');
                    tbody.innerHTML = '';
                    healths.forEach(h => {
                        const tr = document.createElement('tr');
                        const statusBadge = h.status === 'Healthy' ? '<span class="badge badge-active">Healthy</span>' : (h.status === 'Warning' ? '<span class="badge" style="background:#f59e0b; color:#fff;">Warning</span>' : '<span class="badge badge-suspended">Offline</span>');
                        tr.innerHTML = `
                            <td style="text-transform: capitalize; font-weight:600; color:#fff;">${h.portal_name}</td>
                            <td>${h.configured ? 'Yes' : 'No'}</td>
                            <td>${h.enabled ? 'Yes' : 'No'}</td>
                            <td>${h.last_sync !== 'Never' ? new Date(h.last_sync).toLocaleString() : 'Never'}</td>
                            <td>${h.sync_success_rate}%</td>
                            <td>${h.failed_login_count}</td>
                            <td>${h.avg_runtime_sec}s</td>
                            <td>${statusBadge}</td>
                        `;
                        tbody.appendChild(tr);
                    });
                });
        }
        else if (section === 'system-health') {
            fetch('/api/admin/system-health', { headers })
                .then(res => res.json())
                .then(healths => {
                    const tbody = document.getElementById('health-table-body');
                    tbody.innerHTML = '';
                    healths.forEach(h => {
                        const tr = document.createElement('tr');
                        tr.innerHTML = `
                            <td>${new Date(h.timestamp).toLocaleString()}</td>
                            <td><span class="badge badge-active">${h.api_status}</span></td>
                            <td><span class="badge badge-active">${h.database_status}</span></td>
                            <td><span class="badge badge-active">${h.redis_status}</span></td>
                            <td><span class="badge badge-active">${h.queue_status}</span></td>
                            <td>${h.disk_usage_percent}%</td>
                            <td>${h.cpu_usage_percent}%</td>
                            <td>${h.memory_usage_percent}%</td>
                        `;
                        tbody.appendChild(tr);
                    });
                });
        }
        else if (section === 'audit-logs') {
            loadAuditLogsTable();
        }
        else if (section === 'settings') {
            fetch('/api/admin/settings', { headers })
                .then(res => res.json())
                .then(data => {
                    // Populate Form settings fields
                    document.getElementById('set-priority').value = data.settings.ai_provider_priority || '["gemini", "openai"]';
                    let plans = {};
                    try {
                        plans = JSON.parse(data.settings.subscription_plans || '{}');
                    } catch(e) {
                        console.warn("Could not parse subscription_plans JSON:", e);
                    }
                    if (plans.Explorer) {
                        if (document.getElementById('plan-explorer-price')) document.getElementById('plan-explorer-price').value = plans.Explorer.price ?? 0;
                        if (document.getElementById('plan-explorer-resumes')) document.getElementById('plan-explorer-resumes').value = plans.Explorer.limits?.resumes ?? 1;
                        if (document.getElementById('plan-explorer-aireq')) document.getElementById('plan-explorer-aireq').value = plans.Explorer.limits?.ai_requests ?? 20;
                        if (document.getElementById('plan-explorer-jobs')) document.getElementById('plan-explorer-jobs').value = plans.Explorer.limits?.jobs ?? 10;
                    }
                    if (plans.Starter) {
                        if (document.getElementById('plan-starter-price')) document.getElementById('plan-starter-price').value = plans.Starter.price ?? 19;
                        if (document.getElementById('plan-starter-resumes')) document.getElementById('plan-starter-resumes').value = plans.Starter.limits?.resumes ?? 5;
                        if (document.getElementById('plan-starter-aireq')) document.getElementById('plan-starter-aireq').value = plans.Starter.limits?.ai_requests ?? 100;
                        if (document.getElementById('plan-starter-jobs')) document.getElementById('plan-starter-jobs').value = plans.Starter.limits?.jobs ?? 50;
                    }
                    if (plans.Professional) {
                        if (document.getElementById('plan-pro-price')) document.getElementById('plan-pro-price').value = plans.Professional.price ?? 49;
                        if (document.getElementById('plan-pro-resumes')) document.getElementById('plan-pro-resumes').value = plans.Professional.limits?.resumes ?? 20;
                        if (document.getElementById('plan-pro-aireq')) document.getElementById('plan-pro-aireq').value = plans.Professional.limits?.ai_requests ?? 500;
                        if (document.getElementById('plan-pro-jobs')) document.getElementById('plan-pro-jobs').value = plans.Professional.limits?.jobs ?? 300;
                    }
                    if (plans.Enterprise) {
                        if (document.getElementById('plan-enterprise-price')) document.getElementById('plan-enterprise-price').value = plans.Enterprise.price ?? 199;
                        if (document.getElementById('plan-enterprise-resumes')) document.getElementById('plan-enterprise-resumes').value = plans.Enterprise.limits?.resumes ?? 100;
                        if (document.getElementById('plan-enterprise-aireq')) document.getElementById('plan-enterprise-aireq').value = plans.Enterprise.limits?.ai_requests ?? 2000;
                        if (document.getElementById('plan-enterprise-jobs')) document.getElementById('plan-enterprise-jobs').value = plans.Enterprise.limits?.jobs ?? 1500;
                    }
                    
                    document.getElementById('flag-maintenance').checked = data.flags.maintenance_mode || false;
                    document.getElementById('flag-announcements').checked = data.flags.announcements || false;
                    document.getElementById('flag-email').checked = data.flags.email_notifications || false;
                    document.getElementById('flag-resume-forge').checked = data.flags.resume_forge !== false;
                    document.getElementById('flag-quest-scheduler').checked = data.flags.quest_scheduler !== false;
                    document.getElementById('flag-auto-apply').checked = data.flags.auto_apply !== false;
                    document.getElementById('flag-portal-sync').checked = data.flags.portal_sync !== false;
                    document.getElementById('flag-run-headless').checked = data.flags.run_headless !== false;

                    const subLimitsActive = data.flags.subscription_limits !== false;
                    const subLimitMain = document.getElementById('flag-subscription-limits');
                    const subLimitToggle = document.getElementById('flag-sub-limits-toggle');
                    const subLimitLabel = document.getElementById('sub-limits-status-label');

                    const updateSubLimitsUI = (isEnforced) => {
                        if (subLimitMain) subLimitMain.checked = isEnforced;
                        if (subLimitToggle) subLimitToggle.checked = isEnforced;
                        if (subLimitLabel) {
                            subLimitLabel.textContent = isEnforced ? 'ENFORCED MODE' : 'UNLIMITED MODE';
                            subLimitLabel.style.color = isEnforced ? '#4ade80' : '#eab308';
                        }
                    };

                    updateSubLimitsUI(subLimitsActive);

                    if (subLimitMain) subLimitMain.onchange = (e) => updateSubLimitsUI(e.target.checked);
                    if (subLimitToggle) subLimitToggle.onchange = (e) => updateSubLimitsUI(e.target.checked);

                    document.getElementById('set-maintenance-msg').value = data.settings.maintenance_message || '';
                    if (document.getElementById('set-timeout')) {
                        document.getElementById('set-timeout').value = data.settings.timeout || 30000;
                    }
                    if (document.getElementById('set-maxjobs')) {
                        document.getElementById('set-maxjobs').value = data.settings.max_jobs_per_role || 20;
                    }
                    
                    // Populate new AI & SMTP fields
                    document.getElementById('set-gemini-key').value = data.settings.gemini_api_key || '';
                    document.getElementById('set-openai-key').value = data.settings.openai_api_key || '';
                    document.getElementById('set-claude-key').value = data.settings.claude_api_key || '';
                    document.getElementById('set-deepseek-key').value = data.settings.deepseek_api_key || '';
                    document.getElementById('set-primary-model').value = data.settings.ai_primary_model || 'gemini-3.5-flash';
                    document.getElementById('set-fallback-model').value = data.settings.ai_fallback_model || 'gpt-4o-mini';
                    document.getElementById('set-temperature').value = data.settings.ai_temperature || '0.3';
                    document.getElementById('set-max-tokens').value = data.settings.ai_max_tokens || '2048';
                    
                    document.getElementById('set-smtp-host').value = data.settings.email_smtp_server || 'smtp.gmail.com';
                    document.getElementById('set-smtp-port').value = data.settings.email_smtp_port || '587';
                    document.getElementById('set-smtp-sender').value = data.settings.email_sender || '';
                    document.getElementById('set-smtp-password').value = data.settings.email_password || '';
                    document.getElementById('set-smtp-recipient').value = data.settings.email_admin_recipient || 'admin@questforge.io';
                    document.getElementById('set-announcement').value = data.settings.announcement_message || '';
                    if (document.getElementById('set-proxies')) {
                        document.getElementById('set-proxies').value = data.settings.rotating_proxies || '';
                    }
                    document.getElementById('flag-ai-enabled').checked = (data.flags.ai_enabled !== false && data.settings.ai_enabled !== 'false');
                });
        }
    }

    // --- Search & Search Handlers ---
    const btnSearchUsers = document.getElementById('btn-search-users');
    const usersSearchInput = document.getElementById('users-search-input');
    const filterUserRole = document.getElementById('filter-user-role');

    function escapeHTML(str) {
        if (!str) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    function loadPendingUsersTable() {
        const token = localStorage.getItem('adminToken');
        if (!token) return;

        fetch('/api/admin/users/pending', { headers: { 'X-User-Id': token } })
            .then(res => res.json())
            .then(pendingUsers => {
                const tbody = document.getElementById('pending-users-table-body');
                
                // Update badge counts globally
                const count = pendingUsers.length;
                const sidebarBadge = document.getElementById('menu-users-pending-badge');
                if (sidebarBadge) {
                    sidebarBadge.textContent = count;
                    sidebarBadge.style.display = count > 0 ? 'inline-block' : 'none';
                }
                const headerBadge = document.getElementById('pending-approvals-header-badge');
                const headerCount = document.getElementById('header-pending-count');
                if (headerBadge && headerCount) {
                    headerCount.textContent = count;
                    headerBadge.style.display = count > 0 ? 'flex' : 'none';
                }
                const badge = document.getElementById('pending-users-badge');
                if (badge) {
                    badge.textContent = `${count} Pending`;
                    badge.style.background = count > 0 ? '#a855f7' : '#6b7280';
                }

                if (!tbody) return;
                tbody.innerHTML = '';

                if (!Array.isArray(pendingUsers) || pendingUsers.length === 0) {
                    tbody.innerHTML = '<tr><td colspan="6" style="text-align: center; color: var(--text-secondary); padding: 15px; font-style: italic;">No pending access requests. All registered users are approved.</td></tr>';
                    return;
                }

                pendingUsers.forEach(u => {
                    const tr = document.createElement('tr');
                    const safeUsername = escapeHTML(u.username);
                    const safeBetaCode = escapeHTML(u.beta_code || 'N/A');
                    const signupDate = u.signup_date !== 'N/A' ? new Date(u.signup_date).toLocaleString() : 'N/A';
                    tr.innerHTML = `
                        <td>${u.id}</td>
                        <td style="font-weight: 600; color: #fff;">${safeUsername}</td>
                        <td><code style="background: rgba(168,85,247,0.15); color: #c084fc; padding: 2px 6px; border-radius: 4px; font-weight: 700;">${safeBetaCode}</code></td>
                        <td>${signupDate}</td>
                        <td><span class="badge" style="background: #f59e0b; color: #fff;">Pending Approval</span></td>
                        <td style="display: flex; gap: 8px;">
                            <button class="btn btn-primary btn-small btn-approve-user" data-uid="${u.id}" data-name="${safeUsername}" style="padding: 4px 10px; font-size: 11px; background: #10b981; border: none;"><i class="ri-check-line"></i> Approve Access</button>
                            <button class="btn btn-secondary btn-small btn-reject-user text-danger" data-uid="${u.id}" data-name="${safeUsername}" style="padding: 4px 10px; font-size: 11px;"><i class="ri-close-line"></i> Reject</button>
                        </td>
                    `;
                    tbody.appendChild(tr);
                });

                // Attach Handlers
                tbody.querySelectorAll('.btn-approve-user').forEach(btn => {
                    btn.onclick = () => {
                        const uid = btn.getAttribute('data-uid');
                        const name = btn.getAttribute('data-name');
                        if (confirm(`Approve Beta Application access for user '${name}'?`)) {
                            fetch(`/api/admin/users/${uid}/approve`, {
                                method: 'POST',
                                headers: { 'X-User-Id': token }
                            })
                            .then(res => res.json())
                            .then(res => {
                                showTerminalMsg(res.message || 'User approved!', 'success');
                                loadPendingUsersTable();
                                loadUsersTable();
                            });
                        }
                    };
                });

                tbody.querySelectorAll('.btn-reject-user').forEach(btn => {
                    btn.onclick = () => {
                        const uid = btn.getAttribute('data-uid');
                        const name = btn.getAttribute('data-name');
                        if (confirm(`Reject and delete pending access request for user '${name}'?`)) {
                            fetch(`/api/admin/users/${uid}/reject`, {
                                method: 'POST',
                                headers: { 'X-User-Id': token }
                            })
                            .then(res => res.json())
                            .then(res => {
                                showTerminalMsg(res.message || 'User request rejected!', 'warning');
                                loadPendingUsersTable();
                                loadUsersTable();
                            });
                        }
                    };
                });
            })
            .catch(err => console.error("Error loading pending users:", err));
    }

    function loadUsersTable() {
        loadPendingUsersTable();
        const query = usersSearchInput ? usersSearchInput.value.trim() : '';
        const role = filterUserRole ? filterUserRole.value : '';
        
        let url = `/api/admin/users?`;
        if (query) url += `search=${query}&`;
        if (role) url += `role=${role}`;

        fetch(url, { headers: { 'X-User-Id': localStorage.getItem('adminToken') } })
            .then(res => res.json())
            .then(users => {
                usersData = users;
                const tbody = document.getElementById('users-table-body');
                tbody.innerHTML = '';

                users.forEach(u => {
                    const statusClass = u.status === 'Active' ? 'badge-active' : (u.status === 'Pending Approval' ? 'badge-suspended' : 'badge-suspended');
                    const roleClass = u.role === 'Super Admin' ? 'badge-superadmin' : (u.role === 'Admin' ? 'badge-admin' : 'badge-user');
                    const tr = document.createElement('tr');
                    tr.innerHTML = `
                        <td>${u.id}</td>
                        <td style="font-weight: 600; color: #fff;">${escapeHTML(u.username)}</td>
                        <td>${u.plan}</td>
                        <td><span class="badge ${statusClass}">${u.status}</span></td>
                        <td><span class="badge ${roleClass}">${u.role}</span></td>
                        <td>${u.country}</td>
                        <td>${new Date(u.signup_date).toLocaleDateString()}</td>
                        <td>${u.last_login !== 'Never' ? new Date(u.last_login).toLocaleString() : 'Never'}</td>
                        <td>
                            <button class="btn btn-secondary btn-small btn-view-user" data-uid="${u.id}" style="padding:4px 8px; font-size:11px;">View</button>
                        </td>
                    `;
                    tbody.appendChild(tr);
                });

                // Attach View Click handlers
                tbody.querySelectorAll('.btn-view-user').forEach(btn => {
                    btn.onclick = () => {
                        const uid = btn.getAttribute('data-uid');
                        openUserDetailsModal(uid);
                    };
                });
            });
    }

    if (btnSearchUsers) {
        btnSearchUsers.onclick = loadUsersTable;
    }
    if (filterUserRole) {
        filterUserRole.onchange = loadUsersTable;
    }

    // --- User Details Modal ---
    const userModal = document.getElementById('user-modal');
    const btnCloseModal = document.getElementById('btn-close-modal');
    
    // Modal buttons actions
    const modalBtnStatus = document.getElementById('modal-btn-status');
    const modalBtnPlan = document.getElementById('modal-btn-plan');
    const modalBtnRole = document.getElementById('modal-btn-role');
    const modalBtnPw = document.getElementById('modal-btn-pw');
    const modalBtnDelete = document.getElementById('modal-btn-delete');

    let activeModalUser = null;

    function openUserDetailsModal(uid) {
        const token = localStorage.getItem('adminToken');
        fetch(`/api/admin/users/${uid}`, { headers: { 'X-User-Id': token } })
            .then(res => res.json())
            .then(details => {
                activeModalUser = details.user;
                
                document.getElementById('modal-user-title').textContent = `User Details: ${activeModalUser.username}`;
                document.getElementById('modal-plan').textContent = activeModalUser.plan;
                document.getElementById('modal-status').textContent = activeModalUser.status;
                document.getElementById('modal-role').textContent = activeModalUser.role;
                document.getElementById('modal-country').textContent = activeModalUser.country;
                document.getElementById('modal-signup').textContent = new Date(activeModalUser.signup_date).toLocaleDateString();

                document.getElementById('modal-resumes').textContent = details.resumes_count;
                document.getElementById('modal-jobs').textContent = details.jobs_applied_count;
                document.getElementById('modal-creds').textContent = `Naukri: ${details.naukri_credentials_status} / LinkedIn: ${details.linkedin_credentials_status}`;
                document.getElementById('modal-ai').textContent = details.ai_usage_count;

                // Quest Log Table inside modal
                const questBody = document.getElementById('modal-quests-table');
                questBody.innerHTML = '';
                if (details.quests.length === 0) {
                    questBody.innerHTML = '<tr><td colspan="5" style="text-align:center; font-style:italic;">No quest execution history logged.</td></tr>';
                } else {
                    details.quests.forEach(q => {
                        const tr = document.createElement('tr');
                        const duration = q.completed_at ? `${Math.round((new Date(q.completed_at) - new Date(q.started_at)) / 1000)}s` : 'Active';
                        tr.innerHTML = `
                            <td><span class="badge ${q.status === 'completed' ? 'badge-active' : 'badge-suspended'}">${q.status}</span></td>
                            <td>${q.jobs_scraped}</td>
                            <td>${q.jobs_applied}</td>
                            <td>${new Date(q.started_at).toLocaleString()}</td>
                            <td>${duration}</td>
                        `;
                        questBody.appendChild(tr);
                    });
                }

                // Status Action Button
                modalBtnStatus.textContent = activeModalUser.status === 'Active' ? 'Suspend User' : 'Activate User';
                modalBtnStatus.className = activeModalUser.status === 'Active' ? 'btn btn-secondary text-danger' : 'btn btn-secondary text-success';
                
                userModal.style.display = 'flex';
            });
    }

    if (btnCloseModal) {
        btnCloseModal.onclick = () => {
            userModal.style.display = 'none';
            activeModalUser = null;
        };
    }

    // Modal Operations Handlers
    if (modalBtnStatus) {
        modalBtnStatus.onclick = () => {
            if (!activeModalUser) return;
            const newStatus = activeModalUser.status === 'Active' ? 'Suspended' : 'Active';
            if (confirm(`Are you sure you want to set status of ${activeModalUser.username} to ${newStatus}?`)) {
                fetch(`/api/admin/users/${activeModalUser.id}/status`, {
                    method: 'POST',
                    headers: { 
                        'Content-Type': 'application/json',
                        'X-User-Id': localStorage.getItem('adminToken')
                    },
                    body: JSON.stringify({ status: newStatus })
                })
                .then(res => res.json())
                .then(() => {
                    showTerminalMsg(`User status updated successfully to ${newStatus}.`, "success");
                    userModal.style.display = 'none';
                    loadUsersTable();
                });
            }
        };
    }

    if (modalBtnPlan) {
        modalBtnPlan.onclick = () => {
            if (!activeModalUser) return;
            const newPlan = prompt(`Enter new Plan for ${activeModalUser.username} (Free / Starter / Professional / Enterprise):`, activeModalUser.plan);
            if (newPlan && ['Free', 'Starter', 'Professional', 'Enterprise'].includes(newPlan)) {
                fetch(`/api/admin/users/${activeModalUser.id}/plan`, {
                    method: 'POST',
                    headers: { 
                        'Content-Type': 'application/json',
                        'X-User-Id': localStorage.getItem('adminToken')
                    },
                    body: JSON.stringify({ plan: newPlan })
                })
                .then(res => res.json())
                .then(() => {
                    showTerminalMsg(`User subscription plan updated successfully to ${newPlan}.`, "success");
                    userModal.style.display = 'none';
                    loadUsersTable();
                });
            } else if (newPlan) {
                alert("Invalid plan choice. Allowed values: Free, Starter, Professional, Enterprise.");
            }
        };
    }

    if (modalBtnRole) {
        modalBtnRole.onclick = () => {
            if (!activeModalUser) return;
            const newRole = prompt(`Enter new Role for ${activeModalUser.username} (User / Admin / Super Admin):`, activeModalUser.role);
            if (newRole && ['User', 'Admin', 'Super Admin'].includes(newRole)) {
                fetch(`/api/admin/users/${activeModalUser.id}/role`, {
                    method: 'POST',
                    headers: { 
                        'Content-Type': 'application/json',
                        'X-User-Id': localStorage.getItem('adminToken')
                    },
                    body: JSON.stringify({ role: newRole })
                })
                .then(res => res.json())
                .then(() => {
                    showTerminalMsg(`User role updated successfully to ${newRole}.`, "success");
                    userModal.style.display = 'none';
                    loadUsersTable();
                });
            } else if (newRole) {
                alert("Invalid role choice. Allowed values: User, Admin, Super Admin.");
            }
        };
    }

    if (modalBtnPw) {
        modalBtnPw.onclick = () => {
            if (!activeModalUser) return;
            const newPassword = prompt(`Enter new Password for ${activeModalUser.username}:`);
            if (newPassword && newPassword.trim().length > 3) {
                fetch(`/api/admin/users/${activeModalUser.id}/reset-password`, {
                    method: 'POST',
                    headers: { 
                        'Content-Type': 'application/json',
                        'X-User-Id': localStorage.getItem('adminToken')
                    },
                    body: JSON.stringify({ password: newPassword.trim() })
                })
                .then(res => res.json())
                .then(() => {
                    showTerminalMsg(`Password reset successfully for ${activeModalUser.username}.`, "success");
                    userModal.style.display = 'none';
                });
            } else if (newPassword) {
                alert("Password must be at least 4 characters.");
            }
        };
    }

    if (modalBtnDelete) {
        modalBtnDelete.onclick = () => {
            if (!activeModalUser) return;
            if (confirm(`CRITICAL WARNING: Are you absolutely sure you want to permanently delete the account of ${activeModalUser.username}? All profiles, schedulers, and metrics will be dropped. This is irreversible.`)) {
                fetch(`/api/admin/users/${activeModalUser.id}`, {
                    method: 'DELETE',
                    headers: { 'X-User-Id': localStorage.getItem('adminToken') }
                })
                .then(res => res.json())
                .then(() => {
                    showTerminalMsg(`User ${activeModalUser.username} permanently deleted.`, "success");
                    userModal.style.display = 'none';
                    loadUsersTable();
                });
            }
        };
    }

    // --- Audit Logs Table ---
    const btnSearchAudit = document.getElementById('btn-search-audit');
    const auditSearchInput = document.getElementById('audit-search-input');
    const btnExportCsv = document.getElementById('btn-export-csv');

    function loadAuditLogsTable() {
        const query = auditSearchInput ? auditSearchInput.value.trim() : '';
        let url = `/api/admin/audit-logs?`;
        if (query) url += `search=${query}`;

        fetch(url, { headers: { 'X-User-Id': localStorage.getItem('adminToken') } })
            .then(res => res.json())
            .then(logs => {
                auditData = logs;
                const tbody = document.getElementById('audit-table-body');
                tbody.innerHTML = '';

                logs.forEach(l => {
                    const tr = document.createElement('tr');
                    tr.innerHTML = `
                        <td>${l.id}</td>
                        <td style="font-weight:600;">User ID: ${l.user_id || 'Global'}</td>
                        <td><span class="badge" style="background:rgba(255,255,255,0.05); color:#fff;">${l.action}</span></td>
                        <td style="color:#fff;">${l.details}</td>
                        <td><code>${l.ip_address || 'N/A'}</code></td>
                        <td style="color:var(--text-secondary);">${new Date(l.timestamp).toLocaleString()}</td>
                    `;
                    tbody.appendChild(tr);
                });
            });
    }

    if (btnSearchAudit) {
        btnSearchAudit.onclick = loadAuditLogsTable;
    }

    if (btnExportCsv) {
        btnExportCsv.onclick = () => {
            const token = localStorage.getItem('adminToken');
            // Trigger download direct endpoint
            window.location.href = `/api/admin/audit-logs/export?x-user-id=${encodeURIComponent(token)}`;
        };
    }

    // --- Settings Submit Handler ---
    const settingsForm = document.getElementById('settings-form');
    if (settingsForm) {
        settingsForm.onsubmit = (e) => {
            e.preventDefault();
            
            const plansJson = {
                Explorer: {
                    price: parseFloat(document.getElementById('plan-explorer-price')?.value) || 0,
                    limits: {
                        resumes: parseInt(document.getElementById('plan-explorer-resumes')?.value) || 1,
                        ai_requests: parseInt(document.getElementById('plan-explorer-aireq')?.value) || 20,
                        jobs: parseInt(document.getElementById('plan-explorer-jobs')?.value) || 10
                    }
                },
                Starter: {
                    price: parseFloat(document.getElementById('plan-starter-price')?.value) || 19,
                    limits: {
                        resumes: parseInt(document.getElementById('plan-starter-resumes')?.value) || 5,
                        ai_requests: parseInt(document.getElementById('plan-starter-aireq')?.value) || 100,
                        jobs: parseInt(document.getElementById('plan-starter-jobs')?.value) || 50
                    }
                },
                Professional: {
                    price: parseFloat(document.getElementById('plan-pro-price')?.value) || 49,
                    limits: {
                        resumes: parseInt(document.getElementById('plan-pro-resumes')?.value) || 20,
                        ai_requests: parseInt(document.getElementById('plan-pro-aireq')?.value) || 500,
                        jobs: parseInt(document.getElementById('plan-pro-jobs')?.value) || 300
                    }
                },
                Enterprise: {
                    price: parseFloat(document.getElementById('plan-enterprise-price')?.value) || 199,
                    limits: {
                        resumes: parseInt(document.getElementById('plan-enterprise-resumes')?.value) || 100,
                        ai_requests: parseInt(document.getElementById('plan-enterprise-aireq')?.value) || 2000,
                        jobs: parseInt(document.getElementById('plan-enterprise-jobs')?.value) || 1500
                    }
                }
            };

            const priorityStr = document.getElementById('set-priority').value.trim();
            const maintenance = document.getElementById('flag-maintenance').checked;
            const announcements = document.getElementById('flag-announcements').checked;
            const emails = document.getElementById('flag-email').checked;
            const resumeForge = document.getElementById('flag-resume-forge').checked;
            const questScheduler = document.getElementById('flag-quest-scheduler').checked;
            const autoApply = document.getElementById('flag-auto-apply').checked;
            const portalSync = document.getElementById('flag-portal-sync').checked;
            const runHeadless = document.getElementById('flag-run-headless').checked;
            const maintMsg = document.getElementById('set-maintenance-msg').value.trim();
            
            // New inputs
            const geminiKey = document.getElementById('set-gemini-key').value;
            const openaiKey = document.getElementById('set-openai-key').value;
            const claudeKey = document.getElementById('set-claude-key').value;
            const deepseekKey = document.getElementById('set-deepseek-key').value;
            const primaryModel = document.getElementById('set-primary-model').value.trim();
            const fallbackModel = document.getElementById('set-fallback-model').value.trim();
            const temp = document.getElementById('set-temperature').value;
            const maxTokens = document.getElementById('set-max-tokens').value;
            
            const smtpHost = document.getElementById('set-smtp-host').value.trim();
            const smtpPort = document.getElementById('set-smtp-port').value;
            const smtpSender = document.getElementById('set-smtp-sender').value.trim();
            const smtpPassword = document.getElementById('set-smtp-password').value;
            const smtpRecipient = document.getElementById('set-smtp-recipient').value.trim();
            const announcement = document.getElementById('set-announcement').value.trim();
            const aiEnabled = document.getElementById('flag-ai-enabled').checked;
            const proxiesTextarea = document.getElementById('set-proxies');
            const rotatingProxiesVal = proxiesTextarea ? proxiesTextarea.value.trim() : "";

            const timeoutInput = document.getElementById('set-timeout');
            const maxjobsInput = document.getElementById('set-maxjobs');
            const pageTimeoutVal = (timeoutInput && timeoutInput.value.trim() !== "") ? timeoutInput.value.trim() : "30000";
            const maxJobsVal = (maxjobsInput && maxjobsInput.value.trim() !== "") ? maxjobsInput.value.trim() : "20";

            const payload = {
                settings: {
                    ai_provider_priority: priorityStr,
                    subscription_plans: JSON.stringify(plansJson),
                    maintenance_message: maintMsg,
                    timeout: pageTimeoutVal,
                    max_jobs_per_role: maxJobsVal,
                    gemini_api_key: geminiKey,
                    openai_api_key: openaiKey,
                    claude_api_key: claudeKey,
                    deepseek_api_key: deepseekKey,
                    ai_primary_model: primaryModel,
                    ai_fallback_model: fallbackModel,
                    ai_temperature: temp,
                    ai_max_tokens: maxTokens,
                    email_smtp_server: smtpHost,
                    email_smtp_port: smtpPort,
                    email_sender: smtpSender,
                    email_password: smtpPassword,
                    email_admin_recipient: smtpRecipient,
                    announcement_message: announcement,
                    ai_enabled: aiEnabled ? "true" : "false",
                    rotating_proxies: rotatingProxiesVal
                },
                flags: {
                    subscription_limits: document.getElementById('flag-subscription-limits')?.checked ?? true,
                    ai_enabled: aiEnabled,
                    maintenance_mode: maintenance,
                    announcements: announcements,
                    email_notifications: emails,
                    resume_forge: resumeForge,
                    quest_scheduler: questScheduler,
                    auto_apply: autoApply,
                    portal_sync: portalSync,
                    run_headless: runHeadless
                }
            };

            fetch('/api/admin/settings', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-User-Id': localStorage.getItem('adminToken')
                },
                body: JSON.stringify(payload)
            })
            .then(res => {
                if (!res.ok) throw new Error("Access Denied. Only Super Admins can save global settings.");
                return res.json();
            })
            .then(() => {
                showTerminalMsg("Global system configurations saved successfully.", "success");
                alert("Settings saved successfully!");
            })
            .catch(err => {
                alert(err.message);
            });
        };
    }

    // --- Window Resize Event Listener ---
    window.addEventListener('resize', () => {
        Object.keys(charts).forEach(ctxId => {
            if (charts[ctxId]) {
                charts[ctxId].resize();
            }
        });
    });

    // --- Initial Setup Trigger ---
    checkAuth();
});
