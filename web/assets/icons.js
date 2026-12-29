/* 组态智构 · 内联线性图标库（无外部依赖） */
(function () {
  const S = 'fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"';
  const I = {
    plus: `<path ${S} d="M12 5v14M5 12h14"/>`,
    folder: `<path ${S} d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2.2h6.8a2 2 0 0 1 2 2v7.8a2 2 0 0 1-2 2h-12.8a2 2 0 0 1-2-2z"/>`,
    grid: `<g ${S}><rect x="4" y="4" width="6.5" height="6.5" rx="1.4"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.4"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.4"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.4"/></g>`,
    bolt: `<path ${S} d="M13.2 2.8 5.2 13.4h5.6l-1 7.8 8.2-11h-5.6z"/>`,
    flow: `<g ${S}><path d="M3 7h7a4 4 0 0 1 4 4v2a4 4 0 0 0 4 4h3"/><path d="M7 4.5 3.5 7 7 9.5"/><path d="M17.5 14 21 17l-3.5 3"/></g>`,
    trend: `<g ${S}><path d="M3.5 19.5h17"/><path d="M5 15.5l4.2-4.6 3.4 2.7L18.8 6"/><path d="M15.2 6h3.8v3.8"/></g>`,
    sparkles: `<g ${S}><path d="M11 3.5 12.9 9l5.5 1.9-5.5 1.9L11 18.3 9.1 12.8 3.6 10.9 9.1 9z"/><path d="m18.5 15 .8 2.1 2.1.8-2.1.8-.8 2.1-.8-2.1-2.1-.8 2.1-.8z"/></g>`,
    shield: `<g ${S}><path d="M12 3 4.5 6v5.4c0 4.4 3 7.9 7.5 9.6 4.5-1.7 7.5-5.2 7.5-9.6V6z"/><path d="m8.6 12 2.4 2.4 4.5-4.8"/></g>`,
    embed: `<g ${S}><rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M3.5 9h17"/><path d="m9.8 12.2-2.3 2.2 2.3 2.2M14.2 12.2l2.3 2.2-2.3 2.2"/></g>`,
    download: `<g ${S}><path d="M12 3.5v11"/><path d="m7.6 10.3 4.4 4.4 4.4-4.4"/><path d="M4.5 19.5h15"/></g>`,
    trash: `<g ${S}><path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l.8 12.2a1.5 1.5 0 0 0 1.5 1.3h6.4a1.5 1.5 0 0 0 1.5-1.3L17.5 7"/><path d="M10 11v5.5M14 11v5.5"/></g>`,
    arrowLeft: `<path ${S} d="M19 12H5M11 6l-6 6 6 6"/>`,
    arrowRight: `<path ${S} d="M5 12h14M13 6l6 6-6 6"/>`,
    refresh: `<g ${S}><path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19.5 4.5v4.2h-4.2"/></g>`,
    reset: `<g ${S}><path d="M4.5 12a7.5 7.5 0 1 0 2.2-5.3L4.5 8.7"/><path d="M4.5 4.5v4.2h4.2"/></g>`,
    play: `<path ${S} d="M7.5 5.2v13.6a.7.7 0 0 0 1.1.6l10-6.8a.7.7 0 0 0 0-1.2l-10-6.8a.7.7 0 0 0-1.1.6z" fill="currentColor" stroke-width="0"/>`,
    stop: `<rect ${S} x="6" y="6" width="12" height="12" rx="2" fill="currentColor" stroke-width="0"/>`,
    power: `<g ${S}><path d="M12 3.5v8.2"/><path d="M6.8 6.8a7.2 7.2 0 1 0 10.4 0"/></g>`,
    close: `<path ${S} d="M6 6l12 12M18 6 6 18"/>`,
    menu: `<path ${S} d="M4 7h16M4 12h16M4 17h16"/>`,
    info: `<g ${S}><circle cx="12" cy="12" r="8.6"/><path d="M12 11v5.2"/><circle cx="12" cy="7.7" r=".8" fill="currentColor"/></g>`,
    chevronDown: `<path ${S} d="m6 9.5 6 6 6-6"/>`,
    chevronRight: `<path ${S} d="m9.5 6 6 6-6 6"/>`,
    external: `<g ${S}><path d="M13.5 4.5h6v6"/><path d="M19.5 4.5 10 14"/><path d="M18 13.5v5a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 4 18.5v-11A1.5 1.5 0 0 1 5.5 6h5"/></g>`,
    code: `<path ${S} d="m8.5 7-5 5 5 5M15.5 7l5 5-5 5M13.8 4.5 10.2 19.5"/>`,
    copy: `<g ${S}><rect x="8.5" y="8.5" width="11.5" height="11.5" rx="2"/><path d="M15.5 8.5V6A1.8 1.8 0 0 0 13.7 4.2H5.8A1.8 1.8 0 0 0 4 6v7.9a1.8 1.8 0 0 0 1.8 1.8h2.7"/></g>`,
    check: `<path ${S} d="m5 12.5 4.5 4.5L19 6.5"/>`,
    alert: `<g ${S}><path d="M12 3.6 2.9 19a1 1 0 0 0 .9 1.5h16.4a1 1 0 0 0 .9-1.5z"/><path d="M12 9.5v4.8"/><circle cx="12" cy="17" r=".85" fill="currentColor"/></g>`,
    bell: `<g ${S}><path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15z"/><path d="M10 20.3a2.2 2.2 0 0 0 4 0"/></g>`,
    cpu: `<g ${S}><rect x="6.5" y="6.5" width="11" height="11" rx="2"/><rect x="9.8" y="9.8" width="4.4" height="4.4" rx=".8"/><path d="M9 3v3.5M15 3v3.5M9 17.5V21M15 17.5V21M3 9h3.5M3 15h3.5M17.5 9H21M17.5 15H21"/></g>`,
    layers: `<g ${S}><path d="m12 3.5 9 4.8-9 4.8-9-4.8z"/><path d="m3.5 12 8.5 4.5 8.5-4.5"/><path d="m3.5 16 8.5 4.5 8.5-4.5"/></g>`,
    clock: `<g ${S}><circle cx="12" cy="12" r="8.6"/><path d="M12 7v5.3l3.4 2"/></g>`,
    link: `<g ${S}><path d="M10 14a4 4 0 0 0 5.7 0l2.8-2.8a4 4 0 0 0-5.7-5.7l-1.4 1.4"/><path d="M14 10a4 4 0 0 0-5.7 0l-2.8 2.8a4 4 0 0 0 5.7 5.7l1.4-1.4"/></g>`,
    cube: `<g ${S}><path d="m12 2.8 8.5 4.6v9.2L12 21.2l-8.5-4.6V7.4z"/><path d="m3.5 7.4 8.5 4.7 8.5-4.7M12 12.1v9.1"/></g>`,
    pulse: `<path ${S} d="M2.8 12.5h4.6l2.3-6.2 4.2 12 2.6-6.4h4.7"/>`,
    sliders: `<g ${S}><path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/></g>`,
    edit: `<g ${S}><path d="M4 20h4L20 8l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/></g>`,
    search: `<g ${S}><circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 4.5 4.5"/></g>`,
    rocket: `<g ${S}><path d="M12 15.5c5.5-3 8.4-8.2 7-12.5-4.3-1.4-9.5 1.5-12.5 7"/><path d="M6.5 10 3.5 12l3.5 1.2M14 17.5l-1.5 3.2L11.3 17"/><circle cx="14.5" cy="9.5" r="1.7"/><path d="M6 18c-1.6.4-2.4 1.6-2.5 3 1.4-.1 2.6-.9 3-2.5"/></g>`,
    page: `<g ${S}><path d="M6 3.5h8l4.5 4.5v12.5H6z"/><path d="M14 3.5V8h4.5M9 12h6M9 15.5h6"/></g>`,
    dot: `<circle cx="12" cy="12" r="4" fill="currentColor"/>`,
    // ---- device glyphs (24x24 line icons) ----
    incoming: `<g ${S}><rect x="5" y="4" width="14" height="16" rx="2"/><path d="M12 3v3.5"/><path d="M12 7.2 9.2 12h5.6l-2.8 4.8"/><path d="M8.3 18.2h7.4"/></g>`,
    transformer: `<g ${S}><circle cx="9" cy="12" r="4.2"/><circle cx="15" cy="12" r="4.2"/><path d="M3.5 6.5h3M3.5 17.5h3M17.5 6.5h3M17.5 17.5h3"/></g>`,
    busbar: `<g ${S}><path d="M3 7.5h18M3 12h18M3 16.5h18"/><rect x="8.5" y="5.6" width="7" height="3.8" rx="1.2" fill="currentColor"/><circle cx="6" cy="16.5" r="1.3" fill="currentColor"/><circle cx="18" cy="12" r="1.3" fill="currentColor"/></g>`,
    feeder: `<g ${S}><rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 12h8"/><circle cx="12" cy="12" r="2.6"/><path d="M12 8v1.4M12 14.6V16"/></g>`,
    vfd: `<g ${S}><rect x="4" y="4" width="16" height="16" rx="2.5"/><path d="M6.5 14.5c1.2 0 1.2-5 2.4-5s1.2 5 2.4 5 1.2-5 2.4-5 1.2 5 2.4 5"/></g>`,
    load: `<g ${S}><path d="M13.8 3.5 6.2 13.3h4.6l-.8 7.2 7.8-10h-4.8z"/></g>`,
    generator: `<g ${S}><circle cx="12" cy="12" r="8.5"/><path d="M12 7.2 9 12.4h3.2l-1 4.4 3.4-5.5h-3.1z"/></g>`,
    ats: `<g ${S}><circle cx="7.5" cy="12" r="3.2"/><circle cx="16.5" cy="12" r="3.2"/><path d="M10.7 12h2.6M12 8.5v-2M12 17.5v-2"/></g>`,
    ups: `<g ${S}><rect x="4" y="6" width="16" height="13" rx="2"/><path d="M8 3.5h8M12 9v3.5h-2l3.5 4.5v-3.2H16z"/></g>`,
    pv: `<g ${S}><path d="M4 18.5h16M12 18.5V9M8 9h8l1.8 6H6.2z"/><circle cx="12" cy="5.5" r="2.2"/><path d="M12 1.8v1M5.5 5.5l1.2.8M18.5 5.5l-1.2.8"/></g>`,
    inverter: `<g ${S}><rect x="4" y="4" width="16" height="16" rx="2.5"/><path d="M6 9h12M6 15h12"/><path d="M7 12h3l1.5-2 2.2 4 1.5-2h1.8"/></g>`,
    storage: `<g ${S}><rect x="4" y="7" width="16" height="12" rx="2.5"/><path d="M7.5 4.5h9"/><path d="M12 8.5 9.5 12.8h2.8l-.8 3.7 3.2-4.6h-2.7z"/></g>`,
    meter: `<g ${S}><rect x="4.5" y="4.5" width="15" height="15" rx="2.5"/><path d="M8 15.5a4.5 4.5 0 1 1 8 0"/><path d="m12 13.8 2.3-3.3"/><path d="M8 18.3h8"/></g>`,
    pump: `<g ${S}><circle cx="11.3" cy="12" r="7.2"/><circle cx="11.3" cy="12" r="1.7"/><path d="M11.3 10.3C10 7.9 7.8 7.2 6 8.4M12.6 13c2.2-1 4.3-.2 5.1 1.7M10.3 13.5c-1.2 2.1-3.4 2.8-5.2 1.9"/><path d="M18.5 12h2.2"/></g>`,
    tank: `<g ${S}><path d="M5.5 6.5c0-1.6 2.9-2.9 6.5-2.9s6.5 1.3 6.5 2.9v11c0 1.6-2.9 2.9-6.5 2.9s-6.5-1.3-6.5-2.9z"/><path d="M5.5 6.5c0 1.6 2.9 2.9 6.5 2.9s6.5-1.3 6.5-2.9"/><path d="M5.8 13.2c1.8 1.1 3.6-.8 5.5-.2s3 1.8 5.6.8"/></g>`,
    manifold: `<g ${S}><path d="M3 9h18M3 15h18"/><path d="M7 6v12M12 6v12M17 6v12"/></g>`,
    chiller: `<g ${S}><rect x="3.5" y="5.5" width="17" height="13" rx="2.5"/><path d="M12 8v8M8.5 9.6l7 4.8M15.5 9.6l-7 4.8"/><circle cx="7" cy="16" r=".8" fill="currentColor"/><circle cx="17" cy="16" r=".8" fill="currentColor"/></g>`,
    cooling_tower: `<g ${S}><path d="M7 5h10l3.2 15H3.8z"/><circle cx="12" cy="12.5" r="2.1"/><path d="M12 10.4V8.2M14.1 12.5h2.2M9.9 12.5H7.7M13.5 11l1.6-1.6M10.5 14l-1.6 1.6M13.5 14l1.6 1.6M10.5 11 8.9 9.4"/></g>`,
    valve: `<g ${S}><path d="M4 7.5v9l8-4.5zM20 7.5v9l-8-4.5z"/><path d="M12 12V6.5M9 6.5h6"/></g>`,
    fan: `<g ${S}><circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="1.5"/><path d="M12 10.5c.2-3.3 1.6-4.7 3.6-4.4 1.9.4 2.3 2.6.5 4.1M13.5 12c3.2.8 4.2 2.5 3.4 4.4-.8 1.8-3 1.8-4.1-.1M11 13.3c-1.4 3-3.2 3.7-4.8 2.6-1.6-1.1-1.2-3.3.9-4"/></g>`,
    motor: `<g ${S}><circle cx="12" cy="12" r="8.5"/><path d="M8.2 15V9.2l3.8 4.4 3.8-4.4V15"/></g>`,
    sensor_pressure: `<g ${S}><circle cx="12" cy="12" r="8.2"/><path d="M12 12l3.8-3.8"/><circle cx="12" cy="12" r="1.3" fill="currentColor"/><path d="M7 15.5c1.2-1 2.4-1.4 3.6-1.2"/></g>`,
    sensor_temp: `<g ${S}><path d="M10 14.2V5.8a2.2 2.2 0 0 1 4.4 0v8.4a4.2 4.2 0 1 1-4.4 0z"/><path d="M12.2 15.8V9.5"/><circle cx="12.2" cy="18" r="1.5" fill="currentColor"/></g>`,
    sensor_level: `<g ${S}><rect x="5" y="4" width="14" height="16" rx="2.5"/><path d="M5 14c1.8-1.4 3.2.8 4.8.2s2.6-1.6 4.2-.8 2.2.6 3 .2"/><circle cx="12" cy="17" r="1" fill="currentColor"/></g>`,
    flowmeter: `<g ${S}><circle cx="12" cy="12" r="8.5"/><path d="M8 12h8M13.5 9.5 16 12l-2.5 2.5"/><path d="M4 7.5 6 9M20 16.5 18 15"/></g>`,
    plc: `<g ${S}><rect x="3.5" y="6" width="17" height="12" rx="2"/><path d="M6.5 6V4M10 6V4M14 6V4M17.5 6V4M7 10h2M11 10h2M15 10h2M7 13h2M11 13h2M15 13h2"/><path d="M6.5 18v2M10 18v2M14 18v2M17.5 18v2"/></g>`,
    gateway: `<g ${S}><rect x="4" y="13" width="16" height="7" rx="2"/><path d="M8 16.5h.01M11 16.5h.01"/><path d="M8.5 9.5a5 5 0 0 1 7 0M6 6.5a8.5 8.5 0 0 1 12 0"/></g>`,
    generic: `<g ${S}><rect x="4" y="4" width="16" height="16" rx="3"/><circle cx="12" cy="12" r="3"/><path d="M12 4v3M12 17v3M4 12h3M17 12h3"/></g>`
  };
  const ALIAS = {
    incoming: 'incoming', transformer: 'transformer', busbar: 'busbar', feeder: 'feeder', vfd: 'vfd', load: 'load',
    generator: 'generator', ats: 'ats', ups: 'ups', pv: 'pv', inverter: 'inverter', storage: 'storage', meter: 'meter',
    pump: 'pump', tank: 'tank', manifold: 'manifold', chiller: 'chiller', cooling_tower: 'cooling_tower', valve: 'valve',
    fan: 'fan', motor: 'motor', sensor_pressure: 'sensor_pressure', sensor_temp: 'sensor_temp', sensor_level: 'sensor_level',
    flowmeter: 'flowmeter', plc: 'plc', gateway: 'gateway', generic: 'generic'
  };
  function icon(name, size = 18, cls = '') {
    const key = I[name] ? name : (ALIAS[name] || 'generic');
    const inner = I[key] || I.generic;
    return `<svg class="zi ${cls}" width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true">${inner}</svg>`;
  }
  window.ZI = { icon, has: (n) => !!I[n] };
})();
