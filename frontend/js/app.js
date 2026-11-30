const API_BASE = window.location.origin + '/api';

let categories = [];
// 卖家抓取 / 产品抓取 页面配置（每个页面独立分类选择与任务面板）
const FETCH_PAGES = {
    'seller-fetch': {
        title: '卖家抓取',
        gridId: 'seller-category-grid',
        selected: new Set(),
        logsPanelId: 'seller-logs-panel',
        logsTitleId: 'seller-logs-title',
        logsListId: 'seller-logs-list',
        taskPanelId: 'seller-task-panel',
        badgeId: 'seller-task-status-badge',
        progressBarId: 'seller-task-progress-bar',
        progressTextId: 'seller-task-progress-text',
        currentCatId: 'seller-task-current-cat',
        messageId: 'seller-task-message',
        logsId: 'seller-task-logs',
        forceCheckboxId: 'opt-force-seller',
        endpoint: '/seller-fetch',
        taskType: 'seller_fetch'
    },
    'product-fetch': {
        title: '产品抓取',
        gridId: 'product-category-grid',
        selected: new Set(),
        logsPanelId: 'product-logs-panel',
        logsTitleId: 'product-logs-title',
        logsListId: 'product-logs-list',
        taskPanelId: 'product-task-panel',
        badgeId: 'product-task-status-badge',
        progressBarId: 'product-task-progress-bar',
        progressTextId: 'product-task-progress-text',
        currentCatId: 'product-task-current-cat',
        messageId: 'product-task-message',
        logsId: 'product-task-logs',
        forceCheckboxId: 'opt-force-product',
        endpoint: '/product-fetch',
        taskType: 'product_fetch'
    }
};
let activeFetchPage = 'seller-fetch'; // 当前所在抓取页面（任务轮询面板定位用）
let currentTaskId = null;
let activeTaskIds = new Set();
let taskPollInterval = null;
let currentPage = 1;
let productTotal = 0;
let productPageSize = 50;
let productsSort = { field: '', order: 'desc' };
let currentUser = null;


async function apiGet(path) {
    const res = await fetch(`${API_BASE}${path}`, { credentials: 'include' });
    if (res.status === 401) { showLoginPage(); throw new Error('未登录'); }
    return res.json();
}

async function apiPost(path, data) {
    const res = await fetch(`${API_BASE}${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
        credentials: 'include'
    });
    if (res.status === 401) { showLoginPage(); throw new Error('未登录'); }
    return res.json();
}

async function apiPut(path, data) {
    const res = await fetch(`${API_BASE}${path}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
        credentials: 'include'
    });
    if (res.status === 401) { showLoginPage(); throw new Error('未登录'); }
    return res.json();
}

// 时间格式化：ISO(2026-08-06T01:34:52.722603) → 2026-08-06 01:34:52
function formatDateTime(val) {
    if (!val) return '';
    const str = String(val).trim().replace('T', ' ');
    if (str.length >= 19) return str.slice(0, 19);
    return str;
}

async function apiDelete(path) {
    const res = await fetch(`${API_BASE}${path}`, {
        method: 'DELETE',
        credentials: 'include'
    });
    if (res.status === 401) { showLoginPage(); throw new Error('未登录'); }
    return res.json();
}

function formatNumber(num) { return num ? num.toLocaleString() : '0'; }

// ========== 登录 ==========
async function checkAuth() {
    try {
        const res = await fetch(`${API_BASE}/auth/me`, { credentials: 'include' });
        const data = await res.json();
        if (data.success && data.data.logged_in) {
            currentUser = data.data.username;
            showAppPage();
            return true;
        }
    } catch (e) {}
    showLoginPage();
    return false;
}

function showLoginPage() {
    document.getElementById('login-page').classList.remove('hidden');
    document.getElementById('app').classList.add('hidden');
}

function showAppPage() {
    document.getElementById('login-page').classList.add('hidden');
    document.getElementById('app').classList.remove('hidden');
    document.getElementById('username-display').textContent = currentUser || 'admin';
    const hash = window.location.hash.replace('#', '');
    if (hash) switchPage(hash);
    else switchPage('dashboard');
}

async function doLogin() {
    const username = document.getElementById('login-username').value.trim();
    const password = document.getElementById('login-password').value.trim();
    const errorEl = document.getElementById('login-error');
    errorEl.textContent = '';
    if (!username || !password) { errorEl.textContent = '请输入账号和密码'; return; }
    try {
        const res = await fetch(`${API_BASE}/auth/login`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, password }),
            credentials: 'include'
        });
        const data = await res.json();
        if (data.success) { currentUser = data.data.username; showAppPage(); }
        else { errorEl.textContent = data.error || '登录失败'; }
    } catch (e) { errorEl.textContent = '网络错误: ' + e.message; }
}

async function doLogout() {
    try { await fetch(`${API_BASE}/auth/logout`, { method: 'POST', credentials: 'include' }); } catch (e) {}
    currentUser = null;
    showLoginPage();
}

document.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !document.getElementById('login-page').classList.contains('hidden')) doLogin();
});

// ========== 页面切换 ==========
document.querySelectorAll('.nav-item').forEach(item => {
    item.addEventListener('click', () => { switchPage(item.dataset.page); });
});

function switchPage(page) {
    const validPages = ['dashboard', 'seller-fetch', 'product-fetch', 'sync', 'schedule', 'products', 'movement', 'sellers', 'export', 'settings', 'logs'];
    if (!validPages.includes(page)) page = 'dashboard';
    window.location.hash = page;
    document.querySelectorAll('.nav-item').forEach(i => i.classList.remove('active'));
    const navItem = document.querySelector(`.nav-item[data-page="${page}"]`);
    if (navItem) navItem.classList.add('active');
    document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
    const pageEl = document.getElementById(`page-${page}`);
    if (pageEl) pageEl.classList.add('active');
    document.querySelector('.page-title').textContent = getPageTitle(page);

    if (page === 'dashboard') loadDashboard();
    if (page === 'seller-fetch' || page === 'product-fetch') { activeFetchPage = page; loadFetchPage(page); }
    if (page === 'sync') { loadSyncCategories(); }
    if (page === 'schedule') loadSchedulePage();
    if (page === 'products') loadProductsPage();
    if (page === 'movement') loadMovementPage().then(() => loadMovement(1));
    if (page === 'sellers') {
        loadSellersPage();
    } else {
        stopSellerAtomicPolling();
        // 离开卖家信息页时关闭任务弹窗（任务仍在后台轮询，返回该页可重新打开查看）
        hideSellerSyncTaskModal();
    }
    if (page === 'settings') loadCurlConfig();
}

function getPageTitle(page) {
    const titles = { dashboard: '数据概览', 'seller-fetch': '卖家抓取', 'product-fetch': '产品抓取', sync: '库存同步', schedule: '定时任务', products: '产品数据', movement: '产品动销', sellers: '卖家信息', settings: '设置' };
    return titles[page] || '';
}

// ========== 数据概览 ==========
async function loadDashboard() {
    try {
        const statsRes = await apiGet('/stats');

        if (statsRes.success) {
            const data = statsRes.data;
            const overview = data.overview || {};

            // ===== 顶部指标 =====
            document.getElementById('ov-total-products').textContent = formatNumber(overview.total_products || 0);
            document.getElementById('ov-total-sellers').textContent = formatNumber(overview.total_sellers || 0);
            document.getElementById('ov-last-seller-sync').textContent = formatDateTime(overview.last_seller_sync_time) || '未抓取';
            document.getElementById('ov-last-inv-sync').textContent = formatDateTime(overview.last_inventory_sync_time) || '未同步';

            // ===== 卖家产品抓取：按分类统计 =====
            renderSellerSyncCategories(data.seller_sync_categories || []);

            // ===== 产品库存同步：按分类统计 =====
            renderInventorySyncCategories(data.inventory_sync_categories || []);
        }
    } catch (e) { console.error('loadDashboard error', e); }
}

function renderSellerSyncCategories(categories) {
    const tbody = document.getElementById('seller-sync-cat-body');
    if (!categories.length) {
        tbody.innerHTML = `<tr><td colspan="6" class="text-muted text-center" style="padding:20px;">暂无抓取数据</td></tr>`;
        return;
    }
    tbody.innerHTML = categories.map(cat => `
        <tr>
            <td>${cat.category_name}</td>
            <td>${formatNumber(cat.found_sellers || 0)}</td>
            <td>${formatNumber(cat.completed_sellers || 0)}</td>
            <td>${formatNumber(cat.association_count || 0)}</td>
            <td class="text-muted">${cat.first_fetch_time || '未抓取'}</td>
            <td class="text-muted">${cat.last_fetch_time || '未抓取'}</td>
        </tr>
    `).join('');
}

function renderInventorySyncCategories(categories) {
    const tbody = document.getElementById('inv-sync-cat-body');
    if (!categories.length) {
        tbody.innerHTML = `<tr><td colspan="6" class="text-muted text-center" style="padding:20px;">暂无同步数据</td></tr>`;
        return;
    }
    tbody.innerHTML = categories.map(cat => {
        const pending = cat.pending_count || 0;
        const synced = cat.synced_count || 0;
        const total = pending + synced;
        // 完成度 = 已同步产品数 / (待同步产品数 + 已同步产品数)，显示百分比
        const pct = total > 0 ? Math.round(synced / total * 100) : 0;
        return `
        <tr>
            <td>${cat.category_name}</td>
            <td>${formatNumber(pending)}</td>
            <td>${formatNumber(synced)}</td>
            <td>${pct}%</td>
            <td class="text-muted">${cat.earliest_sync_time || '未同步'}</td>
            <td class="text-muted">${cat.latest_sync_time || '未同步'}</td>
        </tr>
    `}).join('');
}

// ========== 卖家抓取 / 产品抓取 ==========
async function loadFetchPage(fetchKey) {
    await loadCategories(fetchKey);
    const cfg = FETCH_PAGES[fetchKey];
    // 先检查是否有运行中任务，无任务则一定隐藏任务面板并显示抓取记录
    if (cfg.selected.size > 0) {
        try {
            const latestRes = await apiGet(`/tasks/latest?task_type=${cfg.taskType}`);
            if (latestRes.success && latestRes.data && latestRes.data.status === 'running') {
                const task = latestRes.data;
                const catIds = task.category_ids || [];
                if (Array.from(cfg.selected).some(cid => catIds.includes(cid))) {
                    currentTaskId = task.id;
                    activeTaskIds.add(currentTaskId);
                    showTaskPanelFromData(task, fetchKey);
                    startTaskPolling(fetchKey);
                    return;
                }
            }
        } catch (e) {}
    }
    // 无运行中任务：隐藏任务面板并（若选中分类）显示抓取记录
    hideTaskPanel(fetchKey);
}

async function loadCategories(fetchKey) {
    try {
        const res = await apiGet('/categories');
        if (res.success) {
            categories = res.data;
            renderCategoryGrid(fetchKey);
        }
    } catch (e) { console.error('loadCategories error', e); }
}

function renderCategoryGrid(fetchKey) {
    const cfg = FETCH_PAGES[fetchKey];
    const container = document.getElementById(cfg.gridId);
    container.innerHTML = categories.map(cat => {
        const isSelected = cfg.selected.has(cat.id);
        const isSellerPage = fetchKey === 'seller-fetch';
        // 卖家抓取页：展示该分类已提取的卖家数；产品抓取页：展示已提取的产品数
        const hasData = isSellerPage ? (cat.seller_count > 0) : cat.fetched_today;
        const statusText = isSellerPage
            ? (cat.seller_count > 0 ? `已提取 ${formatNumber(cat.seller_count)} 个卖家` : '未提取')
            : (cat.fetched_today
                ? (cat.data_source === 'association' ? `已关联 ${formatNumber(cat.product_count)} 个` : `已提取 ${formatNumber(cat.product_count)} 个`)
                : '未提取');
        return `
            <div class="cat-card ${isSelected ? 'selected' : ''} ${hasData ? 'fetched' : ''}" onclick="toggleCategory(${cat.id}, '${fetchKey}')">
                <div class="cat-card-header">
                    <span class="cat-card-id">${cat.id}</span>
                    <div class="cat-card-check">${isSelected ? '<i class="fas fa-check"></i>' : ''}</div>
                </div>
                <div class="cat-card-name">${cat.name}</div>
                <div class="cat-card-count ${hasData ? 'has-data' : ''}">${statusText}</div>
            </div>
        `;
    }).join('');
}

function toggleCategory(id, fetchKey) {
    const cfg = FETCH_PAGES[fetchKey];
    if (cfg.selected.has(id)) cfg.selected.delete(id);
    else cfg.selected.add(id);
    renderCategoryGrid(fetchKey);
    checkSelectedCategoryTasks(fetchKey);
    // 选中分类时展示该分类的抓取记录（有记录则显示，无记录显示"暂无抓取记录"）
    if (cfg.selected.has(id)) {
        loadFetchLogs(id, fetchKey);
    } else {
        // 取消选中时，如果有其他选中的分类，显示最后一个的日志
        const fetchedSelected = Array.from(cfg.selected);
        if (fetchedSelected.length > 0) {
            loadFetchLogs(fetchedSelected[fetchedSelected.length - 1], fetchKey);
        } else {
            hideFetchLogs(fetchKey);
        }
    }
}

function selectAllCats(fetchKey) { const cfg = FETCH_PAGES[fetchKey]; categories.forEach(c => cfg.selected.add(c.id)); renderCategoryGrid(fetchKey); checkSelectedCategoryTasks(fetchKey); hideFetchLogs(fetchKey); }
function selectNoneCats(fetchKey) { const cfg = FETCH_PAGES[fetchKey]; cfg.selected.clear(); renderCategoryGrid(fetchKey); checkSelectedCategoryTasks(fetchKey); hideFetchLogs(fetchKey); }
function selectUnfetchedCats(fetchKey) {
    const cfg = FETCH_PAGES[fetchKey];
    cfg.selected.clear();
    // 卖家抓取页按"未提取"筛选，产品抓取页按"未提取"筛选
    const unfetched = fetchKey === 'seller-fetch'
        ? categories.filter(c => !c.seller_count)
        : categories.filter(c => !c.fetched_today);
    unfetched.forEach(c => cfg.selected.add(c.id));
    renderCategoryGrid(fetchKey); checkSelectedCategoryTasks(fetchKey); hideFetchLogs(fetchKey);
}

async function loadFetchLogs(categoryId, fetchKey) {
    const cfg = FETCH_PAGES[fetchKey];
    const panel = document.getElementById(cfg.logsPanelId);
    const listEl = document.getElementById(cfg.logsListId);
    const titleEl = document.getElementById(cfg.logsTitleId);
    const taskPanel = document.getElementById(cfg.taskPanelId);
    const cat = categories.find(c => c.id === categoryId);
    if (!cat) return;

    // 若当前有运行中任务（属于当前页面），不展示抓取记录面板，避免与任务状态面板同时出现
    if (currentTaskId && activeTaskIds.has(currentTaskId)) {
        panel.classList.add('hidden');
        return;
    }

    // 无运行中任务：强制隐藏任务状态面板，确保两个面板不会同时出现
    taskPanel.classList.add('hidden');
    panel.classList.remove('hidden');
    titleEl.textContent = `${cat.name}(${categoryId}) 抓取记录`;
    listEl.innerHTML = '<div class="log-line">加载中...</div>';

    try {
        const res = await apiGet(`/sync-tasks?category_id=${categoryId}&task_type=${cfg.taskType}`);
        if (!res.success) {
            listEl.innerHTML = '<div class="log-line" style="color:#ef4444;">加载失败</div>';
            return;
        }
        const tasks = res.data || [];
        if (tasks.length === 0) {
            listEl.innerHTML = '<div class="log-line" style="color:#64748b;">暂无抓取记录</div>';
            return;
        }
        const statusMap = {'completed': '✓ 完成', 'failed': '✗ 失败', 'running': '运行中', 'pending': '待处理'};
        listEl.innerHTML = tasks.map(t => {
            const sl = statusMap[t.status] || t.status;
            const duration = (t.start_time && t.end_time) ? ` · 耗时 ${calcDuration(t.start_time, t.end_time)}` : '';
            const logText = `[${t.start_time || ''}] ${sl} · ${t.message || ''}${duration}`;
            const color = t.status === 'completed' ? '#10b981'
                : (t.status === 'failed' ? '#ef4444' : '#94a3b8');
            return `<div class="log-line" style="color: ${color}">${escapeHtml(logText)}</div>`;
        }).join('');
        listEl.scrollTop = listEl.scrollHeight;
    } catch (e) {
        listEl.innerHTML = `<div class="log-line" style="color:#ef4444;">加载失败: ${escapeHtml(e.message)}</div>`;
    }
}

function refreshFetchLogs(fetchKey) {
    const cfg = FETCH_PAGES[fetchKey];
    const titleEl = document.getElementById(cfg.logsTitleId);
    const match = titleEl.textContent.match(/\((\d+)\)/);
    if (match) {
        loadFetchLogs(parseInt(match[1]), fetchKey);
    }
}

function hideFetchLogs(fetchKey) {
    document.getElementById(FETCH_PAGES[fetchKey].logsPanelId).classList.add('hidden');
}

async function checkSelectedCategoryTasks(fetchKey) {
    const cfg = FETCH_PAGES[fetchKey];
    if (cfg.selected.size === 0) {
        hideTaskPanel(fetchKey);
        return;
    }
    // 查询任务管理器中是否有该分类的运行中任务（通过最新任务的 category_ids 判断）
    try {
        const latestRes = await apiGet(`/tasks/latest?task_type=${cfg.taskType}`);
        if (latestRes.success && latestRes.data && latestRes.data.status === 'running') {
            const task = latestRes.data;
            const catIds = task.category_ids || [];
            const hasRunning = Array.from(cfg.selected).some(cid => catIds.includes(cid));
            if (hasRunning) {
                currentTaskId = task.id;
                activeTaskIds.add(currentTaskId);
                showTaskPanelFromData(task, fetchKey);
                startTaskPolling(fetchKey);
                return;
            }
        }
    } catch (e) {}
    // 无运行中任务 → 隐藏任务面板并显示抓取记录
    hideTaskPanel(fetchKey);
}

function showTaskPanelFromData(task, fetchKey) {
    const cfg = FETCH_PAGES[fetchKey];
    // 任务运行中展示任务状态面板，同时隐藏抓取记录面板
    document.getElementById(cfg.taskPanelId).classList.remove('hidden');
    document.getElementById(cfg.logsPanelId).classList.add('hidden');
    updateTaskUI(task, fetchKey);
}

function hideTaskPanel(fetchKey) {
    const cfg = FETCH_PAGES[fetchKey];
    document.getElementById(cfg.taskPanelId).classList.add('hidden');
    // 清除运行中任务状态，允许抓取记录面板显示
    currentTaskId = null;
    activeTaskIds.clear();
    // 若有选中分类，自动加载抓取记录
    if (cfg.selected.size > 0) {
        const lastSel = Array.from(cfg.selected)[cfg.selected.size - 1];
        loadFetchLogs(lastSel, fetchKey);
    } else {
        hideFetchLogs(fetchKey);
    }
}

// 令牌失效类错误关键词：命中后在日志中附加"去设置更新"引导
const CURL_EXPIRED_KEYWORDS = ['令牌已过期', 'Page is redirected', 'cURL 配置', 'product-list-search.txt'];

function goUpdateCurlConfig() {
    switchPage('settings');
    setTimeout(() => {
        const el = document.getElementById('curl-content');
        if (el) el.focus();
    }, 100);
}

function renderLogLine(log) {
    const color = log.includes('✓') ? '#10b981' : log.includes('✗') || log.includes('Failed') ? '#ef4444' : '#94a3b8';
    if (CURL_EXPIRED_KEYWORDS.some(k => log.includes(k))) {
        return `<div class="log-line" style="color: ${color}">${escapeHtml(log)} <a href="javascript:void(0)" onclick="goUpdateCurlConfig()" style="color:#2563eb;font-weight:600;text-decoration:underline;margin-left:6px;">去设置更新令牌 →</a></div>`;
    }
    return `<div class="log-line" style="color: ${color}">${escapeHtml(log)}</div>`;
}

function updateTaskUI(task, fetchKey) {
    const cfg = FETCH_PAGES[fetchKey] || FETCH_PAGES[activeFetchPage];
    const badgeMap = {
        running: ['badge-running', '运行中'],
        completed: ['badge-success', '已完成'],
        failed: ['badge-failed', '失败'],
        replaced: ['badge-failed', '已替换']
    };
    const [cls, text] = badgeMap[task.status] || ['badge-running', task.status];
    document.getElementById(cfg.badgeId).className = `badge ${cls}`;
    document.getElementById(cfg.badgeId).textContent = text;
    document.getElementById(cfg.progressBarId).style.width = task.progress + '%';
    document.getElementById(cfg.progressTextId).textContent = task.progress + '%';
    document.getElementById(cfg.currentCatId).textContent = task.current_category || '-';
    let msg = task.message || '-';
    // 任务失败且命中令牌失效关键词时，在消息后附加引导链接
    if (task.status === 'failed' && CURL_EXPIRED_KEYWORDS.some(k => msg.includes(k))) {
        msg += '  <a href="javascript:void(0)" onclick="goUpdateCurlConfig()" style="color:#2563eb;font-weight:600;text-decoration:underline;">去设置更新令牌 →</a>';
    }
    document.getElementById(cfg.messageId).innerHTML = msg;
    if (task.recent_logs && task.recent_logs.length > 0) {
        const logsContainer = document.getElementById(cfg.logsId);
        logsContainer.innerHTML = task.recent_logs.map(renderLogLine).join('');
        logsContainer.scrollTop = logsContainer.scrollHeight;
    }
}

async function startFetch(fetchKey) {
    const cfg = FETCH_PAGES[fetchKey];
    if (cfg.selected.size === 0) { alert('请至少选择一个分类'); return; }
    // 开始抓取时隐藏分类抓取记录，展示任务状态面板
    hideFetchLogs(fetchKey);
    const force = document.getElementById(cfg.forceCheckboxId).checked;
    const ids = Array.from(cfg.selected);

    document.getElementById(cfg.taskPanelId).classList.remove('hidden');
    document.getElementById(cfg.badgeId).className = 'badge badge-running';
    document.getElementById(cfg.badgeId).textContent = '运行中';
    document.getElementById(cfg.progressBarId).style.width = '0%';
    document.getElementById(cfg.progressTextId).textContent = '0%';
    document.getElementById(cfg.currentCatId).textContent = '-';
    document.getElementById(cfg.messageId).textContent = '启动中...';
    document.getElementById(cfg.logsId).innerHTML = '<div class="log-line">任务启动中...</div>';

    try {
        const res = await apiPost(cfg.endpoint, { category_ids: ids, force: force });
        if (res.success) {
            currentTaskId = res.data.task_id;
            activeTaskIds.add(currentTaskId);
            startTaskPolling(fetchKey);
        } else {
            document.getElementById(cfg.messageId).textContent = '启动失败: ' + res.error;
            document.getElementById(cfg.badgeId).className = 'badge badge-failed';
            document.getElementById(cfg.badgeId).textContent = '失败';
        }
    } catch (e) {
        document.getElementById(cfg.messageId).textContent = '请求异常: ' + e.message;
        document.getElementById(cfg.badgeId).className = 'badge badge-failed';
        document.getElementById(cfg.badgeId).textContent = '失败';
    }
}

function startTaskPolling(fetchKey) {
    activeFetchPage = fetchKey;
    if (taskPollInterval) clearInterval(taskPollInterval);
    taskPollInterval = setInterval(pollTaskStatus, 2000);
}

async function pollTaskStatus() {
    if (!currentTaskId) return;
    try {
        const res = await apiGet(`/tasks/${currentTaskId}`);
        if (!res.success) return;
        updateTaskUI(res.data, activeFetchPage);
        if (res.data.status === 'completed' || res.data.status === 'failed' || res.data.status === 'replaced') {
            clearInterval(taskPollInterval);
            await loadCategories(activeFetchPage);
            if (res.data.status === 'failed') {
                // 失败：保留任务面板，让失败原因与日志驻留可读（任务极快失败时否则一闪而过）
                // 仅清除运行中状态，之后选中分类仍可切回抓取记录面板
                currentTaskId = null;
                activeTaskIds.clear();
            } else {
                // 完成/替换：隐藏任务面板并自动加载抓取记录
                hideTaskPanel(activeFetchPage);
            }
        }
    } catch (e) { console.error('pollTaskStatus error', e); }
}

// ========== 产品数据 ==========
async function loadProductsPage() {
    try {
        const catsRes = await apiGet('/categories');
        if (catsRes.success) {
            const catSelect = document.getElementById('filter-category');
            catSelect.innerHTML = '<option value="">全部分类</option>' + catsRes.data.map(c => `<option value="${c.id}">${c.name}</option>`).join('');
        }
        loadProducts(1);
    } catch (e) { console.error('loadProductsPage error', e); }
}

async function loadProducts(page = 1) {
    const categoryId = document.getElementById('filter-category').value;
    const keyword = document.getElementById('filter-keyword').value.trim();
    const sellerName = document.getElementById('filter-seller-name').value.trim();
    const isFavorite = document.getElementById('filter-is-favorite').value;
    const stockMin = document.getElementById('filter-stock-min').value;
    const stockMax = document.getElementById('filter-stock-max').value;
    productPageSize = parseInt(document.getElementById('products-page-size').value) || 20;
    currentPage = page;
    const tbody = document.getElementById('products-tbody');
    tbody.innerHTML = '<tr><td colspan="9" class="text-center">加载中...</td></tr>';

    try {
        let url = `/products?page=${page}&page_size=${productPageSize}`;
        if (categoryId) url += `&category_id=${categoryId}`;
        if (keyword) url += `&keyword=${encodeURIComponent(keyword)}`;
        if (sellerName) url += `&seller_name=${encodeURIComponent(sellerName)}`;
        if (isFavorite !== '') url += `&is_favorite=${isFavorite}`;
        if (stockMin !== '') url += `&stock_min=${encodeURIComponent(stockMin)}`;
        if (stockMax !== '') url += `&stock_max=${encodeURIComponent(stockMax)}`;
        if (productsSort.field) {
            url += `&sort_field=${productsSort.field}&sort_order=${productsSort.order}`;
        }
        const res = await apiGet(url);
        if (res.success) {
            productTotal = res.total;
            renderProducts(res.data);
            renderPagination(res.total, res.page, res.page_size);
            updateSortIcons();
        } else {
            tbody.innerHTML = `<tr><td colspan="9" class="text-center">${res.error || '加载失败'}</td></tr>`;
        }
    } catch (e) {
        tbody.innerHTML = `<tr><td colspan="9" class="text-center">请求异常: ${e.message}</td></tr>`;
    }
}

function renderProducts(products) {
    const tbody = document.getElementById('products-tbody');
    if (products.length === 0) {
        tbody.innerHTML = '<tr><td colspan="9" class="text-center">暂无数据</td></tr>';
        return;
    }
    tbody.innerHTML = products.map(p => {
        // 产品编号/卖家：点击新窗口打开 gigab2b 对应页面
        const productLink = `<a href="https://www.gigab2b.com/index.php?route=product/product&product_id=${encodeURIComponent(p.product_id)}" target="_blank" rel="noopener" style="color:#2563eb;text-decoration:underline;">${p.product_id || '-'}</a>`;
        const sellerLink = p.seller_id
            ? `<a href="https://www.gigab2b.com/index.php?route=seller_store/home&id=${encodeURIComponent(p.seller_id)}" target="_blank" rel="noopener" style="color:#2563eb;text-decoration:underline;">${escapeHtml(p.seller_name || p.seller_id)}</a>`
            : (p.seller_name || '-');
        return `
        <tr>
            <td>${productLink}</td>
            <td>${p.sku || '-'}</td>
            <td class="col-name" title="${escapeHtml(p.product_name || '')}"><span class="cell-ellipsis">${escapeHtml(p.product_name || '-')}</span></td>
            <td class="text-center">
                ${p.is_favorite ? '<i class="fas fa-star" style="color: var(--warning);"></i>' : '<i class="far fa-star" style="color: var(--text-lightest);"></i>'}
            </td>
            <td>${p.price_min || ''} ${p.price_max && p.price_max !== p.price_min ? '~ ' + p.price_max : ''}</td>
            <td>${p.stock_quantity || '-'}</td>
            <td>${(p.category_names || []).join('、') || '-'}</td>
            <td>${sellerLink}</td>
            <td>${p.seller_score || '-'}</td>
        </tr>
    `}).join('');
}

// ========== 导出条件弹窗 ==========
let exportPageType = '';
let selectedExportCats = new Set();

// 打开导出条件弹窗；查询条件默认回填为列表当前过滤条件
function openExportModal(pageType) {
    exportPageType = pageType;
    ['products', 'movement', 'sellers'].forEach(t => {
        document.getElementById(`export-cond-${t}`).classList.toggle('hidden', t !== pageType);
    });
    document.getElementById('export-limit').value = '';
    const resultEl = document.getElementById('export-modal-result');
    resultEl.textContent = '';
    resultEl.style.color = 'var(--text-light)';

    if (pageType === 'products') initExportProducts();
    else if (pageType === 'movement') initExportMovement();
    else initExportSellers();

    document.getElementById('export-modal').classList.remove('hidden');
}

function hideExportModal() {
    document.getElementById('export-modal').classList.add('hidden');
    document.getElementById('export-cat-dropdown').classList.add('hidden');
    document.getElementById('export-cat-multiselect').classList.remove('open');
}

function initExportProducts() {
    const srcCategory = document.getElementById('filter-category');
    const dstCategory = document.getElementById('export-products-category');
    dstCategory.innerHTML = srcCategory.innerHTML;
    dstCategory.value = srcCategory.value;
    document.getElementById('export-products-keyword').value = document.getElementById('filter-keyword').value;
    document.getElementById('export-products-seller-name').value = document.getElementById('filter-seller-name').value;
    document.getElementById('export-products-is-favorite').value = document.getElementById('filter-is-favorite').value;
    document.getElementById('export-products-stock-min').value = document.getElementById('filter-stock-min').value;
    document.getElementById('export-products-stock-max').value = document.getElementById('filter-stock-max').value;
}

function initExportMovement() {
    document.getElementById('export-movement-range').value = document.getElementById('movement-range').value;
    document.getElementById('export-movement-keyword').value = document.getElementById('movement-keyword').value;
    document.getElementById('export-movement-seller-name').value = document.getElementById('movement-seller-name').value;
    document.getElementById('export-movement-is-favorite').value = document.getElementById('movement-is-favorite').value;
    document.getElementById('export-movement-stock-min').value = document.getElementById('movement-stock-min').value;
    document.getElementById('export-movement-stock-max').value = document.getElementById('movement-stock-max').value;
    selectedExportCats = new Set(selectedMovementCats);
    renderExportCats();
}

function initExportSellers() {
    document.getElementById('export-sellers-keyword').value = document.getElementById('sellers-keyword').value;
    document.getElementById('export-sellers-product-sync-start').value = document.getElementById('sellers-product-sync-start').value;
    document.getElementById('export-sellers-product-sync-end').value = document.getElementById('sellers-product-sync-end').value;
    document.getElementById('export-sellers-inventory-sync-start').value = document.getElementById('sellers-inventory-sync-start').value;
    document.getElementById('export-sellers-inventory-sync-end').value = document.getElementById('sellers-inventory-sync-end').value;
}

// 弹窗内的分类多选（独立于列表状态）
function renderExportCats() {
    const container = document.getElementById('export-cat-options');
    // 阻止 label 默认行为，避免 label 与内部 checkbox 各触发一次导致勾选被回退
    container.innerHTML = categories.map(c => `
        <label class="custom-multiselect-option" onclick="event.preventDefault(); event.stopPropagation(); toggleExportCat(${c.id})">
            <input type="checkbox" ${selectedExportCats.has(c.id) ? 'checked' : ''}>
            <span>${c.name}</span>
        </label>
    `).join('');
    updateExportCatDisplay();
}

function toggleExportCat(catId) {
    if (selectedExportCats.has(catId)) selectedExportCats.delete(catId);
    else selectedExportCats.add(catId);
    renderExportCats();
}

function updateExportCatDisplay() {
    const display = document.getElementById('export-cat-display');
    if (selectedExportCats.size === 0) {
        display.textContent = '请选择分类';
    } else if (selectedExportCats.size === categories.length) {
        display.textContent = '已全选';
    } else {
        display.textContent = categories.filter(c => selectedExportCats.has(c.id)).map(c => c.name).join(', ');
    }
}

function toggleExportCatDropdown() {
    const dropdown = document.getElementById('export-cat-dropdown');
    const multiselect = document.getElementById('export-cat-multiselect');
    const trigger = multiselect.querySelector('.custom-multiselect-trigger');
    if (dropdown.classList.contains('hidden')) {
        const rect = trigger.getBoundingClientRect();
        dropdown.style.top = (rect.bottom + 4) + 'px';
        dropdown.style.left = rect.left + 'px';
        dropdown.style.width = rect.width + 'px';
        dropdown.classList.remove('hidden');
        multiselect.classList.add('open');
    } else {
        dropdown.classList.add('hidden');
        multiselect.classList.remove('open');
    }
}

function confirmExportCatSelection() {
    document.getElementById('export-cat-dropdown').classList.add('hidden');
    document.getElementById('export-cat-multiselect').classList.remove('open');
}

function selectAllExportCats() {
    if (selectedExportCats.size === categories.length) {
        selectedExportCats.clear();
    } else {
        categories.forEach(c => selectedExportCats.add(c.id));
    }
    renderExportCats();
}

async function submitExport() {
    const payload = {};
    const limitVal = document.getElementById('export-limit').value;
    if (limitVal) payload.limit = parseInt(limitVal);

    let url = '';
    if (exportPageType === 'products') {
        url = '/products/export';
        const categoryId = document.getElementById('export-products-category').value;
        const keyword = document.getElementById('export-products-keyword').value.trim();
        const sellerName = document.getElementById('export-products-seller-name').value.trim();
        const isFavorite = document.getElementById('export-products-is-favorite').value;
        const stockMin = document.getElementById('export-products-stock-min').value;
        const stockMax = document.getElementById('export-products-stock-max').value;
        if (categoryId) payload.category_id = parseInt(categoryId);
        if (keyword) payload.keyword = keyword;
        if (sellerName) payload.seller_name = sellerName;
        if (isFavorite !== '') payload.is_favorite = parseInt(isFavorite);
        if (stockMin !== '') payload.stock_min = stockMin;
        if (stockMax !== '') payload.stock_max = stockMax;
        // 与列表排序保持一致
        if (productsSort.field) {
            payload.sort_field = productsSort.field;
            payload.sort_order = productsSort.order;
        }
    } else if (exportPageType === 'movement') {
        url = '/products/movement/export';
        const keyword = document.getElementById('export-movement-keyword').value.trim();
        const sellerName = document.getElementById('export-movement-seller-name').value.trim();
        const isFavorite = document.getElementById('export-movement-is-favorite').value;
        const stockMin = document.getElementById('export-movement-stock-min').value;
        const stockMax = document.getElementById('export-movement-stock-max').value;
        payload.range_type = document.getElementById('export-movement-range').value;
        payload.category_ids = Array.from(selectedExportCats);
        if (keyword) payload.keyword = keyword;
        if (sellerName) payload.seller_name = sellerName;
        if (isFavorite !== '') payload.is_favorite = isFavorite;
        if (stockMin !== '') payload.stock_min = stockMin;
        if (stockMax !== '') payload.stock_max = stockMax;
    } else {
        url = '/sellers/export';
        const keyword = document.getElementById('export-sellers-keyword').value.trim();
        const productSyncStart = document.getElementById('export-sellers-product-sync-start').value;
        const productSyncEnd = document.getElementById('export-sellers-product-sync-end').value;
        const inventorySyncStart = document.getElementById('export-sellers-inventory-sync-start').value;
        const inventorySyncEnd = document.getElementById('export-sellers-inventory-sync-end').value;
        if (keyword) payload.keyword = keyword;
        if (productSyncStart) payload.product_sync_start = productSyncStart;
        if (productSyncEnd) payload.product_sync_end = productSyncEnd;
        if (inventorySyncStart) payload.inventory_sync_start = inventorySyncStart;
        if (inventorySyncEnd) payload.inventory_sync_end = inventorySyncEnd;
    }

    const resultEl = document.getElementById('export-modal-result');
    resultEl.style.color = 'var(--text-light)';
    resultEl.textContent = '导出中...';

    try {
        const res = await apiPost(url, payload);
        if (res.success) {
            resultEl.style.color = 'var(--success)';
            resultEl.textContent = `导出成功，共 ${res.data.total} 条`;
            const link = document.createElement('a');
            link.href = `${API_BASE}/download/${encodeURIComponent(res.data.filename)}`;
            link.download = res.data.filename;
            document.body.appendChild(link);
            link.click();
            document.body.removeChild(link);
        } else {
            resultEl.style.color = 'var(--danger)';
            resultEl.textContent = res.error || '导出失败';
        }
    } catch (e) {
        resultEl.style.color = 'var(--danger)';
        resultEl.textContent = '导出异常: ' + e.message;
    }
}

function resetProductFilters() {
    document.getElementById('filter-keyword').value = '';
    document.getElementById('filter-seller-name').value = '';
    document.getElementById('filter-is-favorite').value = '';
    document.getElementById('filter-stock-min').value = '';
    document.getElementById('filter-stock-max').value = '';
    loadProducts(1);
}

function toggleProductsSort(field) {
    if (productsSort.field === field) {
        productsSort.order = productsSort.order === 'desc' ? 'asc' : 'desc';
    } else {
        productsSort.field = field;
        productsSort.order = 'desc';
    }
    loadProducts(1);
}

function updateSortIcons() {
    const icon = document.getElementById('sort-seller_score');
    if (!icon) return;
    if (productsSort.field === 'seller_score') {
        icon.className = productsSort.order === 'desc' ? 'fas fa-sort-down' : 'fas fa-sort-up';
    } else {
        icon.className = 'fas fa-sort';
    }
}

function renderPagination(total, page, pageSize) {
    const totalPages = Math.ceil(total / pageSize);
    const container = document.getElementById('products-pagination');
    if (totalPages <= 1) { container.innerHTML = ''; return; }
    let html = `<button class="page-btn" ${page <= 1 ? 'disabled' : ''} onclick="loadProducts(${page - 1})">上一页</button>`;
    const maxVisible = 5;
    let start = Math.max(1, page - Math.floor(maxVisible / 2));
    let end = Math.min(totalPages, start + maxVisible - 1);
    if (end - start < maxVisible - 1) start = Math.max(1, end - maxVisible + 1);
    if (start > 1) html += `<button class="page-btn" onclick="loadProducts(1)">1</button>`;
    if (start > 2) html += `<span class="page-btn" disabled>...</span>`;
    for (let i = start; i <= end; i++) html += `<button class="page-btn ${i === page ? 'active' : ''}" onclick="loadProducts(${i})">${i}</button>`;
    if (end < totalPages - 1) html += `<span class="page-btn" disabled>...</span>`;
    if (end < totalPages) html += `<button class="page-btn" onclick="loadProducts(${totalPages})">${totalPages}</button>`;
    html += `<button class="page-btn" ${page >= totalPages ? 'disabled' : ''} onclick="loadProducts(${page + 1})">下一页</button>`;
    container.innerHTML = html;
}

// ========== 产品动销 ==========
let selectedMovementCats = new Set();
let movementTotal = 0;
let currentMovementPage = 1;

async function loadMovementPage() {
    try {
        const catsRes = await apiGet('/categories');
        if (catsRes.success) {
            categories = catsRes.data;
            renderMovementCats();
        }
    } catch (e) { console.error('loadMovementPage error', e); }
}

function renderMovementCats() {
    const container = document.getElementById('movement-cat-options');
    container.innerHTML = categories.map(c => `
        <label class="custom-multiselect-option" onclick="event.stopPropagation(); toggleMovementCat(${c.id})">
            <input type="checkbox" ${selectedMovementCats.has(c.id) ? 'checked' : ''} onclick="event.stopPropagation(); toggleMovementCat(${c.id})">
            <span>${c.name}</span>
        </label>
    `).join('');
    updateMovementCatDisplay();
}

function toggleMovementCat(catId) {
    if (selectedMovementCats.has(catId)) selectedMovementCats.delete(catId);
    else selectedMovementCats.add(catId);
    renderMovementCats();
}

function updateMovementCatDisplay() {
    const display = document.getElementById('movement-cat-display');
    if (selectedMovementCats.size === 0) {
        display.textContent = '请选择分类';
    } else if (selectedMovementCats.size === categories.length) {
        display.textContent = '已全选';
    } else {
        const names = categories.filter(c => selectedMovementCats.has(c.id)).map(c => c.name);
        display.textContent = names.join(', ');
    }
}

function toggleMovementCatDropdown() {
    const dropdown = document.getElementById('movement-cat-dropdown');
    const multiselect = document.getElementById('movement-cat-multiselect');
    const trigger = multiselect.querySelector('.custom-multiselect-trigger');
    const isHidden = dropdown.classList.contains('hidden');
    if (isHidden) {
        const rect = trigger.getBoundingClientRect();
        dropdown.style.top = (rect.bottom + 4) + 'px';
        dropdown.style.left = rect.left + 'px';
        dropdown.style.width = rect.width + 'px';
        dropdown.classList.remove('hidden');
        multiselect.classList.add('open');
    } else {
        dropdown.classList.add('hidden');
        multiselect.classList.remove('open');
    }
}

function confirmMovementCatSelection() {
    document.getElementById('movement-cat-dropdown').classList.add('hidden');
    document.getElementById('movement-cat-multiselect').classList.remove('open');
}

function selectAllMovementCats() {
    if (selectedMovementCats.size === categories.length) {
        selectedMovementCats.clear();
    } else {
        categories.forEach(c => selectedMovementCats.add(c.id));
    }
    renderMovementCats();
}

async function loadMovement(page) {
    currentMovementPage = page;
    const rangeType = document.getElementById('movement-range').value;
    const keyword = document.getElementById('movement-keyword').value.trim();
    const sellerName = document.getElementById('movement-seller-name').value.trim();
    const isFavorite = document.getElementById('movement-is-favorite').value;
    const stockMin = document.getElementById('movement-stock-min').value;
    const stockMax = document.getElementById('movement-stock-max').value;
    const pageSize = parseInt(document.getElementById('movement-page-size').value) || 20;

    const tbody = document.getElementById('movement-tbody');
    tbody.innerHTML = '<tr><td colspan="12" class="text-center">查询中...</td></tr>';

    try {
        let url = `/products/movement?range_type=${encodeURIComponent(rangeType)}&page=${page}&page_size=${pageSize}`;
        if (selectedMovementCats.size > 0) {
            url += '&category_ids=' + encodeURIComponent(Array.from(selectedMovementCats).join(','));
        }
        if (keyword) {
            url += '&keyword=' + encodeURIComponent(keyword);
        }
        if (sellerName) {
            url += '&seller_name=' + encodeURIComponent(sellerName);
        }
        if (isFavorite !== '') {
            url += '&is_favorite=' + encodeURIComponent(isFavorite);
        }
        if (stockMin !== '') {
            url += '&stock_min=' + encodeURIComponent(stockMin);
        }
        if (stockMax !== '') {
            url += '&stock_max=' + encodeURIComponent(stockMax);
        }
        const res = await apiGet(url);
        if (res.success) {
            movementTotal = res.total;
            renderMovementTable(res.data);
            renderMovementPagination(movementTotal, page, pageSize);
        } else {
            tbody.innerHTML = `<tr><td colspan="11" class="text-center">查询失败: ${res.error}</td></tr>`;
        }
    } catch (e) {
        tbody.innerHTML = `<tr><td colspan="11" class="text-center">查询异常: ${e.message}</td></tr>`;
    }
}

function resetMovementFilters() {
    document.getElementById('movement-keyword').value = '';
    document.getElementById('movement-seller-name').value = '';
    document.getElementById('movement-is-favorite').value = '';
    document.getElementById('movement-stock-min').value = '';
    document.getElementById('movement-stock-max').value = '';
    selectedMovementCats.clear();
    renderMovementCats();
    loadMovement(1);
}

function renderMovementTable(products) {
    const tbody = document.getElementById('movement-tbody');
    if (products.length === 0) {
        tbody.innerHTML = '<tr><td colspan="11" class="text-center">暂无数据</td></tr>';
        return;
    }
    tbody.innerHTML = products.map(p => {
        const change = p.stock_change || 0;
        const changeClass = change > 0 ? 'stock-change-positive' : (change < 0 ? 'stock-change-negative' : '');
        const changeIcon = change > 0 ? '↑' : (change < 0 ? '↓' : '');
        const priceRange = p.price_min || p.price_max ? `${p.price_min || ''} ${p.price_max && p.price_max !== p.price_min ? '~ ' + p.price_max : ''}` : '-';
        const favIcon = p.is_favorite ? '<i class="fas fa-star" style="color: var(--warning);"></i>' : '<i class="far fa-star" style="color: var(--text-lightest);"></i>';
        const safeName = escapeHtml(p.product_name || p.product_id || '');
        const safeId = escapeHtml(String(p.product_id || ''));
        // 产品编号/卖家：点击新窗口打开 gigab2b 对应页面
        const productLink = `<a href="https://www.gigab2b.com/index.php?route=product/product&product_id=${encodeURIComponent(p.product_id)}" target="_blank" rel="noopener" style="color:#2563eb;text-decoration:underline;">${p.product_id || '-'}</a>`;
        const sellerLink = p.seller_id
            ? `<a href="https://www.gigab2b.com/index.php?route=seller_store/home&id=${encodeURIComponent(p.seller_id)}" target="_blank" rel="noopener" style="color:#2563eb;text-decoration:underline;">${escapeHtml(p.seller_name || p.seller_id)}</a>`
            : (p.seller_name || '-');
        const hasRemark = !!(p.remark && String(p.remark).trim());
        const remarkTitle = hasRemark ? `备注：${p.remark}` : '添加备注';
        return `
        <tr>
            <td>${productLink}</td>
            <td>${p.sku || '-'}</td>
            <td class="col-name" title="${safeName}"><span class="cell-ellipsis">${safeName || '-'}</span></td>
            <td class="text-center">${favIcon}</td>
            <td>${(p.category_names || []).join('、') || '-'}</td>
            <td>${sellerLink}</td>
            <td>${priceRange}</td>
            <td>${p.stock_quantity != null ? p.stock_quantity : '-'}</td>
            <td class="${changeClass}">${changeIcon} ${change > 0 ? '+' : ''}${change}</td>
            <td>${p.inventory_sync_time || '-'}</td>
            <td>
                <button class="btn btn-sm btn-secondary movement-trend-btn" data-product-id="${safeId}" data-product-name="${safeName}" data-trend-type="stock" title="库存趋势"><i class="fas fa-chart-line"></i> 库存</button>
                <button class="btn btn-sm btn-secondary movement-trend-btn" data-product-id="${safeId}" data-product-name="${safeName}" data-trend-type="price" title="价格趋势"><i class="fas fa-dollar-sign"></i> 价格</button>
                <button class="btn btn-sm ${hasRemark ? 'btn-warning' : 'btn-secondary'} movement-remark-btn" data-product-id="${safeId}" data-product-name="${safeName}" title="${escapeHtml(remarkTitle)}"><i class="fas fa-sticky-note"></i> 备注</button>
            </td>
        </tr>
    `}).join('');
    // 绑定按钮事件
    tbody.querySelectorAll('.movement-trend-btn').forEach(btn => {
        btn.addEventListener('click', function() {
            showMovementTrend(this.dataset.productId, this.dataset.productName, this.dataset.trendType);
        });
    });
    tbody.querySelectorAll('.movement-remark-btn').forEach(btn => {
        btn.addEventListener('click', function() {
            showRemarkModal(this.dataset.productId, this.dataset.productName);
        });
    });
}

function renderMovementPagination(total, page, pageSize) {
    const totalPages = Math.ceil(total / pageSize);
    const container = document.getElementById('movement-pagination');
    if (totalPages <= 1) { container.innerHTML = ''; return; }
    let html = `<button class="page-btn" ${page <= 1 ? 'disabled' : ''} onclick="loadMovement(${page - 1})">上一页</button>`;
    const maxVisible = 5;
    let start = Math.max(1, page - Math.floor(maxVisible / 2));
    let end = Math.min(totalPages, start + maxVisible - 1);
    if (end - start < maxVisible - 1) start = Math.max(1, end - maxVisible + 1);
    if (start > 1) html += `<button class="page-btn" onclick="loadMovement(1)">1</button>`;
    if (start > 2) html += `<span class="page-btn" disabled>...</span>`;
    for (let i = start; i <= end; i++) html += `<button class="page-btn ${i === page ? 'active' : ''}" onclick="loadMovement(${i})">${i}</button>`;
    if (end < totalPages - 1) html += `<span class="page-btn" disabled>...</span>`;
    if (end < totalPages) html += `<button class="page-btn" onclick="loadMovement(${totalPages})">${totalPages}</button>`;
    html += `<button class="page-btn" ${page >= totalPages ? 'disabled' : ''} onclick="loadMovement(${page + 1})">下一页</button>`;
    container.innerHTML = html;
}

async function showMovementTrend(productId, productName, type) {
    const titleEl = document.getElementById('trend-title');
    if (titleEl) {
        titleEl.innerHTML = type === 'price'
            ? '<i class="fas fa-chart-line"></i> 价格变化趋势'
            : '<i class="fas fa-chart-line"></i> 库存变化趋势';
    }
    document.getElementById('trend-info').textContent = productName || productId;
    document.getElementById('trend-modal').classList.remove('hidden');

    try {
        const url = `/products/movement/trend?product_id=${encodeURIComponent(productId)}&type=${type}`;
        const res = await apiGet(url);
        if (res.success) {
            drawTrendChart(res.data, type);
        } else {
            drawTrendChart([], type);
        }
    } catch (e) {
        drawTrendChart([], type);
    }
}

function hideTrendModal() {
    document.getElementById('trend-modal').classList.add('hidden');
}

// ========== 产品备注 ==========
let currentRemarkProductId = null;

async function showRemarkModal(productId, productName) {
    currentRemarkProductId = productId;
    document.getElementById('remark-product-info').textContent = productName || productId;
    document.getElementById('remark-last-time').textContent = '-';
    document.getElementById('remark-input').value = '';
    document.getElementById('remark-save-result').textContent = '';
    document.getElementById('remark-modal').classList.remove('hidden');

    try {
        const res = await apiGet(`/products/remark?product_id=${encodeURIComponent(productId)}`);
        if (res.success) {
            document.getElementById('remark-input').value = res.data.remark || '';
            document.getElementById('remark-last-time').textContent = formatDateTime(res.data.remark_time) || '-';
        } else {
            document.getElementById('remark-save-result').textContent = res.error || '加载备注失败';
        }
    } catch (e) {
        console.error('showRemarkModal error', e);
    }
}

function hideRemarkModal() {
    document.getElementById('remark-modal').classList.add('hidden');
    currentRemarkProductId = null;
}

async function saveRemark() {
    if (!currentRemarkProductId) return;
    await submitRemark(document.getElementById('remark-input').value.trim());
}

// 清空备注：内容与最近备注时间一并清空
async function clearRemark() {
    if (!currentRemarkProductId) return;
    document.getElementById('remark-input').value = '';
    await submitRemark('');
}

// 提交成功后关闭弹窗并刷新列表
async function submitRemark(remark) {
    const productId = currentRemarkProductId;
    const resultEl = document.getElementById('remark-save-result');
    resultEl.textContent = '';

    try {
        const res = await apiPost('/products/remark', { product_id: productId, remark: remark });
        if (res.success) {
            hideRemarkModal();
            loadMovement(currentMovementPage);
        } else {
            resultEl.textContent = res.error || '保存失败';
        }
    } catch (e) {
        resultEl.textContent = '保存异常: ' + e.message;
    }
}

async function downloadMaterial(productId, customerId) {
    if (!customerId) {
        alert('缺少卖家ID，无法下载素材');
        return;
    }
    try {
        const res = await fetch('/api/products/material/download', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ product_id: productId, customer_id: customerId })
        });
        if (!res.ok) {
            const data = await res.json().catch(() => ({}));
            alert(data.error || '下载失败');
            return;
        }
        const blob = await res.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `material_${productId}.zip`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
    } catch (e) {
        alert('下载失败: ' + e.message);
    }
}

function drawTrendChart(data, type) {
    const canvas = document.getElementById('trend-chart');
    const container = document.getElementById('trend-chart-container');
    canvas.width = container.clientWidth;
    canvas.height = container.clientHeight;
    const ctx = canvas.getContext('2d');
    const w = canvas.width;
    const h = canvas.height;
    const padding = { top: 20, right: 20, bottom: 40, left: 50 };
    const valueKey = type === 'price' ? 'price' : 'stock_quantity';
    const lineColor = type === 'price' ? '#10b981' : '#3b82f6';

    ctx.clearRect(0, 0, w, h);

    if (!data || data.length === 0) {
        ctx.fillStyle = '#94a3b8';
        ctx.font = '14px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('暂无数据', w / 2, h / 2);
        return;
    }

    // 数据清洗：将 "300+" 转为 300，空值转为 0
    const cleanData = data.map(d => {
        let val = d[valueKey];
        if (typeof val === 'string') {
            val = val.replace(/\+$/, '').trim();
        }
        const num = parseFloat(val);
        return {
            data_date: d.data_date,
            [valueKey]: isNaN(num) ? 0 : num
        };
    });

    const dates = cleanData.map(d => d.data_date);
    const values = cleanData.map(d => d[valueKey]);
    const minVal = Math.min(...values);
    const maxVal = Math.max(...values);
    const range = maxVal - minVal || 1;

    const chartW = w - padding.left - padding.right;
    const chartH = h - padding.top - padding.bottom;

    // 网格线
    ctx.strokeStyle = '#e2e8f0';
    ctx.lineWidth = 1;
    for (let i = 0; i <= 5; i++) {
        const y = padding.top + (chartH / 5) * i;
        ctx.beginPath();
        ctx.moveTo(padding.left, y);
        ctx.lineTo(w - padding.right, y);
        ctx.stroke();
        const val = Math.round(maxVal - (range / 5) * i);
        ctx.fillStyle = '#64748b';
        ctx.font = '11px sans-serif';
        ctx.textAlign = 'right';
        ctx.fillText(val, padding.left - 8, y + 4);
    }

    // 折线
    ctx.strokeStyle = lineColor;
    ctx.lineWidth = 2;
    ctx.beginPath();
    cleanData.forEach((d, i) => {
        const x = padding.left + (chartW / (cleanData.length - 1 || 1)) * i;
        const y = padding.top + chartH - ((d[valueKey] - minVal) / range) * chartH;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
    });
    ctx.stroke();

    // 数据点
    ctx.fillStyle = lineColor;
    cleanData.forEach((d, i) => {
        const x = padding.left + (chartW / (cleanData.length - 1 || 1)) * i;
        const y = padding.top + chartH - ((d[valueKey] - minVal) / range) * chartH;
        ctx.beginPath();
        ctx.arc(x, y, 3, 0, Math.PI * 2);
        ctx.fill();
    });

    // X轴日期
    ctx.fillStyle = '#64748b';
    ctx.font = '10px sans-serif';
    ctx.textAlign = 'center';
    const step = Math.ceil(dates.length / 6);
    dates.forEach((date, i) => {
        if (i % step === 0) {
            const x = padding.left + (chartW / (cleanData.length - 1 || 1)) * i;
            ctx.fillText(date.slice(5), x, h - padding.bottom + 16);
        }
    });
}

// ========== 设置 ==========
async function loadCurlConfig() {
    try {
        const res = await apiGet('/settings/curl');
        if (res.success) {
            document.getElementById('curl-content').value = res.data.content;
            document.getElementById('curl-save-result').textContent = '';
        }
    } catch (e) {
        document.getElementById('curl-save-result').textContent = '加载失败: ' + e.message;
        document.getElementById('curl-save-result').style.color = 'var(--danger)';
    }
}

async function saveCurlConfig() {
    const content = document.getElementById('curl-content').value;
    const resultEl = document.getElementById('curl-save-result');
    try {
        const res = await apiPost('/settings/curl', { content: content });
        if (res.success) { resultEl.textContent = '保存成功！'; resultEl.style.color = 'var(--success)'; }
        else { resultEl.textContent = '保存失败: ' + res.error; resultEl.style.color = 'var(--danger)'; }
    } catch (e) { resultEl.textContent = '保存异常: ' + e.message; resultEl.style.color = 'var(--danger)'; }
}

// ========== 定时任务配置 ==========
let scheduleConfigs = [];
let scheduleCategories = [];
let scheduleCatSelection = {}; // {task_type: [category_id...]}
let scheduleTab = 'seller_fetch'; // 当前激活页签

const SCHEDULE_TAB_NAMES = { seller_fetch: '卖家抓取', product_fetch: '产品抓取', inventory_sync: '库存同步' };

async function loadSchedulePage() {
    const catsRes = await apiGet('/categories');
    scheduleCategories = (catsRes.success && catsRes.data) || [];
    await loadScheduleConfigs();
    await loadScheduleLogs();
}

async function loadScheduleConfigs() {
    const resultEl = document.getElementById('schedule-config-result');
    try {
        const res = await apiGet('/schedule/configs');
        if (res.success) {
            scheduleConfigs = res.data || [];
            scheduleCatSelection = {};
            scheduleConfigs.forEach(cfg => { scheduleCatSelection[cfg.task_type] = [...(cfg.category_ids || [])]; });
            renderScheduleConfigRows();
        }
        if (resultEl) resultEl.textContent = '';
    } catch (e) {
        if (resultEl) { resultEl.textContent = '加载失败: ' + e.message; resultEl.style.color = 'var(--danger)'; }
    }
}

function switchScheduleTab(taskType) {
    syncScheduleTabToMemory();
    scheduleTab = taskType;
    document.querySelectorAll('#schedule-tabs .tab-btn').forEach(b => {
        b.classList.toggle('active', b.dataset.tab === taskType);
    });
    const titleEl = document.getElementById('schedule-log-title');
    if (titleEl) titleEl.textContent = SCHEDULE_TAB_NAMES[taskType] || taskType;
    renderScheduleConfigRows();
    loadScheduleLogs();
}

/** 把当前页签 DOM 中启用/周期状态同步回内存，避免切换页签丢失未保存的编辑 */
function syncScheduleTabToMemory() {
    const enableEl = document.querySelector(`[data-role="enable"][data-task="${scheduleTab}"]`);
    const stypeEl = document.querySelector(`[data-role="stype"][data-task="${scheduleTab}"]`);
    const timeEl = document.querySelector(`[data-role="time"][data-task="${scheduleTab}"]`);
    const intervalEl = document.querySelector(`[data-role="interval"][data-task="${scheduleTab}"]`);
    const cfg = scheduleConfigs.find(c => c.task_type === scheduleTab);
    if (!cfg) return;
    if (enableEl) cfg.enabled = enableEl.checked;
    if (stypeEl) cfg.schedule_type = stypeEl.value;
    if (timeEl) cfg.run_time = timeEl.value || '02:00';
    if (intervalEl) cfg.interval_hours = parseInt(intervalEl.value) || 24;
}

function renderScheduleConfigRows() {
    const listEl = document.getElementById('schedule-config-list');
    if (!listEl) return;
    const cfg = scheduleConfigs.find(c => c.task_type === scheduleTab);
    if (!cfg) return;
    const isDaily = cfg.schedule_type !== 'interval';
    listEl.innerHTML = `
        <div class="schedule-config-card">
            <div class="schedule-config-head">
                <div class="schedule-config-info">
                    <div class="schedule-config-name">${cfg.name}</div>
                    <div class="schedule-config-type">${cfg.task_type}</div>
                </div>
                <div class="schedule-enable-row">
                    <label class="switch">
                        <input type="checkbox" data-role="enable" data-task="${cfg.task_type}" ${cfg.enabled ? 'checked' : ''}>
                        <span class="switch-slider"></span>
                    </label>
                    <span class="schedule-enable-label">启用定时任务</span>
                </div>
            </div>
            <div class="schedule-time-row">
                <span class="schedule-time-label">执行周期</span>
                <select class="form-input" data-role="stype" data-task="${cfg.task_type}" onchange="toggleScheduleTimeType('${cfg.task_type}')">
                    <option value="daily" ${isDaily ? 'selected' : ''}>每天固定时间</option>
                    <option value="interval" ${!isDaily ? 'selected' : ''}>每 N 小时</option>
                </select>
                <input type="time" class="form-input schedule-time-input ${isDaily ? '' : 'hidden'}"
                    data-role="time" data-task="${cfg.task_type}" value="${cfg.run_time || '02:00'}">
                <div class="schedule-interval-group ${isDaily ? 'hidden' : ''}">
                    <input type="number" class="form-input" data-role="interval" data-task="${cfg.task_type}"
                        value="${cfg.interval_hours || 24}" min="1" max="168">
                    <span>小时执行一次</span>
                </div>
            </div>
            <div class="schedule-cat-block">
                <div class="schedule-cat-actions">
                    <span class="schedule-cat-label">同步分类（不选 = 全部分类）</span>
                    <button class="btn btn-sm btn-secondary" onclick="scheduleCatsAll('${cfg.task_type}')">全选</button>
                    <button class="btn btn-sm btn-secondary" onclick="scheduleCatsClear('${cfg.task_type}')">清空</button>
                </div>
                <div class="category-grid schedule-cat-grid" id="schedule-cat-grid-${cfg.task_type}"></div>
            </div>
        </div>`;
    renderScheduleCatGrid(cfg.task_type);
}

/** 周期模式切换：每天固定时间 / 每 N 小时 */
function toggleScheduleTimeType(taskType) {
    const stypeEl = document.querySelector(`[data-role="stype"][data-task="${taskType}"]`);
    if (!stypeEl) return;
    const isDaily = stypeEl.value === 'daily';
    const timeEl = document.querySelector(`[data-role="time"][data-task="${taskType}"]`);
    const intervalGroup = document.querySelector(`[data-role="interval"][data-task="${taskType}"]`).closest('.schedule-interval-group');
    if (timeEl) timeEl.classList.toggle('hidden', !isDaily);
    if (intervalGroup) intervalGroup.classList.toggle('hidden', isDaily);
}

/** 分类平铺网格渲染（与手动同步页样式一致，支持多选） */
function renderScheduleCatGrid(taskType) {
    const el = document.getElementById(`schedule-cat-grid-${taskType}`);
    if (!el) return;
    const sel = scheduleCatSelection[taskType] || [];
    el.innerHTML = scheduleCategories.map(c => {
        const isSel = sel.includes(c.id);
        return `
            <div class="cat-card ${isSel ? 'selected' : ''}" onclick="toggleScheduleCat('${taskType}', ${c.id})">
                <div class="cat-card-header">
                    <span class="cat-card-id">${c.id}</span>
                    <div class="cat-card-check">${isSel ? '<i class="fas fa-check"></i>' : ''}</div>
                </div>
                <div class="cat-card-name">${c.name}</div>
            </div>`;
    }).join('');
}

function toggleScheduleCat(taskType, id) {
    if (!scheduleCatSelection[taskType]) scheduleCatSelection[taskType] = [];
    const sel = scheduleCatSelection[taskType];
    if (sel.includes(id)) { scheduleCatSelection[taskType] = sel.filter(x => x !== id); }
    else { sel.push(id); }
    renderScheduleCatGrid(taskType);
}

function scheduleCatsAll(taskType) {
    scheduleCatSelection[taskType] = scheduleCategories.map(c => c.id);
    renderScheduleCatGrid(taskType);
}

function scheduleCatsClear(taskType) {
    scheduleCatSelection[taskType] = [];
    renderScheduleCatGrid(taskType);
}

async function saveScheduleConfigs() {
    const resultEl = document.getElementById('schedule-config-result');
    syncScheduleTabToMemory();
    const configs = scheduleConfigs.map(cfg => ({
        task_type: cfg.task_type,
        enabled: cfg.enabled,
        schedule_type: cfg.schedule_type || 'daily',
        run_time: cfg.run_time || '02:00',
        interval_hours: cfg.interval_hours || 24,
        category_ids: scheduleCatSelection[cfg.task_type] || [],
    }));
    try {
        const res = await apiPut('/schedule/configs', { configs: configs });
        if (res.success) {
            scheduleConfigs = res.data || [];
            scheduleCatSelection = {};
            scheduleConfigs.forEach(cfg => { scheduleCatSelection[cfg.task_type] = [...(cfg.category_ids || [])]; });
            renderScheduleConfigRows();
            resultEl.textContent = '保存成功，定时任务已生效！';
            resultEl.style.color = 'var(--success)';
        } else {
            resultEl.textContent = '保存失败: ' + res.error;
            resultEl.style.color = 'var(--danger)';
        }
    } catch (e) {
        resultEl.textContent = '保存异常: ' + e.message;
        resultEl.style.color = 'var(--danger)';
    }
}

// ========== 定时任务执行日志 ==========
function fmtDuration(ms) {
    if (ms == null) return '';
    const s = Math.floor(ms / 1000);
    if (s < 60) return `${s}秒`;
    const m = Math.floor(s / 60);
    const sec = s % 60;
    if (m < 60) return `${m}分${sec}秒`;
    const h = Math.floor(m / 60);
    return `${h}小时${m % 60}分`;
}

function scheduleDetailColor(status) {
    const map = {
        completed: '#10b981', skip: '#3b82f6', running: '#f59e0b',
        failed: '#ef4444', error: '#ef4444', warning: '#f97316',
        category_done: '#10b981', done: '#10b981',
    };
    return map[status] || '#94a3b8';
}

async function loadScheduleLogs() {
    const listEl = document.getElementById('schedule-log-list');
    if (!listEl) return;
    listEl.innerHTML = '<div class="log-line">加载中...</div>';
    try {
        const res = await apiGet(`/schedule/logs?task_type=${encodeURIComponent(scheduleTab)}`);
        if (!res.success) {
            listEl.innerHTML = `<div class="log-line" style="color:#ef4444;">加载失败: ${escapeHtml(res.error || '')}</div>`;
            return;
        }
        const logs = res.data || [];
        if (logs.length === 0) {
            listEl.innerHTML = '<div class="log-line" style="color:#64748b;">暂无定时任务执行记录</div>';
            return;
        }
        const statusMap = {
            success: ['已完成', '#10b981'], failed: ['失败', '#ef4444'],
            running: ['运行中', '#f59e0b'], skipped: ['已跳过', '#94a3b8'],
        };
        listEl.innerHTML = logs.map(l => {
            const [stText, color] = statusMap[l.status] || [l.status, '#94a3b8'];
            const dur = l.duration_ms != null ? ` · 耗时 ${fmtDuration(l.duration_ms)}` : '';
            return `
                <div class="schedule-log-item" onclick="toggleScheduleLogDetail(${l.id}, this)">
                    <div class="log-line" style="color:${color}">
                        [${l.trigger_time}] ${l.name} ${stText} · ${escapeHtml(l.category_text)}${dur}
                    </div>
                    <div class="log-line" style="color:#64748b;">${escapeHtml(l.message || '')}</div>
                    <div class="schedule-log-detail hidden" id="schedule-log-detail-${l.id}"></div>
                </div>`;
        }).join('');
    } catch (e) {
        listEl.innerHTML = `<div class="log-line" style="color:#ef4444;">加载失败: ${escapeHtml(e.message)}</div>`;
    }
}

async function toggleScheduleLogDetail(id, item) {
    const detailEl = document.getElementById(`schedule-log-detail-${id}`);
    if (!detailEl) return;
    if (!detailEl.classList.contains('hidden')) {
        detailEl.classList.add('hidden');
        item.classList.remove('expanded');
        return;
    }
    if (!detailEl.dataset.loaded) {
        detailEl.innerHTML = '<div class="log-line">加载详情...</div>';
        const res = await apiGet(`/schedule/logs/${id}`);
        if (res.success) {
            const detail = res.data.detail || [];
            detailEl.innerHTML = detail.length
                ? detail.map(([ts, st, msg]) =>
                    `<div class="log-line" style="color:${scheduleDetailColor(st)}">[${ts}] ${escapeHtml(msg)}</div>`
                  ).join('')
                : '<div class="log-line" style="color:#94a3b8;">无细节日志</div>';
            detailEl.dataset.loaded = '1';
        } else {
            detailEl.innerHTML = `<div class="log-line" style="color:#ef4444;">加载失败: ${escapeHtml(res.error || '')}</div>`;
        }
    }
    detailEl.classList.remove('hidden');
    item.classList.add('expanded');
}

// ========== 工具函数 ==========
function escapeHtml(text) { const div = document.createElement('div'); div.textContent = text; return div.innerHTML.replace(/"/g, '&quot;'); }

// ========== 初始化 ==========
document.addEventListener('DOMContentLoaded', () => {
    checkAuth();
    document.addEventListener('click', (e) => {
        const exportMultiselect = document.getElementById('export-cat-multiselect');
        if (exportMultiselect && !exportMultiselect.contains(e.target)) {
            document.getElementById('export-cat-dropdown').classList.add('hidden');
            exportMultiselect.classList.remove('open');
        }
        const movementMultiselect = document.getElementById('movement-cat-multiselect');
        if (movementMultiselect && !movementMultiselect.contains(e.target)) {
            document.getElementById('movement-cat-dropdown').classList.add('hidden');
            movementMultiselect.classList.remove('open');
        }
    });
});

// ========== 库存同步管理 ==========

let syncPollTimer = null;
let syncCategories = [];
let selectedSyncCategories = new Set();

async function loadSyncCategories(keepTaskPanel = false) {
    try {
        const res = await apiGet('/categories');
        if (res.success) {
            syncCategories = res.data;
            renderSyncCategoryGrid();
        }
        // 检查是否有运行中的库存同步任务，有则恢复任务面板
        try {
            const latestRes = await apiGet(`/tasks/latest?task_type=inventory_sync`);
            if (latestRes.success && latestRes.data && latestRes.data.status === 'running') {
                startSyncPolling(latestRes.data.id);
                return;
            }
        } catch (e) {}
        // 失败场景：仅刷新分类网格，保留任务状态面板让失败原因与日志驻留可读
        if (keepTaskPanel) return;
        // 无运行中任务：隐藏任务面板，若已有选中分类则加载同步记录
        document.getElementById('sync-task-panel').classList.add('hidden');
        if (selectedSyncCategories.size > 0) {
            const lastSel = Array.from(selectedSyncCategories)[selectedSyncCategories.size - 1];
            loadSyncLogs(lastSel);
        }
    } catch (e) { console.error('loadSyncCategories error', e); }
}

function renderSyncCategoryGrid() {
    const container = document.getElementById('sync-category-grid');
    container.innerHTML = syncCategories.map(cat => {
        const isSelected = selectedSyncCategories.has(cat.id);
        const statusText = cat.synced_today
            ? '已同步'
            : (cat.fetched_today ? `已关联 ${formatNumber(cat.product_count)} 个` : '未同步');
        const syncCountLine = cat.synced_today
            ? `<div class="cat-card-count has-data" style="margin-top:4px;font-size:15px;font-weight:600;">库存 ${formatNumber(cat.synced_count)} 个</div>`
            : '';
        return `
            <div class="cat-card ${isSelected ? 'selected' : ''} ${cat.synced_today ? 'fetched' : ''}" onclick="toggleSyncCategory(${cat.id})">
                <div class="cat-card-header">
                    <span class="cat-card-id">${cat.id}</span>
                    <div class="cat-card-check">${isSelected ? '<i class="fas fa-check"></i>' : ''}</div>
                </div>
                <div class="cat-card-name">${cat.name}</div>
                <div class="cat-card-count ${cat.synced_today ? 'has-data' : ''}">${statusText}</div>
                ${syncCountLine}
            </div>
        `;
    }).join('');
}

function toggleSyncCategory(id) {
    if (selectedSyncCategories.has(id)) selectedSyncCategories.delete(id);
    else selectedSyncCategories.add(id);
    renderSyncCategoryGrid();
    // 选中分类时展示该分类的同步记录（有记录则显示，无记录显示"暂无同步记录"）
    if (selectedSyncCategories.has(id)) {
        loadSyncLogs(id);
    } else {
        const syncedSelected = Array.from(selectedSyncCategories);
        if (syncedSelected.length > 0) {
            loadSyncLogs(syncedSelected[syncedSelected.length - 1]);
        } else {
            hideSyncLogs();
        }
    }
}

function selectAllSyncCats() { syncCategories.forEach(c => selectedSyncCategories.add(c.id)); renderSyncCategoryGrid(); hideSyncLogs(); }
function selectNoneSyncCats() { selectedSyncCategories.clear(); renderSyncCategoryGrid(); hideSyncLogs(); }
function selectUnsyncedCats() { selectedSyncCategories.clear(); syncCategories.filter(c => !c.synced_today).forEach(c => selectedSyncCategories.add(c.id)); renderSyncCategoryGrid(); hideSyncLogs(); }

async function loadSyncLogs(categoryId) {
    const panel = document.getElementById('sync-logs-panel');
    const taskPanel = document.getElementById('sync-task-panel');
    const listEl = document.getElementById('sync-logs-list');
    const titleEl = document.getElementById('sync-logs-title');
    const cat = syncCategories.find(c => c.id === categoryId);
    if (!cat) return;

    // 若当前有运行中库存同步任务，不展示同步记录面板，避免与任务状态面板同时出现
    if (window.currentSyncTaskId) {
        panel.classList.add('hidden');
        return;
    }

    // 无运行中任务：强制隐藏任务状态面板，确保两个面板不会同时出现
    taskPanel.classList.add('hidden');
    panel.classList.remove('hidden');
    titleEl.textContent = `${cat.name}(${categoryId}) 同步记录`;
    listEl.innerHTML = '<div class="log-line">加载中...</div>';

    try {
        const res = await apiGet(`/sync-tasks?category_id=${categoryId}&task_type=inventory_sync`);
        if (!res.success) {
            listEl.innerHTML = '<div class="log-line" style="color:#ef4444;">加载失败</div>';
            return;
        }
        const tasks = res.data || [];
        if (tasks.length === 0) {
            listEl.innerHTML = '<div class="log-line" style="color:#64748b;">暂无同步记录</div>';
            return;
        }
        const statusMap = {'completed': '✓ 完成', 'failed': '✗ 失败', 'running': '运行中', 'pending': '待处理'};
        const typeMap = {'inventory_sync': '库存同步', 'seller_sync': '卖家产品抓取'};
        listEl.innerHTML = tasks.map(t => {
            const sl = statusMap[t.status] || t.status;
            const typeName = typeMap[t.type] || t.type;
            const duration = (t.start_time && t.end_time) ? ` · 耗时 ${calcDuration(t.start_time, t.end_time)}` : '';
            const logText = `[${t.start_time || ''}] ${typeName} ${sl} · ${t.message || ''}${duration}`;
            const color = t.status === 'completed' ? '#10b981'
                : (t.status === 'failed' ? '#ef4444' : '#94a3b8');
            return `<div class="log-line" style="color: ${color}">${escapeHtml(logText)}</div>`;
        }).join('');
        listEl.scrollTop = listEl.scrollHeight;
    } catch (e) {
        listEl.innerHTML = `<div class="log-line" style="color:#ef4444;">加载失败: ${escapeHtml(e.message)}</div>`;
    }
}

function refreshSyncLogs() {
    const titleEl = document.getElementById('sync-logs-title');
    const match = titleEl.textContent.match(/\((\d+)\)/);
    if (match) {
        loadSyncLogs(parseInt(match[1]));
    }
}

function hideSyncLogs() {
    document.getElementById('sync-logs-panel').classList.add('hidden');
}

async function checkSelectedSyncCategoryTasks() {
    // 检查是否有运行中的 inventory_sync 任务
    try {
        const res = await apiGet('/sync-tasks?task_type=inventory_sync');
        if (res.success) {
            const running = (res.data || []).find(t => t.status === 'running' || t.status === 'pending');
            // 注意：list_sync_tasks 返回的是 extraction_logs 持久化记录，运行中任务在 task_manager 内存
            // 这里仅做简单检查，实际运行中任务通过 startSyncPolling 轮询
        }
    } catch (e) {}
}

function startProductSync() {
    if (selectedSyncCategories.size === 0) { alert('请至少选择一个分类'); return; }
    // 仅支持一次同步一个分类（同步库存较慢，避免长时间占用）
    if (selectedSyncCategories.size > 1) {
        alert('仅支持一次同步一个分类，请只选择一个分类后再开始同步');
        return;
    }
    // 已有运行中任务时不允许重复启动
    if (window.currentSyncTaskId) { alert('已有同步任务正在运行，请等待完成后再操作'); return; }
    // 开始同步时隐藏分类同步记录，展示任务状态面板
    hideSyncLogs();
    const force = document.getElementById('sync-opt-force').checked;
    const categoryId = Array.from(selectedSyncCategories)[0];
    apiPost('/sync-tasks/product-sync', { force: force, category_id: categoryId })
        .then(data => {
            if (data.success) {
                startSyncPolling(data.data.task_id);
            } else {
                alert(data.error || '启动失败');
            }
        })
        .catch(e => alert('请求异常: ' + e.message));
}


function updateSyncTaskUI(task) {
    const badgeMap = {
        running: ['badge-running', '运行中'],
        completed: ['badge-success', '已完成'],
        failed: ['badge-failed', '失败'],
        pending: ['badge-running', '待处理']
    };
    const [cls, text] = badgeMap[task.status] || ['badge-running', task.status];
    document.getElementById('sync-status-badge').className = `badge ${cls}`;
    document.getElementById('sync-status-badge').textContent = text;
    const progress = task.progress || 0;
    document.getElementById('sync-progress-bar').style.width = progress + '%';
    document.getElementById('sync-progress-text').textContent = progress + '%';
    document.getElementById('sync-current-cat').textContent = task.current_category || '-';
    document.getElementById('sync-message').textContent = task.message || '-';
    const logs = task.logs || task.recent_logs || [];
    if (logs.length > 0) {
        const logsContainer = document.getElementById('sync-logs');
        logsContainer.innerHTML = logs.map(log => {
            const text = typeof log === 'string' ? log : (log.message || JSON.stringify(log));
            const color = text.includes('✓') ? '#10b981' : (text.includes('✗') || text.includes('Failed') || text.includes('失败')) ? '#ef4444' : '#94a3b8';
            return `<div class="log-line" style="color: ${color}">${escapeHtml(text)}</div>`;
        }).join('');
        logsContainer.scrollTop = logsContainer.scrollHeight;
    }
}

function startSyncPolling(taskId) {
    window.currentSyncTaskId = taskId;
    document.getElementById('sync-task-panel').classList.remove('hidden');
    // 任务运行中隐藏分类日志面板，避免重复
    document.getElementById('sync-logs-panel').classList.add('hidden');

    // 初始化任务状态面板（与 extract 面板保持一致）
    document.getElementById('sync-status-badge').className = 'badge badge-running';
    document.getElementById('sync-status-badge').textContent = '运行中';
    document.getElementById('sync-progress-bar').style.width = '0%';
    document.getElementById('sync-progress-text').textContent = '0%';
    document.getElementById('sync-current-cat').textContent = '-';
    document.getElementById('sync-message').textContent = '启动中...';
    document.getElementById('sync-logs').innerHTML = '<div class="log-line">任务启动中...</div>';

    if (syncPollTimer) clearInterval(syncPollTimer);

    syncPollTimer = setInterval(() => {
        fetch(`/api/sync-tasks/${taskId}`, {credentials: 'same-origin'})
        .then(r => r.json())
        .then(async data => {
            if (!data.success || !data.data) return;
            const task = data.data;
            updateSyncTaskUI(task);

            // 任务结束
            if (task.status === 'completed' || task.status === 'failed') {
                clearInterval(syncPollTimer);
                syncPollTimer = null;
                window.currentSyncTaskId = null;
                if (task.status === 'failed') {
                    // 失败：保留任务面板，让失败原因与日志驻留可读（任务极快失败时否则一闪而过）
                    await loadSyncCategories(true);
                    return;
                }
                // 任务完成后隐藏任务状态面板，刷新分类网格状态
                document.getElementById('sync-task-panel').classList.add('hidden');
                loadSyncCategories();
                // 若已有选中分类，自动加载该分类的同步记录
                if (selectedSyncCategories.size > 0) {
                    const lastSel = Array.from(selectedSyncCategories)[selectedSyncCategories.size - 1];
                    loadSyncLogs(lastSel);
                }
            }
        });
    }, 2000);
}

function calcDuration(start, end) {
    if (!start || !end) return '';
    try {
        const s = new Date(start.replace(' ', 'T'));
        const e = new Date(end.replace(' ', 'T'));
        const diff = Math.max(0, (e - s) / 1000);
        if (diff < 60) return `${Math.floor(diff)}秒`;
        if (diff < 3600) return `${Math.floor(diff/60)}分${Math.floor(diff%60)}秒`;
        return `${Math.floor(diff/3600)}时${Math.floor((diff%3600)/60)}分`;
    } catch (e) { return ''; }
}

// ========== 卖家信息 ==========
let sellersPage = 1;
let sellersTotal = 0;
let sellerSyncTaskId = null;        // 正在运行的任务ID（同一时间仅一个）
let activeSellerSyncTab = 'products';  // 任务状态弹窗当前页签（products / inventory）
let sellerSyncPollTimer = null;
let sellerAtomicPollTimer = null;
let sellersRunningMap = {};  // seller_id -> 正在执行的原子能力（products / inventory）
// 各同步类型最近一次任务，按页签分别保存、互不覆盖
const SELLER_SYNC_MODES = ['products', 'inventory'];
const sellerSyncState = {
    products:  { taskId: null, sellerId: null, task: null },
    inventory: { taskId: null, sellerId: null, task: null }
};
// 「任务状态」弹窗当前展示的卖家及其各类型执行情况（本地实时任务优先，其次为后端记录）
const sellerSyncView = { sellerId: null, products: null, inventory: null };

async function loadSellersPage() {
    loadSellers(1);
    // 原子能力运行态：驱动对应按钮亮色
    refreshAtomicRunning();
    startSellerAtomicPolling();
    // 恢复卖家同步任务：运行中的任务自动打开弹窗继续轮询，已结束的任务保留行内查看入口
    try {
        const latestRes = await apiGet(`/tasks/latest?task_type=seller_sync`);
        const latest = latestRes.success ? latestRes.data : null;
        if (latest) {
            const mode = SELLER_SYNC_MODES.includes(latest.sync_mode) ? latest.sync_mode : 'products';
            sellerSyncState[mode].taskId = latest.id;
            sellerSyncState[mode].sellerId = (latest.category_ids || [])[0] ?? latest.current_category ?? null;
            if (latest.status === 'running') {
                startSellerSyncPolling(latest.id, sellerSyncState[mode].sellerId, mode);
            } else {
                updateSellerSyncTaskUI(latest, mode);
                applySellerButtonState();
            }
        }
    } catch (e) {}
}

function startSellerAtomicPolling() {
    if (sellerAtomicPollTimer) clearInterval(sellerAtomicPollTimer);
    sellerAtomicPollTimer = setInterval(refreshAtomicRunning, 2000);
}

function stopSellerAtomicPolling() {
    if (sellerAtomicPollTimer) {
        clearInterval(sellerAtomicPollTimer);
        sellerAtomicPollTimer = null;
    }
}

async function refreshAtomicRunning() {
    try {
        const res = await apiGet('/atomic-tasks/running');
        const map = {};
        if (res.success) {
            (res.data || []).forEach(item => { map[item.seller_id] = item.capability; });
        }
        sellersRunningMap = map;
        applySellerButtonState();
        refreshSellerSyncModal();
    } catch (e) {}
}

// 弹窗打开时：刷新页签运行态标记；所查看卖家仍有原子能力在执行时拉取最新进度
function refreshSellerSyncModal() {
    const modal = document.getElementById('seller-sync-task-modal');
    if (!modal || modal.classList.contains('hidden')) return;
    renderSellerSyncTabs();
    const sid = sellerSyncView.sellerId;
    if (sid == null || !sellersRunningMap[sid]) return;
    loadSellerLastAtomic(sid).then(() => renderSellerSyncPanel());
}

// 原子能力执行中的按钮亮色显示（产品同步 / 库存同步分别对应各自的原子能力）
function applySellerButtonState() {
    const pairs = [
        ['.seller-product-btn', 'products', '抓取该卖家产品详情'],
        ['.seller-inventory-btn', 'inventory', '刷新该卖家产品库存']
    ];
    pairs.forEach(([selector, capability, defaultTitle]) => {
        document.querySelectorAll(`#sellers-tbody ${selector}`).forEach(btn => {
            const running = sellersRunningMap[btn.dataset.sellerId];
            const isMine = running === capability;
            btn.classList.toggle('btn-atomic-running', isMine);
            btn.title = isMine ? '该卖家原子能力执行中，点击将被忽略' : defaultTitle;
        });
    });
    // 「任务状态」入口：每行均可查看该卖家最近一次的原子能力执行情况，执行中高亮
    document.querySelectorAll('#sellers-tbody .sellers-task-btn').forEach(btn => {
        btn.classList.toggle('btn-atomic-running', !!sellersRunningMap[btn.dataset.sellerId]);
    });
}

async function loadSellers(page) {
    const keyword = document.getElementById('sellers-keyword').value.trim();
    const productSyncStart = document.getElementById('sellers-product-sync-start').value;
    const productSyncEnd = document.getElementById('sellers-product-sync-end').value;
    const inventorySyncStart = document.getElementById('sellers-inventory-sync-start').value;
    const inventorySyncEnd = document.getElementById('sellers-inventory-sync-end').value;
    const pageSize = parseInt(document.getElementById('sellers-page-size').value) || 20;
    sellersPage = page || 1;
    const tbody = document.getElementById('sellers-tbody');
    tbody.innerHTML = '<tr><td colspan="8" class="text-center">加载中...</td></tr>';
    try {
        let url = `/sellers?page=${sellersPage}&page_size=${pageSize}`;
        if (keyword) url += `&keyword=${encodeURIComponent(keyword)}`;
        if (productSyncStart) url += `&product_sync_start=${encodeURIComponent(productSyncStart)}`;
        if (productSyncEnd) url += `&product_sync_end=${encodeURIComponent(productSyncEnd)}`;
        if (inventorySyncStart) url += `&inventory_sync_start=${encodeURIComponent(inventorySyncStart)}`;
        if (inventorySyncEnd) url += `&inventory_sync_end=${encodeURIComponent(inventorySyncEnd)}`;
        const res = await apiGet(url);
        if (!res.success) {
            tbody.innerHTML = `<tr><td colspan="8" class="text-center" style="color:#ef4444;">加载失败: ${escapeHtml(res.error || '')}</td></tr>`;
            return;
        }
        const sellers = res.data || [];
        sellersTotal = res.total || 0;
        document.getElementById('sellers-total').textContent = `共 ${formatNumber(sellersTotal)} 个卖家`;
        if (sellers.length === 0) {
            tbody.innerHTML = '<tr><td colspan="8" class="text-center">暂无卖家</td></tr>';
        } else {
            tbody.innerHTML = sellers.map(s => {
                // 卖家ID：点击新窗口打开 gigab2b 店铺页面
                const sellerLink = `<a href="https://www.gigab2b.com/index.php?route=seller_store/home&id=${encodeURIComponent(s.seller_id)}" target="_blank" rel="noopener" style="color:#2563eb;text-decoration:underline;">${s.seller_id}</a>`;
                return `
                <tr>
                    <td>${sellerLink}</td>
                    <td>${escapeHtml(s.store_name || '-')}</td>
                    <td>${escapeHtml(s.store_code || '-')}</td>
                    <td>${escapeHtml(s.seller_score || '-')}</td>
                    <td>${formatNumber(s.product_count)}</td>
                    <td>${escapeHtml(s.last_fetched_at || '-')}</td>
                    <td>${escapeHtml(s.last_inventory_sync_time || '-')}</td>
                    <td>
                        <button class="btn btn-sm btn-secondary seller-product-btn" data-seller-id="${s.seller_id}" onclick="startSellerProductSync(${s.seller_id})" title="抓取该卖家产品详情">
                            <i class="fas fa-box"></i> 产品同步
                        </button>
                        <button class="btn btn-sm btn-secondary seller-inventory-btn" data-seller-id="${s.seller_id}" onclick="startSellerInventorySync(${s.seller_id})" title="刷新该卖家产品库存">
                            <i class="fas fa-sync-alt"></i> 库存同步
                        </button>
                        <button class="btn btn-sm btn-secondary sellers-task-btn" data-seller-id="${s.seller_id}" onclick="openSellerSyncTaskModal(${s.seller_id})" title="查看该卖家最近一次的原子能力执行情况">
                            <i class="fas fa-tasks"></i> 任务状态
                        </button>
                    </td>
                </tr>
            `}).join('');
            applySellerButtonState();
        }
        renderSellersPagination(sellersTotal, sellersPage, pageSize);
    } catch (e) {
        tbody.innerHTML = `<tr><td colspan="8" class="text-center" style="color:#ef4444;">请求异常: ${escapeHtml(e.message)}</td></tr>`;
    }
}

function resetSellerFilters() {
    document.getElementById('sellers-keyword').value = '';
    document.getElementById('sellers-product-sync-start').value = '';
    document.getElementById('sellers-product-sync-end').value = '';
    document.getElementById('sellers-inventory-sync-start').value = '';
    document.getElementById('sellers-inventory-sync-end').value = '';
    loadSellers(1);
}

function renderSellersPagination(total, page, pageSize) {
    const totalPages = Math.ceil(total / pageSize);
    const container = document.getElementById('sellers-pagination');
    if (totalPages <= 1) { container.innerHTML = ''; return; }
    let html = `<button class="page-btn" ${page <= 1 ? 'disabled' : ''} onclick="loadSellers(${page - 1})">上一页</button>`;
    const maxVisible = 5;
    let start = Math.max(1, page - Math.floor(maxVisible / 2));
    let end = Math.min(totalPages, start + maxVisible - 1);
    if (end - start < maxVisible - 1) start = Math.max(1, end - maxVisible + 1);
    if (start > 1) html += `<button class="page-btn" onclick="loadSellers(1)">1</button>`;
    if (start > 2) html += `<span class="page-btn" disabled>...</span>`;
    for (let i = start; i <= end; i++) html += `<button class="page-btn ${i === page ? 'active' : ''}" onclick="loadSellers(${i})">${i}</button>`;
    if (end < totalPages - 1) html += `<span class="page-btn" disabled>...</span>`;
    if (end < totalPages) html += `<button class="page-btn" onclick="loadSellers(${totalPages})">${totalPages}</button>`;
    html += `<button class="page-btn" ${page >= totalPages ? 'disabled' : ''} onclick="loadSellers(${page + 1})">下一页</button>`;
    container.innerHTML = html;
}

function startSellerProductSync(sellerId) {
    startSellerSyncById(sellerId, { sync_products: true, sync_inventory: false });
}

function startSellerInventorySync(sellerId) {
    startSellerSyncById(sellerId, { sync_products: false, sync_inventory: true });
}

function startSellerSyncById(sellerId, options) {
    // 发起前检查该卖家的原子能力锁：已有能力在执行时提示并忽略本次请求
    const running = sellersRunningMap[sellerId];
    if (running) {
        const name = running === 'products' ? '同步产品' : '同步库存';
        alert(`卖家 ${sellerId} 正在执行${name}，本次请求已忽略`);
        return;
    }
    if (sellerSyncTaskId) {
        alert('已有同步任务正在运行，请等待完成后再操作');
        openSellerSyncTaskModal();
        return;
    }
    const payload = Object.assign({ seller_id: sellerId }, options || {});
    apiPost('/sellers/sync', payload)
        .then(data => {
            if (data.success) {
                startSellerSyncPolling(data.data.task_id, sellerId, options && options.sync_products ? 'products' : 'inventory');
            } else {
                // 服务端原子能力锁校验未通过（409）时同样提示并刷新按钮状态
                alert(data.error || '启动失败');
                refreshAtomicRunning();
            }
        })
        .catch(e => alert('请求异常: ' + e.message));
}

// 任务日志级别：仅在确有错误时标红，正常进度/完成信息使用中性或成功色
const SELLER_LOG_COLORS = { error: '#ef4444', warning: '#f59e0b', success: '#10b981', info: '#94a3b8' };

function classifySellerLogLevel(text) {
    const t = String(text || '');
    if (t.includes('错误') || t.includes('异常') || t.includes('Exception') ||
        t.includes('✗') || t.includes('Failed') || /失败\s*[:：]/.test(t)) {
        return 'error';
    }
    const failMatch = t.match(/失败\s*(\d+)/);
    if (failMatch && parseInt(failMatch[1], 10) > 0) return 'warning';
    if (t.includes('✓') || t.includes('完成') || t.includes('成功')) return 'success';
    return 'info';
}

function renderSellerSyncTabs() {
    const runningCap = sellerSyncView.sellerId != null ? sellersRunningMap[sellerSyncView.sellerId] : null;
    document.querySelectorAll('#seller-sync-tabs .task-tab').forEach(tab => {
        tab.classList.toggle('active', tab.dataset.mode === activeSellerSyncTab);
        tab.classList.toggle('task-tab-running', tab.dataset.mode === runningCap);
    });
}

// 渲染当前页签对应任务的执行情况（各页签数据独立）
function renderSellerSyncPanel() {
    renderSellerSyncTabs();
    const task = sellerSyncView[activeSellerSyncTab];
    const badgeEl = document.getElementById('seller-sync-status-badge');
    const logsEl = document.getElementById('seller-sync-task-logs');
    const sellerText = sellerSyncView.sellerId != null ? `卖家 ${sellerSyncView.sellerId}` : '-';
    if (!task) {
        badgeEl.className = 'badge badge-running';
        badgeEl.textContent = '未执行';
        document.getElementById('seller-sync-progress-bar').style.width = '0%';
        document.getElementById('seller-sync-progress-text').textContent = '0%';
        document.getElementById('seller-sync-current-seller').textContent = sellerText;
        document.getElementById('seller-sync-message').textContent = '暂无该类型的同步任务记录';
        logsEl.innerHTML = '<div class="log-line">暂无日志</div>';
        return;
    }
    const badgeMap = {
        running: ['badge-running', '运行中'],
        completed: ['badge-success', '已完成'],
        skipped: ['badge-success', '已跳过'],
        failed: ['badge-failed', '失败']
    };
    const [cls, badgeText] = badgeMap[task.status] || ['badge-running', task.status];
    badgeEl.className = `badge ${cls}`;
    badgeEl.textContent = badgeText;
    const progress = task.progress || 0;
    document.getElementById('seller-sync-progress-bar').style.width = progress + '%';
    document.getElementById('seller-sync-progress-text').textContent = progress + '%';
    document.getElementById('seller-sync-current-seller').textContent =
        task.source_name ? `${sellerText} · ${task.source_name}` : sellerText;
    document.getElementById('seller-sync-message').textContent = task.message || '-';
    const logs = task.logs || task.recent_logs || [];
    logsEl.innerHTML = logs.length ? logs.map(log => {
        const line = typeof log === 'string' ? log : (log.message || JSON.stringify(log));
        const color = SELLER_LOG_COLORS[classifySellerLogLevel(line)];
        return `<div class="log-line" style="color: ${color}">${escapeHtml(line)}</div>`;
    }).join('') : '<div class="log-line">暂无日志</div>';
    logsEl.scrollTop = logsEl.scrollHeight;
}

function switchSellerSyncTab(mode) {
    if (!sellerSyncView.hasOwnProperty(mode)) return;
    activeSellerSyncTab = mode;
    renderSellerSyncPanel();
}

function updateSellerSyncTaskUI(task, mode) {
    const m = sellerSyncState[mode] ? mode : (sellerSyncState[task.sync_mode] ? task.sync_mode : activeSellerSyncTab);
    const slot = sellerSyncState[m];
    slot.task = task;
    if (task.id) slot.taskId = task.id;
    if (slot.sellerId == null && task.current_category) slot.sellerId = task.current_category;
    // 正在查看同一卖家时同步刷新弹窗内容（本地实时任务优先）
    if (sellerSyncView.sellerId != null && String(slot.sellerId) === String(sellerSyncView.sellerId)) {
        sellerSyncView[m] = task;
    }
    renderSellerSyncTabs();
    if (m === activeSellerSyncTab) renderSellerSyncPanel();
}

// 查询后端记录：该卖家最近一次原子能力执行（含产品抓取、库存同步菜单及定时任务发起）
async function loadSellerLastAtomic(sellerId) {
    try {
        const res = await apiGet(`/atomic-tasks/last?seller_id=${encodeURIComponent(sellerId)}`);
        if (!res.success || !res.data) return false;
        let changed = false;
        SELLER_SYNC_MODES.forEach(m => {
            const remote = res.data[m];
            if (!remote) return;
            // 本地该类型正在执行时不覆盖，保留实时进度
            const localRunning = sellerSyncState[m].taskId && sellerSyncState[m].taskId === sellerSyncTaskId &&
                String(sellerSyncState[m].sellerId) === String(sellerId);
            if (localRunning) return;
            const local = sellerSyncView[m];
            const localStart = local ? (local.started_at || local.start_time || '') : '';
            if (localStart && localStart >= (remote.started_at || '')) return;
            sellerSyncView[m] = {
                id: remote.started_at,
                status: remote.status,
                progress: remote.progress || 0,
                message: remote.message || '',
                current_category: remote.seller_id,
                source_name: remote.source_name,
                started_at: remote.started_at,
                start_time: remote.started_at,
                logs: remote.logs || []
            };
            changed = true;
        });
        return changed;
    } catch (e) {
        return false;
    }
}

function openSellerSyncTaskModal(sellerId) {
    sellerSyncView.sellerId = sellerId;
    // 优先使用本页发起的实时任务，其次由后端记录补充
    SELLER_SYNC_MODES.forEach(m => {
        const local = sellerSyncState[m];
        sellerSyncView[m] = (local.task && String(local.sellerId) === String(sellerId)) ? local.task : null;
    });
    const runningCap = sellersRunningMap[sellerId];
    if (SELLER_SYNC_MODES.includes(runningCap)) activeSellerSyncTab = runningCap;
    renderSellerSyncPanel();
    const modal = document.getElementById('seller-sync-task-modal');
    if (modal) modal.classList.remove('hidden');

    loadSellerLastAtomic(sellerId).then(() => {
        // 当前页签无数据而另一页签有记录时自动切换过去
        const other = activeSellerSyncTab === 'products' ? 'inventory' : 'products';
        if (!sellerSyncView[activeSellerSyncTab] && sellerSyncView[other]) {
            activeSellerSyncTab = other;
        }
        renderSellerSyncPanel();
    });
}

function hideSellerSyncTaskModal() {
    const modal = document.getElementById('seller-sync-task-modal');
    if (modal) modal.classList.add('hidden');
}

function startSellerSyncPolling(taskId, sellerId, mode) {
    const m = sellerSyncState[mode] ? mode : 'products';
    sellerSyncTaskId = taskId;
    sellerSyncState[m].taskId = taskId;
    if (sellerId !== undefined && sellerId !== null) sellerSyncState[m].sellerId = sellerId;
    sellerSyncState[m].task = {
        id: taskId,
        status: 'running',
        progress: 0,
        message: '启动中...',
        current_category: sellerId != null ? String(sellerId) : '-',
        logs: ['任务启动中...']
    };
    activeSellerSyncTab = m;
    sellerSyncView.sellerId = sellerId != null ? sellerId : sellerSyncView.sellerId;
    sellerSyncView[m] = sellerSyncState[m].task;
    applySellerButtonState();
    renderSellerSyncPanel();
    document.getElementById('seller-sync-task-modal').classList.remove('hidden');

    if (sellerSyncPollTimer) clearInterval(sellerSyncPollTimer);
    sellerSyncPollTimer = setInterval(() => {
        fetch(`/api/sellers/tasks/${taskId}`, { credentials: 'same-origin' })
        .then(r => r.json())
        .then(data => {
            if (!data.success || !data.data) return;
            const task = data.data;
            updateSellerSyncTaskUI(task, m);
            if (task.status === 'completed' || task.status === 'failed') {
                clearInterval(sellerSyncPollTimer);
                sellerSyncPollTimer = null;
                sellerSyncTaskId = null;
                // 仅停止轮询：弹窗保持打开便于查看结果，已关闭的弹窗不自动弹出
                renderSellerSyncTabs();
                applySellerButtonState();
                loadSellers(sellersPage);
                refreshAtomicRunning();
            }
        })
        .catch(() => {});
    }, 2000);
}
