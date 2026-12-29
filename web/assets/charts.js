/* 组态智构 · 轻量实时图表（Canvas / SVG，无外部依赖） */
(function () {
  function pad2(n) { return String(n).padStart(2, '0'); }
  function fmtTick(v, unit) {
    const a = Math.abs(v);
    if (a >= 10000) return (v / 1000).toFixed(1) + 'k';
    if (a >= 100) return v.toFixed(0);
    if (a >= 10) return v.toFixed(1);
    return v.toFixed(2);
  }
  function sparkPath(data, w, h, pad) {
    if (!data || data.length < 2) return '';
    const lo = Math.min(...data), hi = Math.max(...data);
    const span = (hi - lo) || Math.max(Math.abs(hi) * 0.02, 1e-6);
    const step = (w - pad * 2) / (data.length - 1);
    let d = '';
    for (let i = 0; i < data.length; i++) {
      const x = pad + i * step;
      const y = h - pad - ((data[i] - lo) / span) * (h - pad * 2);
      d += (i === 0 ? 'M' : 'L') + x.toFixed(1) + ',' + y.toFixed(1);
    }
    return d;
  }
  const FONTS = '"Segoe UI", "Microsoft YaHei UI", sans-serif';
  class LineChart {
    constructor(canvas, opts = {}) {
      this.canvas = canvas;
      this.ctx = canvas.getContext('2d');
      this.color = opts.color || '#2ee6c5';
      this.precision = opts.precision == null ? 2 : opts.precision;
      this.unit = opts.unit || '';
      this.data = [];
      this.ro = null;
      this._draw = this.draw.bind(this);
      if (window.ResizeObserver) {
        this.ro = new ResizeObserver(() => requestAnimationFrame(this._draw));
        this.ro.observe(canvas);
      }
      this.onResize = () => requestAnimationFrame(this._draw);
      window.addEventListener('resize', this.onResize);
      this.draw();
    }
    setData(arr) { this.data = Array.isArray(arr) ? arr : []; this.draw(); }
    destroy() {
      if (this.ro) this.ro.disconnect();
      window.removeEventListener('resize', this.onResize);
    }
    draw() {
      const cv = this.canvas;
      if (!cv.isConnected) return;
      const rect = cv.getBoundingClientRect();
      if (rect.width < 12 || rect.height < 12) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      cv.width = Math.round(rect.width * dpr);
      cv.height = Math.round(rect.height * dpr);
      const ctx = this.ctx;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, rect.width, rect.height);
      const W = rect.width, H = rect.height;
      const pad = { l: 46, r: 14, t: 10, b: 22 };
      const data = this.data || [];
      if (data.length < 2) {
        ctx.fillStyle = 'rgba(160,185,205,.55)';
        ctx.font = `12px ${FONTS}`;
        ctx.textAlign = 'center';
        ctx.fillText('正在采集实时数据…', W / 2, H / 2);
        return;
      }
      const lo0 = Math.min(...data), hi0 = Math.max(...data);
      let span = hi0 - lo0;
      if (span < 1e-9) span = Math.max(Math.abs(hi0) * 0.02, 0.5);
      const min = lo0 - span * 0.16, max = hi0 + span * 0.16;
      const plotW = W - pad.l - pad.r, plotH = H - pad.t - pad.b;
      const yOf = (v) => pad.t + plotH - ((v - min) / (max - min)) * plotH;
      const xOf = (i) => pad.l + (i / (data.length - 1)) * plotW;
      // grid + y labels
      ctx.lineWidth = 1;
      ctx.font = `10.5px ${FONTS}`;
      ctx.textAlign = 'right';
      ctx.textBaseline = 'middle';
      for (let i = 0; i <= 3; i++) {
        const y = pad.t + (plotH * i) / 3;
        ctx.strokeStyle = '#e3e7eb';
        ctx.beginPath(); ctx.moveTo(pad.l, Math.round(y) + 0.5); ctx.lineTo(W - pad.r, Math.round(y) + 0.5); ctx.stroke();
        const val = max - ((max - min) * i) / 3;
        ctx.fillStyle = '#77828c';
        ctx.fillText(fmtTick(val), pad.l - 8, y);
      }
      // x labels
      ctx.textBaseline = 'top';
      ctx.fillStyle = '#87919a';
      const labels = [[0, '60 秒前'], [0.5, '30 秒前'], [1, '现在']];
      labels.forEach(([pos, text], idx) => {
        ctx.textAlign = idx === 0 ? 'left' : idx === 2 ? 'right' : 'center';
        ctx.fillText(text, pad.l + plotW * pos, H - 15);
      });
      // Neutral plot: line only, with no decorative area fill or glow.
      const last = data[data.length - 1];
      // line
      ctx.beginPath();
      for (let i = 0; i < data.length; i++) {
        const x = xOf(i), y = yOf(data[i]);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      ctx.strokeStyle = this.color;
      ctx.lineWidth = 2;
      ctx.lineJoin = 'round';
      ctx.lineCap = 'round';
      ctx.shadowColor = hexA(this.color, 0.55);
      ctx.shadowBlur = 0;
      ctx.stroke();
      ctx.shadowBlur = 0;
      // last point
      const lx = xOf(data.length - 1), ly = yOf(last);
      ctx.beginPath(); ctx.arc(lx, ly, 2.5, 0, Math.PI * 2); ctx.fillStyle = this.color; ctx.fill();
    }
  }
  function hexA(hex, alpha) {
    const h = String(hex || '#2ee6c5').replace('#', '');
    const full = h.length === 3 ? h.split('').map(c => c + c).join('') : h.padEnd(6, '0');
    const r = parseInt(full.slice(0, 2), 16), g = parseInt(full.slice(2, 4), 16), b = parseInt(full.slice(4, 6), 16);
    return `rgba(${r},${g},${b},${alpha})`;
  }
  window.ZCharts = { LineChart, sparkPath, hexA, fmtTick };
})();
