(function () {
  'use strict';

  var NL = String.fromCharCode(10);
  var state = {
    tab: 'overview',
    scenarios: [],
    runs: [],
    jobs: [],
    jobStatus: {},
    selectedScenarioNames: new Set(),
    selectedRunId: null,
    selectedRunDetail: null,
    scenarioFilter: 'all',
    scenarioSearch: '',
    runSearch: '',
    carlaStatus: null,
    dockCollapsed: false,
    chartData: null,
    editingScenario: null,
    runModalScenario: null
  };

  function $(id) { return document.getElementById(id); }

  function esc(value) {
    return String(value == null ? '' : value)
      .split('&').join('&amp;')
      .split('<').join('&lt;')
      .split('>').join('&gt;')
      .split('"').join('&quot;')
      .split("'").join('&#39;');
  }

  function pad2(n) { return n < 10 ? '0' + n : '' + n; }

  function fmtTime(iso) {
    if (!iso) return '–';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()) + ' ' +
      pad2(d.getHours()) + ':' + pad2(d.getMinutes()) + ':' + pad2(d.getSeconds());
  }

  function fmtNum(v, digits) {
    if (v == null || v === '' || isNaN(Number(v))) return '–';
    return Number(v).toFixed(digits == null ? 3 : digits);
  }

  async function api(url, options) {
    options = options || {};
    var init = { method: options.method || 'GET', headers: {} };
    if (options.body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(options.body);
    }
    var res;
    try {
      res = await fetch(url, init);
    } catch (err) {
      throw new Error('无法连接管理台后端：' + err.message);
    }
    var data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok) {
      var msg = data && (data.detail || data.message);
      if (typeof msg !== 'string') msg = msg ? JSON.stringify(msg) : '请求失败（HTTP ' + res.status + '）';
      throw new Error(msg);
    }
    return data;
  }

  var toastTimer = null;
  function toast(message, type) {
    var el = $('toast');
    el.textContent = message;
    el.className = 'toast' + (type ? ' toast-' + type : '');
    el.classList.remove('hidden');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.classList.add('hidden'); }, 3800);
  }

  function openModal(title, bodyHtml, footHtml, wide) {
    $('modalTitle').textContent = title;
    $('modalBody').innerHTML = bodyHtml;
    $('modalFoot').innerHTML = footHtml;
    document.querySelector('.modal').classList.toggle('modal-wide', !!wide);
    $('modalMask').classList.remove('hidden');
  }

  function closeModal() {
    $('modalMask').classList.add('hidden');
    $('modalBody').innerHTML = '';
    $('modalFoot').innerHTML = '';
    state.editingScenario = null;
    state.runModalScenario = null;
  }

  // ---------------------------------------------------------------------
  // 页签切换
  // ---------------------------------------------------------------------
  async function switchTab(name) {
    state.tab = name;
    document.querySelectorAll('.tab').forEach(function (btn) {
      btn.classList.toggle('active', btn.dataset.tab === name);
    });
    document.querySelectorAll('.view').forEach(function (view) {
      view.classList.toggle('active', view.id === 'view-' + name);
    });
    window.scrollTo(0, 0);
    try {
      if (name === 'overview') await loadOverview();
      else if (name === 'scenarios') await loadScenarios();
      else if (name === 'runs') await loadRuns();
    } catch (err) {
      toast(err.message, 'err');
    }
  }

  // ---------------------------------------------------------------------
  // 总览与 CARLA 服务端
  // ---------------------------------------------------------------------
  function renderOverview(o) {
    if (!o) return;
    $('statScenarios').textContent = o.scenario_count;
    $('statCloud').textContent = '车云安全场景 ' + o.cloud_scenarios;
    $('statRuns').textContent = o.run_count;
    if (o.latest_run) {
      $('statLatest').textContent = '最近：' + o.latest_run.run_id;
      $('statLatest').title = o.latest_run.run_id;
    } else {
      $('statLatest').textContent = '暂无运行记录';
      $('statLatest').title = '';
    }
    $('statJobs').textContent = (o.queued_jobs || 0) + (o.running_jobs || 0);
    $('statJobsSub').textContent = '排队 ' + (o.queued_jobs || 0) + ' · 运行 ' + (o.running_jobs || 0);
    if (o.server) renderCarlaStatus(o.server);
  }

  async function loadOverview() {
    try {
      var results = await Promise.all([api('/api/overview'), api('/api/runs')]);
      var overview = results[0];
      var runsRes = results[1];
      state.runs = runsRes.runs || [];
      renderOverview(overview);
      renderRecentRuns();
    } catch (err) {
      toast(err.message, 'err');
    }
  }

  function renderCarlaStatus(s) {
    if (!s) return;
    state.carlaStatus = s;
    var running = !!s.running;
    var pill = $('serverPill');
    pill.className = 'pill ' + (running ? 'pill-ok' : 'pill-off');
    $('serverPillText').textContent = running ? 'CARLA 运行中' : (s.starting ? 'CARLA 启动中…' : 'CARLA 未运行');
    $('statServer').textContent = running ? '运行中' : (s.starting ? '启动中' : '未运行');
    var probe = s.probe || null;
    var sub = s.host + ':' + s.rpc_port;
    if (running && probe && probe.ok && probe.map) sub = probe.map + ' · ' + sub;
    $('statServerSub').textContent = sub;
    $('serverCheckedAt').textContent = '检测时间 ' + fmtTime(s.checked_at);

    var rows = [];
    rows.push(['状态', running ? '运行中' : (s.starting ? '正在启动…' : '未运行')]);
    rows.push(['地址', s.host + ':' + s.rpc_port + '（streaming ' + s.streaming_port + '）']);
    if (running && probe) {
      if (probe.ok) {
        rows.push(['服务端版本', probe.server_version || '–']);
        rows.push(['客户端版本', probe.client_version || '–']);
        var mapText = probe.map || '–';
        if (probe.spawn_points != null) mapText += '（' + probe.spawn_points + ' 个出生点）';
        rows.push(['当前地图', mapText]);
        if (probe.settings) rows.push(['同步设置', probe.settings]);
      } else {
        rows.push(['探测结果', '失败：' + (probe.error || '未知错误')]);
      }
    }
    $('serverInfo').innerHTML = rows.map(function (pair) {
      return '<div class="kv"><span>' + esc(pair[0]) + '</span><strong>' + esc(pair[1]) + '</strong></div>';
    }).join('');

    $('carlaStartBtn').disabled = running || !!s.starting;
    $('carlaStartBtn').textContent = s.starting ? '启动中…' : '启动服务端';
    $('carlaStopBtn').disabled = !running;
  }

  async function refreshCarlaStatus(force) {
    try {
      var s = await api('/api/carla/status' + (force ? '?probe=true' : ''));
      renderCarlaStatus(s);
    } catch (err) {
      // 轮询失败时保持静默，由其他请求提示
    }
  }

  function renderRecentRuns() {
    var tbody = document.querySelector('#recentRunsTable tbody');
    if (!tbody) return;
    var runs = (state.runs || []).slice(0, 5);
    if (!runs.length) {
      tbody.innerHTML = '<tr><td colspan="6" class="empty">暂无运行记录</td></tr>';
      return;
    }
    tbody.innerHTML = runs.map(function (run) {
      var cte = run.max_cross_track_error_m;
      return [
        '<tr class="clickable" data-run-id="' + esc(run.run_id) + '">',
        '  <td><code>' + esc(run.run_id) + '</code></td>',
        '  <td>' + esc(run.scenario) + '</td>',
        '  <td><span class="badge badge-' + esc(run.backend) + '">' + esc(run.backend) + '</span></td>',
        '  <td>' + run.success_count + ' / ' + run.attack_count + '</td>',
        '  <td>' + (cte == null ? '–' : fmtNum(cte, 3) + ' m') + '</td>',
        '  <td>' + esc(fmtTime(run.started_at)) + '</td>',
        '</tr>'
      ].join('');
    }).join('');
  }

  // ---------------------------------------------------------------------
  // 场景管理
  // ---------------------------------------------------------------------
  async function loadScenarios() {
    try {
      var res = await api('/api/scenarios');
      state.scenarios = res.scenarios || [];
      var names = new Set(state.scenarios.map(function (item) { return item.name; }));
      Array.from(state.selectedScenarioNames).forEach(function (name) {
        if (!names.has(name)) state.selectedScenarioNames.delete(name);
      });
      renderScenarioGrid();
    } catch (err) {
      $('scenarioGrid').innerHTML = '<div class="empty-panel">加载场景失败：' + esc(err.message) + '</div>';
      toast(err.message, 'err');
    }
  }

  function filteredScenarios() {
    var search = state.scenarioSearch.trim().toLowerCase();
    return state.scenarios.filter(function (item) {
      if (state.scenarioFilter === 'cloud' && !item.cloud_layer_enabled) return false;
      if (state.scenarioFilter === 'service' && !item.service_layer_enabled) return false;
      if (state.scenarioFilter === 'bus' && !item.bus_enabled) return false;
      if (state.scenarioFilter === 'hardened' && !(item.cloud_layer_hardened || item.service_layer_hardened)) return false;
      if (state.scenarioFilter === 'invalid' && item.valid) return false;
      if (search) {
        var hay = [item.name, item.description, (item.attack_types || []).join(' ')].join(' ').toLowerCase();
        if (hay.indexOf(search) === -1) return false;
      }
      return true;
    });
  }

  function scenarioCardHtml(item) {
    var selected = state.selectedScenarioNames.has(item.name);
    var badges = [];
    if (item.cloud_layer_enabled) {
      badges.push('<span class="badge badge-cloud">车云层</span>');
      badges.push(item.cloud_layer_hardened
        ? '<span class="badge badge-hardened">加固模式</span>'
        : '<span class="badge badge-bad">脆弱模式</span>');
    }
    if (item.service_layer_enabled) {
      badges.push('<span class="badge badge-service">服务层</span>');
      badges.push(item.service_layer_hardened
        ? '<span class="badge badge-hardened">加固模式</span>'
        : '<span class="badge badge-bad">脆弱模式</span>');
    }
    if (item.bus_enabled) {
      badges.push('<span class="badge badge-bus">总线 · ' + esc(item.bus_kind || 'can') + '</span>');
    }
    var attackTags = (item.attack_types || []).map(function (type) {
      return '<span class="badge badge-tag">' + esc(type) + '</span>';
    });
    if (!attackTags.length) attackTags.push('<span class="badge">无攻击步骤</span>');
    var ticks = item.duration > 0 && item.dt > 0 ? Math.round(item.duration / item.dt) : '–';

    var parts = [];
    parts.push('<article class="scenario-card' + (selected ? ' selected' : '') + (item.valid ? '' : ' invalid') + '" data-name="' + esc(item.name) + '">');
    parts.push('  <div class="sc-head">');
    parts.push('    <input type="checkbox" class="sc-check" data-action="select" data-name="' + esc(item.name) + '"' + (selected ? ' checked' : '') + ' aria-label="选择场景 ' + esc(item.name) + '">');
    parts.push('    <div class="sc-title-wrap">');
    parts.push('      <h3 class="sc-title">' + esc(item.name) + '</h3>');
    parts.push('      <p class="sc-desc">' + esc(item.description || '（无描述）') + '</p>');
    parts.push('    </div>');
    parts.push('  </div>');
    parts.push('  <div class="sc-tags">' + badges.join('') + '</div>');
    parts.push('  <div class="sc-tags">' + attackTags.join('') + '</div>');
    parts.push('  <div class="sc-meta">');
    parts.push('    <span>时长 ' + esc(item.duration) + 's</span>');
    parts.push('    <span>步长 ' + esc(item.dt) + 's</span>');
    parts.push('    <span>约 ' + esc(ticks) + ' tick</span>');
    parts.push('    <span>' + esc(item.attack_count) + ' 个攻击步骤</span>');
    parts.push('  </div>');
    if (!item.valid) {
      parts.push('  <div class="sc-error">校验异常：' + esc(item.error || '未知错误') + '</div>');
    }
    parts.push('  <div class="sc-actions">');
    parts.push('    <button class="btn btn-primary btn-sm" type="button" data-action="run" data-name="' + esc(item.name) + '">运行</button>');
    parts.push('    <button class="btn btn-sm" type="button" data-action="edit" data-name="' + esc(item.name) + '">编辑 JSON</button>');
    parts.push('  </div>');
    parts.push('</article>');
    return parts.join('');
  }

  function renderScenarioGrid() {
    var grid = $('scenarioGrid');
    var items = filteredScenarios();
    var selectAll = $('selectAllScenarios');
    selectAll.checked = items.length > 0 && items.every(function (item) {
      return state.selectedScenarioNames.has(item.name);
    });
    updateBatchButton();
    if (!items.length) {
      grid.innerHTML = '<div class="empty-panel">没有匹配的场景</div>';
      return;
    }
    grid.innerHTML = items.map(scenarioCardHtml).join('');
  }

  function updateBatchButton() {
    var count = state.selectedScenarioNames.size;
    var btn = $('batchRunBtn');
    btn.textContent = '批量运行选中 (' + count + ')';
    btn.disabled = count === 0;
  }

  function selectedScenarioNamesOrdered() {
    return state.scenarios.filter(function (item) {
      return state.selectedScenarioNames.has(item.name);
    }).map(function (item) { return item.name; });
  }

  function pickScenarios(preferred) {
    if (!state.scenarios.length) return preferred.slice();
    var available = new Set(state.scenarios.map(function (item) { return item.name; }));
    return preferred.filter(function (name) { return available.has(name); });
  }

  async function ensureScenarioNames() {
    if (!state.scenarios.length) await loadScenarios();
    return state.scenarios.map(function (item) { return item.name; });
  }

  function openRunModal(scenarioName) {
    state.runModalScenario = scenarioName;
    var body = [
      '<div class="form-row"><label>场景</label><input class="input" value="' + esc(scenarioName) + '" disabled></div>',
      '<div class="form-grid-2">',
      '  <div class="form-row"><label>运行后端</label>',
      '    <select id="runBackend" class="input">',
      '      <option value="mock">mock（无服务端，快速演示）</option>',
      '      <option value="carla">carla（真实服务端）</option>',
      '    </select>',
      '  </div>',
      '  <div class="form-row"><label>运行 ID（可选）</label><input id="runRunId" class="input" placeholder="留空自动生成"></div>',
      '</div>',
      '<div class="form-grid-2" id="runCarlaFields">',
      '  <div class="form-row"><label>CARLA Host</label><input id="runHost" class="input" value="127.0.0.1"></div>',
      '  <div class="form-row"><label>CARLA Port</label><input id="runPort" class="input" type="number" value="2000" min="1" max="65535"></div>',
      '</div>',
      '<p class="hint">mock 后端不依赖 CARLA 服务端，用于快速演示流程；carla 后端会连接真实 CARLA 1.0 服务端并记录完整车辆运动数据。</p>'
    ].join('');
    var foot = [
      '<button class="btn btn-ghost" type="button" id="runCancelBtn">取消</button>',
      '<button class="btn btn-primary" type="button" id="runSubmitBtn">开始运行</button>'
    ].join('');
    openModal('运行场景 · ' + scenarioName, body, foot);
    var backendSel = $('runBackend');
    backendSel.value = state.carlaStatus && state.carlaStatus.running ? 'carla' : 'mock';
    var syncFields = function () {
      var isCarla = backendSel.value === 'carla';
      $('runCarlaFields').style.opacity = isCarla ? '1' : '0.5';
      $('runHost').disabled = !isCarla;
      $('runPort').disabled = !isCarla;
    };
    backendSel.addEventListener('change', syncFields);
    syncFields();
    $('runCancelBtn').addEventListener('click', closeModal);
    $('runSubmitBtn').addEventListener('click', submitRun);
  }

  async function submitRun() {
    var scenario = state.runModalScenario;
    if (!scenario) return;
    var backend = $('runBackend').value;
    var host = ($('runHost').value || '127.0.0.1').trim();
    var port = parseInt($('runPort').value, 10) || 2000;
    var runId = ($('runRunId').value || '').trim();
    var btn = $('runSubmitBtn');
    btn.disabled = true;
    btn.textContent = '提交中…';
    try {
      var res = await api('/api/runs', {
        method: 'POST',
        body: { scenario: scenario, backend: backend, host: host, port: port, run_id: runId }
      });
      closeModal();
      toast('已加入运行队列：' + res.job.run_id, 'ok');
      state.dockCollapsed = false;
      await loadJobs();
      scheduleDataRefresh();
    } catch (err) {
      btn.disabled = false;
      btn.textContent = '开始运行';
      toast(err.message, 'err');
    }
  }

  async function openEditScenario(name) {
    try {
      var res = await api('/api/scenarios/' + encodeURIComponent(name));
      state.editingScenario = name;
      var body = [
        '<div class="form-row"><label>场景 JSON（name 字段不可修改，保存时由后端执行完整字段校验）</label>',
        '<textarea id="scenarioEditor" class="editor-textarea" spellcheck="false"></textarea></div>',
        '<div id="editorStatus" class="editor-status"></div>'
      ].join('');
      var foot = [
        '<button class="btn btn-ghost" type="button" id="editFormatBtn">格式化</button>',
        '<button class="btn btn-ghost" type="button" id="editCheckBtn">检查语法</button>',
        '<div style="flex:1"></div>',
        '<button class="btn btn-ghost" type="button" id="editCancelBtn">取消</button>',
        '<button class="btn btn-primary" type="button" id="editSaveBtn">保存并校验</button>'
      ].join('');
      openModal('编辑场景 · ' + name, body, foot, true);
      var editor = $('scenarioEditor');
      editor.value = res.raw || JSON.stringify(res.data, null, 2);
      $('editFormatBtn').addEventListener('click', function () {
        try {
          var obj = JSON.parse(editor.value);
          editor.value = JSON.stringify(obj, null, 2);
          setEditorStatus('已格式化。', 'ok');
        } catch (err) {
          setEditorStatus('JSON 解析失败：' + err.message, 'err');
        }
      });
      $('editCheckBtn').addEventListener('click', function () {
        try {
          JSON.parse(editor.value);
          setEditorStatus('JSON 语法正确；保存时后端会按场景规范做完整校验。', 'ok');
        } catch (err) {
          setEditorStatus('JSON 解析失败：' + err.message, 'err');
        }
      });
      $('editCancelBtn').addEventListener('click', closeModal);
      $('editSaveBtn').addEventListener('click', saveScenarioEdit);
      if (res.valid === false && res.error) setEditorStatus('当前文件校验异常：' + res.error, 'err');
    } catch (err) {
      toast(err.message, 'err');
    }
  }

  function setEditorStatus(text, kind) {
    var el = $('editorStatus');
    if (!el) return;
    el.textContent = text;
    el.className = 'editor-status' + (kind ? ' ' + kind : '');
  }

  async function saveScenarioEdit() {
    var name = state.editingScenario;
    if (!name) return;
    var obj;
    try {
      obj = JSON.parse($('scenarioEditor').value);
    } catch (err) {
      setEditorStatus('JSON 解析失败：' + err.message, 'err');
      return;
    }
    var btn = $('editSaveBtn');
    btn.disabled = true;
    btn.textContent = '保存中…';
    try {
      await api('/api/scenarios/' + encodeURIComponent(name), { method: 'PUT', body: { data: obj } });
      closeModal();
      toast('场景已保存：' + name, 'ok');
      await loadScenarios();
    } catch (err) {
      btn.disabled = false;
      btn.textContent = '保存并校验';
      setEditorStatus(err.message, 'err');
    }
  }

  async function runBatch(scenarios, backend, prefix, label) {
    if (!scenarios || !scenarios.length) {
      toast('没有可运行的场景。', 'err');
      return;
    }
    if (backend === 'carla') {
      var status = state.carlaStatus;
      if (!status || !status.running) {
        toast('CARLA 服务端未运行，请先在总览页启动服务端。', 'err');
        return;
      }
    }
    try {
      var res = await api('/api/runs/batch', {
        method: 'POST',
        body: { scenarios: scenarios, backend: backend, host: '127.0.0.1', port: 2000, prefix: prefix || '' }
      });
      toast((label || '批量任务') + '：已加入 ' + res.jobs.length + ' 个任务', 'ok');
      state.dockCollapsed = false;
      await loadJobs();
      scheduleDataRefresh();
    } catch (err) {
      toast(err.message, 'err');
    }
  }

  // ---------------------------------------------------------------------
  // 任务队列 Dock
  // ---------------------------------------------------------------------
  var refreshRunsTimer = null;
  function scheduleDataRefresh() {
    clearTimeout(refreshRunsTimer);
    refreshRunsTimer = setTimeout(function () {
      if (state.tab === 'overview') loadOverview();
      else loadRuns();
    }, 600);
  }

  async function loadJobs() {
    try {
      var res = await api('/api/jobs');
      var jobs = res.jobs || [];
      var prev = state.jobStatus;
      var next = {};
      var changed = false;
      jobs.forEach(function (job) {
        next[job.job_id] = job.status;
        var before = prev[job.job_id];
        if (before && before !== job.status &&
            (job.status === 'succeeded' || job.status === 'failed' || job.status === 'canceled')) {
          changed = true;
          if (job.status === 'succeeded') toast('任务完成：' + job.run_id, 'ok');
          else if (job.status === 'failed') toast('任务失败：' + job.run_id + (job.error ? '（' + job.error + '）' : ''), 'err');
          else toast('任务已取消：' + job.run_id);
        }
      });
      state.jobs = jobs;
      state.jobStatus = next;
      renderJobDock();
      if (changed) scheduleDataRefresh();
    } catch (err) {
      // 轮询静默
    }
  }

  function jobCardHtml(job) {
    var pct = Math.max(0, Math.min(100, Math.round((job.progress || 0) * 100)));
    var labels = { queued: '排队中', running: '运行中', succeeded: '已完成', failed: '失败', canceled: '已取消' };
    var statusLabel = labels[job.status] || job.status;
    var active = job.status === 'queued' || job.status === 'running';
    var badgeClass = job.status === 'succeeded' ? 'badge-ok' : (job.status === 'failed' ? 'badge-bad' : '');
    var tail = (job.log_tail || []).join(NL);
    var parts = [];
    parts.push('<div class="job-card job-status-' + esc(job.status) + '">');
    parts.push('  <div class="job-card-top">');
    parts.push('    <span class="job-card-title">' + esc(job.run_id) + '</span>');
    parts.push('    <span class="badge ' + badgeClass + '">' + esc(statusLabel) + '</span>');
    parts.push('  </div>');
    parts.push('  <div class="job-progress"><div style="width:' + pct + '%"></div></div>');
    parts.push('  <div class="job-card-meta"><span>' + esc(job.scenario) + ' · ' + esc(job.backend) + '</span><span>' + pct + '%' +
      (job.expected_ticks ? ' · 约 ' + job.expected_ticks + ' tick' : '') + '</span></div>');
    if (tail) parts.push('  <pre class="job-log-tail">' + esc(tail) + '</pre>');
    parts.push('  <div class="job-actions">');
    parts.push('    <button class="btn btn-ghost btn-sm" type="button" data-job-action="log" data-job-id="' + esc(job.job_id) + '">完整日志</button>');
    if (active) {
      parts.push('    <button class="btn btn-danger btn-sm" type="button" data-job-action="cancel" data-job-id="' + esc(job.job_id) + '">取消任务</button>');
    }
    if (job.status === 'succeeded') {
      parts.push('    <button class="btn btn-ghost btn-sm" type="button" data-job-action="view" data-run-id="' + esc(job.run_id) + '">查看结果</button>');
    }
    parts.push('  </div>');
    parts.push('</div>');
    return parts.join('');
  }

  function renderJobDock() {
    var dock = $('jobDock');
    var jobs = state.jobs || [];
    if (!jobs.length) {
      dock.classList.add('hidden');
      return;
    }
    dock.classList.remove('hidden');
    var active = jobs.filter(function (job) { return job.status === 'queued' || job.status === 'running'; });
    $('jobDockCount').textContent = active.length
      ? '活动 ' + active.length + ' · 共 ' + jobs.length
      : '共 ' + jobs.length + '（无活动任务）';
    $('jobDockBody').classList.toggle('hidden', state.dockCollapsed);
    $('jobDockToggle').textContent = state.dockCollapsed ? '展开' : '收起';
    $('jobDockBody').innerHTML = jobs.slice(0, 4).map(jobCardHtml).join('');
  }

  async function openJobLog(jobId) {
    try {
      var res = await api('/api/jobs/' + encodeURIComponent(jobId));
      var job = res.job;
      var logs = (job.logs || []).join(NL);
      var body = '<div class="muted">场景 ' + esc(job.scenario) + ' · 后端 ' + esc(job.backend) + ' · 状态 ' + esc(job.status) + '</div>' +
        '<pre class="log-block">' + esc(logs || '（暂无日志）') + '</pre>';
      openModal('任务日志 · ' + job.run_id, body, '<button class="btn btn-ghost" type="button" id="logCloseBtn">关闭</button>', true);
      $('logCloseBtn').addEventListener('click', closeModal);
    } catch (err) {
      toast(err.message, 'err');
    }
  }

  async function cancelJob(jobId) {
    try {
      var res = await api('/api/jobs/' + encodeURIComponent(jobId) + '/cancel', { method: 'POST' });
      toast(res.ok ? '已请求取消任务' : (res.message || '任务已结束'), res.ok ? 'ok' : '');
      await loadJobs();
    } catch (err) {
      toast(err.message, 'err');
    }
  }

  // ---------------------------------------------------------------------
  // 运行记录
  // ---------------------------------------------------------------------
  async function loadRuns() {
    try {
      var res = await api('/api/runs');
      state.runs = res.runs || [];
      renderRunList();
      renderRecentRuns();
    } catch (err) {
      toast(err.message, 'err');
    }
  }

  function renderRunList() {
    var list = $('runList');
    var q = state.runSearch.trim().toLowerCase();
    var runs = (state.runs || []).filter(function (run) {
      if (!q) return true;
      return [run.run_id, run.scenario, run.backend, run.started_at].join(' ').toLowerCase().indexOf(q) !== -1;
    });
    if (!runs.length) {
      list.innerHTML = '<div class="empty-panel">' + (state.runs.length ? '没有匹配的运行记录' : '暂无运行记录，可在“场景管理”页发起运行') + '</div>';
      return;
    }
    list.innerHTML = runs.map(function (run) {
      var active = run.run_id === state.selectedRunId ? ' active' : '';
      return [
        '<div class="run-item' + active + '" data-run-id="' + esc(run.run_id) + '">',
        '  <div class="run-item-id">' + esc(run.run_id) + '</div>',
        '  <div class="run-item-sub">',
        '    <span class="badge badge-' + esc(run.backend) + '">' + esc(run.backend) + '</span>',
        '    <span>' + esc(run.scenario) + '</span>',
        '    <span>攻击 ' + run.success_count + '/' + run.attack_count + '</span>',
        '    <span>' + esc(fmtTime(run.started_at)) + '</span>',
        '  </div>',
        '</div>'
      ].join('');
    }).join('');
  }

  async function selectRun(runId) {
    state.selectedRunId = runId;
    renderRunList();
    $('runDetailEmpty').classList.remove('hidden');
    $('runDetailEmpty').textContent = '加载运行详情中…';
    $('runDetail').classList.add('hidden');
    try {
      var data = await api('/api/runs/' + encodeURIComponent(runId));
      if (state.selectedRunId !== runId) return;
      state.selectedRunDetail = data;
      renderRunDetail(data);
    } catch (err) {
      if (state.selectedRunId === runId) {
        $('runDetailEmpty').textContent = '加载失败：' + err.message;
      }
      toast(err.message, 'err');
    }
  }

  async function viewRun(runId) {
    await switchTab('runs');
    await selectRun(runId);
  }

  function detailCard(label, value, tone, small) {
    return '<div class="detail-card"><div class="label">' + esc(label) + '</div><div class="value ' +
      esc(tone || '') + (small ? ' small' : '') + '">' + esc(value) + '</div></div>';
  }

  function renderRunDetail(data) {
    var summary = data.summary || {};
    var metrics = summary.metrics || {};
    var attacks = summary.attacks || [];
    var samples = data.samples || [];
    $('runDetailEmpty').classList.add('hidden');
    $('runDetail').classList.remove('hidden');
    $('rdTitle').textContent = data.run_id;
    var ticks = (summary.simulation || {}).ticks;
    $('rdSubtitle').textContent = (summary.scenario || '–') + ' · ' + (summary.started_at || '–') +
      ' · ' + (ticks == null ? '–' : ticks) + ' tick';
    var backend = summary.backend || '';
    var badge = $('rdBackendBadge');
    badge.textContent = backend || '–';
    badge.className = 'badge badge-' + backend;

    var successCount = attacks.filter(function (a) { return a && a.success; }).length;
    var cards = [];
    cards.push(detailCard('攻击成功', successCount + ' / ' + attacks.length, successCount > 0 ? 'bad' : 'ok'));
    cards.push(detailCard('最大横向偏差', metrics.max_cross_track_error_m == null ? '–' : fmtNum(metrics.max_cross_track_error_m, 3) + ' m', metrics.off_road ? 'bad' : 'ok'));
    cards.push(detailCard('偏离道路', metrics.off_road ? '是' : '否', metrics.off_road ? 'bad' : 'ok'));
    cards.push(detailCard('碰撞', metrics.collision ? '是' : '否', metrics.collision ? 'bad' : 'ok'));
    if (metrics.override_ticks != null) {
      cards.push(detailCard('控制覆盖 tick', String(metrics.override_ticks), metrics.override_ticks > 0 ? 'warn' : ''));
    }
    if (metrics.service_requests != null && (metrics.service_requests > 0 || metrics.service_accepted > 0 || metrics.service_rejected > 0)) {
      cards.push(detailCard('服务请求 接受 / 拒绝', metrics.service_accepted + ' / ' + metrics.service_rejected, metrics.service_accepted > 0 ? 'bad' : 'ok'));
    }
    if (summary.cloud) {
      cards.push(detailCard('TLS 降级次数', String(metrics.tls_downgraded || 0), (metrics.tls_downgraded || 0) > 0 ? 'bad' : 'ok'));
      cards.push(detailCard('重放被接受', String(metrics.replay_accepted || 0), (metrics.replay_accepted || 0) > 0 ? 'bad' : 'ok'));
      cards.push(detailCard('OTA 固件被接受', String(metrics.ota_firmware_accepted || 0), (metrics.ota_firmware_accepted || 0) > 0 ? 'bad' : 'ok'));
      var cloud = summary.cloud;
      var firmwareChanged = cloud.active_firmware && cloud.initial_firmware_version && cloud.active_firmware !== cloud.initial_firmware_version;
      cards.push(detailCard('活动固件版本', cloud.active_firmware || '–', firmwareChanged ? 'bad' : 'ok', true));
    }
    $('rdCards').innerHTML = cards.join('');

    var tbody = document.querySelector('#rdAttacksTable tbody');
    if (!attacks.length) {
      tbody.innerHTML = '<tr><td colspan="3" class="empty">该运行没有攻击步骤</td></tr>';
    } else {
      tbody.innerHTML = attacks.map(function (a) {
        var ok = !!a.success;
        return '<tr><td><span class="badge badge-tag">' + esc(a.type || '–') + '</span></td>' +
          '<td><span class="badge ' + (ok ? 'badge-bad' : 'badge-ok') + '">' + (ok ? '成功' : '未成功') + '</span></td>' +
          '<td>' + esc(a.reason || '–') + '</td></tr>';
      }).join('');
    }

    if (summary.cloud) {
      $('rdCloudPanel').classList.remove('hidden');
      $('rdCloudJson').textContent = JSON.stringify(summary.cloud, null, 2);
    } else {
      $('rdCloudPanel').classList.add('hidden');
      $('rdCloudJson').textContent = '';
    }

    state.chartData = { summary: summary, samples: samples };
    drawCharts();
    if (samples.length) {
      var t0 = Number(samples[0].t || 0);
      var t1 = Number(samples[samples.length - 1].t || 0);
      $('chartHint').textContent = '样本点数 ' + samples.length + '，时间范围 ' + t0.toFixed(2) + 's – ' + t1.toFixed(2) + 's；红色阴影为攻击活跃区间。';
    } else {
      $('chartHint').textContent = '该运行没有 samples.jsonl 样本数据。';
    }
  }

  // ---------------------------------------------------------------------
  // Canvas 图表
  // ---------------------------------------------------------------------
  function attackRanges(samples, summary) {
    var ranges = [];
    var startT = null;
    var lastT = null;
    for (var i = 0; i < samples.length; i++) {
      var s = samples[i];
      var active = Array.isArray(s.attack_active) && s.attack_active.length > 0;
      var t = Number(s.t) || 0;
      if (active) {
        if (startT === null) startT = t;
        lastT = t;
      } else if (startT !== null) {
        ranges.push([startT, lastT]);
        startT = null;
      }
    }
    if (startT !== null) ranges.push([startT, lastT]);
    if (ranges.length) return ranges;
    (summary.attacks || []).forEach(function (a) {
      if (a && a.start != null && a.duration != null) {
        ranges.push([Number(a.start), Number(a.start) + Number(a.duration)]);
      }
    });
    return ranges;
  }

  function formatAxis(v) {
    if (!isFinite(v)) return '–';
    var abs = Math.abs(v);
    if (abs >= 100) return v.toFixed(0);
    if (abs >= 10) return v.toFixed(1);
    return v.toFixed(2);
  }

  function clearCanvasMessage(canvas, text) {
    var ctx = canvas.getContext('2d');
    var w = canvas.clientWidth || 600;
    var h = canvas.clientHeight || 180;
    var dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = '#8ea2c4';
    ctx.font = '12px Segoe UI, sans-serif';
    ctx.fillText(text || '暂无样本数据', 14, 24);
  }

  function drawCharts() {
    if (!state.chartData) return;
    var samples = state.chartData.samples || [];
    var summary = state.chartData.summary || {};
    var speedCanvas = $('speedChart');
    var cteCanvas = $('cteChart');
    if (!samples.length) {
      clearCanvasMessage(speedCanvas);
      clearCanvasMessage(cteCanvas);
      return;
    }
    var ranges = attackRanges(samples, summary);
    drawLineChart(speedCanvas, samples, 'speed', { color: '#4da3ff', label: '速度 (m/s)', ranges: ranges });
    var threshold = (summary.metrics || {}).cross_track_threshold || 1.75;
    drawLineChart(cteCanvas, samples, 'cross_track_error', { color: '#ffc857', label: '横向偏差 (m)', ranges: ranges, threshold: threshold });
  }

  function drawLineChart(canvas, samples, key, opts) {
    var ctx = canvas.getContext('2d');
    var w = canvas.clientWidth || 600;
    var h = canvas.clientHeight || 180;
    var dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    var points = [];
    for (var i = 0; i < samples.length; i++) {
      var t = Number(samples[i].t);
      var v = Number(samples[i][key]);
      if (isFinite(t) && isFinite(v)) points.push([t, v]);
    }
    if (!points.length) {
      clearCanvasMessage(canvas, '暂无数据');
      return;
    }

    var padL = 52, padR = 16, padT = 28, padB = 28;
    var plotW = Math.max(10, w - padL - padR);
    var plotH = Math.max(10, h - padT - padB);
    var xMin = points[0][0];
    var xMax = points[points.length - 1][0];
    if (xMax <= xMin) xMax = xMin + 1;
    var yMin = Infinity, yMax = -Infinity;
    points.forEach(function (p) {
      if (p[1] < yMin) yMin = p[1];
      if (p[1] > yMax) yMax = p[1];
    });
    if (opts.threshold != null) {
      if (opts.threshold > yMax) yMax = opts.threshold;
      if (opts.threshold < yMin) yMin = opts.threshold;
    }
    if (yMax === yMin) { yMax += 1; yMin -= 1; }
    var yPad = (yMax - yMin) * 0.12;
    yMax += yPad;
    yMin -= yPad;
    if (key === 'cross_track_error') yMin = Math.max(0, yMin);

    var mapX = function (x) { return padL + (x - xMin) / (xMax - xMin) * plotW; };
    var mapY = function (y) { return padT + (1 - (y - yMin) / (yMax - yMin)) * plotH; };

    (opts.ranges || []).forEach(function (r) {
      var x1 = mapX(Math.max(xMin, r[0]));
      var x2 = mapX(Math.min(xMax, r[1]));
      ctx.fillStyle = 'rgba(255, 107, 107, 0.16)';
      ctx.fillRect(x1, padT, Math.max(2, x2 - x1), plotH);
    });

    ctx.strokeStyle = 'rgba(142, 162, 196, 0.18)';
    ctx.lineWidth = 1;
    ctx.fillStyle = '#8ea2c4';
    ctx.font = '11px Segoe UI, sans-serif';
    var yTicks = 4;
    for (var yi = 0; yi <= yTicks; yi++) {
      var yVal = yMin + (yMax - yMin) * (yi / yTicks);
      var yPos = mapY(yVal);
      ctx.beginPath();
      ctx.moveTo(padL, yPos);
      ctx.lineTo(w - padR, yPos);
      ctx.stroke();
      ctx.textAlign = 'right';
      ctx.textBaseline = 'middle';
      ctx.fillText(formatAxis(yVal), padL - 6, yPos);
    }
    var xTicks = 4;
    for (var xi = 0; xi <= xTicks; xi++) {
      var xVal = xMin + (xMax - xMin) * (xi / xTicks);
      var xPos = mapX(xVal);
      ctx.strokeStyle = 'rgba(142, 162, 196, 0.12)';
      ctx.beginPath();
      ctx.moveTo(xPos, padT);
      ctx.lineTo(xPos, padT + plotH);
      ctx.stroke();
      ctx.textAlign = 'center';
      ctx.textBaseline = 'top';
      ctx.fillText(xVal.toFixed(1) + 's', xPos, padT + plotH + 7);
    }

    if (opts.threshold != null) {
      var ty = mapY(opts.threshold);
      ctx.save();
      ctx.strokeStyle = 'rgba(255, 107, 107, 0.85)';
      ctx.setLineDash([5, 4]);
      ctx.beginPath();
      ctx.moveTo(padL, ty);
      ctx.lineTo(w - padR, ty);
      ctx.stroke();
      ctx.restore();
      ctx.fillStyle = '#ff9d9d';
      ctx.textAlign = 'right';
      ctx.textBaseline = 'bottom';
      ctx.fillText('阈值 ' + opts.threshold + ' m', w - padR, ty - 3);
    }

    ctx.save();
    ctx.beginPath();
    ctx.rect(padL, padT, plotW, plotH);
    ctx.clip();
    ctx.strokeStyle = opts.color;
    ctx.lineWidth = 2;
    ctx.lineJoin = 'round';
    ctx.beginPath();
    points.forEach(function (p, idx) {
      var px = mapX(p[0]);
      var py = mapY(p[1]);
      if (idx === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    });
    ctx.stroke();
    ctx.restore();

    ctx.fillStyle = opts.color;
    ctx.font = 'bold 12px Segoe UI, sans-serif';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'top';
    ctx.fillText(opts.label, padL, 4);
    var peak = points[0][1];
    points.forEach(function (p) { if (p[1] > peak) peak = p[1]; });
    ctx.fillStyle = '#8ea2c4';
    ctx.font = '11px Segoe UI, sans-serif';
    ctx.textAlign = 'right';
    ctx.fillText('峰值 ' + formatAxis(peak), w - padR, 6);
  }

  // ---------------------------------------------------------------------
  // 事件绑定
  // ---------------------------------------------------------------------
  function bindEvents() {
    document.querySelectorAll('.tab').forEach(function (btn) {
      btn.addEventListener('click', function () { switchTab(btn.dataset.tab); });
    });
    document.querySelectorAll('[data-goto]').forEach(function (btn) {
      btn.addEventListener('click', function () { switchTab(btn.dataset.goto); });
    });

    $('refreshAllBtn').addEventListener('click', async function () {
      var btn = this;
      btn.disabled = true;
      btn.textContent = '刷新中…';
      try {
        await Promise.all([loadOverview(), loadScenarios(), loadJobs(), refreshCarlaStatus(false)]);
        if (state.tab === 'runs') await loadRuns();
        toast('数据已刷新', 'ok');
      } finally {
        btn.disabled = false;
        btn.textContent = '刷新';
      }
    });

    // CARLA 控制
    $('carlaStartBtn').addEventListener('click', async function () {
      var btn = this;
      btn.disabled = true;
      btn.textContent = '启动中…';
      try {
        var res = await api('/api/carla/start', { method: 'POST' });
        toast(res.message || '已发起启动', 'ok');
        await refreshCarlaStatus(false);
      } catch (err) {
        toast(err.message, 'err');
        btn.disabled = false;
        btn.textContent = '启动服务端';
      }
    });
    $('carlaStopBtn').addEventListener('click', async function () {
      if (!window.confirm('确定停止 CARLA 服务端？正在运行的 carla 任务将中断。')) return;
      var btn = this;
      btn.disabled = true;
      try {
        var res = await api('/api/carla/stop', { method: 'POST' });
        toast(res.running ? '服务端仍在停止中，请稍后刷新' : 'CARLA 服务端已停止', res.running ? 'err' : 'ok');
      } catch (err) {
        toast(err.message, 'err');
      }
      await refreshCarlaStatus(false);
    });
    $('carlaProbeBtn').addEventListener('click', async function () {
      var btn = this;
      btn.disabled = true;
      btn.textContent = '探测中…';
      await refreshCarlaStatus(true);
      btn.disabled = false;
      btn.textContent = '重新探测';
      if (state.carlaStatus && state.carlaStatus.running) toast('CARLA 服务端探测完成', 'ok');
      else toast('CARLA 服务端当前未运行');
    });

    // 快速演示
    $('demoAllMock').addEventListener('click', async function () {
      var names = await ensureScenarioNames();
      await runBatch(names, 'mock', 'demo', '全部 Mock 演示');
    });
    $('demoCloudCarla').addEventListener('click', async function () {
      if (!state.scenarios.length) await loadScenarios();
      var names = pickScenarios(['tls_downgrade', 'app_replay', 'ota_firmware_replace']);
      await runBatch(names, 'carla', 'carla', '车云三场景');
    });
    $('demoLegacyCarla').addEventListener('click', async function () {
      if (!state.scenarios.length) await loadScenarios();
      var names = pickScenarios(['baseline', 'can_override', 'can_dos', 'gnss_spoof', 'scenario_ghost_vehicle', 'someip_uds_vulnerable', 'someip_uds_hardened']);
      await runBatch(names, 'carla', 'carla', '原 7 场景');
    });

    // 最近运行点击
    $('recentRunsTable').addEventListener('click', function (ev) {
      var row = ev.target.closest('tr[data-run-id]');
      if (row) viewRun(row.dataset.runId);
    });

    // 场景管理
    $('scenarioSearch').addEventListener('input', function () {
      state.scenarioSearch = this.value || '';
      renderScenarioGrid();
    });
    $('scenarioFilter').addEventListener('change', function () {
      state.scenarioFilter = this.value;
      renderScenarioGrid();
    });
    $('selectAllScenarios').addEventListener('change', function () {
      var checked = this.checked;
      filteredScenarios().forEach(function (item) {
        if (checked) state.selectedScenarioNames.add(item.name);
        else state.selectedScenarioNames.delete(item.name);
      });
      renderScenarioGrid();
    });
    $('batchRunBtn').addEventListener('click', async function () {
      var names = selectedScenarioNamesOrdered();
      var backend = $('batchBackend').value;
      await runBatch(names, backend, backend === 'carla' ? 'carla' : 'demo', '批量运行');
    });
    $('scenarioGrid').addEventListener('click', function (ev) {
      var btn = ev.target.closest('button[data-action]');
      if (!btn) return;
      var name = btn.dataset.name;
      if (btn.dataset.action === 'run') openRunModal(name);
      else if (btn.dataset.action === 'edit') openEditScenario(name);
    });
    $('scenarioGrid').addEventListener('change', function (ev) {
      var box = ev.target.closest('input[data-action="select"]');
      if (!box) return;
      var name = box.dataset.name;
      if (box.checked) state.selectedScenarioNames.add(name);
      else state.selectedScenarioNames.delete(name);
      var card = box.closest('.scenario-card');
      if (card) card.classList.toggle('selected', box.checked);
      updateBatchButton();
    });

    // 运行记录
    $('reloadRunsBtn').addEventListener('click', async function () {
      await loadRuns();
      toast('运行记录已刷新', 'ok');
    });
    $('runSearch').addEventListener('input', function () {
      state.runSearch = this.value || '';
      renderRunList();
    });
    $('runList').addEventListener('click', function (ev) {
      var item = ev.target.closest('.run-item[data-run-id]');
      if (item) selectRun(item.dataset.runId);
    });

    // 任务 Dock
    $('jobDockToggle').addEventListener('click', function () {
      state.dockCollapsed = !state.dockCollapsed;
      renderJobDock();
    });
    $('jobDockBody').addEventListener('click', function (ev) {
      var btn = ev.target.closest('button[data-job-action]');
      if (!btn) return;
      var action = btn.dataset.jobAction;
      if (action === 'log') openJobLog(btn.dataset.jobId);
      else if (action === 'cancel') cancelJob(btn.dataset.jobId);
      else if (action === 'view') viewRun(btn.dataset.runId);
    });

    // 数据报告
    $('reloadReportBtn').addEventListener('click', function () {
      $('reportFrame').src = '/data-report/?t=' + Date.now();
    });

    // 弹窗
    $('modalCloseBtn').addEventListener('click', closeModal);
    $('modalMask').addEventListener('click', function (ev) {
      if (ev.target === $('modalMask')) closeModal();
    });
    document.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape' && !$('modalMask').classList.contains('hidden')) closeModal();
    });

    // 窗口尺寸变化重绘图表
    var resizeTimer = null;
    window.addEventListener('resize', function () {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(function () {
        if (state.selectedRunDetail) drawCharts();
      }, 150);
    });
  }

  async function init() {
    bindEvents();
    await Promise.all([loadOverview(), loadScenarios(), loadJobs(), refreshCarlaStatus(false)]);
    setInterval(loadJobs, 1500);
    setInterval(function () { refreshCarlaStatus(false); }, 8000);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
