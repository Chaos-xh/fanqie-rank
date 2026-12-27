/* 番茄小说在读榜 · 前端逻辑（纯静态，无依赖） */
(function () {
  'use strict';

  var state = {
    meta: null,
    categories: [],
    books: [],
    site: 'fanqie',
    lastFanqieTab: 'total',
    channel: 'all',
    type: 'all',
    category: 'all',
    q: '',
    tab: 'total',
    gainMode: 'delta',
    gainPeriod: 'day',
    doneSort: 'read',
    wordBucket: 'all',
    catPeriod: 'week',
    tagPeriod: 'week',
    shown: 100,
    catSel: null,
    history: null,
    events: null,
    tagSort: 'read',
    tagChan: 'all',
    tagSel: null,
    tagDetailSort: 'read',
    tagDetailShown: 60,
    tagsData: null,
    wordsData: null,
    drillData: null,
    drill: null,
    wordsChannel: 'all',
    wordsSub: 'title',
    wordsPeriod: 'week',
    wordsShowAbs: false,
    drillOpenAll: false,
    multiData: null,
    multiChannel: 'qidian',
    multiBoard: 'sanjiang',
    multiQm: { channel: 'boy', board: 'hot', period: 'date' },
    multiHot: 'douyin'
  };

  var TABS = {
    total: { title: '总在读榜', desc: '全站在读人数排行，收录官方榜单全部作品（含新书榜中在读不足 1000 的作品）' },
    gain: { title: '涨幅榜', desc: '按相邻两期快照的在读增量排序，支持日 / 周 / 月对比，涨红跌绿' },
    new: { title: '新书在读榜', desc: '官方新书榜：30 万字以下、已签约、已开始推荐、未断更、完结未超 90 天' },
    read: { title: '阅读榜', desc: '官方阅读榜：30 万字以上、已签约、已开始推荐' },
    done: { title: '完结榜', desc: '官方榜单中已完结的作品（完结后仍可在榜 90 天），按在读或日增排序' },
    wordlen: { title: '字数段榜', desc: '按当前字数分段查看在读排行：8 万以下为刚过验证期的新书，8-20 万、20-50 万、50-100 万、100 万以上逐段对照' },
    cats: { title: '题材分类榜', desc: '' },
    tags: { title: '标签大盘', desc: '' },
    wordhot: { title: '文本分析', desc: '' },
    multi: { title: '渠道榜', desc: '' },
    events: { title: '变更动态', desc: '' }
  };

  var SITE_NAMES = { fanqie: '番茄小说', qidian: '起点中文网', qimao: '七猫中文网', hot: '热搜榜' };

  /* 渠道榜：各渠道覆盖情况（红果/快手/美团暂无稳定可用的公开榜单接口） */
  var MULTI_COVERAGE = [
    { name: '番茄小说', ok: true, note: '总在读 / 涨幅 / 新书 / 阅读 / 完结 / 字数段 / 题材 / 标签 / 热词' },
    { name: '起点中文网', ok: true, note: '月票 / 畅销 / 阅读 / 推荐 / 新书 / 更新 / 签约 / 书友 / 新人 / 三江推荐' },
    { name: '七猫中文网', ok: true, note: '男 / 女 × 大热 / 新书 / 完结 / 收藏 / 更新 × 日 / 月' },
    { name: '抖音', ok: true, note: '热搜榜' },
    { name: '百度', ok: true, note: '实时热搜榜' },
    { name: '今日头条', ok: true, note: '热榜' },
    { name: '红果短剧', ok: false, note: '暂无公开榜单接口（你截图里的红果短剧榜来自第三方转载站，当前不可访问）' },
    { name: '快手', ok: false, note: '暂无公开热榜 / 榜单接口' },
    { name: '美团', ok: false, note: '暂无公开榜单' }
  ];

  var WORD_BUCKETS = [
    { key: 'all', label: '全部字数' },
    { key: 'lt8', label: '8万以下' },
    { key: '8-20', label: '8-20万' },
    { key: '20-50', label: '20-50万' },
    { key: '50-100', label: '50-100万' },
    { key: 'gt100', label: '100万以上' }
  ];

  var EVENT_LABELS = {
    first_seen: { label: '首次上榜', cls: 'ev-new' },
    title_change: { label: '书名变更', cls: 'ev-title' },
    abstract_change: { label: '简介变更', cls: 'ev-abs' },
    word_200k: { label: '字数跨 20 万', cls: 'ev-word' },
    word_1m: { label: '字数跨 100 万', cls: 'ev-word' },
    completed: { label: '新书完结', cls: 'ev-done' }
  };

  function $(id) { return document.getElementById(id); }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function fmtWan(n) {
    if (n == null || isNaN(n)) return '—';
    var a = Math.abs(n);
    if (a >= 1e8) return (n / 1e8).toFixed(2) + '亿';
    if (a >= 1e4) return (n / 1e4).toFixed(1) + '万';
    return Math.round(n).toLocaleString('zh-CN');
  }

  function fmtInt(n) {
    if (n == null || isNaN(n)) return '—';
    return Math.round(n).toLocaleString('zh-CN');
  }

  function fmtWords(n) {
    if (n == null || isNaN(n)) return '—';
    if (n >= 1e4) return (n / 1e4).toFixed(1) + '万';
    return Math.round(n).toLocaleString('zh-CN');
  }

  function fmtDelta(n) {
    if (n == null) return '—';
    var sign = n > 0 ? '+' : '';
    return sign + fmtWan(n);
  }

  function fmtPct(n) {
    if (n == null) return '—';
    var sign = n > 0 ? '+' : '';
    return sign + n.toFixed(2) + '%';
  }

  function deltaClass(n) {
    if (n == null || n === 0) return 'flat';
    return n > 0 ? 'up' : 'down';
  }

  /* 涨跌强弱分级：1 小幅 / 2 明显 / 3 突出（带底色高亮），正=涨(红) 负=跌(绿) */
  function levelClass(level) {
    if (!level) return 'flat';
    return level > 0 ? ('up up-' + level) : ('down down-' + (-level));
  }

  function absLevel(absDelta) {
    if (absDelta >= 20000) return 3;
    if (absDelta >= 5000) return 2;
    if (absDelta >= 1000) return 1;
    return 0;
  }

  /* ---------- 周期（日 / 周 / 月）辅助 ---------- */
  function periodBase(period) {
    var m = state.meta || {};
    if (period === 'week') return { base: m.weekBase, days: m.weekDays || 0 };
    if (period === 'month') return { base: m.monthBase, days: m.monthDays || 0 };
    return { base: m.prevDate, days: m.spanDays || 0 };
  }

  function periodName(period) {
    var p = periodBase(period);
    if (period === 'day') return '日';
    if (!p.base) return period === 'week' ? '周' : '月';
    var d = p.days || 0;
    if (period === 'week') return d === 7 ? '周' : '近' + d + '天';
    return d === 30 ? '月' : '近' + d + '天';
  }

  function periodLabel(period) { return periodName(period) + '增'; }
  function pctLabel(period) { return periodName(period) + '增幅'; }

  function periodCompareLabel(period) {
    var p = periodBase(period);
    if (period === 'day') return '较上期';
    if (!p.base) return period === 'week' ? '较上周' : '较上月';
    var d = p.days || 0;
    if (period === 'week') return d === 7 ? '较上周' : '近' + d + '天';
    return d === 30 ? '较上月' : '近' + d + '天';
  }

  function periodSubtitle(period) {
    var p = periodBase(period);
    if (!p.base) {
      return '需要至少两期快照才能计算' + (period === 'week' ? '周' : period === 'month' ? '月' : '日') + '变动；当前只有 1 期。';
    }
    if (period === 'day') return '对比 ' + p.base + '（' + (p.days || 1) + ' 天）';
    var full = period === 'week' ? 7 : 30;
    var d = p.days || 0;
    return '对比 ' + p.base + '（' + d + ' 天' + (d < full ? '，历史不足 ' + full + ' 天，按已有最早一期计算' : '') + '）';
  }

  function periodBookVals(b, period) {
    if (period === 'week') return { delta: b.delta7, pct: b.delta7Pct, base: b.read7 };
    if (period === 'month') return { delta: b.delta30, pct: b.delta30Pct, base: b.read30 };
    return { delta: b.delta, pct: b.deltaPct, base: b.prevRead };
  }

  function deltaLevelVals(pv) {
    if (pv.delta == null || pv.delta === 0) return 0;
    var s = absLevel(Math.abs(pv.delta));
    if (pv.base != null && pv.base >= 10000 && pv.pct != null) {
      var p = Math.abs(pv.pct);
      var ps = p >= 5 ? 3 : p >= 2 ? 2 : p >= 0.5 ? 1 : 0;
      if (ps > s) s = ps;
    }
    return pv.delta > 0 ? s : -s;
  }

  function pctLevelVals(pv) {
    if (pv.delta == null || pv.delta === 0) return 0;
    var s = 0;
    if (pv.pct != null) {
      var p = Math.abs(pv.pct);
      s = p >= 5 ? 3 : p >= 2 ? 2 : p >= 0.5 ? 1 : 0;
    }
    return pv.delta > 0 ? s : -s;
  }

  function deltaLevel(b) { return deltaLevelVals(periodBookVals(b, 'day')); }
  function pctLevel(b) { return pctLevelVals(periodBookVals(b, 'day')); }

  function rankLevel(rc) {
    if (rc == null || rc === 0) return 0;
    var a = Math.abs(rc);
    var s = a >= 30 ? 3 : a >= 10 ? 2 : a >= 3 ? 1 : 0;
    return rc > 0 ? s : -s;
  }

  function relLevel(delta, base) {
    if (delta == null || delta === 0) return 0;
    var s = absLevel(Math.abs(delta));
    if (base) {
      var p = Math.abs(delta / base * 100);
      var ps = p >= 0.6 ? 3 : p >= 0.3 ? 2 : p >= 0.1 ? 1 : 0;
      if (ps > s) s = ps;
    }
    return delta > 0 ? s : -s;
  }

  function rankChangeHTML(b) {
    if (b.isNew) return '<span class="badge-new">新上榜</span>';
    if (b.rankChange == null) return '<span class="flat">—</span>';
    if (b.rankChange === 0) return '<span class="flat">—</span>';
    var lvl = rankLevel(b.rankChange);
    var txt = b.rankChange > 0 ? '↑' + b.rankChange : '↓' + Math.abs(b.rankChange);
    return '<span class="rk ' + levelClass(lvl) + '">' + txt + '</span>';
  }

  function statusText(b) { return b.creationStatus === 1 ? '连载中' : '已完结'; }

  function inBucket(wn, key) {
    if (key === 'all') return true;
    if (wn == null) return false;
    if (key === 'lt8') return wn < 80000;
    if (key === '8-20') return wn >= 80000 && wn < 200000;
    if (key === '20-50') return wn >= 200000 && wn < 500000;
    if (key === '50-100') return wn >= 500000 && wn < 1000000;
    if (key === 'gt100') return wn >= 1000000;
    return true;
  }

  function loadJSON(url) {
    return fetch(url, { cache: 'no-store' }).then(function (r) {
      if (!r.ok) throw new Error('加载失败 ' + url + ' ' + r.status);
      return r.json();
    });
  }

  /* ---------- 初始化 ---------- */
  function boot() {
    var h = (location.hash || '').replace('#', '');
    if (h === 'qidian' || h === 'qimao' || h === 'hot') {
      state.site = h;
      state.tab = 'multi';
      state.multiChannel = h;
    } else if (h === 'multi') {
      state.site = 'qidian';
      state.tab = 'multi';
      state.multiChannel = 'qidian';
    } else if (h === 'fanqie') {
      state.site = 'fanqie';
      state.tab = 'total';
    } else if (h && TABS[h]) {
      state.tab = h;
    }
    bindEvents();
    Promise.all([loadJSON('data/meta.json'), loadJSON('data/books-male.json'), loadJSON('data/books-female.json')])
      .then(function (res) {
        state.meta = res[0].meta;
        state.categories = res[0].categories || [];
        state.books = res[1].concat(res[2]);
        renderHeader();
        renderStats();
        renderCategorySelect();
        render();
      })
      .catch(function (err) {
        $('statDate').textContent = '加载失败';
        $('notice').innerHTML = '<b>数据加载失败：</b>' + esc(err.message) + '。请通过本地服务器或在线链接访问，不要直接双击打开 HTML 文件。';
      });
  }

  function renderHeader() {
    var m = state.meta;
    $('statDate').textContent = '统计截止 ' + m.statDate + ' 24:00';
    $('fetchedAt').textContent = '采集于 ' + m.fetchedAt;
    if ($('legend')) {
      $('legend').hidden = !m.hasDelta;
      if (m.hasDelta) {
        $('legend').innerHTML =
          '<span class="lg-t">颜色图例</span>' +
          '<span class="lg-item"><span class="up up-1">+小幅</span> <span class="up up-2">+明显</span> <span class="up up-3">+大涨</span></span>' +
          '<span class="lg-sep">·</span>' +
          '<span class="lg-item"><span class="flat">持平</span> <span class="down down-1">-小幅</span> <span class="down down-2">-明显</span> <span class="down down-3">-大跌</span></span>' +
          '<span class="lg-note">越红涨得越多、越绿跌得越多；带底色 = 突出异动（日增 ≥ 2 万或上期在读 ≥ 1 万时增幅 ≥ 5%；排名 ±30 以上）</span>';
      }
    }
    if (!m.hasDelta) {
      $('notice').innerHTML =
        '<b>基准日已建立：' + esc(m.statDate) + '（官方榜单统计截止 24:00）。</b>' +
        '日增、日增幅、排名变化、书名/简介变更、字数里程碑事件将从下一期数据开始显示。系统每天 16:00 后自动采集一次，明天即可看到完整涨幅榜。';
    } else {
      $('notice').innerHTML =
        '<b>统计日 ' + esc(m.statDate) + '</b>，对比基准日 ' + esc(m.prevDate) +
        (m.spanDays > 1 ? '（间隔 ' + m.spanDays + ' 天）' : '') +
        '。日增 = 本期在读 − 上期在读；排名变化按各自分类榜名次计算；本期记录变更事件 ' + fmtInt(m.eventsCount || 0) + ' 条。';
    }
  }

  function renderStats() {
    var m = state.meta;
    var cards = [
      { k: '收录作品', v: fmtInt(m.totalBooks), s: '官方榜单收录的全部作品' },
      { k: '男频作品', v: fmtInt(m.maleCount), s: '男频阅读榜 + 新书榜' },
      { k: '女频作品', v: fmtInt(m.femaleCount), s: '女频阅读榜 + 新书榜' },
      { k: '题材分类', v: fmtInt(m.categoryCount), s: '男频 19 · 女频 18' },
      { k: '新书 / 阅读榜', v: fmtInt(m.newCount) + ' / ' + fmtInt(m.readCount), s: '30 万字以下 / 以上' },
      { k: '全站在读合计', v: fmtWan(m.totalRead), s: '所有收录作品在读之和' }
    ];
    $('stats').innerHTML = cards.map(function (c) {
      return '<div class="stat"><div class="k">' + esc(c.k) + '</div><div class="v">' + esc(c.v) +
        '</div><div class="s">' + esc(c.s) + '</div></div>';
    }).join('');
  }

  function renderCategorySelect() {
    var sel = $('categorySel');
    var html = '<option value="all">全部题材</option>';
    ['male', 'female'].forEach(function (ch) {
      html += '<optgroup label="' + (ch === 'male' ? '男频' : '女频') + '">';
      state.categories.filter(function (c) { return c.channel === ch; })
        .sort(function (a, b) { return b.readTotal - a.readTotal; })
        .forEach(function (c) {
          html += '<option value="' + ch + '|' + esc(c.categoryId) + '">' + esc(c.categoryName) + '（' + c.count + '）</option>';
        });
      html += '</optgroup>';
    });
    sel.innerHTML = html;
    sel.value = state.category;
  }

  /* ---------- 过滤与排序 ---------- */
  function currentTabType() {
    if (state.tab === 'new') return 'new';
    if (state.tab === 'read') return 'read';
    return state.type;
  }

  function getBooks() {
    var q = state.q.trim().toLowerCase();
    var type = currentTabType();
    var cat = state.category;
    // 从「文本分析」下钻点「在总榜查看」时，state.drillOpenAll 标记这次搜索来自倒排索引：
    // 直接复用 drill.ids 里命中的作品，而不是按关键词模糊匹配（简介热词、热梗可能漏掉只出现在书名里的作品）
    var inDrill = state.tab === 'total' && state.drillOpenAll && state.drill && state.drill.ids && state.drill.key &&
      state.drill.key.toLowerCase() === q && q;
    var out = state.books.filter(function (b) {
      if (state.channel !== 'all' && b.channel !== state.channel) return false;
      if (type !== 'all' && b.rankType !== type) return false;
      if (cat !== 'all' && (b.channel + '|' + b.categoryId) !== cat) return false;
      if (q && inDrill) {
        if (!state.drill.ids[b.id]) return false;
      } else if (q && b.title.toLowerCase().indexOf(q) < 0 && b.author.toLowerCase().indexOf(q) < 0 &&
          !(b.abstract && b.abstract.toLowerCase().indexOf(q) >= 0) &&
          !(b.tags && b.tags.join(' ').toLowerCase().indexOf(q) >= 0)) return false;
      if (state.tab === 'done' && b.creationStatus !== 0) return false;
      if (state.tab === 'wordlen' && !inBucket(b.wordNumber, state.wordBucket)) return false;
      return true;
    });
    if (state.tab === 'gain') {
      var gp = state.gainPeriod;
      out = out.filter(function (b) { return periodBookVals(b, gp).delta != null; });
      if (state.gainMode === 'pct') {
        out = out.filter(function (b) {
          var pv = periodBookVals(b, gp);
          return pv.base != null && pv.base >= 10000 && pv.pct != null;
        });
        out.sort(function (a, b) {
          var va = periodBookVals(a, gp), vb = periodBookVals(b, gp);
          return vb.pct - va.pct || vb.delta - va.delta;
        });
      } else {
        out.sort(function (a, b) {
          var va = periodBookVals(a, gp), vb = periodBookVals(b, gp);
          return vb.delta - va.delta || b.readCount - a.readCount;
        });
      }
    } else if (state.tab === 'done') {
      if (state.doneSort === 'delta') {
        out.sort(function (a, b) { return (b.delta || -Infinity) - (a.delta || -Infinity) || b.readCount - a.readCount; });
      } else {
        out.sort(function (a, b) { return b.readCount - a.readCount; });
      }
    } else {
      out.sort(function (a, b) { return b.readCount - a.readCount; });
    }
    return out;
  }

  /* ---------- 渲染 ---------- */
  function render() {
    var site = state.site;
    var isMulti = site !== 'fanqie';
    var tab = isMulti ? 'multi' : state.tab;
    var isList = !isMulti && tab !== 'cats' && tab !== 'events' && tab !== 'tags' && tab !== 'wordhot';

    Array.prototype.forEach.call($('topNav').children, function (btn) {
      btn.classList.toggle('active', btn.dataset.site === site);
    });
    $('tabs').hidden = isMulti;
    $('stats').hidden = isMulti;
    $('notice').hidden = isMulti;
    $('panelList').hidden = !isList;
    $('panelCats').hidden = isMulti || tab !== 'cats';
    $('panelEvents').hidden = isMulti || tab !== 'events';
    $('panelTags').hidden = isMulti || tab !== 'tags';
    $('panelWords').hidden = isMulti || tab !== 'wordhot';
    if (isMulti || tab !== 'wordhot') $('wordDrill').hidden = true;
    $('panelMulti').hidden = !isMulti;
    Array.prototype.forEach.call($('tabs').children, function (btn) {
      btn.classList.toggle('active', btn.dataset.tab === state.tab);
    });
    var segBtns = $('typeSeg').children;
    $('typeSeg').style.display = isList ? '' : 'none';
    $('channelSeg').style.display = (isList || (!isMulti && tab === 'tags')) ? '' : 'none';
    Array.prototype.forEach.call($('channelSeg').children, function (btn) {
      btn.classList.toggle('active', btn.dataset.channel === state.channel);
    });
    $('categorySel').style.display = isList ? '' : 'none';
    $('searchInput').placeholder = isMulti ? '搜榜单作品 / 热搜标题' : '搜书名 / 作者 / 简介 / 标签';
    Array.prototype.forEach.call(segBtns, function (btn) {
      var forced = tab === 'new' ? 'new' : tab === 'read' ? 'read' : null;
      btn.disabled = !!forced;
      btn.classList.toggle('active', forced ? btn.dataset.type === forced : btn.dataset.type === state.type);
    });

    if (isMulti) {
      state.multiChannel = site;
      renderMulti();
      return;
    }
    if (tab === 'cats') { renderCats(); return; }
    if (tab === 'events') { renderEvents(); return; }
    if (tab === 'tags') { renderTags(); return; }
    if (tab === 'wordhot') { renderWords(); return; }

    var period = tab === 'gain' ? state.gainPeriod : 'day';
    if ($('thDelta')) $('thDelta').textContent = periodLabel(period);
    if ($('thPct')) $('thPct').textContent = pctLabel(period);

    var title = TABS[tab].title;
    var suffix = [];
    if (state.channel !== 'all') suffix.push(state.channel === 'male' ? '男频' : '女频');
    if (state.category !== 'all') {
      var c = state.categories.filter(function (x) { return (x.channel + '|' + x.categoryId) === state.category; })[0];
      if (c) suffix.push(c.categoryName);
    }
    if (state.tab === 'total' && state.type !== 'all') suffix.push(state.type === 'new' ? '新书榜' : '阅读榜');
    if (state.tab === 'wordlen' && state.wordBucket !== 'all') {
      var wb = WORD_BUCKETS.filter(function (x) { return x.key === state.wordBucket; })[0];
      if (wb) suffix.push(wb.label);
    }
    $('listTitle').textContent = title + (suffix.length ? ' · ' + suffix.join(' · ') : '');
    $('listDesc').textContent = TABS[tab].desc +
      (tab === 'gain' ? ' 当前按' + periodLabel(period) + '排序；' + periodSubtitle(state.gainPeriod) + '。' : '') +
      (tab === 'gain' && state.gainMode === 'pct' ? '（仅统计对比基准在读 ≥ 1 万的作品，避免小基数失真）' : '');

    var tools = '';
    if (tab === 'gain') {
      tools = '<div class="seg" id="gainPeriodSeg">' +
        [['day', '日'], ['week', '周'], ['month', '月']].map(function (x) {
          return '<button data-period="' + x[0] + '" class="' + (state.gainPeriod === x[0] ? 'active' : '') + '">' + x[1] + '</button>';
        }).join('') + '</div>' +
        '<div class="seg" id="gainSeg">' +
        '<button data-mode="delta" class="' + (state.gainMode === 'delta' ? 'active' : '') + '">按增量</button>' +
        '<button data-mode="pct" class="' + (state.gainMode === 'pct' ? 'active' : '') + '">按增幅</button></div>';
    } else if (tab === 'done') {
      tools = '<div class="seg" id="doneSeg">' +
        '<button data-sort="read" class="' + (state.doneSort === 'read' ? 'active' : '') + '">按在读</button>' +
        '<button data-sort="delta" class="' + (state.doneSort === 'delta' ? 'active' : '') + '">按日增</button></div>';
    } else if (tab === 'wordlen') {
      tools = '<div class="seg" id="wordSeg">' + WORD_BUCKETS.map(function (w) {
        return '<button data-bucket="' + w.key + '" class="' + (state.wordBucket === w.key ? 'active' : '') + '">' + w.label + '</button>';
      }).join('') + '</div>';
    }
    $('listTools').innerHTML = tools;
    if (tab === 'gain') {
      Array.prototype.forEach.call($('gainPeriodSeg').children, function (btn) {
        btn.addEventListener('click', function () {
          state.gainPeriod = btn.dataset.period;
          state.shown = 100;
          render();
        });
      });
      Array.prototype.forEach.call($('gainSeg').children, function (btn) {
        btn.addEventListener('click', function () {
          state.gainMode = btn.dataset.mode;
          state.shown = 100;
          render();
        });
      });
    } else if (tab === 'done') {
      Array.prototype.forEach.call($('doneSeg').children, function (btn) {
        btn.addEventListener('click', function () {
          state.doneSort = btn.dataset.sort;
          state.shown = 100;
          render();
        });
      });
    } else if (tab === 'wordlen') {
      Array.prototype.forEach.call($('wordSeg').children, function (btn) {
        btn.addEventListener('click', function () {
          state.wordBucket = btn.dataset.bucket;
          state.shown = 100;
          render();
        });
      });
    }

    var list = getBooks();
    var emptyEl = $('emptyState');
    var wrap = document.querySelector('#panelList .table-wrap');
    if (tab === 'gain' && state.gainPeriod !== 'day' && !periodBase(state.gainPeriod).base) {
      wrap.hidden = true;
      $('loadMoreWrap').hidden = true;
      emptyEl.hidden = false;
      emptyEl.innerHTML =
        '<h3>' + periodLabel(state.gainPeriod) + '榜需要更多历史快照</h3>' +
        '<p>目前只有 <b>' + esc(state.meta.statDate) + '</b> 一期数据，周 / 月变动需要至少两期快照。</p>' +
        '<p>站点每天自动采集一次；等积累到第二期后，这里会自动出现周 / 月涨幅榜。</p>';
      return;
    }
    if (!state.meta.hasDelta && tab === 'gain' && state.gainPeriod === 'day') {
      wrap.hidden = true;
      $('loadMoreWrap').hidden = true;
      emptyEl.hidden = false;
      emptyEl.innerHTML =
        '<h3>涨幅榜将在下一期数据后生成</h3>' +
        '<p>已把 <b>' + esc(state.meta.statDate) + ' 24:00</b> 的官方榜单存为基准数据。</p>' +
        '<p>明天 16:00 后再采集一次，就能算出每本书的在读日增、日增幅和排名变化。</p>' +
        '<p>口径：涨幅 = 本期在读 − 上期在读。</p>';
      return;
    }
    wrap.hidden = false;
    emptyEl.hidden = list.length > 0;
    if (!list.length) {
      emptyEl.innerHTML = '<h3>没有符合条件的作品</h3><p>试试放宽筛选条件或清空搜索关键词。</p>';
    }
    var slice = list.slice(0, state.shown);
    $('rankBody').innerHTML = slice.map(function (b, i) { return rowHTML(b, i + 1, period); }).join('');
    $('loadMoreWrap').hidden = list.length <= state.shown;
    $('loadMore').textContent = '加载更多（已显示 ' + slice.length + ' / ' + list.length + '）';
  }

  function wordCell(b) {
    var tip = '当前字数 ' + fmtInt(b.wordNumber) + ' 字';
    if (b.peakRead != null) {
      tip += '；跟踪期峰值 ' + fmtInt(b.peakRead) + ' 在读（' + (b.peakDate || '—') + '，峰值时 ' + fmtWords(b.peakWord) + ' 字）';
    }
    if (b.completedDate) tip += '；完结日期 ' + b.completedDate;
    return '<td class="c-num c-word" title="' + esc(tip) + '"><span class="num-sub-inline">' + fmtWords(b.wordNumber) + '</span></td>';
  }

  function peakCell(b) {
    if (b.peakRead == null) return '<td class="c-num c-peak"><span class="flat">—</span></td>';
    var tip = '跟踪期峰值 ' + fmtInt(b.peakRead) + ' 在读（' + (b.peakDate || '—') + '，峰值时 ' + fmtWords(b.peakWord) + ' 字）；从建库之日起记录，不是历史真实巅峰';
    return '<td class="c-num c-peak" title="' + esc(tip) + '"><span class="peak-num">' + fmtWan(b.peakRead) + '</span><span class="num-sub">' + fmtInt(b.peakRead) + '</span></td>';
  }

  function rowHTML(b, rank, period) {
    var noCls = rank <= 3 ? ' top' + rank : '';
    var pv = periodBookVals(b, period || 'day');
    var dcls = levelClass(deltaLevelVals(pv));
    var pcls = levelClass(pctLevelVals(pv));
    var change = rankChangeHTML(b);

    return '<tr data-id="' + esc(b.id) + '">' +
      '<td class="c-rank"><span class="rank-no' + noCls + '">' + rank + '</span></td>' +
      '<td><div class="book-cell">' +
        '<img class="cover" loading="lazy" referrerpolicy="no-referrer" src="' + esc(b.cover) + '" alt="">' +
        '<div class="book-text">' +
          '<a class="book-title" href="https://fanqienovel.com/page/' + esc(b.id) + '" target="_blank" rel="noopener">' + esc(b.title) + '</a>' +
          '<div class="book-author">' + esc(b.author) + '</div>' +
        '</div></div></td>' +
      '<td class="c-cat"><span class="chip ' + (b.channel === 'male' ? 'chip-male' : 'chip-female') + '">' + (b.channel === 'male' ? '男频' : '女频') + '</span>' +
        '<span class="chip chip-cat">' + esc(b.categoryName) + '</span>' +
        '<span class="chip ' + (b.rankType === 'new' ? 'chip-new' : 'chip-read') + '">' + (b.rankType === 'new' ? '新书' : '阅读') + '</span></td>' +
      '<td class="c-status"><span class="status' + (b.creationStatus === 1 ? '' : ' done') + '">' + statusText(b) + '</span></td>' +
      wordCell(b) +
      '<td class="c-num"><span class="num">' + fmtWan(b.readCount) + '</span><span class="num-sub">' + fmtInt(b.readCount) + '</span></td>' +
      peakCell(b) +
      '<td class="c-num"><span class="mv ' + dcls + '">' + fmtDelta(pv.delta) + '</span></td>' +
      '<td class="c-num"><span class="mv ' + pcls + '">' + fmtPct(pv.pct) + '</span></td>' +
      '<td class="c-change">' + change + '</td>' +
      '</tr>';
  }

  /* ---------- 周期变动榜（题材 / 标签共用） ---------- */
  function catPeriodVals(c, period) {
    if (period === 'week') return { delta: c.delta7, pct: c.delta7Pct };
    if (period === 'month') return { delta: c.delta30, pct: c.delta30Pct };
    var base = c.readTotal - (c.deltaTotal || 0);
    return { delta: c.deltaTotal, pct: (c.deltaTotal != null && base > 0) ? c.deltaTotal / base * 100 : null };
  }

  function tagPeriodVals(t, period) {
    if (period === 'week') return { delta: t.delta7, pct: t.delta7Pct };
    if (period === 'month') return { delta: t.delta30, pct: t.delta30Pct };
    var base = t.readTotal - (t.deltaTotal || 0);
    return { delta: t.deltaTotal, pct: (t.deltaTotal != null && base > 0) ? t.deltaTotal / base * 100 : null };
  }

  function buildMovers(cfg) {
    var period = cfg.period;
    var rows = cfg.list.map(function (x) {
      var v = cfg.vals(x, period);
      return { x: x, delta: v.delta, pct: v.pct };
    }).filter(function (r) { return r.delta != null; });
    var gain = rows.slice().sort(function (a, b) { return b.delta - a.delta; }).slice(0, 5);
    var drop = rows.filter(function (r) { return r.delta < 0; })
      .sort(function (a, b) { return a.delta - b.delta; }).slice(0, 5);

    function col(title, arr, emptyTxt) {
      return '<div class="mover-col"><h5>' + title + '</h5>' + (arr.length ? arr.map(function (r, i) {
        return '<div class="mover-row" data-' + cfg.attr + '="' + esc(cfg.key(r.x)) + '">' +
          '<span class="mover-rank">' + (i + 1) + '</span>' +
          '<span class="mover-name" title="' + esc(cfg.name(r.x)) + '">' + esc(cfg.name(r.x)) + '</span>' +
          '<span class="mv ' + levelClass(relLevel(r.delta, cfg.read(r.x))) + '">' + fmtDelta(r.delta) + '</span>' +
          '<span class="mover-pct ' + deltaClass(r.delta) + '">' + fmtPct(r.pct) + '</span>' +
          '</div>';
      }).join('') : '<div class="mover-empty">' + emptyTxt + '</div>') + '</div>';
    }

    var seg = '<div class="seg" id="' + cfg.segId + '">' + [['day', '日'], ['week', '周'], ['month', '月']].map(function (x) {
      return '<button data-period="' + x[0] + '" class="' + (period === x[0] ? 'active' : '') + '">' + x[1] + '</button>';
    }).join('') + '</div>';
    return '<div class="movers-head"><div><div class="movers-title">' + esc(cfg.title) + '</div>' +
      '<div class="movers-sub">' + esc(periodSubtitle(period)) + '</div></div>' + seg + '</div>' +
      '<div class="movers-cols">' + col('上涨最多', gain, '暂无数据') + col('下跌最多', drop, '没有下跌的' + cfg.unit) + '</div>';
  }

  /* ---------- 题材分类榜 ---------- */
  function renderCats() {
    var cats = state.categories.filter(function (c) {
      return state.channel === 'all' || c.channel === state.channel;
    });
    var period = state.catPeriod;
    $('catMovers').innerHTML = buildMovers({
      title: '题材' + periodName(period) + '变动榜',
      period: period, segId: 'catPeriodSeg', attr: 'key', unit: '题材',
      list: cats,
      vals: catPeriodVals,
      key: function (c) { return c.channel + '|' + c.categoryId; },
      name: function (c) { return (c.channel === 'male' ? '男·' : '女·') + c.categoryName; },
      read: function (c) { return c.readTotal; }
    });
    $('catGrid').innerHTML = cats.map(function (c) {
      var key = c.channel + '|' + c.categoryId;
      var cv = catPeriodVals(c, period);
      var deltaTxt = cv.delta != null
        ? '<span class="mv ' + levelClass(relLevel(cv.delta, c.readTotal)) + '">' + fmtDelta(cv.delta) + '</span>' +
          (cv.pct != null ? ' <span class="mover-pct ' + deltaClass(cv.delta) + '">' + fmtPct(cv.pct) + '</span>' : '')
        : '—';
      var tagChips = (c.topTags || []).slice(0, 4).map(function (t) {
        return '<span class="mini-tag">' + esc(t.name) + '</span>';
      }).join('');
      var newTxt = (c.listedNow ? (' · 新上榜 ' + c.listedNow + ' 本') : '');
      return '<button class="cat-card' + (state.catSel === key ? ' active' : '') + '" data-key="' + esc(key) + '">' +
        '<div class="cat-card-top"><h4>' + esc(c.categoryName) + '</h4>' +
          '<span class="chip ' + (c.channel === 'male' ? 'chip-male' : 'chip-female') + '">' + (c.channel === 'male' ? '男频' : '女频') + '</span></div>' +
        '<div class="cat-total">' + fmtWan(c.readTotal) + '<small>总在读</small></div>' +
        '<div class="cat-meta">' + c.count + ' 本（新书 ' + c.newCount + '）· 均 ' + fmtWan(Math.round(c.readTotal / c.count)) + '<br>' + periodCompareLabel(period) + ' ' + deltaTxt + newTxt + '</div>' +
        sparkline(c.history, c.channel === 'male' ? '#1e5fa8' : '#a83a63') +
        (tagChips ? '<div class="cat-tags">' + tagChips + '</div>' : '') +
        '<div class="cat-top">榜首：' + esc(c.topBook ? c.topBook.title : '—') + '</div>' +
        '</button>';
    }).join('');

    var detail = $('catDetail');
    if (!state.catSel) { detail.hidden = true; return; }
    var parts = state.catSel.split('|');
    var ch = parts[0], cid = parts[1];
    var cat = state.categories.filter(function (c) { return c.channel === ch && c.categoryId === cid; })[0];
    if (!cat) { detail.hidden = true; return; }
    var list = state.books.filter(function (b) { return b.channel === ch && b.categoryId === cid; })
      .sort(function (a, b) { return a.rankPos - b.rankPos; });
    $('catDetailTitle').textContent = (ch === 'male' ? '男频' : '女频') + ' · ' + cat.categoryName + ' · 分类排行（' + list.length + ' 本）';
    $('catBody').innerHTML = list.map(function (b, i) {
      var dcls = levelClass(deltaLevel(b));
      var change = rankChangeHTML(b);
      return '<tr data-id="' + esc(b.id) + '">' +
        '<td class="c-rank"><span class="rank-no' + (i < 3 ? ' top' + (i + 1) : '') + '">' + (i + 1) + '</span></td>' +
        '<td><div class="book-cell"><img class="cover" loading="lazy" referrerpolicy="no-referrer" src="' + esc(b.cover) + '" alt="">' +
          '<div class="book-text"><a class="book-title" href="https://fanqienovel.com/page/' + esc(b.id) + '" target="_blank" rel="noopener">' + esc(b.title) + '</a>' +
          '<div class="book-author">' + esc(b.author) + ' · ' + (b.rankType === 'new' ? '新书榜' : '阅读榜') + '</div></div></div></td>' +
        '<td class="c-status"><span class="status' + (b.creationStatus === 1 ? '' : ' done') + '">' + statusText(b) + '</span></td>' +
        wordCell(b) +
        '<td class="c-num"><span class="num">' + fmtWan(b.readCount) + '</span><span class="num-sub">' + fmtInt(b.readCount) + '</span></td>' +
        peakCell(b) +
        '<td class="c-num"><span class="mv ' + dcls + '">' + fmtDelta(b.delta) + '</span></td>' +
        '<td class="c-change">' + change + '</td></tr>';
    }).join('');
    detail.hidden = false;
  }

  /* ---------- 变更动态 ---------- */
  function loadEvents() {
    if (state.events) return Promise.resolve(state.events);
    return loadJSON('data/events.json').then(function (ev) { state.events = ev || []; return state.events; });
  }

  function renderEvents() {
    var box = $('evList');
    box.innerHTML = '<div class="empty"><p>加载中…</p></div>';
    loadEvents().then(function (evs) {
      var list = evs.filter(function (e) {
        if (state.channel !== 'all' && e.channel !== state.channel) return false;
        return true;
      });
      if (!list.length) {
        box.innerHTML = '<div class="empty"><h3>暂无变更记录</h3>' +
          '<p>' + (state.meta.hasDelta
            ? '本期没有检测到书名/简介变更、字数里程碑或新完结作品。'
            : '已把 ' + esc(state.meta.statDate) + ' 存为基准日。从下一期采集开始，这里会自动记录书名变更、简介变更、字数跨 20 万 / 100 万、新书完结、首次上榜。') +
          '</p></div>';
        return;
      }
      var byDate = {};
      var order = [];
      list.forEach(function (e) {
        if (!byDate[e.date]) { byDate[e.date] = []; order.push(e.date); }
        byDate[e.date].push(e);
      });
      box.innerHTML = order.map(function (d) {
        return '<div class="ev-day"><h3 class="ev-date">' + esc(d) + ' <small>' + byDate[d].length + ' 条</small></h3>' +
          byDate[d].map(function (e) {
            var meta = EVENT_LABELS[e.type] || { label: e.type, cls: '' };
            var body = '';
            if (e.type === 'title_change') {
              body = '<div class="ev-old">' + esc(e.oldValue) + '</div><div class="ev-arrow">→</div><div class="ev-new-val">' + esc(e.newValue) + '</div>';
            } else if (e.type === 'abstract_change') {
              body = '<div class="ev-old">' + esc(e.oldValue) + '</div><div class="ev-arrow">→</div><div class="ev-new-val">' + esc(e.newValue) + '</div>';
            } else if (e.type === 'word_200k' || e.type === 'word_1m') {
              body = '<div class="ev-plain">' + fmtWords(Number(e.oldValue)) + ' → <b>' + fmtWords(Number(e.newValue)) + '</b></div>';
            } else if (e.type === 'completed') {
              body = '<div class="ev-plain">状态变为 <b>已完结</b></div>';
            } else {
              body = '<div class="ev-plain">进入官方榜单</div>';
            }
            return '<div class="ev-item" data-id="' + esc(e.bookId) + '">' +
              '<div class="ev-top"><span class="ev-tag ' + meta.cls + '">' + esc(meta.label) + '</span>' +
              '<span class="ev-book">' + esc(e.title) + '</span>' +
              '<span class="ev-cat">' + (e.channel === 'male' ? '男频' : e.channel === 'female' ? '女频' : '') + (e.categoryName ? ' · ' + esc(e.categoryName) : '') + '</span></div>' +
              '<div class="ev-body">' + body + '</div></div>';
          }).join('') + '</div>';
      }).join('');
    }).catch(function () {
      box.innerHTML = '<div class="empty"><p>变更数据加载失败</p></div>';
    });
  }

  /* ---------- 迷你趋势图 ---------- */
  function sparkline(history, color) {
    if (!history || history.length < 2) return '';
    var W = 150, H = 30, pad = 3;
    var vals = history.map(function (p) { return p[1]; });
    var min = Math.min.apply(null, vals), max = Math.max.apply(null, vals);
    if (max === min) max = min + 1;
    var n = vals.length;
    var pts = vals.map(function (v, i) {
      var x = pad + (W - pad * 2) * (n === 1 ? 0.5 : i / (n - 1));
      var y = pad + (H - pad * 2) * (1 - (v - min) / (max - min));
      return x.toFixed(1) + ' ' + y.toFixed(1);
    });
    var line = 'M' + pts.join(' L');
    var area = line + ' L' + (W - pad) + ' ' + (H - pad) + ' L' + pad + ' ' + (H - pad) + ' Z';
    return '<svg class="spark" viewBox="0 0 ' + W + ' ' + H + '" width="100%" height="' + H + '" preserveAspectRatio="none">' +
      '<path d="' + area + '" fill="' + color + '" fill-opacity=".10"/>' +
      '<path d="' + line + '" fill="none" stroke="' + color + '" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/>' +
      '</svg>';
  }

  /* ---------- 标签大盘 ---------- */
  function loadTags() {
    if (state.tagsData) return Promise.resolve(state.tagsData);
    return loadJSON('data/tags.json').then(function (d) { state.tagsData = d; return d; });
  }

  function renderTags() {
    var tools = '<div class="seg" id="tagChanSeg">' +
      [['all', '全部'], ['male', '仅男频'], ['female', '仅女频'], ['both', '男女通用']].map(function (x) {
        return '<button data-tchan="' + x[0] + '" class="' + ((state.tagChan || 'all') === x[0] ? 'active' : '') + '">' + x[1] + '</button>';
      }).join('') + '</div>' +
      '<div class="seg" id="tagSortSeg">' +
      [['read', '按在读'], ['delta', '按日增'], ['wdelta', '按周增'], ['mdelta', '按月增'], ['count', '按本数'], ['avg', '按均读']].map(function (x) {
        return '<button data-sort="' + x[0] + '" class="' + (state.tagSort === x[0] ? 'active' : '') + '">' + x[1] + '</button>';
      }).join('') + '</div>';
    $('tagTools').innerHTML = tools;
    Array.prototype.forEach.call($('tagSortSeg').children, function (btn) {
      btn.addEventListener('click', function () {
        state.tagSort = btn.dataset.sort;
        renderTags();
      });
    });
    Array.prototype.forEach.call($('tagChanSeg').children, function (btn) {
      btn.addEventListener('click', function () {
        state.tagChan = btn.dataset.tchan;
        state.tagSel = null;
        renderTags();
      });
    });
    var box = $('tagGrid');
    box.innerHTML = '<div class="empty" style="grid-column:1/-1"><p>加载中…</p></div>';
    loadTags().then(function (d) {
      var allList = (d[state.channel] || []).slice();
      var list = allList.slice();
      var tp = state.tagPeriod;
      var chName = state.channel === 'all' ? '全部频道' : (state.channel === 'male' ? '男频' : '女频');
      // 标签的男女频归属：maleCount / femaleCount 来自 build.py（按每本书的频道统计）。
      // 男频 / 女频视图里的条目是“该频道内的计数”（femaleCount 恒为 0），要判断「男女通用」得用全部频道的数据。
      var allChTags = {};
      (d.all || []).forEach(function (t) { allChTags[t.name] = t; });
      function tagChan(t) {
        var full = allChTags[t.name] || t;
        var m = full.maleCount, f = full.femaleCount;
        if (m == null && f == null) return 'all';
        if ((m || 0) > 0 && (f || 0) > 0) return 'both';
        return (m || 0) > 0 ? 'male' : 'female';
      }
      var TAG_CHAN_TXT = { male: '男频', female: '女频', both: '男女', all: '' };
      $('tagMovers').innerHTML = buildMovers({
        title: (state.channel === 'all' ? '' : chName + ' · ') + '标签' + periodName(tp) + '变动榜',
        period: tp, segId: 'tagPeriodSeg', attr: 'tag', unit: '标签',
        list: allList,
        vals: tagPeriodVals,
        key: function (t) { return t.name; },
        name: function (t) { return t.name; },
        read: function (t) { return t.readTotal; }
      });
      var flt = d.filter || { minCount: 5, minRead: 3000000, hidden: {} };
      var hiddenN = (flt.hidden && flt.hidden[state.channel]) || 0;
      var filterTxt = hiddenN > 0
        ? '已省略 <b>' + hiddenN + '</b> 个冷门标签（本数 &lt; ' + flt.minCount + ' 或 在读合计 &lt; ' + fmtWan(flt.minRead) + '）。'
        : '';
      var covObj = (d.coverage && d.coverage[state.channel]) || { tagged: d.taggedBooks, total: d.totalBooks, share: 0, tags: allList.length };
      var cov = covObj.tagged, tot = covObj.total;
      var coverTxt = cov < tot
        ? '<b>' + chName + ' · 标签采集进行中：</b>已采集 ' + fmtInt(cov) + ' / ' + fmtInt(tot) + ' 本（' + covObj.share + '%，优先覆盖在读最高的作品），当前列出 ' + allList.length + ' 个标签；剩余作品会陆续补齐，当前标签合计只反映已采集部分，仅供看结构。'
        : '<b>' + chName + ' · 已覆盖全部 ' + fmtInt(tot) + ' 本作品</b>：共 ' + allList.length + ' 个标签；标签合计 = 所有带该标签作品的在读之和（一本书可以同时带多个标签，所以各标签合计会大于全站在读）。';
      $('tagCoverage').innerHTML = coverTxt + ' ' + filterTxt;
      var q = state.q.trim().toLowerCase();
      if (q) list = list.filter(function (t) { return t.name.toLowerCase().indexOf(q) >= 0; });
      // 男女频筛选：仅男频 = 男频作品带的标签；仅女频 = 女频作品带的标签；男女通用 = 两个频道都有人用
      var tchan = state.tagChan || 'all';
      if (tchan !== 'all') list = list.filter(function (t) { return tagChan(t) === tchan; });
      if (state.tagSort === 'delta') {
        list.sort(function (a, b) { return (b.deltaTotal || -Infinity) - (a.deltaTotal || -Infinity) || b.readTotal - a.readTotal; });
      } else if (state.tagSort === 'wdelta') {
        list.sort(function (a, b) { return (b.delta7 || -Infinity) - (a.delta7 || -Infinity) || b.readTotal - a.readTotal; });
      } else if (state.tagSort === 'mdelta') {
        list.sort(function (a, b) { return (b.delta30 || -Infinity) - (a.delta30 || -Infinity) || b.readTotal - a.readTotal; });
      } else if (state.tagSort === 'count') {
        list.sort(function (a, b) { return b.count - a.count || b.readTotal - a.readTotal; });
      } else if (state.tagSort === 'avg') {
        list.sort(function (a, b) { return b.avgRead - a.avgRead || b.readTotal - a.readTotal; });
      } else {
        list.sort(function (a, b) { return b.readTotal - a.readTotal; });
      }
      if (!list.length) {
        box.innerHTML = '<div class="empty" style="grid-column:1/-1"><h3>没有匹配的标签</h3><p>换个关键词试试，或清空搜索框 / 切换上面的频道筛选。</p></div>';
        $('tagDetail').hidden = true;
        return;
      }
      box.innerHTML = list.map(function (t) {
        var tv = tagPeriodVals(t, tp);
        var cntD = tp === 'week' ? t.delta7Count : tp === 'month' ? t.delta30Count : null;
        var deltaTxt = tv.delta == null ? '—' : '<span class="mv ' + levelClass(relLevel(tv.delta, t.readTotal)) + '">' + fmtDelta(tv.delta) + '</span>' +
          (tv.pct != null ? ' <span class="mover-pct ' + deltaClass(tv.delta) + '">' + fmtPct(tv.pct) + '</span>' : '') +
          (cntD != null && cntD !== 0 ? ' <span class="mover-pct ' + deltaClass(cntD) + '">本数' + fmtDelta(cntD) + '</span>' : '');
        var tc = tagChan(t);
        var tcBadge = tc === 'male' ? '<span class="tchan tchan-male" title="只出现在男频作品">男频</span>'
          : tc === 'female' ? '<span class="tchan tchan-female" title="只出现在女频作品">女频</span>'
          : tc === 'both' ? '<span class="tchan tchan-both" title="男频、女频作品都有使用">男女</span>' : '';
        var tcNote = (tc === 'both' && t.maleCount != null) ? ' · 男' + t.maleCount + ' / 女' + t.femaleCount : '';
        return '<button class="tag-card' + (state.tagSel === t.name ? ' active' : '') + '" data-tag="' + esc(t.name) + '" title="' + esc(t.desc || '') + '">' +
          '<div class="tag-card-top"><h4>' + esc(t.name) + ' ' + tcBadge + '</h4><span class="tag-cnt">' + t.count + ' 本</span></div>' +
          '<div class="tag-total">' + fmtWan(t.readTotal) + '<small>在读合计</small></div>' +
          '<div class="tag-meta">均 ' + fmtWan(t.avgRead) + ' · ' + periodCompareLabel(tp) + ' ' + deltaTxt + (t.newCount ? ' · 新上榜 ' + t.newCount : '') + tcNote + '</div>' +
          '<div class="tag-top">代表：' + esc(t.topBooks && t.topBooks[0] ? t.topBooks[0].title : '—') + '</div>' +
          '</button>';
      }).join('');
      renderTagDetail(d);
    }).catch(function () {
      box.innerHTML = '<div class="empty" style="grid-column:1/-1"><p>标签数据加载失败</p></div>';
    });
  }

  var DRILL_SORTS = [
    ['read', '按在读'], ['delta', '按日增'], ['delta7', '按周增'], ['delta30', '按月增'],
    ['word', '按字数'], ['peak', '按峰值'], ['weight', '按标签权重']
  ];

  function sortToolsHTML(containerId, active, withWeight) {
    var items = withWeight ? DRILL_SORTS : DRILL_SORTS.filter(function (x) { return x[0] !== 'weight'; });
    return '<div class="seg" id="' + containerId + '">' + items.map(function (x) {
      return '<button data-sort="' + x[0] + '" class="' + (active === x[0] ? 'active' : '') + '">' + x[1] + '</button>';
    }).join('') + '</div>';
  }

  function sortBookList(list, sortKey, tagName) {
    var key = sortKey || 'read';
    return list.slice().sort(function (a, b) {
      var va, vb;
      if (key === 'weight' && tagName) {
        va = weightOf(a, tagName); vb = weightOf(b, tagName);
      } else if (key === 'delta7') {
        va = a.delta7 == null ? -Infinity : a.delta7; vb = b.delta7 == null ? -Infinity : b.delta7;
      } else if (key === 'delta30') {
        va = a.delta30 == null ? -Infinity : a.delta30; vb = b.delta30 == null ? -Infinity : b.delta30;
      } else if (key === 'delta') {
        va = a.delta == null ? -Infinity : a.delta; vb = b.delta == null ? -Infinity : b.delta;
      } else if (key === 'word') {
        va = a.wordNumber || 0; vb = b.wordNumber || 0;
      } else if (key === 'peak') {
        va = a.peakRead || 0; vb = b.peakRead || 0;
      } else {
        va = a.readCount || 0; vb = b.readCount || 0;
      }
      return vb - va || (b.readCount || 0) - (a.readCount || 0);
    });
  }

  function weightOf(b, tagName) {
    if (!b.tags) return 0;
    var i = b.tags.indexOf(tagName);
    if (i < 0) return 0;
    // 主标签（第 1 个）权重最高，越靠前权重越大；结合在读做轻微加权
    return (b.tags.length - i) * 1e9 + (b.readCount || 0);
  }

  function bookDetailRows(list, start, withAbs) {
    return list.map(function (b, i) {
      var dcls = levelClass(deltaLevel(b));
      var change = rankChangeHTML(b);
      return '<tr data-id="' + esc(b.id) + '">' +
        '<td class="c-rank"><span class="rank-no' + (start + i < 3 ? ' top' + (start + i + 1) : '') + '">' + (start + i + 1) + '</span></td>' +
        '<td><div class="book-cell"><img class="cover" loading="lazy" referrerpolicy="no-referrer" src="' + esc(b.cover) + '" alt="">' +
          '<div class="book-text"><a class="book-title" href="https://fanqienovel.com/page/' + esc(b.id) + '" target="_blank" rel="noopener">' + esc(b.title) + '</a>' +
          '<div class="book-author">' + esc(b.author) + '</div>' +
          (withAbs && b.abstract ? '<div class="book-abs-inline" title="' + esc(b.abstract) + '">' + esc(b.abstract) + '</div>' : '') +
          '</div></div></td>' +
        '<td class="c-cat"><span class="chip ' + (b.channel === 'male' ? 'chip-male' : 'chip-female') + '">' + (b.channel === 'male' ? '男频' : '女频') + '</span>' +
          '<span class="chip chip-cat">' + esc(b.categoryName) + '</span></td>' +
        '<td class="c-status"><span class="status' + (b.creationStatus === 1 ? '' : ' done') + '">' + statusText(b) + '</span></td>' +
        wordCell(b) +
        '<td class="c-num"><span class="num">' + fmtWan(b.readCount) + '</span><span class="num-sub">' + fmtInt(b.readCount) + '</span></td>' +
        peakCell(b) +
        '<td class="c-num"><span class="mv ' + dcls + '">' + fmtDelta(b.delta) + '</span></td>' +
        '<td class="c-change">' + change + '</td></tr>';
    }).join('');
  }

  function renderTagDetail(d) {
    var detail = $('tagDetail');
    if (!state.tagSel) { detail.hidden = true; return; }
    // 标签条目优先取当前频道；当前频道没有时（比如切到女频但该标签只在男频）回退到全部频道
    var tag = null;
    (d[state.channel] || []).forEach(function (t) { if (t.name === state.tagSel) tag = t; });
    if (!tag) {
      (d.all || []).forEach(function (t) { if (t.name === state.tagSel) tag = t; });
    }
    // 兜底：标签可能不在当前筛选列表（如阈值过滤、频道差异），用 books 里带该标签的作品判断
    var allTagged = state.books.filter(function (b) {
      if (!b.tags || b.tags.indexOf(state.tagSel) < 0) return false;
      if (state.channel !== 'all' && b.channel !== state.channel) return false;
      return true;
    });
    if (!tag && !allTagged.length) { detail.hidden = true; return; }
    var list = sortBookList(allTagged, state.tagDetailSort, state.tagSel);
    var mCount = tag && tag.maleCount != null ? tag.maleCount : allTagged.filter(function (b) { return b.channel === 'male'; }).length;
    var fCount = tag && tag.femaleCount != null ? tag.femaleCount : allTagged.filter(function (b) { return b.channel === 'female'; }).length;
    var scopeTxt = state.channel === 'all' ? '' : '（' + (state.channel === 'male' ? '男频' : '女频') + '）';
    $('tagDetailTitle').textContent = '标签「' + state.tagSel + '」' + scopeTxt + ' · 共 ' + list.length + ' 本' +
      (tag && tag.maleCount != null ? '（男频 ' + mCount + ' / 女频 ' + fCount + '）' : '') +
      (tag && tag.desc ? ' · ' + tag.desc : '');
    // 代表作品（tags.json 的 topBooks）：按在读最高的前几本，作为快速入口
    var topBooks = (tag && tag.topBooks) || [];
    $('tagDetailTop').innerHTML = topBooks.length
      ? '<span class="tag-top-label">代表作品</span>' + topBooks.map(function (x) {
          return '<button class="tag-top-book" data-id="' + esc(x.id) + '">' + esc(x.title) + '</button>';
        }).join('')
      : '';
    $('tagDetailTop').hidden = !topBooks.length;
    $('tagSortTools').innerHTML = sortToolsHTML('tagSortSeg', state.tagDetailSort, true);
    if (!list.length) {
      // 该标签在当前频道下没有命中作品时，给出明确说明而不是静默隐藏
      $('tagBody').innerHTML = '<tr><td colspan="9"><div class="empty" style="border:0;padding:20px"><p>当前频道下没有带「' + esc(state.tagSel) + '」标签的作品' +
        (topBooks.length ? '；该标签的代表作品：' + topBooks.map(function (x) { return esc(x.title); }).join('、') : '') +
        '。试试把顶部频道切到「全部」。</p></div></td></tr>';
      $('tagLoadMoreWrap').hidden = true;
      detail.hidden = false;
      return;
    }
    var shown = list.slice(0, state.tagDetailShown);
    $('tagBody').innerHTML = bookDetailRows(shown, 0, true);
    $('tagLoadMoreWrap').hidden = list.length <= shown.length;
    $('tagLoadMore').textContent = '加载更多（已显示 ' + shown.length + ' / ' + list.length + '）';
    detail.hidden = false;
  }

  /* ---------- 书名 / 简介热词 ---------- */
  function loadWords() {
    if (state.wordsData) return Promise.resolve(state.wordsData);
    return loadJSON('data/words.json').then(function (d) { state.wordsData = d; return d; });
  }

  function hotChips(words, kind) {
    return '<div class="word-cloud">' + words.map(function (x, i) {
      var sz = x.count >= 200 ? ' xl' : x.count >= 80 ? ' lg' : x.count >= 30 ? ' md' : ' sm';
      var tip = '出现 ' + x.count + ' 本 · 覆盖在读 ' + fmtWan(x.readTotal) + ' · 均在读 ' + fmtWan(x.avgRead) + '（大盘的 ' + x.lift + ' 倍）· 点击查看作品';
      return '<button class="word-chip' + sz + '" data-word="' + esc(x.w) + '" data-drill="' + esc(kind || '') + '" title="' + esc(tip) + '">' + esc(x.w) +
        '<span class="wc">' + x.count + '</span></button>';
    }).join('') + '</div>';
  }

  function patternTable(patterns) {
    return '<div class="table-wrap"><table class="rank-table pat-table"><thead><tr>' +
      '<th>写法特征</th><th class="c-num">作品数</th><th class="c-num">占比</th><th class="c-num">平均在读</th><th class="c-num">中位在读</th><th class="c-num">相对大盘</th>' +
      '</tr></thead><tbody>' + patterns.map(function (p) {
        var liftCls = p.lift >= 1.05 ? 'up' : p.lift <= 0.95 ? 'down' : 'flat';
        return '<tr class="clickable-row" data-drill="features" data-key="' + esc(p.key) + '" data-label="' + esc(p.label) + '" title="点击查看该写法的作品">' +
          '<td><span class="word-link">' + esc(p.label) + '</span></td><td class="c-num">' + fmtInt(p.count) + '</td><td class="c-num">' + p.share + '%</td>' +
          '<td class="c-num">' + fmtWan(p.avgRead) + '</td><td class="c-num">' + fmtWan(p.medianRead) + '</td>' +
          '<td class="c-num"><span class="' + liftCls + '">×' + p.lift.toFixed(2) + '</span></td></tr>';
      }).join('') + '</tbody></table></div>';
  }

  function lenTable(dist) {
    return '<div class="table-wrap"><table class="rank-table pat-table"><thead><tr>' +
      '<th>长度段</th><th class="c-num">作品数</th><th class="c-num">平均在读</th></tr></thead><tbody>' +
      dist.map(function (x) {
        return '<tr><td>' + esc(x.label) + '</td><td class="c-num">' + fmtInt(x.count) + '</td><td class="c-num">' + fmtWan(x.avgRead) + '</td></tr>';
      }).join('') + '</tbody></table></div>';
  }

  var ANA_CH_NAMES = { all: '全部频道', male: '男频', female: '女频' };

  function loadDrill() {
    if (state.drillData) return Promise.resolve(state.drillData);
    return loadJSON('data/drill.json').then(function (d) { state.drillData = d; return d; });
  }

  function anaSection(title, desc, body) {
    return '<div class="ana-section"><div class="ana-head"><h3>' + title + '</h3><p>' + desc + '</p></div>' + body + '</div>';
  }

  function statCards(cards) {
    return '<div class="ana-cards">' + cards.map(function (c) {
      return '<div class="ana-card"><div class="ana-card-val">' + c.v + '</div><div class="ana-card-label">' + c.l + '</div></div>';
    }).join('') + '</div>';
  }

  function overTable(rule) {
    return '<div class="table-wrap"><table class="rank-table pat-table"><thead><tr>' +
      '<th>书名</th><th>作者</th><th class="c-num">字数（含标点）</th><th class="c-num">在读</th><th>频道</th>' +
      '</tr></thead><tbody>' + rule.over.map(function (b) {
        return '<tr data-id="' + esc(b.id) + '"><td><span class="word-link" data-word="' + esc(b.title) + '">' + esc(b.title) + '</span></td>' +
          '<td>' + esc(b.author || '—') + '</td><td class="c-num"><span class="mv down">' + b.len + '</span></td>' +
          '<td class="c-num">' + fmtWan(b.readCount) + '</td>' +
          '<td><span class="chip ' + (b.channel === 'male' ? 'chip-male' : 'chip-female') + '">' + (b.channel === 'male' ? '男频' : '女频') + '</span></td></tr>';
      }).join('') + '</tbody></table></div>';
  }

  function memeTable(list, showChannel) {
    return '<div class="table-wrap"><table class="rank-table pat-table meme-table"><thead><tr>' +
      '<th>热梗 / 词</th><th>分类</th><th class="c-num">书名</th><th class="c-num">简介</th><th class="c-num">合计本数</th>' +
      '<th class="c-num">覆盖在读</th><th class="c-num">均读</th><th class="c-num">相对大盘</th>' +
      (showChannel ? '<th class="c-num">男频</th><th class="c-num">女频</th>' : '') + '<th>示例作品</th></tr></thead><tbody>' +
      list.map(function (x) {
        var liftCls = x.lift >= 1.05 ? 'up' : x.lift <= 0.95 ? 'down' : 'flat';
        var ex = (x.examples || [])[0];
        return '<tr><td><span class="word-link drill-word" data-drill="memes" data-word="' + esc(x.w) + '" title="点击查看命中该梗的作品">' + esc(x.w) + '</span></td>' +
          '<td><span class="chip chip-cat drill-cat" data-drill="memeCats" data-key="' + esc(x.cat) + '" title="点击查看该类别的作品">' + esc(x.cat) + '</span></td>' +
          '<td class="c-num">' + fmtInt(x.titleCount) + '</td><td class="c-num">' + fmtInt(x.abstractCount) + '</td>' +
          '<td class="c-num"><b>' + fmtInt(x.count) + '</b></td><td class="c-num">' + fmtWan(x.readTotal) + '</td>' +
          '<td class="c-num">' + fmtWan(x.avgRead) + '</td><td class="c-num"><span class="' + liftCls + '">×' + x.lift.toFixed(2) + '</span></td>' +
          (showChannel ? '<td class="c-num">' + fmtInt(x.maleCount || 0) + '</td><td class="c-num">' + fmtInt(x.femaleCount || 0) + '</td>' : '') +
          '<td>' + (ex ? '<button class="link-btn meme-ex" data-id="' + esc(ex.id) + '">' + esc(ex.title) + '</button>' : '—') + '</td></tr>';
      }).join('') + '</tbody></table></div>';
  }

  function trendTable(data, drillKind) {
    function col(list, cls, label) {
      if (!list || !list.length) return '<div class="trend-col"><h4>' + label + '</h4><div class="trend-empty">暂无显著变化</div></div>';
      return '<div class="trend-col"><h4>' + label + '</h4>' + list.map(function (x) {
        var dk = drillKind ? ' data-drill="' + esc(drillKind) + '" data-label="' + esc(x.w) + '"' : '';
        return '<div class="trend-row"><button class="word-link" data-word="' + esc(x.w) + '"' + dk + '>' + esc(x.w) + '</button>' +
          '<span class="trend-nums">本期 ' + fmtInt(x.cur) + ' · 上期 ' + fmtInt(x.base) + ' · ' +
          '<span class="' + deltaClass(x.delta) + '">' + (x.delta > 0 ? '+' : '') + x.delta + ' 本</span></span></div>';
      }).join('') + '</div>';
    }
    return '<div class="trend-cols">' + col(data.rising, 'up', '上升最快') + col(data.falling, 'down', '下降最快') + '</div>';
  }

  function styleCards(styles) {
    return '<div class="style-grid">' + styles.map(function (s, i) {
      var liftCls = s.lift >= 1.05 ? 'up' : s.lift <= 0.95 ? 'down' : 'flat';
      return '<button class="style-card" data-drill="styles" data-key="' + esc(s.key) + '" data-label="' + esc(s.label) + '" title="' + esc(s.desc) + ' · 点击查看该类作品">' +
        '<div class="style-card-top"><h4>' + (i + 1) + '. ' + esc(s.label) + '</h4><span class="style-cnt">' + s.count + ' 本</span></div>' +
        '<p class="style-desc">' + esc(s.desc) + '</p>' +
        '<div class="style-meta">占比 ' + s.share + '% · 均读 ' + fmtWan(s.avgRead) + ' <span class="' + liftCls + '">×' + s.lift.toFixed(2) + '</span> · 男 ' + fmtInt(s.maleCount) + ' / 女 ' + fmtInt(s.femaleCount) + '</div>' +
        '<div class="style-words">' + (s.topWords || []).slice(0, 6).map(function (w) { return '<span class="mini-tag">' + esc(w) + '</span>'; }).join('') + '</div>' +
        '<div class="style-ex">代表：' + esc(s.examples && s.examples[0] ? s.examples[0].title : '—') + '</div>' +
        '</button>';
    }).join('') + '</div>';
  }

  function memeCatCards(cats) {
    return '<div class="style-grid">' + cats.map(function (c, i) {
      var liftCls = c.lift >= 1.05 ? 'up' : c.lift <= 0.95 ? 'down' : 'flat';
      return '<button class="style-card" data-drill="memeCats" data-key="' + esc(c.cat) + '" data-label="' + esc(c.cat) + '" title="点击查看该类别作品">' +
        '<div class="style-card-top"><h4>' + (i + 1) + '. ' + esc(c.cat) + '</h4><span class="style-cnt">' + c.count + ' 本</span></div>' +
        '<div class="style-meta">收录 ' + c.memeCount + ' 个梗 · 覆盖 ' + c.share + '% · 均读 ' + fmtWan(c.avgRead) + ' <span class="' + liftCls + '">×' + c.lift.toFixed(2) + '</span> · 男 ' + fmtInt(c.maleCount) + ' / 女 ' + fmtInt(c.femaleCount) + '</div>' +
        '<div class="style-words">' + (c.topMemes || []).slice(0, 8).map(function (w) { return '<span class="mini-tag">' + esc(w) + '</span>'; }).join('') + '</div>' +
        '<div class="style-ex">代表：' + esc(c.examples && c.examples[0] ? c.examples[0].title : '—') + '</div>' +
        '</button>';
    }).join('') + '</div>';
  }

  /* ---------- 文本分析下钻：点任意词 / 结构 / 套路 → 看具体作品并排序 ---------- */
  var DRILL_LABELS = {
    styles: '简介套路', memeCats: '热梗类别', memes: '热梗',
    titleWords: '书名热词', abstractWords: '简介热词', features: '书名写法特征', prefix: '冒号前缀'
  };

  // 下钻结果表格：是否在书名下方显示完整简介（由「显示简介」开关控制，默认关闭，避免表格过长）
  function drillTableHTML(list, shown) {
    return bookDetailRows(shown, 0, !!state.wordsShowAbs);
  }

  function drillSwitchHTML() {
    return '<button class="link-btn drill-switch" id="wordDrillAbsToggle">' +
      (state.wordsShowAbs ? '✓ 已显示书名简介（点此隐藏）' : '显示书名简介') + '</button>';
  }

  function openWordDrill(kind, key, label) {
    if (!state.drillData) {
      loadDrill().then(function () { openWordDrill(kind, key, label); });
      return;
    }
    var idx = (state.drillData[kind] || {})[key] || [];
    var idSet = {};
    idx.forEach(function (id) { idSet[id] = true; });
    var ch = state.wordsChannel || 'all';
    var list = state.books.filter(function (b) {
      if (!idSet[b.id]) return false;
      if (ch !== 'all' && b.channel !== ch) return false;
      return true;
    });
    list = sortBookList(list, state.drillSort || 'read');
    state.drill = { kind: kind, key: key, label: label || key, ids: idSet, list: list };
    $('wordDrillTitle').textContent = (DRILL_LABELS[kind] || '分析') + '「' + (label || key) + '」· ' + ANA_CH_NAMES[ch] + ' ' + list.length + ' 本';
    $('wordDrillDesc').textContent = '以下为命中该' + (DRILL_LABELS[kind] || '项') + '的作品，可切换排序；点击任意一行查看作品详情，点「显示书名简介」可在表格里直接看每本书的书名和完整简介。';
    $('wordDrillSort').innerHTML = sortToolsHTML('wordDrillSortSeg', state.drillSort || 'read', false) + drillSwitchHTML();
    var shown = list.slice(0, state.drillShown || 60);
    $('wordDrillBody').innerHTML = drillTableHTML(list, shown);
    $('wordDrillMoreWrap').hidden = list.length <= shown.length;
    $('wordDrillMore').textContent = '加载更多（已显示 ' + shown.length + ' / ' + list.length + '）';
    $('wordDrill').hidden = false;
    if ($('wordDrill').scrollIntoView) $('wordDrill').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  // 按给定书单 id 展开下钻（用于 AI 套路卡片等不依赖 drill.json 的场景）
  function openIdDrill(title, ids, label) {
    var idSet = {};
    (ids || []).forEach(function (id) { idSet[id] = true; });
    var ch = state.wordsChannel || 'all';
    var list = state.books.filter(function (b) {
      if (!idSet[b.id]) return false;
      if (ch !== 'all' && b.channel !== ch) return false;
      return true;
    });
    list = sortBookList(list, state.drillSort || 'read');
    state.drill = { kind: 'ids', key: '', label: label || title, ids: idSet, list: list };
    $('wordDrillTitle').textContent = title + ' · ' + ANA_CH_NAMES[ch] + ' ' + list.length + ' 本';
    $('wordDrillDesc').textContent = '以下为命中 ' + (label || title) + ' 的作品，可切换排序；点击任意一行查看作品详情与简介。';
    $('wordDrillSort').innerHTML = sortToolsHTML('wordDrillSortSeg', state.drillSort || 'read', false) + drillSwitchHTML();
    var shown = list.slice(0, state.drillShown || 60);
    $('wordDrillBody').innerHTML = drillTableHTML(list, shown);
    $('wordDrillMoreWrap').hidden = list.length <= shown.length;
    $('wordDrillMore').textContent = '加载更多（已显示 ' + shown.length + ' / ' + list.length + '）';
    $('wordDrill').hidden = false;
    if ($('wordDrill').scrollIntoView) $('wordDrill').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  function wordsTitleHTML(d, ch) {
    var t = d.title[ch];
    if (!t) return '<div class="empty"><p>暂无数据</p></div>';
    var f = t.filters || {};
    var fTitle = f.titleHot || { minCount: 20, minLift: 0.5, dropped: 0 };
    var fPrefix = f.prefix || { minCount: 10, minLift: 0.6, dropped: 0 };
    var fCatchy = f.catchy || { minScore: 8.5, dropped: 0 };
    var rule = t.lengthRule || { limit: 15, total: t.totalBooks, avgLen: 0, withinCount: 0, withinShare: 0, overCount: 0, over: [] };
    var html = '<div class="ana-chline">' + ANA_CH_NAMES[ch] + '：' + fmtInt(t.totalBooks) + ' 本作品 · 平均在读 ' + fmtWan(t.overallAvgRead) + '</div>';
    html += statCards([
      { v: rule.avgLen + ' 字', l: '书名平均字数（含标点）' },
      { v: rule.withinShare + '%', l: '≤' + rule.limit + ' 字占比（' + fmtInt(rule.withinCount) + ' 本）' },
      { v: rule.overCount + ' 本', l: '超过 ' + rule.limit + ' 字的作品' }
    ]);
    if (rule.overCount) {
      html += anaSection('超过 ' + rule.limit + ' 字的作品（' + rule.overCount + ' 本）',
        '番茄书名上限为含标点不超过 ' + rule.limit + ' 个字；以下作品超出上限，供排查参考。', overTable(rule));
    }
    html += anaSection('书名热词 Top ' + t.hot.length,
      '数字为出现该词的作品数；点击任意词查看命中该词的具体作品并可排序。统计口径：' + ANA_CH_NAMES[ch] + ' ' + fmtInt(t.totalBooks) + ' 本，平均在读 ' + fmtWan(t.overallAvgRead) + '。只保留出现 ≥ ' + fTitle.minCount + ' 本且平均在读不低于大盘 ' + fTitle.minLift + ' 倍的词，已省略 ' + fmtInt(fTitle.dropped) + ' 个冷门/低热度候选词。',
      hotChips(t.hot, 'titleWords'));
    html += anaSection('书名写法特征 vs 平均在读',
      '“相对大盘”= 该写法作品的平均在读 ÷ 本频道平均在读，大于 1 表示这类书名平均更吃香（只是相关性，不代表因果）。点击任意一行查看该写法的作品。',
      patternTable(t.patterns) + '<div class="ana-sub">书名长度分布（含标点）</div>' + lenTable(t.lengthDist));
    html += anaSection('书名冒号前缀 Top ' + t.prefix.length,
      '“前缀：钩子”结构里，冒号前最常出现的设定词；只保留出现 ≥ ' + fPrefix.minCount + ' 本且平均在读不低于大盘 ' + fPrefix.minLift + ' 倍的前缀。点击前缀查看作品。',
      hotChips(t.prefix, 'prefix'));
    html += anaSection('网感榜（规则打分）',
      '按“冒号结构、疑问/反问、第二人称、反转反差、数字量化、感叹号、网感词、口语开场、长度适中”等规则累加得分，限定在读 ≥ 2 万；只展示网感分 ≥ ' + fCatchy.minScore + ' 的前 ' + t.catchy.length + ' 条（已省略 ' + fmtInt(fCatchy.dropped) + ' 条分数较低的作品）。',
      '<div class="catchy-list">' + t.catchy.map(function (x, i) {
        return '<div class="catchy-item" data-id="' + esc(x.id) + '">' +
          '<div class="catchy-rank">' + (i + 1) + '</div>' +
          '<div class="catchy-main"><div class="catchy-title">' + esc(x.title) + '</div>' +
          '<div class="catchy-meta"><span class="chip ' + (x.channel === 'male' ? 'chip-male' : 'chip-female') + '">' + (x.channel === 'male' ? '男频' : '女频') + '</span>' +
          '<span class="chip chip-cat">' + esc(x.categoryName) + '</span><span class="catchy-read">在读 ' + fmtWan(x.readCount) + '</span></div>' +
          '<div class="catchy-reasons">' + x.reasons.map(function (r) { return '<span class="reason">' + esc(r) + '</span>'; }).join('') + '</div></div>' +
          '<div class="catchy-score">' + x.score.toFixed(1) + '<small>网感分</small></div></div>';
      }).join('') + '</div>');
    return html;
  }

  function wordsAbstractHTML(d, ch) {
    var a = d.abstract[ch];
    if (!a) return '<div class="empty"><p>暂无数据</p></div>';
    var f = (a.filters && a.filters.abstractHot) || { minCount: 300, minLift: 0.7, dropped: 0 };
    var html = '<div class="ana-chline">' + ANA_CH_NAMES[ch] + '：' + fmtInt(a.totalBooks) + ' 本作品 · 平均在读 ' + fmtWan(a.overallAvgRead) + '</div>';
    html += statCards([
      { v: fmtInt(a.abstractBooks), l: '有简介的作品' },
      { v: a.avgLen + ' 字', l: '简介平均长度' },
      { v: a.hot.length + ' 个', l: '简介热词' }
    ]);
    html += anaSection('简介套路 / 叙事风格分类（规则版）',
      '用关键词与句式规则把每本简介归入若干「套路类型」（一本可命中多个），看当前频道最主流的简介写法、各自在读表现与男女频分布；点任意一类查看命中作品并排序。',
      d.styles && d.styles[ch] ? styleCards(d.styles[ch]) : '<div class="empty"><p>暂无数据</p></div>');
    html += anaSection('简介热词 Top ' + a.hot.length,
      '从' + ANA_CH_NAMES[ch] + '作品简介中统计的高频词，可看出简介里最常出现的设定与钩子；只保留出现 ≥ ' + f.minCount + ' 本且平均在读不低于大盘 ' + f.minLift + ' 倍的词，已省略 ' + fmtInt(f.dropped) + ' 个候选词。点击任意词查看具体作品。',
      hotChips(a.hot, 'abstractWords'));
    html += anaSection('简介写法特征 vs 平均在读',
      '简介平均长度 ' + fmtInt(a.avgLen) + ' 字；“相对大盘”= 该类简介作品平均在读 ÷ 本频道平均在读（相关性，不代表因果）。点击行查看作品。',
      patternTable(a.patterns) + '<div class="ana-sub">简介长度分布</div>' + lenTable(a.lengthDist));
    return html;
  }

  function wordsMemesHTML(d, ch) {
    var list = d.memes[ch] || [];
    var dict = d.memeDict || [];
    var html = '<div class="ana-chline">' + ANA_CH_NAMES[ch] + '：' + fmtInt((d.channels[ch] || {}).totalBooks || d.totalBooks) + ' 本作品</div>';
    var dictHtml = '<div class="meme-dict">' + dict.map(function (g) {
      return '<div class="meme-cat"><b>' + esc(g.cat) + '</b><span>' + esc(g.words.join(' / ')) + '</span></div>';
    }).join('') + '</div>';
    if (!list.length) {
      html += anaSection('热梗榜', '当前频道没有命中词库的作品。', '');
      return html;
    }
    html += anaSection('热梗类别综合分析',
      '把热梗按题材 / 网感类别汇总，看哪一类梗覆盖作品最多、平均在读更高、男女频偏好如何；点任意类别或其中热梗查看具体作品并排序。',
      d.memeCategories && d.memeCategories[ch] ? memeCatCards(d.memeCategories[ch]) : '<div class="empty"><p>暂无数据</p></div>');
    html += anaSection('热梗 / 网感词 Top ' + list.length,
      '用内置网文热梗词库扫描书名 + 简介：出现本数按“一本书只计一次”；“相对大盘”= 带该词作品平均在读 ÷ 本频道平均在读。点词或分类查看具体作品。',
      '<div class="ana-sub">热词速览（点击查看作品）</div>' + hotChips(list.slice(0, 24), 'memes') +
      '<div class="ana-sub">词库分类</div>' + dictHtml +
      '<div class="ana-sub">明细表</div>' + memeTable(list, ch === 'all'));
    return html;
  }

  function wordsTrendsHTML(d, ch) {
    var pkey = state.wordsPeriod || 'week';
    var p = (d.periods && d.periods[pkey]) || { base: null, days: 0 };
    var seg = '<div class="ana-bar ana-bar-sub"><div class="seg" id="wordsPeriodSeg">' +
      [['week', '周度'], ['month', '月度']].map(function (x) {
        return '<button data-wperiod="' + x[0] + '" class="' + (pkey === x[0] ? 'active' : '') + '">' + x[1] + '</button>';
      }).join('') + '</div><span class="ana-tip">' +
      (p.base ? '对比基准 ' + esc(p.base) + '（' + p.days + ' 天前）' : '暂无可对比的历史快照') + '</span></div>';
    if (!p.base) {
      return seg + '<div class="empty"><h3>还需要更多历史快照</h3><p>周 / 月热词风向需要至少两期快照对比。当前只有 1 期（' + esc(d.statDate) + '），GitHub Actions 每天会自动积累，之后这里会自动出现书名与简介热词的“上升最快 / 下降最快”。每日词频已开始记录到 word_daily 表，后续会越来越准。</p></div>';
    }
    var tr = (d.trends && d.trends[ch] && d.trends[ch][pkey]) || {};
    var t = tr.title || { available: false, rising: [], falling: [] };
    var a = tr.abstract || { available: false, rising: [], falling: [] };
    var html = seg + '<div class="ana-chline">' + ANA_CH_NAMES[ch] + '：自动对比基准日快照书单与本期书单的 n-gram 出现本数，已过滤虚词与子串，只展示变化 ≥ 3 本的词。</div>';
    if (!t.available) {
      html += '<div class="empty"><h3>暂无可对比数据</h3><p>' + esc(t.reason || '需要更多历史快照') + '</p></div>';
    } else {
      html += anaSection('书名热词' + (pkey === 'week' ? '周度' : '月度') + '变化', '上升 / 下降最多各 15 个，点击词查看命中作品。', trendTable(t, 'titleWords'));
      html += anaSection('简介热词' + (pkey === 'week' ? '周度' : '月度') + '变化', '上升 / 下降最多各 15 个，点击词查看命中作品。', trendTable(a, 'abstractWords'));
    }
    html += '<div class="ana-tip" style="margin-top:4px">标签与题材的周 / 月变动榜在「标签大盘」「题材分类榜」页面顶部。</div>';
    return html;
  }

  function loadLlm() {
    if (state.llmData) return Promise.resolve(state.llmData);
    return loadJSON('data/llm.json').then(function (d) { state.llmData = d; return d; });
  }

  function wordsAIHTML(d) {
    var llm = state.llmData;
    var head = '<div class="ana-section"><div class="ana-head"><h3>AI 深度分析（大模型）</h3>' +
      '<p>由大模型阅读头部作品的公开书名与简介，逐本给出套路分类、一句话卖点、目标读者和核心钩子。' +
      '分析范围为每个频道在读最高的前若干本，结果带缓存、每天自动增量更新，不重复消耗额度。</p></div>';
    if (!llm || !llm.enabled || !llm.items || !llm.items.length) {
      return head + '<div class="empty"><h3>尚未启用 AI 分析</h3>' +
        '<p>需要在 GitHub 仓库 Settings → Secrets and variables → Actions 里添加 <b>LLM_API_KEY</b>（各大模型服务商的 API Key），' +
        '之后每天自动任务会自动生成分析结果并出现在这里。未配置时不影响网站其它功能，也不会产生费用。</p>' +
        '<p>可选密钥：<b>LLM_BASE_URL</b>（接口地址，默认 DeepSeek）、<b>LLM_MODEL</b>（模型名，默认 deepseek-chat）、' +
        '<b>LLM_MAX_PER_CHANNEL</b>（每频道分析本数，默认 30）。</p></div></div>';
    }
    var ch = state.wordsChannel || 'all';
    var items = llm.items.filter(function (x) { return ch === 'all' || x.channel === ch; });
    var styles = (llm.styles || []).filter(function (s) {
      return ch === 'all' || (ch === 'male' ? s.male > 0 : s.female > 0);
    });
    var html = '<div class="ana-chline">' + ANA_CH_NAMES[ch] + '：AI 已分析 ' + items.length + ' 本 · 模型 ' + esc(llm.model) + ' · 生成于 ' + esc(llm.generatedAt) + '</div>';
    html += head + '</div>';
    if (styles.length) {
      html += anaSection('AI 归纳的套路分布（' + styles.length + ' 类）',
        '大模型按简介语义归纳的套路类型，点任意一类查看该类的 AI 分析结果。',
        '<div class="style-grid">' + styles.map(function (s, i) {
          var n = ch === 'all' ? s.count : (ch === 'male' ? s.male : s.female);
          return '<button class="style-card" data-ai-style="' + esc(s.style) + '" title="点击查看该类作品">' +
            '<div class="style-card-top"><h4>' + (i + 1) + '. ' + esc(s.style) + '</h4><span class="style-cnt">' + n + ' 本</span></div>' +
            '<div class="style-meta">均读 ' + fmtWan(s.avgRead) + ' · 男 ' + fmtInt(s.male) + ' / 女 ' + fmtInt(s.female) + '</div>' +
            '<div class="style-ex">代表：' + esc(s.examples && s.examples[0] ? s.examples[0].title : '—') + '</div></button>';
        }).join('') + '</div>');
    }
    html += anaSection('逐本 AI 解析（' + items.length + ' 本）',
      '每本含套路分类、一句话卖点、目标读者与核心钩子；点击卡片查看作品详情。',
      '<div class="ai-list">' + items.map(function (x, i) {
        return '<div class="ai-item" data-id="' + esc(x.id) + '">' +
          '<div class="ai-rank">' + (i + 1) + '</div>' +
          '<div class="ai-main"><div class="ai-title">' + esc(x.title) + '</div>' +
          '<div class="ai-meta"><span class="chip ' + (x.channel === 'male' ? 'chip-male' : 'chip-female') + '">' + (x.channel === 'male' ? '男频' : '女频') + '</span>' +
          '<span class="chip chip-cat">' + esc(x.categoryName) + '</span>' +
          '<span class="chip chip-style">' + esc(x.style) + '</span>' +
          '<span class="ai-read">在读 ' + fmtWan(x.readCount) + '</span></div>' +
          '<div class="ai-summary">' + esc(x.summary || '—') + '</div>' +
          '<div class="ai-tags">' + (x.audience ? '<span class="ai-audience">读者：' + esc(x.audience) + '</span>' : '') +
          (x.hooks || []).map(function (w) { return '<span class="mini-tag">' + esc(w) + '</span>'; }).join('') + '</div></div></div>';
      }).join('') + '</div>');
    return html;
  }

  function renderWords() {
    var box = $('wordsBody');
    Array.prototype.forEach.call($('wordsChannelSeg').children, function (b) {
      b.classList.toggle('active', b.dataset.wch === state.wordsChannel);
    });
    Array.prototype.forEach.call($('wordsSubSeg').children, function (b) {
      b.classList.toggle('active', b.dataset.wsub === state.wordsSub);
    });
    if (state.wordsSub === 'ai') {
      if (state.llmData) {
        box.innerHTML = wordsAIHTML(state.llmData);
        return;
      }
      box.innerHTML = '<div class="empty"><p>加载中…</p></div>';
      loadLlm().then(function () { renderWords(); }).catch(function () {
        state.llmData = { enabled: false };
        renderWords();
      });
      return;
    }
    if (!state.wordsData) {
      box.innerHTML = '<div class="empty"><p>加载中…</p></div>';
      loadWords().then(function (d) { state.wordsData = d; renderWords(); }).catch(function () {
        box.innerHTML = '<div class="empty"><p>文本分析数据加载失败</p></div>';
      });
      return;
    }
    var d = state.wordsData;
    var ch = state.wordsChannel || 'all';
    if (state.wordsSub === 'abstract') box.innerHTML = wordsAbstractHTML(d, ch);
    else if (state.wordsSub === 'memes') box.innerHTML = wordsMemesHTML(d, ch);
    else if (state.wordsSub === 'trends') box.innerHTML = wordsTrendsHTML(d, ch);
    else box.innerHTML = wordsTitleHTML(d, ch);
  }

  /* ---------- 渠道榜：起点 / 七猫 / 热搜 ---------- */
  function valueLevel(delta, prev) {
    if (delta == null || delta === 0) return 0;
    var s = 1;
    if (prev) {
      var p = Math.abs(delta / prev * 100);
      s = p >= 15 ? 3 : p >= 5 ? 2 : 1;
    }
    return delta > 0 ? s : -s;
  }

  function loadMulti() {
    if (state.multiData) return Promise.resolve(state.multiData);
    return loadJSON('data/multi.json').then(function (d) { state.multiData = d; return d; });
  }

  function multiSeg(items, activeKey, attr) {
    return items.map(function (x) {
      return '<button data-' + attr + '="' + esc(x.key) + '" class="' + (x.key === activeKey ? 'active' : '') + '">' + esc(x.label) + '</button>';
    }).join('');
  }

  function multiNoteText(sec, label) {
    if (!sec || !sec.statDate) return label + '：暂无数据。';
    if (!sec.hasDelta) {
      return label + ' 首期快照 ' + sec.statDate + '：已存为基准日，排名变化与数值变化从下一期（明天）开始显示。';
    }
    return label + ' 统计日 ' + sec.statDate + '，对比上期 ' + sec.prevDate +
      '；排名变化 = 上期名次 − 本期名次（↑ 红 = 上升，↓ 绿 = 下降）；数值变化 = 本期 − 上期。';
  }

  function multiBookCell(x, sub) {
    return '<td><div class="book-cell">' +
      (x.cover ? '<img class="cover" loading="lazy" referrerpolicy="no-referrer" src="' + esc(x.cover) + '" alt="">' : '<span class="cover"></span>') +
      '<div class="book-text">' +
        '<a class="book-title" href="' + esc(x.url || '#') + '" target="_blank" rel="noopener">' + esc(x.title) + '</a>' +
        '<div class="book-author">' + esc(sub || '') + '</div>' +
        (x.abstract ? '<div class="book-abs" title="' + esc(x.abstract) + '">' + esc(x.abstract) + '</div>' : '') +
      '</div></div></td>';
  }

  function multiRankCell(x, i) {
    return '<td class="c-rank"><span class="rank-no' + (i < 3 ? ' top' + (i + 1) : '') + '">' + (x.rank != null ? x.rank : i + 1) + '</span></td>';
  }

  function multiDeltaCell(delta, prev) {
    if (delta == null) return '<td class="c-num"><span class="flat">—</span></td>';
    return '<td class="c-num"><span class="mv ' + levelClass(valueLevel(delta, prev)) + '">' + fmtDelta(delta) + '</span></td>';
  }

  function multiRankChangeCell(x) {
    return '<td class="c-change">' + rankChangeHTML(x) + '</td>';
  }

  function hotLabelText(l) {
    if (l === 'hot') return '热';
    if (l === 'new') return '新';
    return l || '';
  }

  function renderQdShouding(sd) {
    var box = $('qdShouding');
    if (!sd || !sd.items || !sd.items.length) {
      box.hidden = true;
      box.innerHTML = '';
      return;
    }
    box.hidden = false;
    var itemsHtml = sd.items.map(function (x, i) {
      var dlt = '';
      if (x.shoudingDelta != null && x.shoudingDelta !== 0) {
        dlt = '<span class="mv ' + levelClass(valueLevel(x.shoudingDelta, x.prevShouding)) + '">' + fmtDelta(x.shoudingDelta) + '</span>';
      } else if (x.isNew && sd.hasDelta) {
        dlt = '<span class="badge-new">新上榜</span>';
      }
      return '<div class="qd-sd-item">' +
        '<span class="qd-sd-rank' + (i < 3 ? ' top' + (i + 1) : '') + '">' + (x.rank != null ? x.rank : i + 1) + '</span>' +
        '<div class="qd-sd-main"><div class="qd-sd-name" title="' + esc(x.title) + '">' + esc(x.title) + '</div>' +
          '<div class="qd-sd-author">' + esc(x.author || '') + '</div></div>' +
        '<div class="qd-sd-num"><b>' + fmtInt(x.shouding) + '</b><small>首订</small>' + dlt + '</div>' +
        '</div>';
    }).join('');
    box.innerHTML = '<div class="qd-sd-head">' +
      '<div><span class="qd-sd-title">起点首订榜</span><span class="qd-sd-date">' + esc(sd.listDate || sd.statDate || '') + '</span></div>' +
      '<a class="qd-sd-src" href="https://www.qidiantu.com/" target="_blank" rel="noopener">来源：第三方「起点图」qidiantu.com →</a>' +
      '</div>' +
      '<div class="qd-sd-list">' + itemsHtml + '</div>' +
      '<div class="qd-sd-note">完整首订榜已迁移至微信小程序「起点数据图」，其网页端暂停服务只保留 Top3，无法自动获取完整榜；首订 / 收订比也不是起点官方公开数据，本站仅展示公开 Top3 并附新书榜的公开收藏 / 粉丝数据。</div>';
  }

  function renderMulti() {
    var d = state.multiData;
    var site = state.site;
    $('multiTitle').textContent = SITE_NAMES[site] + (site === 'hot' ? '' : '榜单');
    $('multiDesc').textContent = site === 'qidian'
      ? '起点中文网公开榜单：三江新书、月票、推荐、阅读、畅销、新书、更新、签约、书友、新人，以及第三方公开的起点首订 Top3 与新书收藏 / 粉丝。各榜每日更新。'
      : site === 'qimao'
      ? '七猫中文网公开排行榜：男 / 女频道 × 大热 / 新书 / 完结 / 收藏 / 更新 × 日榜 / 月榜，含热度与排名变化。'
      : '抖音热搜、百度实时热搜、今日头条热榜，含热度、排名变化与标签。';
    $('multiCoverage').innerHTML = '<div class="mc-title">渠道覆盖</div><div class="mc-list">' +
      MULTI_COVERAGE.map(function (c) {
        return '<span class="mc-item ' + (c.ok ? 'ok' : 'no') + '" title="' + esc(c.note) + '">' +
          (c.ok ? '✓ ' : '— ') + esc(c.name) +
          (c.ok ? '' : '<small>' + esc(c.note.split('（')[0]) + '</small>') + '</span>';
      }).join('') + '</div>';
    $('qdShouding').hidden = true;
    $('qdShouding').innerHTML = '';

    var ctrl = $('multiControls'), head = $('multiHead'), body = $('multiBody');
    var empty = $('multiEmpty'), wrap = $('multiTableWrap'), note = $('multiNote');

    function showEmpty(html) {
      wrap.hidden = true;
      empty.hidden = false;
      empty.innerHTML = html;
    }

    if (!d) {
      ctrl.innerHTML = '';
      note.textContent = '';
      showEmpty('<p>加载中…</p>');
      loadMulti().then(function () {
        if (state.site !== 'fanqie') renderMulti();
      }).catch(function () {
        showEmpty('<h3>渠道榜数据加载失败</h3><p>请刷新页面重试。</p>');
      });
      return;
    }

    var q = state.q.trim().toLowerCase();
    function hit(text) { return !q || String(text).toLowerCase().indexOf(q) >= 0; }

    /* ---- 起点 ---- */
    if (state.multiChannel === 'qidian') {
      var sec = d.qidian;
      renderQdShouding(sec && sec.shouding);
      var boards = (sec && sec.boards) || [];
      if (!boards.length) {
        ctrl.innerHTML = ''; note.textContent = '';
        showEmpty('<h3>起点暂无数据</h3><p>本期起点榜单未抓到，稍后会自动重试。</p>');
        return;
      }
      if (!boards.some(function (b) { return b.key === state.multiBoard; })) state.multiBoard = boards[0].key;
      ctrl.innerHTML = '<div class="multi-row"><span class="mr-label">榜单</span><div class="seg">' +
        boards.map(function (b) {
          return '<button data-qdboard="' + esc(b.key) + '" class="' + (b.key === state.multiBoard ? 'active' : '') + '">' + esc(b.name) + '</button>';
        }).join('') + '</div></div>';
      var board = boards.filter(function (b) { return b.key === state.multiBoard; })[0];
      var showQdStats = board.key === 'newbook' && board.items.some(function (x) { return x.collectCount != null; });
      note.textContent = (board.statDate && sec.statDate && board.statDate !== sec.statDate ? '（该榜本期未抓到，显示最近一期）' : '') +
        multiNoteText(board, '起点中文网') + ' 当前：' + board.name + ' — ' + board.desc + '。' +
        (showQdStats ? ' 收藏 / 粉丝 / 月票取自起点书籍页公开数据；首订 / 收订比起点未公开，见上方首订榜 Top3。' : '');
      var showMetric = !!board.metric, showDelta = !!board.hasValue;
      head.innerHTML = '<tr><th class="c-rank">排名</th><th class="c-book">作品</th><th class="c-cat">分类</th>' +
        '<th class="c-num c-word">字数</th>' +
        (showQdStats ? '<th class="c-num">收藏</th><th class="c-num">粉丝</th>' : '') +
        (showMetric ? '<th class="c-num">' + esc(board.metric) + '</th>' : '') +
        (showDelta ? '<th class="c-num c-delta">较上期</th>' : '') +
        '<th class="c-change c-delta">排名变化</th></tr>';
      var items = board.items.filter(function (x) { return hit(x.title + ' ' + x.author + ' ' + x.category); });
      if (!items.length) {
        showEmpty('<h3>没有符合条件的作品</h3><p>试试清空搜索关键词。</p>');
        return;
      }
      wrap.hidden = false; empty.hidden = true;
      body.innerHTML = items.map(function (x, i) {
        var metricCell = '';
        if (showMetric) {
          var mtxt = x.scoreText || (x.scoreValue != null ? fmtWan(x.scoreValue) : '—');
          metricCell = '<td class="c-num"><span class="' + (showDelta ? 'num' : 'num-sub-inline') + '">' + esc(mtxt) + '</span></td>';
        }
        var statCells = showQdStats
          ? '<td class="c-num"><span class="num-sub-inline">' + fmtInt(x.collectCount) + '</span></td>' +
            '<td class="c-num"><span class="num-sub-inline">' + fmtInt(x.fansCount) + '</span></td>'
          : '';
        return '<tr>' + multiRankCell(x, i) +
          multiBookCell(x, x.author) +
          '<td class="c-cat">' + (x.category ? '<span class="chip chip-cat">' + esc(x.category) + '</span>' : '—') + '</td>' +
          '<td class="c-num c-word"><span class="num-sub-inline">' + fmtWords(x.wordNumber) + '</span></td>' +
          statCells + metricCell +
          (showDelta ? multiDeltaCell(x.scoreDelta, x.prevScoreValue) : '') +
          multiRankChangeCell(x) + '</tr>';
      }).join('');
      return;
    }

    /* ---- 七猫 ---- */
    if (state.multiChannel === 'qimao') {
      var sec2 = d.qimao;
      var qb = (sec2 && sec2.boards) || [];
      if (!qb.length) {
        ctrl.innerHTML = ''; note.textContent = '';
        showEmpty('<h3>七猫暂无数据</h3><p>本期七猫榜单未抓到，稍后会自动重试。</p>');
        return;
      }
      var qm = state.multiQm;
      var exists = function (ch, bd, pd) {
        return qb.some(function (x) { return x.channel === ch && x.board === bd && x.period === pd; });
      };
      if (!exists(qm.channel, qm.board, qm.period)) qm = { channel: 'boy', board: 'hot', period: 'date' };
      var chList = [], typList = [], perList = [];
      qb.forEach(function (b) {
        if (!chList.some(function (x) { return x.key === b.channel; })) chList.push({ key: b.channel, label: b.channelName });
        if (!typList.some(function (x) { return x.key === b.board; })) typList.push({ key: b.board, label: b.boardName });
        if (!perList.some(function (x) { return x.key === b.period; })) perList.push({ key: b.period, label: b.periodName });
      });
      ctrl.innerHTML =
        '<div class="multi-row"><span class="mr-label">频道</span><div class="seg">' + multiSeg(chList, qm.channel, 'qmch') + '</div>' +
        '<span class="mr-label">类型</span><div class="seg">' + multiSeg(typList, qm.board, 'qmboard') + '</div>' +
        '<span class="mr-label">周期</span><div class="seg">' + multiSeg(perList, qm.period, 'qmperiod') + '</div></div>';
      var cur = qb.filter(function (x) { return x.key === (qm.channel + '|' + qm.board + '|' + qm.period); })[0];
      note.textContent = (cur.statDate && sec2.statDate && cur.statDate !== sec2.statDate ? '（该榜本期未抓到，显示最近一期）' : '') +
        multiNoteText(cur, '七猫中文网') + ' 当前：' + cur.channelName + ' · ' + cur.boardName + ' · ' + cur.periodName + '。';
      if (!cur.items.length) {
        showEmpty('<h3>七猫「' + esc(cur.channelName) + ' · ' + esc(cur.boardName) + ' · ' + esc(cur.periodName) + '」本期暂无数据</h3>' +
          '<p>' + (cur.statDate ? '该榜单当前显示“排行榜暂未更新”（七猫的收藏榜·月榜、更新榜·月榜长期为空），不是抓取出错。换其他类型或周期看看。' : '该榜单页面当前没有数据，换其他类型或周期看看。') + '</p>');
        return;
      }
      var qShowVal = !!cur.hasValue;
      head.innerHTML = '<tr><th class="c-rank">排名</th><th class="c-book">作品</th><th class="c-cat">分类</th><th class="c-status">状态</th>' +
        '<th class="c-num c-word">字数</th>' +
        (qShowVal ? '<th class="c-num">热度</th><th class="c-num c-delta">热度变化</th>' : '') +
        '<th class="c-change c-delta">排名变化</th></tr>';
      var qitems = cur.items.filter(function (x) { return hit(x.title + ' ' + x.author + ' ' + x.category + ' ' + x.subCategory); });
      if (!qitems.length) {
        showEmpty('<h3>没有符合条件的作品</h3><p>试试清空搜索关键词。</p>');
        return;
      }
      wrap.hidden = false; empty.hidden = true;
      body.innerHTML = qitems.map(function (x, i) {
        var cat = x.category + (x.subCategory ? ' · ' + x.subCategory : '');
        var done = x.status && x.status.indexOf('完结') >= 0;
        return '<tr>' + multiRankCell(x, i) +
          multiBookCell(x, x.author) +
          '<td class="c-cat">' + (cat ? '<span class="chip chip-cat">' + esc(cat) + '</span>' : '—') + '</td>' +
          '<td class="c-status"><span class="status' + (done ? ' done' : '') + '">' + esc(x.status || '—') + '</span></td>' +
          '<td class="c-num c-word"><span class="num-sub-inline">' + fmtWords(x.wordNumber) + '</span></td>' +
          (qShowVal
            ? '<td class="c-num"><span class="num">' + esc(x.heatText || fmtWan(x.heatValue)) + '</span></td>' +
              multiDeltaCell(x.heatDelta, x.prevHeatValue)
            : '') +
          multiRankChangeCell(x) + '</tr>';
      }).join('');
      return;
    }

    /* ---- 热搜 ---- */
    var sec3 = d.hot;
    var plats = (sec3 && sec3.platforms) || [];
    if (!plats.length) {
      ctrl.innerHTML = ''; note.textContent = '';
      showEmpty('<h3>热搜暂无数据</h3><p>本期热搜榜未抓到，稍后会自动重试。</p>');
      return;
    }
    if (!plats.some(function (p) { return p.key === state.multiHot; })) state.multiHot = plats[0].key;
    ctrl.innerHTML = '<div class="multi-row"><span class="mr-label">平台</span><div class="seg">' +
      multiSeg(plats.map(function (p) { return { key: p.key, label: p.name }; }), state.multiHot, 'hotplat') + '</div></div>';
    var plat = plats.filter(function (p) { return p.key === state.multiHot; })[0];
    note.textContent = (plat.statDate && sec3.statDate && plat.statDate !== sec3.statDate ? '（该平台本期未抓到，显示最近一期）' : '') +
      multiNoteText(plat, '热搜') + ' 当前：' + plat.name + ' — ' + plat.desc + '。';
    head.innerHTML = '<tr><th class="c-rank">排名</th><th class="c-book">热搜标题</th><th class="c-num">热度</th>' +
      '<th class="c-num c-delta">热度变化</th><th class="c-change c-delta">排名变化</th><th class="c-cat">标签</th></tr>';
    var hitems = plat.items.filter(function (x) { return hit(x.title + ' ' + x.extra + ' ' + x.label); });
    if (!hitems.length) {
      showEmpty('<h3>没有符合条件的热搜</h3><p>试试清空搜索关键词。</p>');
      return;
    }
    wrap.hidden = false; empty.hidden = true;
    body.innerHTML = hitems.map(function (x, i) {
      var t = x.url
        ? '<a class="book-title" href="' + esc(x.url) + '" target="_blank" rel="noopener">' + esc(x.title) + '</a>'
        : '<span class="book-title">' + esc(x.title) + '</span>';
      var lbl = hotLabelText(x.label);
      return '<tr>' + multiRankCell(x, i) +
        '<td><div class="hot-cell">' + t + (x.extra ? '<div class="book-abs" title="' + esc(x.extra) + '">' + esc(x.extra) + '</div>' : '') + '</div></td>' +
        '<td class="c-num"><span class="num">' + fmtWan(x.hotValue) + '</span></td>' +
        multiDeltaCell(x.hotDelta, x.prevHotValue) +
        multiRankChangeCell(x) +
        '<td class="c-cat">' + (lbl ? '<span class="chip ' + (lbl === '置顶' ? 'chip-new' : lbl === '新' ? 'chip-read' : 'chip-cat') + '">' + esc(lbl) + '</span>' : '—') + '</td></tr>';
    }).join('');
  }

  /* ---------- 详情抽屉 ---------- */
  function findBook(id) {
    for (var i = 0; i < state.books.length; i++) if (state.books[i].id === id) return state.books[i];
    return null;
  }

  function openDrawer(id) {
    var b = findBook(id);
    if (!b) return;
    var dcls = levelClass(deltaLevel(b));
    var pcls = levelClass(pctLevel(b));
    var peakSub = b.peakDate ? (b.peakDate + ' · 峰值时 ' + fmtWords(b.peakWord) + ' 字') : '暂无';
    $('drawerBody').innerHTML =
      '<div class="d-head">' +
        '<img class="d-cover" referrerpolicy="no-referrer" src="' + esc(b.cover) + '" alt="">' +
        '<div><h3 class="d-title">' + esc(b.title) + '</h3>' +
          '<div class="d-author">' + esc(b.author) + '</div>' +
          '<div class="d-chips">' +
            '<span class="chip ' + (b.channel === 'male' ? 'chip-male' : 'chip-female') + '">' + (b.channel === 'male' ? '男频' : '女频') + '</span>' +
            '<span class="chip chip-cat">' + esc(b.categoryName) + '</span>' +
            '<span class="chip ' + (b.rankType === 'new' ? 'chip-new' : 'chip-read') + '">' + (b.rankType === 'new' ? '新书榜' : '阅读榜') + '</span>' +
            '<span class="chip chip-cat">' + statusText(b) + '</span>' +
          '</div>' +
          (b.tags && b.tags.length ? '<div class="d-tags">' + b.tags.map(function (t) {
            return '<span class="mini-tag">' + esc(t) + '</span>';
          }).join('') + '</div>' : '') +
        '</div>' +
      '</div>' +
      '<div class="d-stats">' +
        '<div class="d-stat"><div class="k">在读</div><div class="v">' + fmtWan(b.readCount) + '</div></div>' +
        '<div class="d-stat"><div class="k">较上期</div><div class="v"><span class="mv ' + dcls + '">' + fmtDelta(b.delta) + '</span></div></div>' +
        '<div class="d-stat"><div class="k">日增幅</div><div class="v"><span class="mv ' + pcls + '">' + fmtPct(b.deltaPct) + '</span></div></div>' +
        '<div class="d-stat"><div class="k">' + periodCompareLabel('week') + '</div><div class="v"><span class="mv ' + levelClass(deltaLevelVals(periodBookVals(b, 'week'))) + '">' + fmtDelta(b.delta7) + '</span></div></div>' +
        '<div class="d-stat"><div class="k">' + periodCompareLabel('month') + '</div><div class="v"><span class="mv ' + levelClass(deltaLevelVals(periodBookVals(b, 'month'))) + '">' + fmtDelta(b.delta30) + '</span></div></div>' +
        '<div class="d-stat"><div class="k">跟踪期峰值</div><div class="v">' + fmtWan(b.peakRead) + '</div><div class="s">' + esc(peakSub) + '</div></div>' +
        '<div class="d-stat"><div class="k">当前字数</div><div class="v">' + fmtWords(b.wordNumber) + '</div><div class="s">首次收录时 ' + fmtWords(b.firstSeenWord) + ' 字</div></div>' +
        '<div class="d-stat"><div class="k">分类榜排名</div><div class="v">第 ' + b.rankPos + ' 名</div><div class="s">' + (b.isNew ? '新上榜' : (b.rankChange == null ? '—' : (b.rankChange > 0 ? '↑' + b.rankChange : b.rankChange < 0 ? '↓' + Math.abs(b.rankChange) : '持平'))) + '</div></div>' +
      '</div>' +
      '<div class="d-section"><h4>在读趋势（跟踪期）</h4><div class="d-chart" id="dChart"><div class="d-chart-note">加载中…</div></div></div>' +
      '<div class="d-section"><h4>作品简介</h4><p class="d-abstract">' + esc(b.abstract || '暂无简介') + '</p></div>' +
      '<div class="d-section"><h4>记录</h4><p class="d-abstract">首次收录 ' + esc(b.firstSeen || b.peakDate || '—') +
        (b.completedDate ? ' · 完结日期 ' + esc(b.completedDate) : '') + '</p></div>' +
      '<a class="d-link" href="https://fanqienovel.com/page/' + esc(b.id) + '" target="_blank" rel="noopener">在番茄小说打开这本书</a>';

    $('drawer').classList.add('open');
    $('drawer').setAttribute('aria-hidden', 'false');
    $('drawerMask').hidden = false;
    loadHistory().then(function () { drawChart(b.id); }).catch(function () {
      var el = $('dChart');
      if (el) el.innerHTML = '<div class="d-chart-note">历史数据加载失败</div>';
    });
  }

  function closeDrawer() {
    $('drawer').classList.remove('open');
    $('drawer').setAttribute('aria-hidden', 'true');
    $('drawerMask').hidden = true;
  }

  function loadHistory() {
    if (state.history) return Promise.resolve(state.history);
    return loadJSON('data/history.json').then(function (h) { state.history = h; return h; });
  }

  function drawChart(id) {
    var el = $('dChart');
    if (!el) return;
    var pts = (state.history && state.history[id]) || [];
    if (pts.length < 2) {
      el.innerHTML = '<div class="d-chart-note">目前只有 ' + pts.length + ' 期快照（' + esc(pts.length ? pts[0][0] : state.meta.statDate) +
        '）。从下一期开始，这里会显示每日在读曲线。</div>';
      return;
    }
    var W = 380, H = 150, padL = 12, padR = 12, padT = 16, padB = 24;
    var vals = pts.map(function (p) { return p[1]; });
    var min = Math.min.apply(null, vals), max = Math.max.apply(null, vals);
    if (max === min) { max = min + 1; }
    var n = pts.length;
    function X(i) { return padL + (W - padL - padR) * (n === 1 ? 0.5 : i / (n - 1)); }
    function Y(v) { return padT + (H - padT - padB) * (1 - (v - min) / (max - min)); }
    var line = pts.map(function (p, i) { return (i ? 'L' : 'M') + X(i).toFixed(1) + ' ' + Y(p[1]).toFixed(1); }).join(' ');
    var area = line + ' L' + X(n - 1).toFixed(1) + ' ' + (H - padB) + ' L' + X(0).toFixed(1) + ' ' + (H - padB) + ' Z';
    var dots = pts.map(function (p, i) {
      return '<circle cx="' + X(i).toFixed(1) + '" cy="' + Y(p[1]).toFixed(1) + '" r="' + (i === n - 1 ? 3.2 : 1.8) + '" fill="#d9482f"/>';
    }).join('');
    el.innerHTML =
      '<svg viewBox="0 0 ' + W + ' ' + H + '" width="100%" height="' + H + '" role="img">' +
        '<path d="' + area + '" fill="rgba(217,72,47,.10)"/>' +
        '<path d="' + line + '" fill="none" stroke="#d9482f" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>' +
        dots +
        '<text x="' + padL + '" y="' + (H - 6) + '" font-size="10" fill="#8b877f">' + esc(pts[0][0]) + '</text>' +
        '<text x="' + (W - padR) + '" y="' + (H - 6) + '" font-size="10" fill="#8b877f" text-anchor="end">' + esc(pts[n - 1][0]) + '</text>' +
        '<text x="' + X(n - 1).toFixed(1) + '" y="' + Math.max(10, Y(pts[n - 1][1]) - 8).toFixed(1) + '" font-size="10" fill="#d9482f" text-anchor="end">' + fmtWan(pts[n - 1][1]) + '</text>' +
      '</svg>';
  }

  /* ---------- 事件 ---------- */
  function bindEvents() {
    $('topNav').addEventListener('click', function (e) {
      var btn = e.target.closest('button[data-site]');
      if (!btn) return;
      var site = btn.dataset.site;
      state.site = site;
      state.shown = 100;
      if (site === 'fanqie') {
        state.tab = state.lastFanqieTab || 'total';
        try { history.replaceState(null, '', '#' + state.tab); } catch (err) { /* ignore */ }
      } else {
        state.tab = 'multi';
        state.multiChannel = site;
        try { history.replaceState(null, '', '#' + site); } catch (err) { /* ignore */ }
      }
      render();
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });

    $('channelSeg').addEventListener('click', function (e) {
      var btn = e.target.closest('button');
      if (!btn) return;
      state.channel = btn.dataset.channel;
      state.shown = 100;
      state.drillOpenAll = false;
      if (state.catSel && state.channel !== 'all' && state.catSel.split('|')[0] !== state.channel) state.catSel = null;
      // 切换频道后，标签详情按新频道重新筛选；标签本身可能只在另一个频道，所以重置选中避免详情错乱
      if (state.tab === 'tags') state.tagSel = null;
      Array.prototype.forEach.call($('channelSeg').children, function (b) { b.classList.toggle('active', b === btn); });
      if (state.category !== 'all') {
        var ch = state.category.split('|')[0];
        if (state.channel !== 'all' && ch !== state.channel) {
          state.category = 'all';
          $('categorySel').value = 'all';
        }
      }
      render();
    });

    $('typeSeg').addEventListener('click', function (e) {
      var btn = e.target.closest('button');
      if (!btn || btn.disabled) return;
      state.type = btn.dataset.type;
      state.shown = 100;
      render();
    });

    $('categorySel').addEventListener('change', function () {
      state.category = this.value;
      state.shown = 100;
      if (state.tab === 'cats' && state.category !== 'all') state.tab = 'total';
      render();
    });

    var timer = null;
    $('searchInput').addEventListener('input', function () {
      var v = this.value;
      clearTimeout(timer);
      timer = setTimeout(function () { state.q = v; state.drillOpenAll = false; state.shown = 100; render(); }, 150);
    });

    $('tabs').addEventListener('click', function (e) {
      var btn = e.target.closest('button');
      if (!btn) return;
      state.site = 'fanqie';
      state.tab = btn.dataset.tab;
      state.lastFanqieTab = state.tab;
      state.shown = 100;
      try { history.replaceState(null, '', '#' + state.tab); } catch (err) { /* file:// 等环境忽略 */ }
      render();
    });

    $('loadMore').addEventListener('click', function () {
      state.shown += 100;
      render();
    });

    function tableClick(e) {
      if (e.target.closest('a')) return;
      var tr = e.target.closest('tr[data-id]');
      if (tr) openDrawer(tr.dataset.id);
    }
    $('rankBody').addEventListener('click', tableClick);
    $('catBody').addEventListener('click', tableClick);
    $('tagBody').addEventListener('click', tableClick);
    $('tagGrid').addEventListener('click', function (e) {
      var card = e.target.closest('.tag-card');
      if (!card) return;
      state.tagSel = state.tagSel === card.dataset.tag ? null : card.dataset.tag;
      state.tagDetailShown = 60;
      state.tagDetailSort = 'read';
      if (state.tagsData) renderTags();
      if (state.tagSel) {
        var el = $('tagDetail');
        if (el && el.scrollIntoView) el.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      }
    });
    $('tagOpenAll').addEventListener('click', function () {
      if (!state.tagSel) return;
      // 让总榜搜索与当前频道一致：标签详情本来就是按 state.channel 过滤的
      state.tab = 'total';
      state.q = state.tagSel;
      state.type = 'all';
      state.category = 'all';
      $('categorySel').value = 'all';
      $('searchInput').value = state.tagSel;
      state.shown = 100;
      render();
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });
    $('wordsChannelSeg').addEventListener('click', function (e) {
      var btn = e.target.closest('button[data-wch]');
      if (!btn) return;
      state.wordsChannel = btn.dataset.wch;
      state.drillShown = 60;
      $('wordDrill').hidden = true;
      renderWords();
    });
    $('wordsSubSeg').addEventListener('click', function (e) {
      var btn = e.target.closest('button[data-wsub]');
      if (!btn) return;
      state.wordsSub = btn.dataset.wsub;
      $('wordDrill').hidden = true;
      renderWords();
    });
    $('wordsBody').addEventListener('click', function (e) {
      var wp = e.target.closest('button[data-wperiod]');
      if (wp) { state.wordsPeriod = wp.dataset.wperiod; renderWords(); return; }
      // 统一的下钻入口：点词 / 结构 / 套路 / 类别 → 看命中作品并排序
      var drillEl = e.target.closest('[data-drill]');
      if (drillEl) {
        var kind = drillEl.dataset.drill;
        var key = drillEl.dataset.key || drillEl.dataset.word;
        var label = drillEl.dataset.label || key;
        if (kind && key) { state.drillSort = 'read'; state.drillShown = 60; openWordDrill(kind, key, label); return; }
      }
      var aiStyle = e.target.closest('[data-ai-style]');
      if (aiStyle && state.llmData && state.llmData.items) {
        var sc = state.llmData.items.filter(function (x) { return x.style === aiStyle.dataset.aiStyle; })
          .map(function (x) { return x.id; });
        openIdDrill('AI 套路「' + aiStyle.dataset.aiStyle + '」', sc, 'AI 归纳的套路类型');
        return;
      }
      var item = e.target.closest('.catchy-item[data-id], .meme-ex[data-id], .ai-item[data-id]');
      if (item) { openDrawer(item.dataset.id); return; }
      var tr = e.target.closest('tr[data-id]');
      if (tr) openDrawer(tr.dataset.id);
    });

    // 下钻作品清单：排序、显示简介、加载更多、收起、在总榜查看
    function refreshWordDrill() {
      if (!state.drill) return;
      $('wordDrillSort').innerHTML = sortToolsHTML('wordDrillSortSeg', state.drillSort || 'read', false) + drillSwitchHTML();
      var shown = state.drill.list.slice(0, state.drillShown || 60);
      $('wordDrillBody').innerHTML = drillTableHTML(state.drill.list, shown);
      $('wordDrillMoreWrap').hidden = state.drill.list.length <= shown.length;
      $('wordDrillMore').textContent = '加载更多（已显示 ' + shown.length + ' / ' + state.drill.list.length + '）';
    }
    $('wordDrillSort').addEventListener('click', function (e) {
      if (e.target.closest('#wordDrillAbsToggle')) {
        state.wordsShowAbs = !state.wordsShowAbs;
        refreshWordDrill();
        return;
      }
      var btn = e.target.closest('button[data-sort]');
      if (!btn) return;
      state.drillSort = btn.dataset.sort;
      if (state.drill) {
        state.drill.list = sortBookList(state.books.filter(function (b) { return state.drill.ids[b.id]; }), state.drillSort);
        refreshWordDrill();
      }
    });
    $('wordDrillMore').addEventListener('click', function () {
      state.drillShown = (state.drillShown || 60) + 100;
      if (state.drill) refreshWordDrill();
    });
    $('wordDrillClose').addEventListener('click', function () { $('wordDrill').hidden = true; });
    $('wordDrillOpenAll').addEventListener('click', function () {
      if (!state.drill) return;
      var d = state.drill;
      if (d.kind === 'titleWords' || d.kind === 'abstractWords' || d.kind === 'memes' || d.kind === 'prefix') {
        state.tab = 'total';
        state.q = d.key;
        $('searchInput').value = d.key;
        // 切到总榜时让顶部频道与文本分析当前频道保持一致，避免搜索被频道过滤成 0 条
        state.channel = state.wordsChannel || 'all';
        state.type = 'all';
        state.category = 'all';
        $('categorySel').value = 'all';
        state.drillOpenAll = true;
        state.shown = 100;
        render();
        window.scrollTo({ top: 0, behavior: 'smooth' });
      }
    });
    $('wordDrillBody').addEventListener('click', tableClick);
    $('tagDetailTop').addEventListener('click', function (e) {
      var btn = e.target.closest('button[data-id]');
      if (btn) openDrawer(btn.dataset.id);
    });

    // 标签详情排序与加载更多
    $('tagSortTools').addEventListener('click', function (e) {
      var btn = e.target.closest('button[data-sort]');
      if (!btn) return;
      state.tagDetailSort = btn.dataset.sort;
      if (state.tagsData) renderTagDetail(state.tagsData);
    });
    $('tagLoadMore').addEventListener('click', function () {
      state.tagDetailShown = (state.tagDetailShown || 60) + 100;
      if (state.tagsData) renderTagDetail(state.tagsData);
    });
    $('evList').addEventListener('click', function (e) {
      var item = e.target.closest('.ev-item[data-id]');
      if (item) openDrawer(item.dataset.id);
    });

    $('catGrid').addEventListener('click', function (e) {
      var card = e.target.closest('.cat-card');
      if (!card) return;
      state.catSel = state.catSel === card.dataset.key ? null : card.dataset.key;
      renderCats();
      if (state.catSel) {
        var el = $('catDetail');
        if (el && el.scrollIntoView) el.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      }
    });

    $('catOpenAll').addEventListener('click', function () {
      if (!state.catSel) return;
      state.category = state.catSel;
      state.channel = state.catSel.split('|')[0];
      $('categorySel').value = state.catSel;
      Array.prototype.forEach.call($('channelSeg').children, function (b) {
        b.classList.toggle('active', b.dataset.channel === state.channel);
      });
      state.tab = 'total';
      state.shown = 100;
      render();
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });

    $('catMovers').addEventListener('click', function (e) {
      var pb = e.target.closest('button[data-period]');
      if (pb) { state.catPeriod = pb.dataset.period; renderCats(); return; }
      var row = e.target.closest('.mover-row[data-key]');
      if (row) {
        state.catSel = row.dataset.key;
        renderCats();
        var el = $('catDetail');
        if (el && el.scrollIntoView) el.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      }
    });
    $('tagMovers').addEventListener('click', function (e) {
      var pb = e.target.closest('button[data-period]');
      if (pb) { state.tagPeriod = pb.dataset.period; if (state.tagsData) renderTags(); return; }
      var row = e.target.closest('.mover-row[data-tag]');
      if (row) {
        state.tagSel = row.dataset.tag;
        if (state.tagsData) renderTags();
        var el = $('tagDetail');
        if (el && el.scrollIntoView) el.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      }
    });

    $('multiControls').addEventListener('click', function (e) {
      var btn = e.target.closest('button');
      if (!btn || btn.disabled) return;
      var ds = btn.dataset;
      if (ds.qdboard) state.multiBoard = ds.qdboard;
      else if (ds.qmch) state.multiQm.channel = ds.qmch;
      else if (ds.qmboard) state.multiQm.board = ds.qmboard;
      else if (ds.qmperiod) state.multiQm.period = ds.qmperiod;
      else if (ds.hotplat) state.multiHot = ds.hotplat;
      else return;
      renderMulti();
    });

    $('drawerClose').addEventListener('click', closeDrawer);
    $('drawerMask').addEventListener('click', closeDrawer);
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') closeDrawer(); });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
