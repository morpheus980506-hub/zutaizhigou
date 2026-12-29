/* 组态智构 · 前端实时数据运行时
 * 1) 设备点位模拟：基于工程引擎输出的点位 sim 参数生成连续测量序列
 * 2) 工艺耦合：泵组投切/给定频率 → 流量、压力、液位、变频电流一阶响应
 * 3) 告警评估：阈值高/低限实时判定
 * 4) 控制写回：通过后端 /runtime 接口持久化可写点（给定频率 / 启停状态）
 * 说明：本运行时用于组态页面的数据绑定演示，不接入真实 PLC，不构成控制安全回路。
 */
(function () {
  function clamp(v, a, b) { return Math.min(Math.max(v, a), b); }
  function stateText(point, val) {
    const on = Number(val) >= 0.5;
    const tag = String(point.tag || point.id.split('.').pop() || '').toUpperCase();
    const name = point.name || '';
    if (/RUN|运行/.test(tag + name)) return on ? '运行' : '停机';
    if (/ONLINE|在线/.test(tag + name)) return on ? '在线' : '离线';
    if (/QG|QD|合闸/.test(tag + name)) return on ? '合闸' : '分闸';
    if (/FREQ/.test(tag)) return on ? '运行' : '停机';
    return on ? '1' : '0';
  }
  function fmt(point, val) {
    if (!point) return '--';
    const v = Number(val);
    if (!isFinite(v)) return '--';
    if (point.kind === 'status') return stateText(point, v);
    const p = point.precision == null ? 2 : point.precision;
    let s = v.toFixed(p);
    if (p === 0 && Math.abs(v) >= 1000) s = Number(s).toLocaleString('en-US');
    return s;
  }
  function fmtUnit(point, val) {
    const t = fmt(point, val);
    if (point && point.kind === 'status') return t;
    return t + (point && point.unit ? ' ' + point.unit : '');
  }
  function isOn(point, val) { return Number(val) >= 0.5; }

  class Engine {
    constructor(project, opts = {}) {
      this.project = project;
      this.points = project.points || [];
      this.pointMap = new Map(this.points.map(p => [p.id, p]));
      this.alarms = project.alarms || [];
      this.rt = project.runtime || {};
      this.hyd = this.rt.pumpSystem || null;
      this.intervalMs = Math.max(250, Number(this.rt.tickMs) || 1000);
      this.onUpdate = opts.onUpdate || null;
      this.simT = 0;
      this.running = false;
      this.timer = null;
      this.values = {};
      this.initial = {};
      for (const p of this.points) {
        const lv = project.liveValues ? project.liveValues[p.id] : undefined;
        const v = (lv === undefined || lv === null) ? p.init : lv;
        this.values[p.id] = Number(v);
        this.initial[p.id] = this.values[p.id];
      }
      this._restoreInit();
      this.baseFactor = this.hyd ? this._factor(this.initial) : 0;
      this.history = new Map();
      this.alarmSince = new Map();
      this.activeAlarms = [];
      this._seedHistory();
      this._evalAlarms();
    }

    _restoreInit() {
      // server reset returns original init values; keep a clone for seeding history
      this._initValues = {};
      for (const p of this.points) this._initValues[p.id] = Number(p.init);
    }

    _factor(vals) {
      if (!this.hyd || !this.hyd.pumps) return 0;
      let f = 0;
      for (const pump of this.hyd.pumps) {
        if (Number(vals[pump.runPointId]) >= 0.5) {
          f += clamp(Number(vals[pump.freqPointId]) || 0, 0, 50) / 50;
        }
      }
      return f;
    }

    _noise(seed, t) {
      return Math.sin(t * 1.731 + seed * 3.17) * 0.62 + Math.sin(t * 3.113 + seed * 7.41) * 0.38;
    }

    _seedNum(point) { return (point.id.split('').reduce((a, c) => a + c.charCodeAt(0), 0) % 97) / 13; }

    _seedHistory() {
      this.history = new Map();
      for (const p of this.points) {
        if (p.kind !== 'measure') continue;
        const arr = [];
        const cur = Number(this.values[p.id]);
        const sim = p.sim || {};
        const amp = sim.amp || 0, period = sim.period || 30, phase = sim.phase || 0;
        if (p.counter) {
          for (let i = 0; i < 60; i++) arr.push(cur - (59 - i) * 0.075);
        } else {
          const s = this._seedNum(p);
          for (let i = 0; i < 60; i++) {
            const t = -(59 - i);
            let v = cur;
            if (i < 59) {
              v = cur + amp * 0.8 * (Math.sin(2 * Math.PI * t / period + phase + s) - Math.sin(phase + s));
              v += (sim.noise || 0) * 0.5 * this._noise(s, t);
              v = clamp(v, p.min == null ? -1e12 : p.min, p.max == null ? 1e12 : p.max);
            }
            arr.push(v);
          }
        }
        this.history.set(p.id, arr);
      }
    }

    historyFor(pointId, n = 60) {
      const arr = this.history.get(pointId) || [];
      return n > 0 ? arr.slice(-n) : arr.slice();
    }

    start() {
      if (this.running) return;
      this.running = true;
      this.timer = setInterval(() => this.tick(), this.intervalMs);
      this._emit();
    }

    stop() {
      this.running = false;
      if (this.timer) clearInterval(this.timer);
      this.timer = null;
      this._emit();
    }

    toggle() { if (this.running) this.stop(); else this.start(); }

    destroy() {
      if (this.timer) clearInterval(this.timer);
      this.timer = null;
      this.running = false;
      this.onUpdate = null;
      if (this._persistTimer) clearTimeout(this._persistTimer);
    }

    tick() {
      this._step();
      this._emit();
    }

    _step() {
      this.simT += 1;
      const vals = this.values;
      const t = this.simT;
      const hyd = this.hyd;
      let flowNow = null;

      if (hyd && hyd.pumps && hyd.pumps.length) {
        const factor = this._factor(vals);
        // ---- 流量：额定流量 × Σ(运行泵频率/50) ----
        if (hyd.flowPointId && this.pointMap.has(hyd.flowPointId)) {
          const pf = this.pointMap.get(hyd.flowPointId);
          const rated = Number(hyd.ratedFlow) || 0;
          const target = rated * factor;
          let cur = Number(vals[hyd.flowPointId]);
          const seed = this._seedNum(pf);
          cur = cur + (target - cur) * 0.52 + rated * 0.0045 * Math.sin(t * 0.87 + seed) + rated * 0.0022 * this._noise(seed, t);
          cur = clamp(cur, pf.min == null ? 0 : pf.min, pf.max == null ? rated * 1.2 : pf.max);
          vals[hyd.flowPointId] = cur;
          flowNow = cur;
        }
        // ---- 压力：按泵组流量比的一阶非线性扬程特性 ----
        if (hyd.pressurePointId && this.pointMap.has(hyd.pressurePointId)) {
          const pp = this.pointMap.get(hyd.pressurePointId);
          const ratio = factor > 1e-6 ? Math.pow(factor / Math.max(this.baseFactor || 0.001, 1e-6), 0.3) : 0.12;
          const target = (Number(hyd.pressureOffset) || 0) + (Number(hyd.pressureGain) || 0) * ratio;
          let cur = Number(vals[hyd.pressurePointId]);
          const seed = this._seedNum(pp);
          cur = cur + (target - cur) * 0.38 + (Number(hyd.pressureGain) || 0.01) * 0.008 * this._noise(seed, t);
          vals[hyd.pressurePointId] = cur;
        }
        // ---- 液位：泵组净流量积分 + 自然漂移 ----
        if (hyd.levelPointId && this.pointMap.has(hyd.levelPointId)) {
          const lp = this.pointMap.get(hyd.levelPointId);
          const drift = Number(hyd.levelDrift) || 0;
          const baseFlow = (Number(hyd.ratedFlow) || 0) * this.baseFactor;
          const flowSample = flowNow == null ? vals[hyd.flowPointId] : flowNow;
          let cur = Number(vals[hyd.levelPointId]);
          cur += drift + 0.0004 * ((Number(flowSample) || 0) - baseFlow) + 0.0008 * Math.sin(t * 0.61 + this._seedNum(lp));
          vals[hyd.levelPointId] = clamp(cur, lp.min == null ? 0 : lp.min, lp.max == null ? 10 : lp.max);
        }
      }

      // ---- 变频器输出电流随给定频率变化 ----
      for (const d of (this.rt.drives || [])) {
        if (!d.currentPointId || !this.pointMap.has(d.currentPointId)) continue;
        const cp = this.pointMap.get(d.currentPointId);
        const run = d.runPointId ? Number(vals[d.runPointId]) >= 0.5 : true;
        const freq = clamp(Number(vals[d.freqPointId]) || 0, 0, 50);
        const target = run ? (Number(d.currentAt50) || 0) * freq / 50 : 0;
        let cur = Number(vals[d.currentPointId]);
        cur += (target - cur) * 0.55 + (target > 0 ? target * 0.006 * Math.sin(t * 0.73 + this._seedNum(cp)) : 0);
        if (cur < 0.02) cur = 0;
        vals[d.currentPointId] = cur;
      }

      // ---- 其它测量点：周期性波动 + 确定性噪声 ----
      for (const p of this.points) {
        if (p.kind !== 'measure') continue;
        if (p.id === (hyd && hyd.flowPointId) || p.id === (hyd && hyd.pressurePointId) || p.id === (hyd && hyd.levelPointId)) continue;
        if ((this.rt.drives || []).some(d => d.currentPointId === p.id)) continue;
        if (p.counter) {
          const f = hyd && hyd.flowPointId ? Number(vals[hyd.flowPointId]) || 0 : 0;
          vals[p.id] = Number(vals[p.id]) + f / 3600;
          continue;
        }
        const sim = p.sim || {};
        const base = sim.base == null ? Number(p.init) : sim.base;
        const amp = sim.amp || 0, period = sim.period || 37.4, phase = sim.phase || 0, noise = sim.noise || 0;
        const seed = this._seedNum(p);
        let v = base + amp * Math.sin(2 * Math.PI * t / period + phase) + noise * this._noise(seed, t);
        v = clamp(v, p.min == null ? -1e12 : p.min, p.max == null ? 1e12 : p.max);
        vals[p.id] = v;
      }

      // ---- 历史序列滚动（保留 60 点） ----
      for (const p of this.points) {
        if (p.kind !== 'measure') continue;
        let arr = this.history.get(p.id);
        if (!arr) { arr = []; this.history.set(p.id, arr); }
        arr.push(Number(vals[p.id]));
        if (arr.length > 60) arr.shift();
      }

      this._evalAlarms();
    }

    _evalAlarms() {
      const now = Date.now();
      const list = [];
      const seen = new Set();
      for (const a of this.alarms) {
        const v = Number(this.values[a.pointId]);
        if (!isFinite(v)) continue;
        const hit = a.type === 'high' ? v > a.threshold : v < a.threshold;
        if (!hit) continue;
        let since = this.alarmSince.get(a.id);
        if (since == null) { since = now; this.alarmSince.set(a.id, since); }
        seen.add(a.id);
        list.push(Object.assign({}, a, { value: v, since }));
      }
      for (const id of Array.from(this.alarmSince.keys())) {
        if (!seen.has(id)) this.alarmSince.delete(id);
      }
      list.sort((x, y) => (x.level === y.level ? 0 : x.level === 'critical' ? -1 : 1));
      this.activeAlarms = list;
    }

    snapshot() {
      return {
        values: Object.assign({}, this.values),
        alarms: this.activeAlarms.slice(),
        running: this.running,
        simT: this.simT,
        tickMs: this.intervalMs
      };
    }

    _emit() {
      if (typeof this.onUpdate === 'function') {
        try { this.onUpdate(this.snapshot()); } catch (err) { console.error('[runtime] onUpdate', err); }
      }
    }

    _runIdFor(pointId) {
      const p = this.pointMap.get(pointId);
      if (!p) return null;
      // 1) pumpSystem 中显式映射（如 VFD01.FREQ → P01.RUN）
      if (this.hyd && this.hyd.pumps) {
        const m = this.hyd.pumps.find(x => x.freqPointId === pointId);
        if (m && m.runPointId) return m.runPointId;
      }
      // 2) drives 映射
      const d = (this.rt.drives || []).find(x => x.freqPointId === pointId);
      if (d && d.runPointId) return d.runPointId;
      // 3) 同设备 RUN 点
      const own = pointId.split('.')[0] + '.RUN';
      const rp = this.pointMap.get(own);
      if (rp && rp.writable) return own;
      return null;
    }

    /** Explicit command write. Frequency changes do not implicitly start or stop equipment. */
    async setPoint(pointId, rawValue) {
      const p = this.pointMap.get(pointId);
      if (!p) throw new Error('点位不存在');
      if (!p.writable) throw new Error('该点位为只读监视点，不可写入');
      if(rawValue === null || String(rawValue).trim()==='' || !Number.isFinite(Number(rawValue)))throw new Error('请输入有效数值');
      const updates = {};
      if (p.kind === 'status') {
        const v = Number(rawValue) >= 0.5 ? 1 : 0;
        updates[pointId] = v;
        if (p.kind === 'status' && /\.RUN$/.test(pointId)) {
          if (v === 1) {
            const f = this.points.find(x => x.kind === 'setpoint' && x.writable && this._runIdFor(x.id) === pointId && /\.FREQ$/.test(x.id));
            if (f && Number(this.values[f.id]) <= 0.01) updates[f.id] = f.init > 0 ? f.init : 45;
          } else {
            // 停机时把同一驱动回路的给定频率清零，避免画面出现“停机但仍有输出频率”的矛盾状态
            const f = this.points.find(x => x.kind === 'setpoint' && x.writable && this._runIdFor(x.id) === pointId && /\.FREQ$/.test(x.id));
            if (f) updates[f.id] = 0;
          }
        }
      } else {
        const v = Number(rawValue);
        if(v < (p.min ?? 0) || v > (p.max ?? 50))throw new Error('数值超出点位量程');
        if (!isFinite(v)) throw new Error('请输入有效数值');
        updates[pointId] = v;

      }
      const data = await this._post('runtime', { values: updates });
      const live = data.liveValues || {};
      for (const id of Object.keys(updates)) {
        const v = live[id] !== undefined ? live[id] : updates[id];
        this.values[id] = Number(v);
      }
      // 控制生效后立即推进一次，使操作员看到响应
      this._step();
      this._emit();
      return updates;
    }

    async reset() {
      const data = await this._post('reset', {});
      const live = data.liveValues || {};
      for (const p of this.points) {
        this.values[p.id] = live[p.id] !== undefined ? Number(live[p.id]) : Number(p.init);
      }
      this.simT = 0;
      this.alarmSince = new Map();
      this._seedHistory();
      this._evalAlarms();
      this._emit();
      return live;
    }

    async _post(action, body) {
      if(this._writePending)throw new Error('上一项设备操作尚未完成，请稍候');
      this._writePending=true;
      try{return await this._request(action,body);}
      finally{this._writePending=false;}
    }

    async _request(action, body) {
      let res;
      try {
        res = await fetch('/api/projects/' + encodeURIComponent(this.project.id) + '/' + action, {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(Object.assign({},body,{baseRevision:this.project.revision || 1}))
        });
      } catch (e) {
        throw new Error('无法连接后端服务：' + e.message);
      }
      let data = null;
      try { data = await res.json(); } catch (e) { /* ignore */ }
      if (!res.ok || !data || data.ok === false) {
        throw new Error((data && (data.error || (data.details && data.details[0]))) || ('请求失败（HTTP ' + res.status + '）'));
      }
      return data;
    }
  }

  window.ZRuntime = { Engine, fmt, fmtUnit, stateText, isOn };
})();
