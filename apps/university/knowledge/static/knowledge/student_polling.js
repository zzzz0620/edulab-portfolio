// ========== 前端局部轮询（自动实时更新，无整体刷新 / 非 WebSocket） ==========
// 本文件由 student.html 通过 <script src> 引入，独立维护三个模块的轮询定时器：
//   ① 专注学习中心 ② 班级任务 ③ 知识图谱检索弹窗视频。
// 规则：仅在对应页面/组件可见时轮询；切换/隐藏/关弹窗立即清除定时器；用户操作后由页面内联脚本立即调用刷新。
// 依赖：页面内联脚本声明的全局变量/函数（currentCourse、masteredIds、currentRoomId、classTasks、
//       updateMasteredDropdown、loadPersonalStats、fcLoadStats、fcRenderTimerChart、renderClassTasks、loadKpVideoList、isKpVideoExpanded）。
//       以上均为「运行时」引用，故本文件需先于内联脚本加载，确保 view-switched/visibilitychange 监听器先注册。

// 统一轮询间隔：5 秒
const POLL_INTERVAL = 5000;
// 三个模块的独立定时器句柄
const pollTimers = { focus: null, task: null, kpvideo: null };
// 检索弹窗当前展示的各知识点 {n: 序号, kpId, sort: 排序方式}
let searchKpHits = [];

// 清除指定模块的轮询定时器
function stopPoll(module) {
    if (pollTimers[module]) { clearInterval(pollTimers[module]); pollTimers[module] = null; }
}
// 开启指定模块的轮询：立即执行一次再进入周期轮询，保证切换后无需等待一个轮询周期即实时刷新
function startPoll(module, fn) {
    stopPoll(module);
    try { fn(); } catch (e) {}
    pollTimers[module] = setInterval(fn, POLL_INTERVAL);
}
// 判断某个 workbench 视图是否处于激活可见状态
function isViewActive(viewId) {
    const el = document.getElementById(viewId);
    return !!el && el.classList.contains('active');
}
// 判断某个 overlay 弹窗是否打开
function isOverlayOpen(id) {
    const el = document.getElementById(id);
    return !!el && el.classList.contains('show');
}

// 刷新「已掌握知识点」数量（顶部常驻徽章 + 个人空间统计）
function refreshMastered() {
    fetch('/mastery/my/?course_id=' + currentCourse)
    .then(r => r.json())
    .then(data => {
        masteredIds = new Set(data.mastered_ids || []);
        const badge = document.getElementById('masteredBadge');
        if (badge) badge.textContent = '✅ 已掌握: ' + masteredIds.size;
        const dd = document.getElementById('masteredDropdown');
        if (dd && dd.style.display === 'block') updateMasteredDropdown();
    })
    .catch(() => {});
}

// ① 专注学习中心轮询：专注时长 + 今日任务 + 累计时长趋势 + 已掌握知识点数量（静默，不触碰计时 ticker）
function focusPoll() {
    fetch('/focus/overview/')
    .then(r => r.json())
    .then(d => {
        if (d.error) return;
        const mins = d.today_minutes || 0;
        const mEl = document.getElementById('fcMinutes'); if (mEl) mEl.textContent = mins;
        const mb = document.getElementById('fcMinutesBar'); if (mb) mb.style.width = Math.max(0, Math.min(100, (mins / 45) * 100)) + '%';
        const dEl = document.getElementById('fcTaskDone'); if (dEl) dEl.textContent = d.today_tasks_done || 0;
        const tEl = document.getElementById('fcTaskTotal'); if (tEl) tEl.textContent = d.today_tasks_total || 0;
        const done = d.today_tasks_done || 0, total = d.today_tasks_total || 0;
        const tb = document.getElementById('fcTaskBar'); if (tb) tb.style.width = total ? Math.min(100, (done / total) * 100) + '%' : '0%';
    })
    .catch(() => {});
    const days = Number(document.getElementById('fcTimerStatsRange').value) || 7;
    fetch('/focus/timer/stats/?days=' + days)
    .then(r => r.json())
    .then(d => {
        const el = document.getElementById('fcTimerStatsSummary');
        if (el) el.textContent = '近 ' + days + ' 天共专注 ' + (d.total || 0) + ' 分钟';
        if (d.dates && d.minutes) fcRenderTimerChart(d.dates, d.minutes);
    })
    .catch(() => {});
    // 任务完成统计柱状图实时刷新（复用内联 fcLoadStats，静默更新 summary 与柱状图）
    fcLoadStats(Number(document.getElementById('fcStatsRange').value) || 7);
    refreshMastered();
    loadPersonalStats();
}

// ② 班级任务模块轮询：待完成/已完成列表 + 任务完成统计（静默）
function taskPoll() {
    if (!currentRoomId) return;
    fetch('/class/' + currentRoomId + '/task/list/')
    .then(res => res.json())
    .then(d => { classTasks = d.tasks || []; renderClassTasks(); })
    .catch(() => {});
}

// ③ 检索弹窗视频轮询：对当前打开的每个知识点静默刷新（保持各自排序）
function pollKpVideos() {
    if (!isOverlayOpen('popupOverlay') || !searchKpHits.length) return;
    searchKpHits.forEach(h => { if (isKpVideoExpanded(h.n)) loadKpVideoList(h.n, h.sort, true); });
}

// 依据当前可见视图/弹窗，统一开启或关闭三个模块的轮询定时器
function syncPolling() {
    if (isViewActive('view-focus')) startPoll('focus', focusPoll); else stopPoll('focus');
    if (isViewActive('view-class')) startPoll('task', taskPoll); else stopPoll('task');
    if (isOverlayOpen('popupOverlay') && searchKpHits.length) startPoll('kpvideo', pollKpVideos); else stopPoll('kpvideo');
}

// 切换视图时重算轮询开关（离开视图即清除定时器）
document.addEventListener('view-switched', syncPolling);
// 标签页隐藏立即停全部轮询；回到前台按当前可见状态恢复
document.addEventListener('visibilitychange', function() {
    if (document.hidden) { stopPoll('focus'); stopPoll('task'); stopPoll('kpvideo'); }
    else syncPolling();
});
