/**
 * MSNR Trading Terminal — Frontend JavaScript Engine
 * Bounded Formation Rays, Candlestick Markers & Level Inspector
 */

document.addEventListener("DOMContentLoaded", () => {
  // MASTER SWITCHES — mirrors config/settings.py.
  const INDICATORS_ENABLED = false;
  const TS_ENABLED = true;
  const SR_ENABLED = true;
  const QM_ENABLED = true;
  const OCL_ENABLED = true;
  const APEX_ENABLED = true;
  const IDM_ENABLED = true;
  const BOS_ENABLED = true;
  const FVG_ENABLED = true;
  const IFVG_ENABLED = true;
  const OB_ENABLED = true;
  const TL_ENABLED = true;
  const LIQ_ENABLED = true;
  const CRT_ENABLED = true;
  const LUAP_SMC_ENABLED = true;
  // Agent autostart default — mirrors config/settings.py's AGENT_ENABLED gate.
  // false means the runtime is armed only by the panel toggle / settings tab,
  // never on page load. (The store gate stays authoritative server-side.)
  const AGENT_ENABLED = false;

  if (window.lucide) {
    lucide.createIcons();
  }

  // State Management
  const state = {
    symbol: "XAUUSDm",
    timeframe: "D1",
    chartType: "candles",
    inspectMode: "custom", // default: clean candles, everything off
    freshness: "all",
    indicators: {
      sr: false,
      ocl: false,
      qm: false,
      apex: false,
      ts: false,
      idm: false,
      bos: false,
      fvg: false,
      ifvg: false,
      ob: false,
      tl: false,
      liq: false,
      crt: false,
      luap_smc: LUAP_SMC_ENABLED
    },
    candles: [],
    levels: [],
    account: null,
    positions: [],
    pendingOrders: [],
    currentPrice: 0,
    priceLines: [],
    customRaySeries: [], // Array of lineSeries used for finite bounded rays
    focusedLevelKey: null,
    renderedLevelKeys: [],
    chartLabels: [], // HTML overlay tags pinned to line midpoints / right ends
    agentDrawings: [], // Agent-authored annotations {id, type, timeframe, points, style, text, reason}
    agentDrawingPreviews: [], // transient chart-tool previews, independent of persisted drawing polls
    agentDrawingLock: false, // when true, drawings from other timeframes stay visible
  };

  // Bars per timeframe: intraday needs more bars to cover the same past.
  const TF_BARS = {
    MN1: 100, MN: 100, W1: 300, D1: 100,
    H4: 500, H2: 500, H1: 500,
    M15: 2000, M30: 2000, M45: 800, M5: 1000, M3: 1000, M1: 1000,
  };
  const tfBars = () => TF_BARS[state.timeframe] || 300;

  // Initial candle density for the agentic chart. Keep the larger data window
  // above for exact OHLC/index lookups, but show a readable recent slice by
  // default. Faster timeframes get a modestly wider context window.
  const AGENT_VISIBLE_BARS = {
    MN1: 80, MN: 80, W1: 100, D1: 100,
    H4: 120, H2: 140, H1: 300,
    M45: 180, M30: 180, M15: 180,
    M5: 200, M3: 200, M1: 200,
  };
  const agentVisibleBars = () => AGENT_VISIBLE_BARS[state.timeframe] || 120;
  const applyAgentDefaultTimeRange = (count) => {
    const visibleBars = Math.min(count, agentVisibleBars());
    const rightGridMargin = visibleBars * 3 / 10;
    chart.timeScale().applyOptions({ rightOffset: rightGridMargin });
    chart.timeScale().setVisibleLogicalRange({
      from: Math.max(-1, count - visibleBars),
      to: count - 1 + rightGridMargin,
    });
  };

  let refreshSequence = 0;
  let activeRefreshController = null;
  let lastChartContext = "";

  // DOM Elements
  const symbolSelect = document.getElementById("symbolSelect");
  const livePriceDisplay = document.getElementById("livePriceDisplay");
  const tfButtons = document.querySelectorAll(".tf-btn");
  const tfMoreBtn = document.getElementById("tfMoreBtn");
  const tfDropdownMenu = document.getElementById("tfDropdownMenu");
  const btnCandles = document.getElementById("btnCandles");
  const btnLine = document.getElementById("btnLine");
  const btnRefresh = document.getElementById("btnRefresh");
  const btnResetZoom = document.getElementById("btnResetZoom");
  const btnSettings = document.getElementById("btnSettings");
  const brandSection = document.getElementById("brandSection");
  const settingsDrawer = document.getElementById("settingsDrawer");
  const settingsBackdrop = document.getElementById("settingsBackdrop");
  const btnCloseSettings = document.getElementById("btnCloseSettings");
  const modulesList = document.getElementById("modulesList");
  const modulesCountBadge = document.getElementById("modulesCountBadge");
  const btnModulesAll = document.getElementById("btnModulesAll");
  const btnModulesNone = document.getElementById("btnModulesNone");
  // Agent indicator-families knob (settings tab): which families the chart
  // agent is offered at all — schema, validation, fetches and prompt guide.
  const familiesList = document.getElementById("familiesList");
  const familiesCountBadge = document.getElementById("familiesCountBadge");
  // Agent panel + chat (all optional — the drawer degrades gracefully if absent)
  const btnAgent = document.getElementById("btnAgent");
  const agentDrawer = document.getElementById("agentDrawer");
  const agentBackdrop = document.getElementById("agentBackdrop");
  const agentRenderModal = document.getElementById("agentRenderModal");
  const agentRenderModalImage = document.getElementById("agentRenderModalImage");
  const btnCloseAgentRenderModal = document.getElementById("btnCloseAgentRenderModal");
  const btnCloseAgent = document.getElementById("btnCloseAgent");
  const agentEnableToggle = document.getElementById("agentEnableToggle");
  const agentMode = document.getElementById("agentMode");
  const agentModel = document.getElementById("agentModel");
  const agentRunDot = document.getElementById("agentRunDot");
  const agentRunState = document.getElementById("agentRunState");
  const btnAgentPause = document.getElementById("btnAgentPause");
  const btnAgentRunNow = document.getElementById("btnAgentRunNow");
  const btnAgentResetContext = document.getElementById("btnAgentResetContext");
  const agentError = document.getElementById("agentError");
  const agentView = document.getElementById("agentView");
  const agentThesis = document.getElementById("agentThesis");
  const agentSubs = document.getElementById("agentSubs");
  const agentSubsCountBadge = document.getElementById("agentSubsCountBadge");
  const agentPins = document.getElementById("agentPins");
  const agentPinsCountBadge = document.getElementById("agentPinsCountBadge");
  const agentProposals = document.getElementById("agentProposals");
  const agentProposalsCountBadge = document.getElementById("agentProposalsCountBadge");
  const agentBudget = document.getElementById("agentBudget");
  const agentTurns = document.getElementById("agentTurns");
  const agentActivity = document.getElementById("agentActivity");
  const agentRender = document.getElementById("agentRender");
  const agentChatInput = document.getElementById("agentChatInput");
  const btnAgentSend = document.getElementById("btnAgentSend");
  const btnAgentChat = document.getElementById("btnAgentChat");
  const agentChatSlider = document.getElementById("agentChatSlider");
  const agentChatSliderClose = document.querySelector("[data-agent-chat-close]");
  const btnAgentChatClose = document.getElementById("btnAgentChatClose");
  const btnAgentChatClear = document.getElementById("btnAgentChatClear");
  const agentChatInputSlider = document.getElementById("agentChatInputSlider");
  const btnAgentSendSlider = document.getElementById("btnAgentSendSlider");
  const agentChatMessages = document.getElementById("agentChatMessages");
  const connectionStatus = document.getElementById("connectionStatus");
  const connectionStatusText = connectionStatus ? connectionStatus.querySelector(".status-text") : null;
  // Only real chart-mode pills carry data-mode. Drawer action buttons (settings
  // "Enable all"/"Disable all", agent Pause/Run now/Send) use .action-pill so the
  // binding below can never touch chart-mode state.
  const modePills = document.querySelectorAll(".mode-pill[data-mode]");
  const segButtons = document.querySelectorAll(".seg-btn");
  
  const toggleSR = document.getElementById("toggleSR");
  const toggleOCL = document.getElementById("toggleOCL");
  const toggleQM = document.getElementById("toggleQM");
  const toggleApex = document.getElementById("toggleApex");
  const toggleTS = document.getElementById("toggleTS");
  const toggleIDM = document.getElementById("toggleIDM");
  const toggleBOS = document.getElementById("toggleBOS");
  const toggleFVG = document.getElementById("toggleFVG");
  const toggleIFVG = document.getElementById("toggleIFVG");
  const toggleOB = document.getElementById("toggleOB");
  const toggleTL = document.getElementById("toggleTL");
  const toggleLIQ = document.getElementById("toggleLIQ");
  const toggleCRT = document.getElementById("toggleCRT");
  const toggleLUAP_SMC = document.getElementById("toggleLUAP_SMC");
  
  const overlaySymbol = document.getElementById("overlaySymbol");
  const overlayTF = document.getElementById("overlayTF");
  const overlayActiveCount = document.getElementById("overlayActiveCount");
  const levelsTableBody = document.getElementById("levelsTableBody");
  const chartContainer =
    document.getElementById("tvChartContainer") ||
    document.getElementById("agentChartContainer");
  const labelLayer =
    document.getElementById("chartLabelLayer") ||
    document.getElementById("labelLayer");
  const agentChartViewport = document.getElementById("agentChartViewport");
  const agentChartSurface = document.getElementById("agentChartSurface");

  // Account & Positions elements
  const accEquity = document.getElementById("accEquity");
  const accLeverage = document.getElementById("accLeverage");
  const positionsTableBody = document.getElementById("positionsTableBody");

  // Initialize TradingView Lightweight Chart
  // The agentic dashboard (/agenticdashboard) portrays a light, indicator-style
  // chart to match the reference renders; the main dashboard keeps the dark
  // theme. Scope this strictly to the agentic page so the main UI is untouched.
  const isAgenticPage = !!document.getElementById("agentChartContainer");
  const chartBg = isAgenticPage ? "#ffffff" : "#121418";
  const chartText = isAgenticPage ? "#111827" : "#9aa5b5";
  const chartGrid = isAgenticPage ? "#e5e7eb" : "#1e222b";
  const chartScale = isAgenticPage ? "#e5e7eb" : "#2b313d";
  const candleUp = isAgenticPage ? "#ffffff" : "#089981";
  const candleDown = isAgenticPage ? "#000000" : "#f23645";
  let agentExplicitPriceRange = null;

  const chart = LightweightCharts.createChart(chartContainer, {
    layout: {
      background: { color: chartBg },
      textColor: chartText,
      fontFamily: "'Inter', -apple-system, sans-serif",
      fontSize: 11,
    },
    grid: {
      vertLines: { color: chartGrid, style: 2 },
      horzLines: { color: chartGrid, style: 2 },
    },
    crosshair: {
      mode: LightweightCharts.CrosshairMode.Normal,
      vertLine: {
        color: isAgenticPage ? "rgba(0,0,0,0)" : "#00e5ff",
        visible: !isAgenticPage,
        width: 1,
        style: 3,
        // Keep the native axis badge visible on the agentic chart while its
        // crosshair strokes are drawn by the clipped HTML overlay below.
        labelVisible: true,
        labelBackgroundColor: isAgenticPage ? "#000000" : "#00e5ff",
      },
      horzLine: {
        color: isAgenticPage ? "rgba(0,0,0,0)" : "#00e5ff",
        visible: !isAgenticPage,
        width: 1,
        style: 3,
        labelVisible: true,
        labelBackgroundColor: isAgenticPage ? "#000000" : "#00e5ff",
      },
    },
    rightPriceScale: {
      borderColor: chartScale,
      autoScale: true,
      scaleMargins: {
        top: isAgenticPage ? (1 / 25) : 0.1,
        bottom: isAgenticPage ? (5 / 25) : 0.1,
      },
    },
    timeScale: {
      borderColor: chartScale,
      timeVisible: true,
      secondsVisible: false,
      rightOffset: isAgenticPage ? 0 : 3,
    },
  });

  const candleSeries = chart.addCandlestickSeries({
    upColor: candleUp,
    downColor: candleDown,
    borderVisible: true,
    borderUpColor: isAgenticPage ? "#000000" : candleUp,
    borderDownColor: isAgenticPage ? "#000000" : candleDown,
    priceLineColor: isAgenticPage ? "#000000" : candleUp,
    wickUpColor: isAgenticPage ? "#000000" : candleUp,
    wickDownColor: candleDown,
    autoscaleInfoProvider: original => {
      if (isAgenticPage && agentExplicitPriceRange) {
        return {
          priceRange: { minValue: agentExplicitPriceRange.low, maxValue: agentExplicitPriceRange.high },
          margins: { above: 0, below: 0 },
        };
      }
      return original();
    },
  });

  const lineSeries = chart.addLineSeries({
    color: isAgenticPage ? "#000000" : "#00e5ff",
    lineWidth: 2,
    autoscaleInfoProvider: original => {
      if (isAgenticPage && agentExplicitPriceRange) {
        return { priceRange: { minValue: agentExplicitPriceRange.low, maxValue: agentExplicitPriceRange.high }, margins: { above: 0, below: 0 } };
      }
      return original();
    },
    crosshairMarkerVisible: true,
    crosshairMarkerBackgroundColor: isAgenticPage ? "#000000" : "#00e5ff",
    crosshairMarkerBorderColor: isAgenticPage ? "#000000" : "#00e5ff",
    visible: false,
  });
  const turningPointSeries = chart.addLineSeries({
    color: isAgenticPage ? "#000000" : "#00e5ff",
    lineVisible: false,
    lineWidth: 1,
    pointMarkersVisible: true,
    pointMarkersRadius: 3,
    crosshairMarkerVisible: false,
    priceLineVisible: false,
    lastValueVisible: false,
    visible: false,
  });
  const activeChartSeries = () => state.chartType === "line" ? lineSeries : candleSeries;
  const resetAgentPriceRange = () => {
    if (!isAgenticPage) return;
    agentExplicitPriceRange = null;
    chart.applyOptions({ rightPriceScale: { autoScale: true, scaleMargins: { top: 1 / 25, bottom: 5 / 25 } } });
    if (state.candles.length) candleSeries.setData(state.candles);
  };
  const setAgentPriceRange = (low, high, visibleRangeOverride = null) => {
    if (!isAgenticPage || !state.candles.length || !Number.isFinite(low) || !Number.isFinite(high) || low >= high) {
      throw new Error("price range is invalid");
    }
    const visible = visibleRangeOverride || chart.timeScale().getVisibleLogicalRange();
    agentExplicitPriceRange = { low, high };
    chart.applyOptions({ rightPriceScale: { autoScale: true, scaleMargins: { top: 0, bottom: 0 } } });
    candleSeries.setData(state.candles);
    if (visible) chart.timeScale().setVisibleLogicalRange(visible);
  };

  function setConnectionStatus(kind, label, title) {
    if (!connectionStatus) return;
    connectionStatus.classList.remove("live", "loading", "error", "stale");
    connectionStatus.classList.add(kind);
    if (connectionStatusText) {
      connectionStatusText.textContent = label;
    }
    connectionStatus.title = title || label;
  }

  function syncChartSeriesVisibility() {
    const showCandles = state.chartType !== "line";
    const showLine = state.chartType === "line";

    candleSeries.applyOptions({ visible: showCandles });
    lineSeries.applyOptions({ visible: showLine });
    turningPointSeries.applyOptions({ visible: isAgenticPage && showLine });
  }

  function confirmedLineTurns(candles = state.candles) {
    const turns = [];
    // Require a full candle after the candidate. The final loaded candle may
    // still be forming, so it cannot confirm the preceding turn.
    for (let i = 1; i < candles.length - 2; i++) {
      const previous = Number(candles[i - 1].close);
      const value = Number(candles[i].close);
      const next = Number(candles[i + 1].close);
      if (value > previous && value >= next) {
        turns.push({ index: candles.length - 1 - i, time: candles[i].time, price: value, kind: "high" });
      } else if (value < previous && value <= next) {
        turns.push({ index: candles.length - 1 - i, time: candles[i].time, price: value, kind: "low" });
      }
    }
    return turns;
  }

  // dot_index is local to the visible line-chart viewport: zero is the
  // newest visible turning point, increasing toward older points.
  function visibleLineTurns(visibleIndexMin, visibleIndexMax) {
    return confirmedLineTurns()
      .filter(point => point.index >= visibleIndexMin && point.index <= visibleIndexMax)
      .sort((a, b) => a.index - b.index)
      .map((point, dot_index) => ({
        dot_index,
        candle_index: point.index,
        price: point.price,
        close: point.price,
        time: point.time,
        turn_type: point.kind,
      }));
  }

  // =========================================================================
  // On-chart HTML label layer (mid-line pills like TradingView drawings).
  // Markers can only sit above/below bars, so line labels ("daily rejection",
  // "LONG 2.4R", "TP"...) are absolutely-positioned pills re-pinned on every
  // pan/zoom via timeToCoordinate/priceToCoordinate.
  // Label: { tBar, price, text, cls, align: 'mid' | 'right' }
  // =========================================================================

  function pushLabel(tBar, price, text, cls, align, fontSize, color, opacity) {
    state.chartLabels.push({ tBar, price, text, cls: cls || "", align: align || "mid", fontSize, color, opacity });
  }

  function clearLabels() {
    state.chartLabels = [];
    if (labelLayer) {
      if (agentDrawingSvg && agentDrawingSvg.parentElement === labelLayer) agentDrawingSvg.remove();
      labelLayer.innerHTML = "";
      if (agentDrawingSvg) labelLayer.appendChild(agentDrawingSvg);
    }
  }

  // Nearest candle at or before a timestamp (mid-segment anchors must be real bars).
  function barAtOrBefore(ts) {
    if (!state.candles || state.candles.length === 0) return null;
    let lo = state.candles[0].time;
    if (ts <= lo) return lo;
    let best = lo;
    for (let i = 0; i < state.candles.length; i++) {
      if (state.candles[i].time <= ts) best = state.candles[i].time;
      else break;
    }
    return best;
  }

  function timeToChartCoordinate(ts) {
    const target = Number(ts);
    if (!Number.isFinite(target) || !state.candles || !state.candles.length) return null;
    try {
      const exact = chart.timeScale().timeToCoordinate(target);
      if (exact != null) return exact;
    } catch (_) {}
    const candles = state.candles;
    let lo = 0, hi = candles.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (candles[mid].time < target) lo = mid + 1;
      else hi = mid;
    }
    const left = Math.max(0, Math.min(candles.length - 1, lo - 1));
    const right = Math.max(0, Math.min(candles.length - 1, lo));
    if (left === right) {
      const neighbor = left === 0 ? 1 : left - 1;
      if (!candles[neighbor]) return null;
      const x0 = chart.timeScale().timeToCoordinate(candles[left].time);
      const x1 = chart.timeScale().timeToCoordinate(candles[neighbor].time);
      if (x0 == null || x1 == null || candles[left].time === candles[neighbor].time) return x0;
      return x0 + (target - candles[left].time) * (x0 - x1) / (candles[left].time - candles[neighbor].time);
    }
    const x0 = chart.timeScale().timeToCoordinate(candles[left].time);
    const x1 = chart.timeScale().timeToCoordinate(candles[right].time);
    if (x0 == null || x1 == null || candles[right].time === candles[left].time) return null;
    return x0 + (target - candles[left].time) * (x1 - x0) / (candles[right].time - candles[left].time);
  }

  function renderOverlayLabels() {
    if (!labelLayer || !state.candles || state.candles.length === 0) return;
    // Rebuild DOM only when the label set changed (flag set by renderers).
    if (!renderOverlayLabels._dirty) {
      // Still re-pin positions on view change using existing nodes.
      const nodes = labelLayer.querySelectorAll(".chart-tag");
      for (let i = 0; i < nodes.length && i < state.chartLabels.length; i++) {
        pinLabelNode(nodes[i], state.chartLabels[i]);
      }
      resolveAgentLabelCollisions();
      return;
    }
    renderOverlayLabels._dirty = false;
    if (agentDrawingSvg && agentDrawingSvg.parentElement === labelLayer) agentDrawingSvg.remove();
    labelLayer.innerHTML = "";
    if (agentDrawingSvg) labelLayer.appendChild(agentDrawingSvg);
    const frag = document.createDocumentFragment();
    state.chartLabels.forEach((lb) => {
      const el = document.createElement("div");
      el.className = ("chart-tag" + (lb.align === "right" ? " tag-right" : "") + " " + lb.cls).trim();
      el.textContent = lb.text;
      if (lb.fontSize) el.style.fontSize = `${lb.fontSize}px`;
      if (lb.color) el.style.color = lb.color;
      if (lb.opacity != null) el.style.opacity = String(lb.opacity);
      frag.appendChild(el);
      pinLabelNode(el, lb);
    });
    labelLayer.appendChild(frag);
    // Measure after insertion so edge labels can stay inside the plot bounds.
    const labelNodes = labelLayer.querySelectorAll(".chart-tag");
    for (let i = 0; i < labelNodes.length && i < state.chartLabels.length; i++) {
      pinLabelNode(labelNodes[i], state.chartLabels[i]);
    }
    resolveAgentLabelCollisions();
  }

  function pinLabelNode(el, lb) {
    let x = null;
    try {
      x = timeToChartCoordinate(lb.tBar);
    } catch (e) { x = null; }
    let y = null;
    try {
      y = activeChartSeries().priceToCoordinate(lb.price);
    } catch (e) { y = null; }
    if (x === null || x === undefined || y === null || y === undefined) {
      el.style.display = "none";
      return;
    }
    // Historical anchors can map well outside the currently visible chart.
    // Keep their HTML labels clipped to the plot just as the canvas series are.
    if (isAgenticPage && (x < 0 || x > chart.timeScale().width() || y < 0 || y > chartContainer.clientHeight)) {
      el.style.display = "none";
      return;
    }
    el.style.display = "block";
    let anchorX = x;
    if (isAgenticPage && el.offsetWidth > 0) {
      const margin = el.offsetWidth / 2 + 3;
      anchorX = Math.max(margin, Math.min(chart.timeScale().width() - margin, x));
    }
    if (lb.align === "along-line" && lb.lineA && lb.lineB) {
      const x1 = timeToChartCoordinate(lb.lineA.time), x2 = timeToChartCoordinate(lb.lineB.time);
      const y1 = activeChartSeries().priceToCoordinate(lb.lineA.price), y2 = activeChartSeries().priceToCoordinate(lb.lineB.price);
      if ([x1, x2, y1, y2].every(Number.isFinite)) {
        let angle = Math.atan2(y2 - y1, x2 - x1) * 180 / Math.PI;
        if (angle > 90) angle -= 180;
        if (angle < -90) angle += 180;
        el.style.transform = `translate(${anchorX}px, ${y}px) translate(-50%, -50%) rotate(${angle}deg)`;
        return;
      }
    }
    el.style.transform = lb.align === "inside-right"
      ? `translate(${x}px, ${y}px) translate(-100%, -50%)`
      : lb.align === "right"
      ? `translate(${anchorX + 8}px, ${y + Number(el.dataset.agentOffsetY || 0)}px) translateY(-50%)`
      : lb.align === "above"
        ? `translate(${anchorX}px, ${y + Number(el.dataset.agentOffsetY || 0)}px) translate(-50%, -100%)`
        : `translate(${anchorX}px, ${y + Number(el.dataset.agentOffsetY || 0)}px) translate(-50%, -50%)`;
  }

  function resolveAgentLabelCollisions() {
    if (!isAgenticPage || !labelLayer) return;
    const allLabels = Array.from(labelLayer.querySelectorAll(".chart-tag"));
    const placed = [];
    allLabels.forEach((el, index) => {
      if (!el.classList.contains("agent-line-text") && !el.classList.contains("agent-box-text")) return;
      const lb = state.chartLabels[index];
      if (!lb) return;
      let offset = 0;
      for (let attempt = 0; attempt < 12; attempt++) {
        el.dataset.agentOffsetY = String(offset);
        pinLabelNode(el, lb);
        const box = el.getBoundingClientRect();
        if (!placed.some((other) => box.left < other.right && box.right > other.left && box.top < other.bottom && box.bottom > other.top)) break;
        offset -= box.height + 2;
      }
      const finalBox = el.getBoundingClientRect();
      if (finalBox.top < labelLayer.getBoundingClientRect().top) el.style.display = "none";
      else placed.push(finalBox);
    });
  }

  function markLabelsDirty() {
    renderOverlayLabels._dirty = true;
  }

  // Re-pin HTML labels on every pan/zoom (positions depend on the view).
  try {
    chart.timeScale().subscribeVisibleLogicalRangeChange(() => {
      renderOverlayLabels();
      if (isAgenticPage) renderAgentDrawings();
    });
  } catch (e) {}

  const AGENT_CHART_WIDTH = 1536;
  const AGENT_CHART_HEIGHT = 864;
  let agentChartViewId = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`;
  const tagAgentChartAxisCanvases = () => {
    if (!isAgenticPage) return;
    chartContainer.querySelectorAll("canvas").forEach((canvas) => {
      const priceAxis = canvas.clientWidth <= 80 && canvas.clientHeight > 100;
      const timeAxis = canvas.clientHeight <= 80 && canvas.clientWidth > 100;
      canvas.classList.toggle("agent-price-axis-canvas", priceAxis);
      canvas.classList.toggle("agent-time-axis-canvas", timeAxis);
    });
  };
  function resizeAgentChartFrame() {
    if (isAgenticPage && agentChartViewport && agentChartSurface) {
      const scale = Math.min(agentChartViewport.clientWidth / AGENT_CHART_WIDTH, agentChartViewport.clientHeight / AGENT_CHART_HEIGHT);
      agentChartSurface.style.transform = `scale(${scale || 1})`;
      chart.resize(AGENT_CHART_WIDTH, AGENT_CHART_HEIGHT);
      tagAgentChartAxisCanvases();
      return;
    }
    chart.resize(chartContainer.clientWidth, chartContainer.clientHeight);
  }
  window.addEventListener("resize", resizeAgentChartFrame);
  resizeAgentChartFrame();

  if (isAgenticPage) {
    const nextViewId = () => (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`;
    chart.timeScale().subscribeVisibleLogicalRangeChange(() => { agentChartViewId = nextViewId(); });
    if (labelLayer) {
      labelLayer.style.overflow = "hidden";
      labelLayer.style.contain = "layout paint";
    }
    if (agentChartSurface) {
      agentChartSurface.style.overflow = "hidden";
      agentChartSurface.style.contain = "layout paint";
    }
    const pointFromPixel = (point) => {
      const x = Number(point && point.x), y = Number(point && point.y);
      if (!Number.isFinite(x) || !Number.isFinite(y) || x < 0 || y < 0 || x >= AGENT_CHART_WIDTH || y >= AGENT_CHART_HEIGHT) throw new Error("point is outside the chart screenshot");
      const logical = chart.timeScale().coordinateToLogical(x);
      const price = activeChartSeries().coordinateToPrice(y);
      if (logical == null || price == null || !Number.isFinite(Number(price))) throw new Error("point does not map to visible chart data");
      const candles = state.candles || [];
      const barIndex = Math.max(0, Math.min(candles.length - 1, Math.round(logical)));
      const index = candles.length - 1 - barIndex;
      const candle = candles[barIndex];
      if (!candle) throw new Error("chart has no candle at that point");
      return { time: candle.time, price: Number(price) };
    };
    let agentCrosshairPixel = null;
    const chartPlotHeight = () => {
      const canvas = Array.from(chartContainer.querySelectorAll("canvas"))
        .filter(item => item.width > AGENT_CHART_WIDTH / 2 && item.height > AGENT_CHART_HEIGHT / 2)
        .sort((a, b) => a.height - b.height)[0];
      if (!canvas || !canvas.width) return Math.max(1, chartContainer.clientHeight - 28);
      return canvas.height * chart.timeScale().width() / canvas.width;
    };
    const agentCrosshairVertical = document.createElement("div");
    const agentCrosshairHorizontal = document.createElement("div");
    Object.assign(agentCrosshairVertical.style, {
      position: "absolute", top: "0", width: "0", borderLeft: "1px dashed #111111",
      opacity: "0.8", pointerEvents: "none", zIndex: "11", display: "none",
    });
    Object.assign(agentCrosshairHorizontal.style, {
      position: "absolute", left: "0", height: "0", borderTop: "1px dashed #111111",
      opacity: "0.8", pointerEvents: "none", zIndex: "11", display: "none",
    });
    agentChartSurface.appendChild(agentCrosshairVertical);
    agentChartSurface.appendChild(agentCrosshairHorizontal);
    const setAgentCrosshairPixel = (x, y) => {
      agentCrosshairPixel = { x, y };
      agentCrosshairVertical.style.left = `${x}px`;
      agentCrosshairVertical.style.height = `${chartPlotHeight()}px`;
      agentCrosshairHorizontal.style.top = `${y}px`;
      agentCrosshairHorizontal.style.width = `${chart.timeScale().width()}px`;
      const frame = agentChartSurface.getBoundingClientRect();
      const scale = frame.width / Math.max(1, agentChartSurface.clientWidth);
      const screenPixel = 1 / Math.max(scale, 0.01);
      agentCrosshairVertical.style.borderLeftWidth = `${screenPixel}px`;
      agentCrosshairVertical.style.transform = `translateX(${-screenPixel / 2}px)`;
      agentCrosshairHorizontal.style.borderTopWidth = `${screenPixel}px`;
      agentCrosshairHorizontal.style.transform = `translateY(${-screenPixel / 2}px)`;
      agentCrosshairVertical.style.display = "block";
      agentCrosshairHorizontal.style.display = "block";
    };
    const hideAgentCrosshair = () => {
      agentCrosshairPixel = null;
      agentCrosshairVertical.style.display = "none";
      agentCrosshairHorizontal.style.display = "none";
    };
    const coordinateMap = viewId => {
      const candles = state.candles || [];
      const range = chart.timeScale().getVisibleLogicalRange();
      const width = chart.timeScale().width();
      const height = chartPlotHeight();
      const first = candles.length
        ? Math.max(0, Math.min(candles.length - 1, Math.ceil(range ? range.from : 0))) : 0;
      const last = candles.length
        ? Math.max(0, Math.min(candles.length - 1, Math.floor(range ? range.to : candles.length - 1))) : -1;
      const newestIndex = candles.length - 1;
      const newestX = newestIndex >= first && newestIndex <= last
        ? chart.timeScale().timeToCoordinate(candles[newestIndex].time) : null;
      const previousX = newestIndex > 0 && newestIndex - 1 >= first
        ? chart.timeScale().timeToCoordinate(candles[newestIndex - 1].time) : null;
      const yMarks = Array.from({ length: 9 }, (_, i) => {
        const y = Math.min(height - 1, height * i / 8);
        return { y, price: Number(activeChartSeries().coordinateToPrice(y)) };
      }).filter(mark => Number.isFinite(mark.price));
      const topPrice = Number(activeChartSeries().coordinateToPrice(0));
      const bottomPrice = Number(activeChartSeries().coordinateToPrice(height - 1));
      const visibleCandleCount = Math.max(0, last - first + 1);
      const pixelsPerCandle = newestX != null && previousX != null ? Math.abs(previousX - newestX) : null;
      const visiblePriceRange = Number.isFinite(topPrice) && Number.isFinite(bottomPrice)
        ? { low: Math.min(topPrice, bottomPrice), high: Math.max(topPrice, bottomPrice) } : null;
      const pixelsPerPriceUnit = visiblePriceRange && visiblePriceRange.high > visiblePriceRange.low
        ? (height - 1) / (visiblePriceRange.high - visiblePriceRange.low) : null;
      const visibleIndexMin = candles.length - 1 - last;
      const visibleIndexMax = candles.length - 1 - first;
      const cursor = agentCrosshairPixel ? (() => {
        const logical = chart.timeScale().coordinateToLogical(agentCrosshairPixel.x);
        const barIndex = Math.max(0, Math.min(candles.length - 1, Math.round(logical)));
        const index = candles.length - 1 - barIndex;
        const candle = candles[barIndex];
        const price = activeChartSeries().coordinateToPrice(agentCrosshairPixel.y);
        return candle && price != null
          ? { x: agentCrosshairPixel.x, y: agentCrosshairPixel.y, index, time: candle.time, price: Number(price) }
          : null;
      })() : null;
      return {
        view_id: viewId,
        chart_type: state.chartType,
        visible_index_range: [candles.length - 1 - last, candles.length - 1 - first],
        visible_candle_count: visibleCandleCount,
        visible_price_range: visiblePriceRange,
        pixels_per_candle: pixelsPerCandle,
        pixels_per_price_unit: pixelsPerPriceUnit,
        cursor: cursor ? { index: cursor.index, price: cursor.price } : null,
        ...(state.chartType === "line" ? {
          line_chart: {
            turning_point_rule: "confirmed three-candle close pivot; dot_index 0 is the newest visible dot, larger dot_index values are older; candle_index is the normal candle index; close is exact",
            view_id: viewId,
            dot_index_basis: "0 is the newest visible rendered turning-point dot; larger values are older; valid only for this view_id",
            candle_index_basis: "0 is the newest loaded candle; larger values are older",
            turning_points: visibleLineTurns(visibleIndexMin, visibleIndexMax),
          },
        } : {}),
      };
    };
    const centerCrosshair = () => {
      const candles = state.candles || [];
      if (!candles.length) throw new Error("chart has no candles to calibrate");
      const xCenter = chart.timeScale().width() / 2;
      const y = chartPlotHeight() / 2;
      const logical = chart.timeScale().coordinateToLogical(xCenter);
      const barIndex = Math.max(0, Math.min(candles.length - 1, Math.round(logical)));
      const index = candles.length - 1 - barIndex;
      const candle = candles[barIndex];
      const x = chart.timeScale().timeToCoordinate(candle.time);
      const price = activeChartSeries().coordinateToPrice(y);
      if (x == null || price == null) throw new Error("chart center could not be calibrated");
      chart.setCrosshairPosition(Number(price), candle.time, activeChartSeries());
      setAgentCrosshairPixel(x, y);
      return { index, time: candle.time, price: Number(price), x, y };
    };
    const syncHumanCrosshair = (event) => {
      const plotCanvas = Array.from(chartContainer.querySelectorAll("canvas"))
        .filter(canvas => canvas.width > AGENT_CHART_WIDTH / 2 && canvas.height > AGENT_CHART_HEIGHT / 2)
        .sort((a, b) => a.height - b.height)[0];
      if (!plotCanvas || !plotCanvas.clientWidth || !plotCanvas.clientHeight) {
        hideAgentCrosshair();
        return;
      }
      const rect = plotCanvas.getBoundingClientRect();
      const scaleX = rect.width / plotCanvas.clientWidth;
      const scaleY = rect.height / plotCanvas.clientHeight;
      if (!scaleX || !scaleY || event.clientX < rect.left || event.clientX > rect.right
          || event.clientY < rect.top || event.clientY > rect.bottom) {
        hideAgentCrosshair();
        return;
      }
      const x = (event.clientX - rect.left) / scaleX;
      const y = (event.clientY - rect.top) / scaleY;
      const candles = state.candles || [];
      const logical = chart.timeScale().coordinateToLogical(x);
      const price = activeChartSeries().coordinateToPrice(y);
      if (!candles.length || logical == null || price == null || !Number.isFinite(Number(price))) {
        hideAgentCrosshair();
        return;
      }
      const barIndex = Math.max(0, Math.min(candles.length - 1, Math.round(logical)));
      const candle = candles[barIndex];
      if (!candle) {
        hideAgentCrosshair();
        return;
      }
      setAgentCrosshairPixel(x, y);
      chart.setCrosshairPosition(Number(price), candle.time, activeChartSeries());
    };
    if (agentChartViewport) {
      // This bubbles after the chart's canvas handler. Correct the horizontal
      // price crosshair and exact-pixel vertical guide in the same input event.
      agentChartViewport.addEventListener("mousemove", syncHumanCrosshair);
      agentChartViewport.addEventListener("mouseleave", () => {
        hideAgentCrosshair();
        if (typeof chart.clearCrosshairPosition === "function") chart.clearCrosshairPosition();
      });
    }
    const resolveDataAnchor = point => {
      let index, price, dotIndex = null;
      if (point && point.dot_index != null) {
        if (Object.keys(point).some(key => key !== "dot_index")) {
          throw new Error("a dot anchor must contain dot_index only");
        }
        if (state.chartType !== "line") throw new Error("dot_index anchors require line-chart mode");
        const range = chart.timeScale().getVisibleLogicalRange();
        const candles = state.candles || [];
        const first = candles.length
          ? Math.max(0, Math.min(candles.length - 1, Math.ceil(range ? range.from : 0))) : 0;
        const last = candles.length
          ? Math.max(0, Math.min(candles.length - 1, Math.floor(range ? range.to : candles.length - 1))) : -1;
        const visible = visibleLineTurns(candles.length - 1 - last, candles.length - 1 - first);
        dotIndex = Number(point.dot_index);
        if (!Number.isInteger(dotIndex) || dotIndex < 0) throw new Error("dot_index must be a nonnegative visible line-chart dot index");
        const turn = visible.find(item => item.dot_index === dotIndex);
        if (!turn) throw new Error("dot_index is not in the current visible line-chart map; observe the latest chart first");
        index = turn.candle_index;
        price = turn.price;
      } else {
        if (!point || Object.keys(point).some(key => !["index", "candle_index", "price", "field"].includes(key))) {
          throw new Error("a candle anchor needs candle_index and price, or an index for cursor navigation");
        }
        if (point.candle_index != null) {
          if (state.chartType === "line") throw new Error("use dot_index for line-chart drawing anchors");
          index = Number(point.candle_index);
        } else {
          index = Number(point.index);
        }
      }
      if (!Number.isInteger(index) || index < 0 || index >= state.candles.length) {
        throw new Error("anchor needs a valid index from the current coordinate_map");
      }
      const candle = state.candles[state.candles.length - 1 - index];
      const field = String(point && point.field || "").toUpperCase();
      const fieldKey = { O: "open", H: "high", L: "low", C: "close" }[field];
      if (price == null) price = fieldKey ? Number(candle[fieldKey]) : Number(point && point.price);
      if (!Number.isFinite(price)) {
        throw new Error(fieldKey ? `candle ${index} has no finite ${field} value` : "anchor needs a finite exact price");
      }
      const x = chart.timeScale().timeToCoordinate(candle.time);
      const y = activeChartSeries().priceToCoordinate(price);
      if (x == null || y == null || x < 0 || x >= chart.timeScale().width() || y < 0 || y >= chartPlotHeight()) {
        throw new Error("anchor is outside the visible chart; inspect the latest coordinate_map");
      }
      return {
        pixel: { x, y },
        data: {
          index, candle_index: index, time: candle.time, price,
          ...(dotIndex == null ? {} : { dot_index: dotIndex, close: price }),
        },
      };
    };
    const animateCrosshair = async (a, b, drawingType = "") => {
      const start = { x: Number(a.x), y: Number(a.y) };
      const end = { x: Number(b.x), y: Number(b.y) };
      const svg = drawingType ? ensureAgentDrawingSvg() : null;
      let previewShape = null;
      if (svg && (drawingType === "draw_line" || drawingType === "draw_box")) {
        previewShape = document.createElementNS("http://www.w3.org/2000/svg", drawingType === "draw_line" ? "line" : "rect");
        previewShape.setAttribute("stroke", "#000000");
        previewShape.setAttribute("stroke-width", "1");
        previewShape.setAttribute("vector-effect", "non-scaling-stroke");
        previewShape.setAttribute("fill", drawingType === "draw_box" ? "rgba(0,0,0,0.05)" : "none");
        svg.appendChild(previewShape);
      }
      const paint = (ratio) => {
        const x = start.x + (end.x - start.x) * ratio;
        const y = start.y + (end.y - start.y) * ratio;
        const logical = chart.timeScale().coordinateToLogical(x);
        const price = activeChartSeries().coordinateToPrice(y);
        const candle = state.candles[Math.max(0, Math.min(state.candles.length - 1, Math.round(logical)))];
        if (candle && price != null) chart.setCrosshairPosition(Number(price), candle.time, activeChartSeries());
        setAgentCrosshairPixel(x, y);
        if (previewShape) {
          if (drawingType === "draw_line") {
            previewShape.setAttribute("x1", String(start.x)); previewShape.setAttribute("y1", String(start.y));
            previewShape.setAttribute("x2", String(x)); previewShape.setAttribute("y2", String(y));
          } else {
            previewShape.setAttribute("x", String(Math.min(start.x, x)));
            previewShape.setAttribute("y", String(Math.min(start.y, y)));
            previewShape.setAttribute("width", String(Math.max(1, Math.abs(x - start.x))));
            previewShape.setAttribute("height", String(Math.max(1, Math.abs(y - start.y))));
          }
        }
      };
      // Skip the animated preview when the tab isn't visible —
      // requestAnimationFrame is throttled/paused in background tabs and would
      // otherwise hang the drawing flow. Just render the final frame instead.
      if (document.visibilityState !== "visible") {
        paint(1);
        return previewShape;
      }

      // A short time-based animation adapts to the display refresh rate and
      // keeps the live chart responsive while the stroke follows the cursor.
      const durationMs = 200;
      const maxDurationMs = 5000;
      const startedAt = performance.now();
      paint(0);
      while (true) {
        const deadline = Math.max(0, startedAt + maxDurationMs - performance.now());
        const timestamp = await new Promise(resolve => {
          const timer = setTimeout(() => resolve(null), deadline);
          const raf = requestAnimationFrame(ts => { clearTimeout(timer); resolve(ts); });
        });
        if (timestamp === null) break;
        const progress = Math.min(1, Math.max(0, (timestamp - startedAt) / durationMs));
        const eased = 1 - Math.pow(1 - progress, 3);
        paint(eased);
        if (progress >= 1) break;
      }
      return previewShape;
    };
    const animateRange = async (from, to, setRange) => {
      // Skip animation in background tabs to avoid hanging on throttled
      // requestAnimationFrame — just render the final range immediately.
      if (document.visibilityState !== "visible") {
        setRange({ from: to.from, to: to.to });
        return;
      }

      const startedAt = performance.now();
      const durationMs = 180;
      const maxDurationMs = 5000;
      while (true) {
        const deadline = Math.max(0, startedAt + maxDurationMs - performance.now());
        const timestamp = await new Promise(resolve => {
          const timer = setTimeout(() => resolve(null), deadline);
          const raf = requestAnimationFrame(ts => { clearTimeout(timer); resolve(ts); });
        });
        if (timestamp === null) break;
        const progress = Math.min(1, Math.max(0, (timestamp - startedAt) / durationMs));
        const eased = 1 - Math.pow(1 - progress, 3);
        setRange({
          from: from.from + (to.from - from.from) * eased,
          to: from.to + (to.to - from.to) * eased,
        });
        if (progress >= 1) break;
      }
    };
    const visiblePriceBounds = () => {
      const height = chartPlotHeight();
      const a = Number(activeChartSeries().coordinateToPrice(0));
      const b = Number(activeChartSeries().coordinateToPrice(height - 1));
      if (!Number.isFinite(a) || !Number.isFinite(b) || a === b) throw new Error("price scale is unavailable");
      return { low: Math.min(a, b), high: Math.max(a, b) };
    };
    const setActionCrosshair = (index, price) => {
      const candle = state.candles[state.candles.length - 1 - index];
      if (!candle) return;
      const x = chart.timeScale().timeToCoordinate(candle.time);
      const y = activeChartSeries().priceToCoordinate(price);
      if (x == null || y == null || x < 0 || x >= chart.timeScale().width() || y < 0 || y >= chartPlotHeight()) return;
      chart.setCrosshairPosition(Number(price), candle.time, activeChartSeries());
      setAgentCrosshairPixel(x, y);
    };
    const animateViewport = async (fromX, toX, fromY, toY, anchor) => {
      // Skip animation in background tabs to avoid hanging on throttled
      // requestAnimationFrame — just render the final viewport immediately.
      if (document.visibilityState !== "visible") {
        if (toY) setAgentPriceRange(toY.low, toY.high);
        hideAgentCrosshair();
        chart.timeScale().setVisibleLogicalRange(toX);
        if (anchor) setActionCrosshair(anchor.index, anchor.price);
        return;
      }

      if (toY) setAgentPriceRange(fromY.low, fromY.high);
      hideAgentCrosshair();
      const startedAt = performance.now();
      const durationMs = 180;
      const maxDurationMs = 5000;
      while (true) {
        const deadline = Math.max(0, startedAt + maxDurationMs - performance.now());
        const timestamp = await new Promise(resolve => {
          const timer = setTimeout(() => resolve(null), deadline);
          const raf = requestAnimationFrame(ts => { clearTimeout(timer); resolve(ts); });
        });
        if (timestamp === null) break;
        const progress = Math.min(1, Math.max(0, (timestamp - startedAt) / durationMs));
        const eased = 1 - Math.pow(1 - progress, 3);
        const nextX = {
          from: fromX.from + (toX.from - fromX.from) * eased,
          to: fromX.to + (toX.to - fromX.to) * eased,
        };
        chart.timeScale().setVisibleLogicalRange(nextX);
        if (toY) {
          setAgentPriceRange(
            fromY.low + (toY.low - fromY.low) * eased,
            fromY.high + (toY.high - fromY.high) * eased,
            nextX,
          );
        }
        if (anchor) setActionCrosshair(anchor.index, anchor.price);
        if (progress >= 1) break;
      }
    };
    const chartScreenshot = async () => {
      const base = chart.takeScreenshot(true, true);
      const out = document.createElement("canvas"); out.width = AGENT_CHART_WIDTH; out.height = AGENT_CHART_HEIGHT;
      const ctx = out.getContext("2d"); ctx.drawImage(base, 0, 0, out.width, out.height);
      if (agentCrosshairPixel) {
        ctx.save();
        ctx.strokeStyle = "#111111";
        ctx.lineWidth = 1;
        ctx.setLineDash([3, 3]);
        ctx.beginPath();
        ctx.moveTo(agentCrosshairPixel.x + 0.5, 0);
        ctx.lineTo(agentCrosshairPixel.x + 0.5, chartPlotHeight());
        ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(0, agentCrosshairPixel.y + 0.5);
        ctx.lineTo(chart.timeScale().width(), agentCrosshairPixel.y + 0.5);
        ctx.stroke();
        ctx.restore();
      }
      if (agentDrawingSvg && agentDrawingSvg.childNodes.length) {
        const xml = new XMLSerializer().serializeToString(agentDrawingSvg);
        const objectUrl = URL.createObjectURL(new Blob([xml], { type: "image/svg+xml;charset=utf-8" }));
        try {
          const overlay = new Image();
          await new Promise((resolve, reject) => { overlay.onload = resolve; overlay.onerror = reject; overlay.src = objectUrl; });
          ctx.drawImage(overlay, 0, 0, out.width, out.height);
        } finally { URL.revokeObjectURL(objectUrl); }
      }
      if (labelLayer) {
        const root = labelLayer.getBoundingClientRect();
        for (const el of labelLayer.children) {
          const r = el.getBoundingClientRect();
          if (!r.width || !r.height || getComputedStyle(el).display === "none") continue;
          const x = (r.left - root.left) / (root.width / out.width), y = (r.top - root.top) / (root.height / out.height);
          const hasBg = el.classList.contains("agent-box-fill") || el.classList.contains("agent-line-text") || el.classList.contains("agent-box-text");
          if (hasBg) { ctx.fillStyle = getComputedStyle(el).backgroundColor; ctx.fillRect(x,y,r.width/(root.width/out.width),r.height/(root.height/out.height)); }
          if (!el.classList.contains("agent-box-fill")) { const cs = getComputedStyle(el); ctx.font = `${cs.fontWeight} ${parseFloat(cs.fontSize) * out.width / root.width}px ${cs.fontFamily}`; ctx.fillStyle = cs.color; ctx.textBaseline = "middle"; ctx.fillText(el.textContent || "", x, y + r.height * out.height / root.height / 2); }
        }
      }
      return out.toDataURL("image/png").split(",")[1];
    };
    window.__agentChartViewId = () => agentChartViewId;
    window.__agentExecuteChartAction = async (event) => {
      const oldViewId = agentChartViewId;
      const operation = String(event.operation || "");
      let newViewId = oldViewId;
      let result = {};
      let streamingShape = null;
      try {
        if (event.view_id !== oldViewId) {
          result.coordinate_map = coordinateMap(oldViewId);
          result.screenshot_base64 = await chartScreenshot();
          return { ok: false, error: "stale chart view; use this current screenshot and view_id", result, view_id: oldViewId };
        }
        if (["zoom_at_point", "fit_region", "reset_view", "set_view", "observe"].includes(operation)) {
          newViewId = nextViewId();
        }
        const payload = event.payload || {}, path = payload.path || [];
        const requestedTimeframe = String(payload.timeframe || "").toUpperCase();
        if (requestedTimeframe && requestedTimeframe !== state.timeframe) {
          state.timeframe = requestedTimeframe;
          if (isAgenticPage && window.__agentDashboardState) window.__agentDashboardState.timeframe = requestedTimeframe;
          tfButtons.forEach(button => button.classList.toggle("active", button.dataset.tf === requestedTimeframe));
          const activeButton = Array.from(tfButtons).find(button => button.dataset.tf === requestedTimeframe);
          if (tfMoreBtn && tfDropdownMenu) {
            const inMenu = activeButton && activeButton.closest("#tfDropdownMenu");
            tfMoreBtn.textContent = inMenu ? `${activeButton.textContent.trim()} ▾` : "More ▾";
            tfMoreBtn.classList.toggle("active", !!inMenu);
            tfDropdownMenu.classList.remove("open");
          }
          const chartContextLabel = document.getElementById("chartContext");
          if (chartContextLabel) chartContextLabel.textContent = `${state.symbol} • ${state.timeframe}`;
          newViewId = nextViewId();
          await refreshData();
        }
        if (operation === "move_to") {
          const anchor = resolveDataAnchor(payload);
          await animateCrosshair(agentCrosshairPixel || anchor.pixel, anchor.pixel);
          result.cursor = anchor.data;
        } else if (operation === "zoom_at_point") {
          const index = Number(payload.index), price = Number(payload.price);
          const xFactor = Number(payload.x_factor), yFactor = Number(payload.y_factor);
          if (!Number.isInteger(index) || index < 0 || index >= state.candles.length || !Number.isFinite(price)) {
            throw new Error("zoom anchor needs a loaded candle index and finite price");
          }
          if (![xFactor, yFactor].every(v => Number.isFinite(v) && v >= 0.2 && v <= 5)
              || (xFactor === 1 && yFactor === 1)) throw new Error("zoom factors must be 0.2-5 and at least one must differ from 1");
          const currentX = chart.timeScale().getVisibleLogicalRange();
          if (!currentX) throw new Error("time axis is not ready");
          const currentY = visiblePriceBounds();
          const currentSpanX = Math.max(1, currentX.to - currentX.from);
          const loadedCount = state.candles.length;
          const currentVisibleBars = currentSpanX / 1.3;
          const nextVisibleBars = Math.max(20, Math.min(loadedCount, currentVisibleBars / xFactor));
          const nextSpanX = nextVisibleBars * 1.3;
          const anchorLogical = loadedCount - 1 - index;
          let xRatio = (anchorLogical - currentX.from) / currentSpanX;
          if (!Number.isFinite(xRatio) || xRatio < 0 || xRatio > 1) xRatio = 0.5;
          const targetX = {
            from: anchorLogical - xRatio * nextSpanX,
            to: anchorLogical + (1 - xRatio) * nextSpanX,
          };
          let targetY = null;
          if (yFactor !== 1) {
            const currentSpanY = currentY.high - currentY.low;
            const maxLoadedPrice = Math.max(...state.candles.map(c => c.high));
            const minLoadedPrice = Math.min(...state.candles.map(c => c.low));
            const maxSpanY = Math.max(currentSpanY, (maxLoadedPrice - minLoadedPrice) * 4);
            const minSpanY = Math.max(0.01, Math.abs(price) * 1e-5);
            const nextSpanY = Math.max(minSpanY, Math.min(maxSpanY, currentSpanY / yFactor));
            let yRatio = (currentY.high - price) / currentSpanY;
            if (!Number.isFinite(yRatio) || yRatio < 0 || yRatio > 1) yRatio = 0.5;
            const firstVisible = Math.max(0, Math.min(loadedCount - 1, Math.floor(targetX.from)));
            const lastVisible = Math.max(firstVisible, Math.min(loadedCount - 1, Math.ceil(targetX.to)));
            const visibleCandles = state.candles.slice(firstVisible, lastVisible + 1);
            const visibleHigh = Math.max(...visibleCandles.map(c => c.high));
            const visibleLow = Math.min(...visibleCandles.map(c => c.low));
            let anchoredSpan = nextSpanY;
            if (yRatio > 0) anchoredSpan = Math.max(anchoredSpan, (visibleHigh - price) / yRatio);
            if (yRatio < 1) anchoredSpan = Math.max(anchoredSpan, (price - visibleLow) / (1 - yRatio));
            anchoredSpan = Math.max(minSpanY, Math.min(maxSpanY, anchoredSpan));
            const high = price + yRatio * anchoredSpan;
            targetY = { low: high - anchoredSpan, high };
          }
          await animateViewport(currentX, targetX, currentY, targetY, { index, price });
          result.cursor = { index, time: state.candles[loadedCount - 1 - index].time, price };
        } else if (operation === "fit_region") {
          const count = state.candles.length;
          const indexStart = Number(payload.index_start), indexEnd = Number(payload.index_end);
          const priceMin = Number(payload.price_min), priceMax = Number(payload.price_max);
          const context = Number(payload.context_bars ?? 5), padding = Number(payload.padding_percent ?? 15);
          if (![indexStart, indexEnd].every(i => Number.isInteger(i) && i >= 0 && i < count)
              || ![priceMin, priceMax, context, padding].every(Number.isFinite)
              || priceMin >= priceMax || context < 0 || context > 100 || padding < 0 || padding > 50) {
            throw new Error("fit_region needs valid loaded index bounds, ascending prices, context 0-100, and padding 0-50%");
          }
          const olderIndex = Math.max(indexStart, indexEnd), newerIndex = Math.min(indexStart, indexEnd);
          const olderLogical = count - 1 - olderIndex, newerLogical = count - 1 - newerIndex;
          let from = Math.max(-1, olderLogical - context);
          let to = newerLogical + context;
          const targetCandleCount = Math.max(1, to - from + 1);
          if (targetCandleCount < Math.min(20, count)) {
            const extra = (Math.min(20, count) - targetCandleCount) / 2;
            from = Math.max(-1, from - extra);
            to += extra;
          }
          const targetX = { from, to: to + Math.max(1, to - from) * 3 / 10 };
          const pricePadding = (priceMax - priceMin) * padding / 100;
          let targetY = { low: priceMin - pricePadding, high: priceMax + pricePadding };
          const firstVisible = Math.max(0, Math.min(count - 1, Math.floor(targetX.from)));
          const lastVisible = Math.max(firstVisible, Math.min(count - 1, Math.ceil(targetX.to)));
          const visibleCandles = state.candles.slice(firstVisible, lastVisible + 1);
          targetY = {
            low: Math.min(targetY.low, ...visibleCandles.map(c => c.low)),
            high: Math.max(targetY.high, ...visibleCandles.map(c => c.high)),
          };
          const currentX = chart.timeScale().getVisibleLogicalRange();
          if (!currentX) throw new Error("time axis is not ready");
          const currentY = visiblePriceBounds();
          const anchorIndex = Math.round((olderIndex + newerIndex) / 2);
          const anchorPrice = (priceMin + priceMax) / 2;
          await animateViewport(currentX, targetX, currentY, targetY, { index: anchorIndex, price: anchorPrice });
          result.region = { index_start: olderIndex, index_end: newerIndex, price_min: targetY.low, price_max: targetY.high };
        } else if (operation === "reset_view") {
          const currentX = chart.timeScale().getVisibleLogicalRange();
          if (!currentX || !state.candles.length) throw new Error("chart is not ready to reset");
          resetAgentPriceRange();
          const count = state.candles.length;
          const visibleBars = Math.min(count, agentVisibleBars());
          const rightGridMargin = visibleBars * 3 / 10;
          const targetX = { from: Math.max(-1, count - visibleBars), to: count - 1 + rightGridMargin };
          await animateRange(currentX, targetX, next => chart.timeScale().setVisibleLogicalRange(next));
          chart.timeScale().applyOptions({ rightOffset: rightGridMargin });
          result.reset = true;
          result.cursor = centerCrosshair();
        } else if (operation === "move") {
          if (path.length !== 1) throw new Error("move requires one point");
          const p = path[0];
          const target = { x: Number(p.x), y: Number(p.y) };
          await animateCrosshair(agentCrosshairPixel || target, target);
          const logical = chart.timeScale().coordinateToLogical(target.x), price = activeChartSeries().coordinateToPrice(target.y);
          const barIndex = Math.max(0, Math.min(state.candles.length - 1, Math.round(logical)));
          const idx = state.candles.length - 1 - barIndex;
          const candle = state.candles[barIndex]; if (!candle || price == null) throw new Error("crosshair point is outside chart data");
          chart.setCrosshairPosition(Number(price), candle.time, activeChartSeries());
          result.cursor = { time: candle.time, price: Number(price), index: idx };
        } else if (operation === "set_view") {
          const applied = window.__agentApplyChartView && window.__agentApplyChartView(payload.view || {});
          if (applied === false || applied == null) throw new Error("chart view could not be applied");
          await applied;
          result.cursor = centerCrosshair();
          result.timeframe = state.timeframe;
          result.symbol = state.symbol;
        } else if (operation === "preview_draw_line" || operation === "preview_draw_box") {
          let requestedPoints = payload.points;
          if (payload.level) {
            const start = resolveDataAnchor(payload.level);
            let endIndex = Number(payload.end_index);
            if (payload.end_index == null) endIndex = start.data.index === 0 ? 1 : start.data.index - 1;
            if (!Number.isInteger(endIndex) || endIndex < 0 || endIndex >= state.candles.length || endIndex === start.data.index) {
              throw new Error("level end_index must identify a different loaded candle");
            }
            requestedPoints = [payload.level, { index: endIndex, price: start.data.price }];
          }
          if (!Array.isArray(requestedPoints) || requestedPoints.length !== 2) throw new Error("drawing preview requires two index/price anchors or one OHLC level");
          const anchors = requestedPoints.map(resolveDataAnchor);
          streamingShape = await animateCrosshair(anchors[0].pixel, anchors[1].pixel, operation === "preview_draw_line" ? "draw_line" : "draw_box");
          result.resolved_points = anchors.map(anchor => anchor.data);
          result.timeframe = state.timeframe;
          if (streamingShape) streamingShape.remove();
          streamingShape = null;
          const preview = {
            id: `preview-${payload.preview_id}`, type: operation === "preview_draw_line" ? "line" : "box",
            timeframe: state.timeframe, points: result.resolved_points, text: String(payload.text || ""),
          };
          window.__agentShowDrawingPreview(preview);
          result.preview_id = payload.preview_id;
        } else if (operation === "clear_preview") {
          const previewId = String(payload.preview_id || "");
          window.__agentClearDrawingPreview(previewId);
        } else if (operation === "set_drawing_lock") {
          if (typeof payload.locked !== "boolean" || (Boolean(payload.all) === Boolean(payload.drawing_id))) {
            throw new Error("set_drawing_lock needs locked and exactly one of all=true or drawing_id");
          }
          const query = new URLSearchParams({ locked: String(payload.locked) });
          if (!payload.all) query.set("drawing_id", String(payload.drawing_id));
          const response = await fetch(`/api/agent/drawings/lock?${query}`, { method: "POST" });
          const body = await response.json();
          if (!response.ok) throw new Error(body.detail || "drawing lock update failed");
          const drawingsResponse = await fetch("/api/agent/drawings");
          if (!drawingsResponse.ok) throw new Error("updated drawings could not be loaded");
          const drawingData = await drawingsResponse.json();
          const drawings = drawingData.drawings || [];
          const allLocked = drawings.length > 0 && drawings.every(d => d.locked === true);
          if (window.__agentDashboardState) {
            window.__agentDashboardState.drawings = drawings;
            window.__agentDashboardState.locked = allLocked;
          }
          window.__agentRenderDrawings(drawings, allLocked, state.timeframe);
          result.locked = payload.locked;
          result.drawing_id = payload.drawing_id || null;
          result.all = Boolean(payload.all);
          result.changed = (body.drawings || []).length;
        } else if (operation !== "observe") throw new Error("unsupported chart operation");
        if (["zoom_at_point", "fit_region", "reset_view"].includes(operation)) {
          renderAgentDrawings();
        }
        result.timeframe = state.timeframe;
        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        if (operation === "observe") result.cursor = centerCrosshair();
        result.coordinate_map = coordinateMap(newViewId);
        result.screenshot_base64 = await chartScreenshot();
        agentChartViewId = newViewId;
        return { ok: true, result, view_id: newViewId };
      } catch (err) {
        if (streamingShape) streamingShape.remove();
        try { result.screenshot_base64 = await chartScreenshot(); } catch (_) {}
        agentChartViewId = newViewId;
        return { ok: false, error: String(err && err.message || err), result, view_id: newViewId };
      }
    };
  }

  // =========================================================================
  // Load All Broker Symbols
  // =========================================================================

  async function loadSymbols() {
    try {
      // Never let a slow broker scan block the dashboard: 15s cap, then
      // fall back to the default symbol already in the dropdown.
      const res = await fetch("/api/symbols", { signal: AbortSignal.timeout(15000) });
      const data = await res.json();
      if (data.symbols && data.symbols.length > 0) {
        symbolSelect.innerHTML = "";
        data.symbols.forEach((sym) => {
          const opt = document.createElement("option");
          opt.value = sym;
          opt.textContent = sym;
          if (sym === state.symbol || sym === "XAUUSDm" || sym === "XAUUSD") {
            opt.selected = true;
            state.symbol = sym;
          }
          symbolSelect.appendChild(opt);
        });
      }
    } catch (err) {
      console.warn("Could not load symbol list, using defaults.", err);
    }
  }

  // =========================================================================
  // Main Data Refresh Pipeline
  // =========================================================================

  async function refreshData() {
    const requestId = ++refreshSequence;
    if (activeRefreshController) {
      activeRefreshController.abort();
    }
    const controller = new AbortController();
    activeRefreshController = controller;
    const chartContext = `${state.symbol}::${state.timeframe}`;
    const shouldFitContent = lastChartContext !== chartContext;

    try {
      if (btnRefresh) btnRefresh.classList.add("spinning");
      setConnectionStatus("loading", "UPDATING", `Refreshing ${state.symbol} ${state.timeframe}`);
      if (overlaySymbol) overlaySymbol.textContent = state.symbol;
      if (overlayTF) overlayTF.textContent = state.timeframe;

      // 1. Fetch Candles
      const candleRes = await fetch(
        `/api/candles?symbol=${encodeURIComponent(state.symbol)}&timeframe=${state.timeframe}&bars=${tfBars()}`,
        { signal: controller.signal }
      );
      if (!candleRes.ok) {
        const error = await candleRes.json().catch(() => null);
        throw new Error(error?.detail || "Failed to fetch candle data.");
      }
      const candleData = await candleRes.json();
      if (controller.signal.aborted || requestId !== refreshSequence) return;

      state.candles = candleData.candles || [];
      // Sanitize candles: drop any bar with non-finite price/time values so
      // Lightweight Charts never receives null/NaN (throws "Value is null").
      state.candles = state.candles.filter((c) => {
        return c != null
          && Number.isFinite(c.time)
          && Number.isFinite(c.open)
          && Number.isFinite(c.high)
          && Number.isFinite(c.low)
          && Number.isFinite(c.close)
          && Number.isFinite(c.volume);
      });
      if (state.candles.length > 0) {
        state.currentPrice = state.candles[state.candles.length - 1].close;
        livePriceDisplay.textContent = state.currentPrice.toFixed(2);
      }

      candleSeries.setData(state.candles);
      if (shouldFitContent && isAgenticPage && state.candles.length) {
        // Apply the timeframe's bounded view as soon as its candles arrive.
        // Using the full loaded history here creates a large temporary gap on
        // timeframes that load deeper history (such as H4 and W1).
        resetAgentPriceRange();
        applyAgentDefaultTimeRange(state.candles.length);
        lastChartContext = chartContext;
      }
      const lineData = state.candles.map(c => ({ time: c.time, value: c.close }));
      lineSeries.setData(lineData);
      turningPointSeries.setData(confirmedLineTurns().map(point => ({ time: point.time, value: point.price })));
      syncChartSeriesVisibility();

      // 2. Fetch Account & Positions
      await fetchAccountMetrics();
      await fetchLivePositions();

      // 3. Indicators — each enabled detector runs independently on the
      // selected chart timeframe.
      const wantTS = TS_ENABLED && state.indicators.ts;
      const wantSR = (SR_ENABLED || INDICATORS_ENABLED) && state.indicators.sr;
      const wantQM = (QM_ENABLED || INDICATORS_ENABLED) && state.indicators.qm;
      const wantIDM = IDM_ENABLED && state.indicators.idm;
      const wantBOS = BOS_ENABLED && state.indicators.bos;
      const wantFVG = FVG_ENABLED && state.indicators.fvg;
      const wantIFVG = IFVG_ENABLED && state.indicators.ifvg;
      const wantOB = OB_ENABLED && state.indicators.ob;
      const wantTL = TL_ENABLED && state.indicators.tl;
      const wantLIQ = LIQ_ENABLED && state.indicators.liq;
      const wantCRT = CRT_ENABLED && state.indicators.crt;
      const wantLUAP_SMC = LUAP_SMC_ENABLED && state.indicators.luap_smc;
      const wantOCL = (OCL_ENABLED || INDICATORS_ENABLED) && state.indicators.ocl;
      const wantAPEX = (APEX_ENABLED || INDICATORS_ENABLED) && state.indicators.apex;
      const wantLegacy = wantOCL || wantAPEX;
      if (!wantTS && !wantCRT && !wantSR && !wantQM && !wantIDM && !wantBOS && !wantFVG && !wantIFVG && !wantOB && !wantTL && !wantLIQ && !wantLegacy && !wantLUAP_SMC) {
        state.levels = [];
      } else {
      // 5. Fetch Raw Indicators
      {
        const params = new URLSearchParams({
          symbol: state.symbol,
          timeframe: state.timeframe,
          bars: tfBars(),
          show_sr: (SR_ENABLED || INDICATORS_ENABLED) && state.indicators.sr,
          freshness_filter: state.freshness,
          show_ocl: (OCL_ENABLED || INDICATORS_ENABLED) && state.indicators.ocl,
          show_qm: (QM_ENABLED || INDICATORS_ENABLED) && state.indicators.qm,
          show_apex: (APEX_ENABLED || INDICATORS_ENABLED) && state.indicators.apex,
          show_ts: TS_ENABLED && state.indicators.ts,
          show_idm: IDM_ENABLED && state.indicators.idm,
          show_bos: BOS_ENABLED && state.indicators.bos,
          show_fvg: FVG_ENABLED && state.indicators.fvg,
          show_ifvg: IFVG_ENABLED && state.indicators.ifvg,
          show_ob: OB_ENABLED && state.indicators.ob,
          show_tl: TL_ENABLED && state.indicators.tl,
          show_liq: LIQ_ENABLED && state.indicators.liq,
          show_crt: CRT_ENABLED && state.indicators.crt,
          show_luap_smc: LUAP_SMC_ENABLED && state.indicators.luap_smc,
        });

        // Mode pills assign a *partial* indicator set, so whole layers can be
        // undefined here. Sending the literal string "undefined" makes FastAPI
        // reject the whole request (bool parsing -> 422) and the chart silently
        // shows nothing, so drop those keys instead.
        for (const key of [...params.keys()]) {
          if (params.get(key) === "undefined") params.delete(key);
        }

        const indRes = await fetch(`/api/indicators?${params.toString()}`, { signal: controller.signal });
        if (indRes.ok) {
          const indData = await indRes.json();
          if (controller.signal.aborted || requestId !== refreshSequence) return;
          state.levels = indData.levels || [];
          // Sanitize levels: drop any level with non-finite price/time so
          // Lightweight Charts never receives null/NaN (throws "Value is null").
          state.levels = state.levels.filter((lvl) => {
            return lvl != null
              && Number.isFinite(lvl.price)
              && Number.isFinite(lvl.time);
          });
        } else {
          state.levels = [];
        }
      }
      } // end INDICATORS_ENABLED guard

      if (controller.signal.aborted || requestId !== refreshSequence) return;
      renderVisualRaysAndMarkers();
      loadDrawings();
      renderDrawings();
      renderLevelsTable();
      renderAgentDrawings();
      const chartContextLabel = document.getElementById("chartContext");
      if (chartContextLabel) chartContextLabel.textContent = `${state.symbol} • ${state.timeframe}`;

      if (shouldFitContent && !isAgenticPage) {
        chart.timeScale().fitContent();
        lastChartContext = chartContext;
      }

      setConnectionStatus("live", "MT5 LIVE", `Live data for ${state.symbol} ${state.timeframe}`);
      console.info("[MSNR UI] refresh done", { symbol: state.symbol, timeframe: state.timeframe, requestId });
    } catch (err) {
      if (err && err.name === "AbortError") {
        return;
      }
      console.error("Data load error:", err);
      setConnectionStatus("error", "OFFLINE", err && err.message ? err.message : "Refresh failed");
      if (levelsTableBody) levelsTableBody.innerHTML = `<tr><td colspan="4" class="empty-state" style="color:#f23645;">Error: ${err.message}</td></tr>`;
    } finally {
      if (requestId === refreshSequence) {
        if (btnRefresh) btnRefresh.classList.remove("spinning");
        if (activeRefreshController === controller) {
          activeRefreshController = null;
        }
      }
    }
  }

  // Agent set_view calls are streamed to this browser so the human chart follows
  // the same symbol/timeframe the agent is inspecting. Candle data is fetched
  // immediately; the old chart remains visible until the new candles arrive.
  window.__agentApplyChartView = (view = {}) => {
    if (!isAgenticPage || !view || typeof view !== "object") return false;
    const nextSymbol = String(view.symbol || state.symbol);
    const nextTimeframe = String(view.timeframe || state.timeframe).toUpperCase();
    const nextChartType = String(view.chart_type || state.chartType).toLowerCase();
    const changed = nextSymbol !== state.symbol || nextTimeframe !== state.timeframe || nextChartType !== state.chartType;
    if (!changed) return true;

    if (nextSymbol !== state.symbol) {
      state.symbol = nextSymbol;
      if (symbolSelect) {
        if (![...symbolSelect.options].some(option => option.value === nextSymbol)) {
          symbolSelect.add(new Option(nextSymbol, nextSymbol));
        }
        symbolSelect.value = nextSymbol;
      }
    }
    if (nextTimeframe !== state.timeframe) {
      state.timeframe = nextTimeframe;
      if (isAgenticPage && window.__agentDashboardState) window.__agentDashboardState.timeframe = nextTimeframe;
      tfButtons.forEach(button => button.classList.toggle("active", button.dataset.tf === nextTimeframe));
      const activeButton = Array.from(tfButtons).find(button => button.dataset.tf === nextTimeframe);
      if (tfMoreBtn && tfDropdownMenu) {
        const inMenu = activeButton && activeButton.closest("#tfDropdownMenu");
        tfMoreBtn.textContent = inMenu ? `${activeButton.textContent.trim()} ▾` : "More ▾";
        tfMoreBtn.classList.toggle("active", !!inMenu);
        tfDropdownMenu.classList.remove("open");
      }
    }
    if (nextChartType === "candles" || nextChartType === "line") {
      const typeButton = nextChartType === "line" ? btnLine : btnCandles;
      if (typeButton && state.chartType !== nextChartType) typeButton.click();
    }
    const chartContextLabel = document.getElementById("chartContext");
    if (chartContextLabel) chartContextLabel.textContent = `${state.symbol} • ${state.timeframe}`;
    return refreshData();
  };

  // =========================================================================
  // Phase 5 Account & Live Positions Management
  // =========================================================================

  async function fetchAccountMetrics() {
    if (!accEquity || !accLeverage) return;
    try {
      const res = await fetch("/api/account");
      if (res.ok) {
        state.account = await res.json();
        accEquity.textContent = `$${state.account.equity.toLocaleString()}`;
        accLeverage.textContent = `1:${state.account.leverage}`;
      }
    } catch (e) {}
  }

  async function fetchLivePositions() {
    if (!positionsTableBody) return;
    try {
      const res = await fetch("/api/positions");
      if (res.ok) {
        const data = await res.json();
        state.positions = data.positions || [];
        state.pendingOrders = data.pending_orders || [];
        renderPositionsTable();
      }
    } catch (e) {}
  }

  function renderPositionsTable() {
    const allItems = [
      ...state.positions.map(p => ({ ...p, is_pos: true })),
      ...state.pendingOrders.map(o => ({ ...o, is_pos: false, profit: 0.0 }))
    ];

    if (allItems.length === 0) {
      positionsTableBody.innerHTML = `<tr><td colspan="9" class="empty-state">No active orders or positions in MT5. Ready for entry.</td></tr>`;
      return;
    }

    let html = "";
    allItems.forEach((item) => {
      const isPos = item.is_pos;
      const pnlColor = item.profit >= 0 ? "#00e676" : "#ff1744";
      const actionBtn = isPos
        ? `<button class="btn-close-pos" onclick="window.closeTrade(${item.ticket})">Close</button>`
        : `<button class="btn-close-pos" onclick="window.cancelTrade(${item.ticket})">Cancel</button>`;

      html += `
        <tr>
          <td>#${item.ticket}</td>
          <td>${item.symbol}</td>
          <td style="font-weight:700; color:${item.type.includes('BUY') ? '#00e5ff' : '#ff9100'};">${item.type}</td>
          <td>${item.lots.toFixed(2)}</td>
          <td>${item.open_price.toFixed(2)}</td>
          <td style="color:#ff1744;">${item.sl.toFixed(2)}</td>
          <td style="color:#00e676;">${item.tp.toFixed(2)}</td>
          <td style="font-weight:700; color:${pnlColor};">${isPos ? `$${item.profit.toFixed(2)}` : 'Pending'}</td>
          <td>${actionBtn}</td>
        </tr>
      `;
    });

    positionsTableBody.innerHTML = html;
  }

  window.closeTrade = async (ticket) => {
    try {
      const res = await fetch(`/api/orders/close?ticket=${ticket}`, { method: "POST" });
      const data = await res.json();
      if (data.success) {
        alert(`Position #${ticket} closed successfully.`);
        refreshData();
      }
    } catch (e) {
      alert(`Error closing position: ${e.message}`);
    }
  };

  window.cancelTrade = async (ticket) => {
    try {
      const res = await fetch(`/api/orders/cancel?ticket=${ticket}`, { method: "POST" });
      const data = await res.json();
      if (data.success) {
        alert(`Order #${ticket} cancelled.`);
        refreshData();
      }
    } catch (e) {
      alert(`Error cancelling order: ${e.message}`);
    }
  };

  // =========================================================================
  // Bounded Rays & Candlestick Markers Rendering (No screen-spanning clutter!)
  // =========================================================================

  function clearVisualRays() {
    // Remove all custom ray series
    state.customRaySeries.forEach(s => {
      try {
        chart.removeSeries(s);
      } catch (e) {}
    });
    state.customRaySeries = [];
    clearLabels();

    // Clear price lines
    state.priceLines.forEach(line => {
      try {
        candleSeries.removePriceLine(line);
      } catch (e) {}
    });
    state.priceLines = [];

    try {
      candleSeries.setMarkers([]);
    } catch (e) {}
    try {
      lineSeries.setMarkers([]);
    } catch (e) {}
  }

  // Index of nearest candle at or before a timestamp.
  function candleIndexOf(targetTs) {
    if (!state.candles || state.candles.length === 0) return 0;
    let idx = 0;
    for (let i = 0; i < state.candles.length; i++) {
      if (state.candles[i].time <= targetTs) idx = i;
      else break;
    }
    return idx;
  }

  function levelFocusKey(lvl) {
    return [lvl.category || "", lvl.type || "", lvl.sub_type || "",
      Number(lvl.time || 0), Number(lvl.price || 0),
      Number(lvl.box_top || 0), Number(lvl.box_bottom || 0)].join("|");
  }

  // TS span: exactly three steps — the anchor (where the range sat), the
  // sweeping candle, and ONE bar to its right (the third candle). The ray is
  // the sweep EVENT, never the outcome — it does not run until the
  // invalidation/break bar.
  function tsSpan(lvl) {
    const i1 = candleIndexOf(lvl.start_time || lvl.time);
    const i2 = candleIndexOf(lvl.time);
    const endIdx = Math.min(state.candles.length - 1, i2 + 1);
    return { startTime: state.candles[i1].time, endTime: state.candles[endIdx].time, extend: true };
  }

  function findCandleIndexAndSpan(targetTs, spanBars = 8) {
    if (!state.candles || state.candles.length === 0) return { start: null, end: null };
    
    let startIdx = 0;
    if (targetTs && targetTs > 0) {
      for (let i = 0; i < state.candles.length; i++) {
        if (state.candles[i].time <= targetTs) {
          startIdx = i;
        } else {
          break;
        }
      }
    } else {
      startIdx = Math.max(0, state.candles.length - spanBars - 2);
    }

    const endIdx = Math.min(state.candles.length - 1, startIdx + spanBars);
    return {
      startTime: state.candles[startIdx].time,
      endTime: state.candles[endIdx].time,
      startIdx,
      endIdx
    };
  }

  function renderVisualRaysAndMarkers() {
    clearVisualRays();

    if (!state.candles || state.candles.length === 0) return;
    const markers = [];
    const markerSeries = state.chartType === "line" ? lineSeries : candleSeries;

    // Full Inspector Modes — zone-to-zone rays: each level draws from its
    // formation candle to its life-cycle end (mitigation touch / break), with
    // a shorthand tag at the RIGHT end of the line. Still-active levels extend
    // a short open-ended span. Budget is per CATEGORY so a busy layer can never
    // starve a small one — a single global recency cap is what used to keep
    // older IDM levels off the chart entirely.
    const MAX_RAYS_PER_CATEGORY = 80;
    const ordered = [...state.levels].sort((a, b) => (b.time || 0) - (a.time || 0));
    const perCat = new Map();
    const visible = [];
    ordered.forEach((lvl) => {
      const cat = lvl.category || "other";
      const used = perCat.get(cat) || 0;
      if (used >= MAX_RAYS_PER_CATEGORY && levelFocusKey(lvl) !== state.focusedLevelKey) return;
      perCat.set(cat, used + 1);
      visible.push(lvl);
    });
    state.renderedLevelKeys = visible.map(levelFocusKey);
    const hidden = ordered.length - visible.length;

    const isIdmLevel = (lvl) => {
      const identity = [lvl.type, lvl.label, lvl.level_type, lvl.sub_type]
        .filter(Boolean).join(" ").toUpperCase();
      return lvl.category === "idm" || identity.includes("IDM");
    };

    // Short tag for the level kind (right-end label).
    const levelTag = (lvl) => {
      const t = (lvl.type || "").toUpperCase();
      // IDM rendering uses one chart annotation regardless of detector family,
      // rule, or Major/Minor metadata. The level list can retain those details.
      if (isIdmLevel(lvl)) return "x";
      if (lvl.category === "sr") {
        if (t.includes("SBR")) return "SBR";
        if (t.includes("RBS")) return "RBS";
        if (t.includes("SUPPORT")) return "S";
        if (t.includes("RESISTANCE")) return "R";
        return t.slice(0, 3);
      }
      if (lvl.category === "ocl") {
        if (t.includes("LS")) return "LS";
        if (t.includes("SOCL")) return "sOCL";
        if (t.includes("ROCL")) return "rOCL";
        if (t.includes("ONE_LAP")) return "1LAP";
        return "OCL";
      }
      if (lvl.category === "qm") return "QM";
      if (lvl.category === "liquidity") return (lvl.type || "").includes("HIGH") ? "EQH" : "EQL";
      if (lvl.category === "bos") return (lvl.type || "").split(" ")[0] || "BOS";
      if (lvl.category === "luap_smc") {
        const sub = (lvl.sub_type || "").toLowerCase();
        if (sub === "bos") return "BOS";
        if (sub === "choch") return "COCH";
        if (sub === "orderflow") return "OF";
        if (sub === "orderblock") return "OB";
        return "";
      }
      if (lvl.category === "fvg") return "FVG";
      if (lvl.category === "ifvg") return "IFVG";
      if (lvl.category === "ts") {
        // Turtle Soup variants: inside-bar accumulation gets the ·IB badge
        // (the higher-probability read, mirroring CRT·IB).
        const _base = (lvl.type || "").includes("HIGH") ? "TS-H" : "TS-L";
        return _base + (lvl.variant && lvl.variant.includes("inside_bar")
          ? "·IB" : "");
      }
      if (lvl.category === "crt") return lvl.variant === "inside_bar" ? "CRT·IB" : "CRT";
      if (lvl.category === "trendline") return lvl.flipped ? "BRT" : "TL";
      if (lvl.category === "apex") return t.includes("IAB") ? "IAB" : "APX";
      return t.slice(0, 3);
    };
    // Zone levels (FVG/IFVG/OB + Luap SMC zones): top+bottom edges + fill band + mid label.
    const isZoneLevel = (lvl) => (lvl.category === "fvg" || lvl.category === "ifvg" || lvl.category === "ob"
      || (lvl.category === "luap_smc" && (lvl.sub_type === "orderflow" || lvl.sub_type === "orderblock"
        || lvl.sub_type === "eng_lqd" || lvl.sub_type === "extreme_poi")))
      && lvl.box_top !== undefined && lvl.box_top !== null
      && lvl.box_bottom !== undefined && lvl.box_bottom !== null;

    const zoneFillBand = (top, bottom, span, css) => {
      if (typeof chart.addBaselineSeries !== "function") return;
      const CLEAR = "rgba(0, 0, 0, 0)";
      const band = chart.addBaselineSeries({
        baseValue: { type: "price", price: top },
        topLineColor: CLEAR,
        bottomLineColor: CLEAR,
        topFillColor1: css,
        topFillColor2: css,
        bottomFillColor1: css,
        bottomFillColor2: css,
        lineWidth: 1,
        crosshairMarkerVisible: false,
        priceLineVisible: false,
        lastValueVisible: false,
      });
      band.setData([
        { time: span.startTime, value: bottom },
        { time: span.endTime, value: bottom },
      ]);
      state.customRaySeries.push(band);
    };

    const drawZoneLevel = (lvl) => {
      const bull = (lvl.type || "").includes("BULLISH");
      const isIfvg = lvl.category === "ifvg";
      const isLuap = lvl.category === "luap_smc";
      const sub = (lvl.sub_type || "").toLowerCase();
      const isLuapPoi = isLuap && (sub === "orderflow" || sub === "orderblock");
      const edge = isIfvg ? "#b388ff"
        : isLuapPoi ? "rgba(255, 220, 92, 0.9)"
        : isLuap ? (bull ? "#00e676" : "#ff5c6c")
        : bull ? "#089981" : "#f23645";
      const fill = isIfvg ? "rgba(179,136,255,0.08)"
        : isLuapPoi ? "rgba(255, 230, 128, 0.28)"
        : isLuap ? (bull ? "rgba(0,230,118,0.10)" : "rgba(255,92,108,0.10)")
        : bull ? "rgba(8,153,129,0.08)" : "rgba(242,54,69,0.08)";
      let span;
      if (lvl.end_time && lvl.end_time > lvl.time) {
        const a = findCandleIndexAndSpan(lvl.time, 0);
        const b = findCandleIndexAndSpan(lvl.end_time, 0);
        span = { startTime: a.startTime, endTime: b.startTime };
      } else {
        span = findCandleIndexAndSpan(lvl.time, 8);
      }
      [lvl.box_top, lvl.box_bottom].forEach((edgePrice) => {
        const ray = chart.addLineSeries({
          color: edge,
          lineWidth: levelFocusKey(lvl) === state.focusedLevelKey ? 3 : 1,
          lineStyle: isLuapPoi ? LightweightCharts.LineStyle.Solid : LightweightCharts.LineStyle.Dotted,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        ray.setData([
          { time: span.startTime, value: edgePrice },
          { time: span.endTime, value: edgePrice }
        ]);
        state.customRaySeries.push(ray);
      });
      zoneFillBand(lvl.box_top, lvl.box_bottom, span, fill);
      const mid = (lvl.box_top + lvl.box_bottom) / 2;
      const anchorBar = barAtOrBefore((span.startTime + span.endTime) / 2) || span.startTime;
      if (isLuapPoi) {
        const poiMidline = chart.addLineSeries({
          color: "#d65ac5",
          lineWidth: 1,
          lineStyle: LightweightCharts.LineStyle.Dashed,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        poiMidline.setData([
          { time: span.startTime, value: lvl.price },
          { time: span.endTime, value: lvl.price },
        ]);
        state.customRaySeries.push(poiMidline);
        pushLabel(anchorBar, lvl.price, sub === "orderblock" ? "order block" : "order flow",
          "tag-plain luap-poi", "mid");
        return;
      }
      let zoneLabel = isIfvg ? "IFVG" : "FVG";
      if (isLuap) {
        if (sub === "orderflow") zoneLabel = "OF";
        else if (sub === "orderblock") zoneLabel = "OB";
        else if (sub === "eng_lqd") zoneLabel = "Eng LQD";
        else if (sub === "extreme_poi") zoneLabel = "Extreme POI";
      }
      const cls = isIfvg ? "tag-plain ifvg"
        : isLuap ? ("tag-plain luap-" + sub)
        : bull ? "tag-plain fvg-bull" : "tag-plain fvg-bear";
      pushLabel(anchorBar, mid, zoneLabel, cls, "mid");
    };
    // Order Blocks: origin-color edges; breakers redraw from the flip bar
    // in breaker colors (red was-bullish, green was-bearish).
    const drawOBLevel = (lvl) => {
      const breaker = (lvl.type || "").includes("BREAKER");
      const bull = (lvl.type || "").includes("BULLISH");
      const edge = !breaker ? (bull ? "#2962ff" : "#ff6d00") : (bull ? "#00e676" : "#ff1744");
      const fill = !breaker
        ? (bull ? "rgba(41,98,255,0.08)" : "rgba(255,109,0,0.08)")
        : (bull ? "rgba(0,230,118,0.10)" : "rgba(255,23,68,0.10)");
      const origEdge = bull ? "#ff6d00" : "#2962ff";
      const origFill = bull ? "rgba(255,109,0,0.08)" : "rgba(41,98,255,0.08)";
      let span;
      if (lvl.end_time && lvl.end_time > lvl.time) {
        const a = findCandleIndexAndSpan(lvl.time, 0);
        const b = findCandleIndexAndSpan(lvl.end_time, 0);
        span = { startTime: a.startTime, endTime: b.startTime };
      } else {
        span = findCandleIndexAndSpan(lvl.time, 8);
      }
      const edgeRay = (price, from, to, color) => {
        const ray = chart.addLineSeries({
          color, lineWidth: 1,
          lineStyle: LightweightCharts.LineStyle.Solid,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        ray.setData([{ time: from, value: price }, { time: to, value: price }]);
        state.customRaySeries.push(ray);
      };
      if (breaker && lvl.break_time && lvl.break_time > lvl.time) {
        const b = findCandleIndexAndSpan(lvl.break_time, 0);
        [lvl.box_top, lvl.box_bottom].forEach((p) => edgeRay(p, span.startTime, b.startTime, origEdge));
        zoneFillBand(lvl.box_top, lvl.box_bottom,
          { startTime: span.startTime, endTime: b.startTime }, origFill);
        [lvl.box_top, lvl.box_bottom].forEach((p) => edgeRay(p, b.startTime, span.endTime, edge));
        zoneFillBand(lvl.box_top, lvl.box_bottom,
          { startTime: b.startTime, endTime: span.endTime }, fill);
      } else {
        [lvl.box_top, lvl.box_bottom].forEach((p) => edgeRay(p, span.startTime, span.endTime, edge));
        zoneFillBand(lvl.box_top, lvl.box_bottom, span, fill);
      }
      const mid = (lvl.box_top + lvl.box_bottom) / 2;
      const anchorBar = barAtOrBefore((span.startTime + span.endTime) / 2) || span.startTime;
      const cls = breaker ? "tag-plain brkr" : bull ? "tag-plain ob-bull" : "tag-plain ob-bear";
      pushLabel(anchorBar, mid, breaker ? "BRKR" : "OB", cls, "mid");
    };
    // Event suffix: MIT = wicked/mitigated, BRK = body-broken.
    const endTag = (lvl) => {
      if (isIdmLevel(lvl)) return "x";
      const tag = levelTag(lvl);
      if (lvl.end_kind === "broken") return `${tag}·BRK`;
      if (lvl.end_kind === "mitigated") return `${tag}·MIT`;
      return tag;
    };
    // Trendline segment: pivot -> end, sloped. Support (lower) teal / resistance
    // (upper) red / break-retest (flipped) orange. Broken lines go thin gray.
    const drawTrendlineLevel = (lvl) => {
      const role = (lvl.role || "").toLowerCase();
      const resistance = role === "resistance"
        || (lvl.type || "").includes("RESISTANCE")
        || (lvl.type || "").includes("UPPER");
      const flipped = !!lvl.flipped;
      const broken = lvl.end_kind === "broken";
      const retest = lvl.end_kind === "retest";
      const color = flipped ? "#ff9100"
        : (broken && !retest) ? "#5a6b7a"
        : resistance ? "#26a69a" : "#ef5350";
      const t0 = barAtOrBefore(lvl.time) || lvl.time;
      const t1 = (lvl.end_time && lvl.end_time > lvl.time)
        ? (barAtOrBefore(lvl.end_time) || lvl.end_time) : t0;
      if (t1 <= t0) return;
      const p1 = (lvl.price_end !== undefined && lvl.price_end !== null)
        ? lvl.price_end : lvl.price;
      const ray = chart.addLineSeries({
        color: color,
        lineWidth: 1,
        lineStyle: (broken && !retest)
          ? LightweightCharts.LineStyle.Dotted
          : LightweightCharts.LineStyle.Dashed,
        crosshairMarkerVisible: false,
        priceLineVisible: false,
        lastValueVisible: false,
      });
      ray.setData([
        { time: t0, value: lvl.price },
        { time: t1, value: p1 }
      ]);
      state.customRaySeries.push(ray);
      const cls = flipped ? "tag-plain tl-brt"
        : resistance ? "tag-plain tl-up" : "tag-plain tl-dn";
      const mid = barAtOrBefore((t0 + t1) / 2) || t0;
      pushLabel(mid, (lvl.price + p1) / 2, flipped ? "BRT" : "TL", cls, "mid");
      if (broken) {
        const bt = lvl.break_time ? (barAtOrBefore(lvl.break_time) || t1) : t1;
        pushLabel(bt, retest ? p1 : lvl.price, "B", cls, "mid");
      }
      if (retest && lvl.retest_time) {
        const rt = barAtOrBefore(lvl.retest_time) || t1;
        pushLabel(rt, p1, "RT", cls, "mid");
      }
    };
    let count = 0;
    visible.forEach((lvl) => {
      // Gap/order-block zones draw edges + fill instead of a single ray.
      if (isZoneLevel(lvl)) {
        if (lvl.category === "ob") drawOBLevel(lvl);
        else drawZoneLevel(lvl);
        count++;
        return;
      }
      // Trendlines: sloped pivot -> end segment (LuxAlgo-style dashed).
      if (lvl.category === "trendline") {
        drawTrendlineLevel(lvl);
        count++;
        return;
      }
      let color = "#00e5ff";
      let lineStyle = LightweightCharts.LineStyle.Solid;
      let lineWidth = 1;

      if (lvl.category === "sr") {
        if (lvl.type.includes("SUPPORT")) {
          color = lvl.state === "FRESH" ? "#00e5ff" : "#546e7a";
        } else if (lvl.type.includes("RESISTANCE")) {
          color = lvl.state === "FRESH" ? "#ff9100" : "#78909c";
        } else if (lvl.type.includes("RBS")) {
          color = "#00e676";
        } else if (lvl.type.includes("SBR")) {
          color = "#ff1744";
        }
        lineStyle = lvl.state === "FRESH" ? LightweightCharts.LineStyle.Solid : LightweightCharts.LineStyle.Dashed;
      } else if (lvl.category === "ocl") {
        color = lvl.state === "FRESH" ? "#ffd600" : "#8a7a00";
        lineStyle = LightweightCharts.LineStyle.Dotted;
        lineWidth = 2;
      } else if (lvl.category === "qm") {
        color = lvl.state === "FRESH" ? "#b388ff" : "#6d5b99";
        lineStyle = lvl.state === "FRESH" ? LightweightCharts.LineStyle.Solid : LightweightCharts.LineStyle.Dashed;
        lineWidth = 2;
      } else if (lvl.category === "apex") {
        const sup = lvl.type.includes("SUPPORT");
        color = lvl.state === "FRESH" ? (sup ? "#00e676" : "#ff1744") : "#546e7a";
        lineStyle = LightweightCharts.LineStyle.LargeDashed;
      } else if (lvl.category === "ts") {
        const bearish = (lvl.type || "").includes("HIGH");
        color = bearish ? "#ff5c6c" : "#00e676";
        lineStyle = LightweightCharts.LineStyle.Solid;
        lineWidth = 1;
      } else if (lvl.category === "idm") {
        // One colour per IDM family so all three read apart at a glance:
        // BOS-anchored = gold, two-candle = amber, reference-candle = lime.
        color = lvl.rule === "two_candle" ? "#ffab40"
          : lvl.rule === "ref_candle" ? "#d4e157" : "#ffd600";
        lineStyle = LightweightCharts.LineStyle.Solid;
        lineWidth = 1;
      } else if (lvl.category === "luap_smc") {
        // Match standalone IDM/BOS colors and annotations inside Luap.
        const sub = lvl.sub_type || "";
        color = lvl.rule === "two_candle" ? "#ffab40"
          : lvl.rule === "ref_candle" ? "#d4e157" : "#ffd600";
        lineWidth = 1;
        lineStyle = LightweightCharts.LineStyle.Solid;

        if (sub === "major_idm" || sub === "minor_idm") {
          // Standalone IDM palette on the dark dashboard; subdued charcoal
          // keeps the same dotted drawing legible on Luap's white chart.
          color = isAgenticPage
            ? (lvl.end_kind === "swept" ? "rgba(70, 70, 70, 0.38)" : "#5a5a5a")
            : (lvl.end_kind === "swept" ? "rgba(255, 214, 0, 0.42)" : "#ffd600");
          lineStyle = LightweightCharts.LineStyle.Dotted;
        } else if (sub === "bos" || sub === "choch") {
          color = isAgenticPage ? "#262626"
            : (sub === "choch" ? "#ff9100" : "#7aa2ff");
          lineStyle = LightweightCharts.LineStyle.Solid;
          lineWidth = 1;
        }
      } else if (lvl.category === "bos") {
        const choch = (lvl.type || "").includes("CHOCH");
        color = choch ? "#ff9100" : "#7aa2ff";
        lineStyle = LightweightCharts.LineStyle.Solid;
        lineWidth = 1;
      } else if (lvl.category === "liquidity") {
        // Buy-side pools (equal highs) above, sell-side (equal lows) below.
        color = (lvl.type || "").includes("HIGH") ? "#ff5252" : "#4dd0e1";
        lineStyle = LightweightCharts.LineStyle.Solid;
        lineWidth = 1;
      } else if (lvl.category === "crt") {
        // CRT: the swept boundary. Bullish (sell-side raid, target = range
        // high) green; bearish red. The inside-bar accumulation is dashed —
        // the nested range is the higher-probability read.
        const crtBull = (lvl.type || "").includes("BULLISH");
        color = crtBull ? "#00e676" : "#ff5c6c";
        lineStyle = lvl.variant === "inside_bar"
          ? LightweightCharts.LineStyle.Dashed
          : LightweightCharts.LineStyle.Solid;
        lineWidth = 1;
      }

      // Broken levels are history: thin gray dotted, no emphasis.
      // A CRT whose body closed through the swept boundary is the same story:
      // the sweep was a real break, so the setup is void. Mitigated FVG/IFVG
      // zones (emitted as history since 2026-10-20) draw the same way.
      if (lvl.end_kind === "broken" || lvl.end_kind === "invalidated"
          || (lvl.end_kind === "mitigated"
              && (lvl.category === "fvg" || lvl.category === "ifvg" || lvl.category === "ob"))) {
        color = "#5a6b7a";
        lineStyle = LightweightCharts.LineStyle.Dotted;
        lineWidth = 1;
      }

      // Swept inducement / taken liquidity fade out (history, not targets).
      if (lvl.category === "idm" && lvl.end_kind === "swept") {
        color = "rgba(255, 214, 0, 0.35)";
      }
      if (lvl.category === "liquidity" && lvl.end_kind === "taken") {
        color = (lvl.type || "").includes("HIGH")
          ? "rgba(255, 82, 82, 0.35)" : "rgba(77, 208, 225, 0.35)";
      }
      // Distributed CRTs are played out (the target was reached): history.
      if (lvl.category === "crt" && lvl.end_kind === "distributed") {
        color = (lvl.type || "").includes("BULLISH")
          ? "rgba(0, 230, 118, 0.35)" : "rgba(255, 92, 108, 0.35)";
      }

      // Zone-to-zone span: formation -> life-cycle end (or short active span).
      // TS rays instead run swept-wick (candle 1) -> just past candle 2.
      let span;

      if (lvl.category === "ts" && lvl.start_time) {
        span = tsSpan(lvl);
      } else if (lvl.end_time && lvl.end_time > lvl.time) {
        const a = findCandleIndexAndSpan(lvl.time, 0);
        const b = findCandleIndexAndSpan(lvl.end_time, 0);
        span = { startTime: a.startTime, endTime: b.startTime };
      } else {
        span = findCandleIndexAndSpan(lvl.time, 8);
      }

      // Add bounded ray series
      const ray = chart.addLineSeries({
        color: color,
        lineWidth: levelFocusKey(lvl) === state.focusedLevelKey ? Math.max(3, lineWidth) : lineWidth,
        lineStyle: lineStyle,
        priceLineVisible: false,
        lastValueVisible: false,
      });

      ray.setData([
        { time: span.startTime, value: lvl.price },
        { time: span.endTime, value: lvl.price }
      ]);
      state.customRaySeries.push(ray);

      // Shorthand text on the line (broken history: line only).
      // TS tags sit middle-right (75% along the ray), plain text, no bubble.
      if (lvl.end_kind !== "broken" || isIdmLevel(lvl)) {
        const frac = span.extend ? 0.75 : 0.5;
        const anchorTs = span.startTime + (span.endTime - span.startTime) * frac;
        const anchorBar = barAtOrBefore(anchorTs) || span.startTime;
      const plainCls = isIdmLevel(lvl)
          ? "tag-plain idm"
          : lvl.category === "ts"
          ? ("tag-plain " + ((lvl.type || "").includes("HIGH") ? "ts-high" : "ts-low"))
            : lvl.category === "liquidity"
              ? ("tag-plain " + ((lvl.type || "").includes("HIGH") ? "liq-eqh" : "liq-eql"))
              : lvl.category === "crt"
                ? (lvl.end_kind === "invalidated" ? "tag-dim"
                  : "tag-plain " + ((lvl.type || "").includes("BULLISH") ? "crt-bull" : "crt-bear"))
              : lvl.category === "bos"
              ? ("tag-plain " + ((lvl.type || "").includes("CHOCH") ? "choch" : "bos"))
              : lvl.category === "luap_smc" && (lvl.sub_type === "bos" || lvl.sub_type === "choch")
                ? ("tag-plain " + (lvl.sub_type === "choch" ? "luap-structure-coch" : "luap-structure-bos"))
                : lvl.category === "luap_smc" && (lvl.sub_type === "major_idm" || lvl.sub_type === "minor_idm")
                  ? "tag-plain idm luap-x"
              : "tag-dim";
        const luapSub = lvl.sub_type || "";
        const labelColor = isIdmLevel(lvl)
          ? (isAgenticPage ? "#111111" : "#ffd600")
          : lvl.category !== "luap_smc" ? undefined
          : isAgenticPage ? "#111111"
          : luapSub === "choch" ? "#ff9100"
          : luapSub === "bos" ? "#7aa2ff" : undefined;
        pushLabel(anchorBar, lvl.price, endTag(lvl), plainCls, "mid", undefined, labelColor);
      }

      count++;
    });

    markers.sort((a, b) => a.time - b.time);
    markerSeries.setMarkers(markers);
    markLabelsDirty();
    renderOverlayLabels();
    if (overlayActiveCount) overlayActiveCount.textContent = hidden > 0 ? `${count} (+${hidden} older hidden)` : `${count}`;
  }

  // =========================================================================
  // Agent drawing layer — agent-only ink overlaid on the live chart.
  // Each drawing carries data coordinates (time, price). We map them to
  // pixel coordinates via timeToCoordinate/priceToCoordinate and re-pin on
  // pan/zoom so the ink stays glued to its candles at any zoom.
  // =========================================================================

  const agentRaySeries = []; // lineSeries used for agent lines/box edges
  const agentLabelEls = []; // HTML label elements for agent text/line labels
  let agentDrawingSvg = null;

  function ensureAgentDrawingSvg() {
    if (!labelLayer) return null;
    if (!agentDrawingSvg) {
      agentDrawingSvg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      agentDrawingSvg.setAttribute("width", String(AGENT_CHART_WIDTH));
      agentDrawingSvg.setAttribute("height", String(AGENT_CHART_HEIGHT));
      agentDrawingSvg.setAttribute("viewBox", `0 0 ${AGENT_CHART_WIDTH} ${AGENT_CHART_HEIGHT}`);
      agentDrawingSvg.style.cssText = "position:absolute;inset:0;width:100%;height:100%;overflow:hidden;pointer-events:none;z-index:6";
    }
    if (agentDrawingSvg.parentElement !== labelLayer) labelLayer.insertBefore(agentDrawingSvg, labelLayer.firstChild);
    return agentDrawingSvg;
  }

  function clearAgentDrawingsFromChart() {
    agentRaySeries.forEach((s) => {
      try { chart.removeSeries(s); } catch (_) {}
    });
    agentRaySeries.length = 0;
    if (agentDrawingSvg) agentDrawingSvg.replaceChildren();
    agentLabelEls.forEach((el) => {
      try { el.remove(); } catch (_) {}
    });
    agentLabelEls.length = 0;
  }

function drawAgentLine(axPointA, axPointB, text) {
    // Match renderer.py: black one-pixel solid line, with a plain 8pt label
    // centered on and rotated to the segment midpoint.
    const agentColor = "#000000";
    const x1 = timeToChartCoordinate(axPointA.time);
    const x2 = timeToChartCoordinate(axPointB.time);
    const y1 = activeChartSeries().priceToCoordinate(axPointA.price);
    const y2 = activeChartSeries().priceToCoordinate(axPointB.price);
    const svg = ensureAgentDrawingSvg();
    if (svg && x1 != null && x2 != null && y1 != null && y2 != null) {
      const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
      line.setAttribute("x1", x1); line.setAttribute("y1", y1);
      line.setAttribute("x2", x2); line.setAttribute("y2", y2);
      line.setAttribute("stroke", agentColor);
      line.setAttribute("stroke-width", "1");
      line.setAttribute("stroke-linecap", "butt");
      line.setAttribute("vector-effect", "non-scaling-stroke");
      svg.appendChild(line);
    }
    // Matplotlib anchors labels at the data midpoint with the baseline on the
    // line, so the HTML label is centered above the same point.
    if (text) {
      const [anchor, price] = drawingMidpoint(axPointA, axPointB);
      pushLabel(anchor, price, text, "tag-plain agent-line-text", "along-line", 8, agentColor);
      state.chartLabels[state.chartLabels.length - 1].lineA = axPointA;
      state.chartLabels[state.chartLabels.length - 1].lineB = axPointB;
    }
  }

  function drawingFontSize() {
    return 8 * 100 / 72;
  }

  function drawingMidpoint(a, b) {
    const t0 = barAtOrBefore(a.time) || a.time;
    const t1 = barAtOrBefore(b.time) || b.time;
    const i0 = state.candles.findIndex((c) => c.time === t0);
    const i1 = state.candles.findIndex((c) => c.time === t1);
    const mid = state.candles[Math.round((Math.max(0, i0) + Math.max(0, i1)) / 2)];
    return [mid ? mid.time : (t0 + t1) / 2, (Number(a.price) + Number(b.price)) / 2];
  }

  function colorWithAlpha(color, alpha) {
    if (alpha >= 1) return color;
    const hex = String(color).match(/^#([\da-f]{3}|[\da-f]{6})$/i);
    if (hex) {
      let value = hex[1];
      if (value.length === 3) value = value.split("").map((ch) => ch + ch).join("");
      const rgb = [0, 2, 4].map((i) => parseInt(value.slice(i, i + 2), 16));
      return `rgba(${rgb.join(",")},${alpha})`;
    }
    const rgb = String(color).match(/^rgba?\(([^)]+)\)$/i);
    if (rgb) return `rgba(${rgb[1].split(",").slice(0, 3).join(",")},${alpha})`;
    return color;
  }

  function drawAgentBox(p0, p1, text) {
    // Match renderer.py: black one-pixel border and faint fill.
    const agentColor = "#000000";
    const [x0, x1] = [p0.time, p1.time].sort((a, b) => a - b);
    const [y0, y1] = [p0.price, p1.price].sort((a, b) => a - b);
    // Use one clipped SVG shape instead of four line series. Vertical edges
    // need duplicate timestamps, which Lightweight Charts rejects in series data.
    try {
      const px0 = timeToChartCoordinate(x0);
      const px1 = timeToChartCoordinate(x1);
      const py0 = activeChartSeries().priceToCoordinate(y0);
      const py1 = activeChartSeries().priceToCoordinate(y1);
      const svg = ensureAgentDrawingSvg();
      if (svg && px0 != null && px1 != null && py0 != null && py1 != null) {
        const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
        rect.setAttribute("x", Math.min(px0, px1)); rect.setAttribute("y", Math.min(py0, py1));
        rect.setAttribute("width", Math.max(1, Math.abs(px1 - px0)));
        rect.setAttribute("height", Math.max(1, Math.abs(py1 - py0)));
        rect.setAttribute("fill", "rgba(0,0,0,0.05)");
        rect.setAttribute("stroke", agentColor);
        rect.setAttribute("stroke-width", "1");
        rect.setAttribute("vector-effect", "non-scaling-stroke");
        svg.appendChild(rect);
      }
    } catch (_) {
      // never throw
    }
    // Place the label inside the box at the vertical midpoint of its right edge.
    if (text) {
      const anchor = state.candles.find(c => c.time === x1)?.time || x1;
      pushLabel(anchor, (y0 + y1) / 2, text, "tag-plain agent-box-text", "inside-right", 8, agentColor);
    }
  }

  function renderAgentDrawings() {
    if (!state.candles || state.candles.length === 0) return;
    clearAgentDrawingsFromChart();
    // Remove only agent label elements (indicator labels are owned by
    // renderVisualRaysAndMarkers / renderOverlayLabels).
    agentLabelEls.forEach((el) => {
      try { el.remove(); } catch (_) {}
    });
    agentLabelEls.length = 0;
    const activeTf = state.timeframe;
    const locked = state.agentDrawingLock;
    state.chartLabels = state.chartLabels.filter((lb) => !/agent-(?:line|box|text)-text/.test(lb.cls || ""));

    [...state.agentDrawings, ...state.agentDrawingPreviews].forEach((d) => {
      try {
        if (!locked && !d.locked && d.timeframe && d.timeframe !== activeTf) return;
        const pts = d.points || [];
        if (d.type === "line" && pts.length >= 2) {
          drawAgentLine(pts[0], pts[1], d.text);
        } else if (d.type === "box" && pts.length >= 2) {
          drawAgentBox(pts[0], pts[1], d.text);
        } else if (d.type === "text" && pts.length >= 1) {
          const p = pts[0];
          const anchor = barAtOrBefore(p.time) || p.time;
          pushLabel(anchor, p.price, d.text, "tag-plain agent-text", "mid");
        }
      } catch (_) {
        // never let one bad drawing break the whole chart render
      }
    });
    markLabelsDirty();
    renderOverlayLabels();
  }

  function handleAgentDrawingCreated(data) {
    const d = data && data.drawing ? data.drawing : data;
    if (!d || !d.id) return;
    if (data && data.preview_id) {
      state.agentDrawingPreviews = state.agentDrawingPreviews.filter(p => p.id !== `preview-${data.preview_id}`);
    } else {
      // A confirmed drawing supersedes any stale preview left by a reconnect.
      state.agentDrawingPreviews = [];
    }
    // Avoid duplicates from reconnect replays.
    if (state.agentDrawings.find((e) => e.id === d.id)) return;
    state.agentDrawings.push(d);
    // Auto-switch chart to the drawing's timeframe (unless locked).
    if (d.timeframe && d.timeframe !== state.timeframe && !state.agentDrawingLock) {
      const btn = tfButtons && Array.from(tfButtons).find((b) => (b.dataset && b.dataset.tf) === d.timeframe);
      if (btn) btn.click();
    }
    renderAgentDrawings();
    renderAgentPanelDrawings();
  }

  function handleAgentDrawingRemoved(data) {
    const id = data && data.drawing_id != null ? data.drawing_id : (data && data.id);
    if (!id) return;
    state.agentDrawings = state.agentDrawings.filter((e) => e.id !== id);
    renderAgentDrawings();
    renderAgentPanelDrawings();
  }

  function handleAgentDrawingsCleared(data) {
    state.agentDrawings = [];
    state.agentDrawingPreviews = [];
    renderAgentDrawings();
    renderAgentPanelDrawings();
  }

  // Exposed for the standalone agentic dashboard (agenticdashboard.html), whose
  // inline script keeps its own drawings state and delegates chart rendering
  // to this module so a single TradingView chart instance owns all agent ink.
  window.__agentRenderDrawings = (drawings, locked, timeframe) => {
    state.agentDrawings = Array.isArray(drawings) ? drawings : [];
    state.agentDrawingLock = !!locked;
    if (timeframe) state.timeframe = timeframe;
    renderAgentDrawings();
    renderAgentPanelDrawings();
  };
  window.__agentShowDrawingPreview = (preview) => {
    if (!preview || !preview.id) return;
    state.agentDrawingPreviews = state.agentDrawingPreviews.filter(p => p.id !== preview.id);
    state.agentDrawingPreviews.push(preview);
    renderAgentDrawings();
  };
  window.__agentClearDrawingPreview = (previewId) => {
    state.agentDrawingPreviews = state.agentDrawingPreviews.filter(p => p.id !== `preview-${previewId}`);
    renderAgentDrawings();
  };
  window.__agentDrawingCreated = handleAgentDrawingCreated;

  async function fetchAgentDrawings() {
    try {
      const res = await fetch("/api/agent/drawings");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const payload = await res.json();
      state.agentDrawings = Array.isArray(payload.drawings) ? payload.drawings : [];
      renderAgentDrawings();
      renderAgentPanelDrawings();
    } catch (err) {
      // Non-fatal: the panel poll will retry.
    }
  }

  function renderAgentPanelDrawings() {
    const container = document.getElementById("agentDrawingsList");
    if (!container) return;
    const locked = state.agentDrawingLock;
    if (!state.agentDrawings.length) {
      container.innerHTML = `<div class="empty-state">No agent drawings yet.</div>`;
      return;
    }
    container.innerHTML = "";
    state.agentDrawings.forEach((d) => {
      const row = document.createElement("div");
      row.className = "agent-drawing-row";
      const tfMatch = d.timeframe === state.timeframe;
      row.innerHTML = `
        <div class="agent-drawing-info">
          <div class="agent-drawing-type">${d.type}</div>
          <div class="agent-drawing-meta">TF: ${d.timeframe || "—"} · ${locked || d.locked || tfMatch ? "visible" : "hidden (other TF)"}${d.locked ? " · locked across timeframes" : ""}</div>
          ${d.text ? `<div class="agent-drawing-text">"${d.text}"</div>` : ""}
        </div>
        <button class="agent-drawing-remove" data-id="${d.id}" title="Remove drawing">✕</button>
      `;
      const btn = row.querySelector(".agent-drawing-remove");
      btn.addEventListener("click", () => {
        fetch(`/api/agent/drawings/${d.id}`, { method: "DELETE" }).catch(() => {});
      });
      container.appendChild(row);
    });
  }

  // =========================================================================
  // Live Levels Drawer Table
  // =========================================================================

  function renderLevelsTable() {
    const anyIndicatorOn = (TS_ENABLED && state.indicators.ts)
      || (TL_ENABLED && state.indicators.tl)
      || (IDM_ENABLED && state.indicators.idm)
      || (LIQ_ENABLED && state.indicators.liq)
      || (BOS_ENABLED && state.indicators.bos)
      || (FVG_ENABLED && state.indicators.fvg)
      || (IFVG_ENABLED && state.indicators.ifvg)
      || (OB_ENABLED && state.indicators.ob)
      || (CRT_ENABLED && state.indicators.crt)
      || (LUAP_SMC_ENABLED && state.indicators.luap_smc)
      || ((SR_ENABLED || INDICATORS_ENABLED) && state.indicators.sr)
      || ((QM_ENABLED || INDICATORS_ENABLED) && state.indicators.qm)
      || ((OCL_ENABLED || INDICATORS_ENABLED) && state.indicators.ocl)
      || ((APEX_ENABLED || INDICATORS_ENABLED) && state.indicators.apex);
    if (!anyIndicatorOn) {
      if (levelsTableBody) levelsTableBody.innerHTML = `<tr><td colspan="4" class="empty-state">No indicators enabled — pick a view or toggle a layer.</td></tr>`;
      return;
    }
    if (!state.levels || state.levels.length === 0) {
      if (levelsTableBody) levelsTableBody.innerHTML = `<tr><td colspan="4" class="empty-state">No levels.</td></tr>`;
      return;
    }

    let html = "";
    state.levels.forEach((lvl) => {
      let badgeClass = "badge-support";
      if (lvl.category === "ocl") badgeClass = "badge-ocl";
      else if (lvl.category === "qm") badgeClass = "badge-qm";
      else if (lvl.category === "idm") badgeClass =
        lvl.rule === "two_candle" ? "badge-idm-2c"
          : lvl.rule === "ref_candle" ? "badge-idm-rc" : "badge-idm";
      else if (lvl.category === "liquidity") badgeClass = "badge-liq";
      else if (lvl.category === "bos") badgeClass = "badge-bos";
      else if (lvl.category === "fvg") badgeClass = "badge-fvg";
      else if (lvl.category === "ifvg") badgeClass = "badge-ifvg";
      else if (lvl.category === "ob") badgeClass = (lvl.type || "").includes("BREAKER") ? "badge-breaker" : "badge-ob";
      else if (lvl.category === "ts") badgeClass = "badge-ts";
      else if (lvl.category === "crt") badgeClass = "badge-crt";
      else if (lvl.category === "apex") badgeClass = "badge-apex";
      else if (lvl.category === "luap_smc") {
        badgeClass = (lvl.sub_type === "major_idm" || lvl.sub_type === "minor_idm")
          ? "badge-idm"
          : (lvl.sub_type === "bos" || lvl.sub_type === "choch")
            ? "badge-bos" : "badge-ob";
      }
      else if (lvl.type.includes("RESISTANCE")) badgeClass = "badge-resistance";

      let statusClass = "tag-fresh";
      if (lvl.state === "UNFRESH" || lvl.state === "DISTRIBUTED") statusClass = "tag-unfresh";
      else if (lvl.state === "BROKEN" || lvl.state === "INVALIDATED") statusClass = "tag-broken";

      const distPts = Math.abs(lvl.price - state.currentPrice).toFixed(1);

      html += `
        <tr data-price="${lvl.price}" data-level-index="${state.levels.indexOf(lvl)}"
            class="${levelFocusKey(lvl) === state.focusedLevelKey ? "level-row-focused" : ""}"
            aria-selected="${levelFocusKey(lvl) === state.focusedLevelKey ? "true" : "false"}">
          <td><span class="level-badge ${badgeClass}">${lvl.type}</span></td>
          <td style="font-weight:600; color:#fff;">${lvl.price.toFixed(2)}</td>
          <td><span class="status-tag ${statusClass}">${lvl.state}</span></td>
          <td style="color:#9aa5b5;">${distPts}</td>
        </tr>
      `;
    });

    levelsTableBody.innerHTML = html;
    bindTableRowClicks();
  }

  function bindTableRowClicks() {
    levelsTableBody.querySelectorAll("tr").forEach((row) => {
      row.addEventListener("click", () => {
        focusLevel(Number(row.dataset.levelIndex), true);
      });
    });
  }

  function updateFocusedLevelRow() {
    if (!levelsTableBody) return;
    levelsTableBody.querySelectorAll("tr[data-level-index]").forEach((row) => {
      const lvl = state.levels[Number(row.dataset.levelIndex)];
      const focused = !!lvl && levelFocusKey(lvl) === state.focusedLevelKey;
      row.classList.toggle("level-row-focused", focused);
      row.setAttribute("aria-selected", focused ? "true" : "false");
      if (focused) row.scrollIntoView({ block: "nearest" });
    });
  }

  function focusLevel(index, centerChart) {
    const lvl = state.levels && state.levels[index];
    if (!lvl) return;
    state.focusedLevelKey = levelFocusKey(lvl);
    updateFocusedLevelRow();
    renderVisualRaysAndMarkers();
    if (!centerChart || !state.candles.length) return;

    const candleIndex = candleIndexOf(Number(lvl.time));
    const range = chart.timeScale().getVisibleLogicalRange();
    const visibleWidth = range && Number.isFinite(range.from) && Number.isFinite(range.to)
      ? Math.max(30, range.to - range.from) : Math.min(100, state.candles.length);
    const half = visibleWidth / 2;
    chart.timeScale().setVisibleLogicalRange({
      from: Math.max(-2, candleIndex - half),
      to: Math.min(state.candles.length + 2, candleIndex + half),
    });
    requestAnimationFrame(() => {
      const candle = state.candles[candleIndex];
      if (candle && Number.isFinite(Number(lvl.price))) {
        chart.setCrosshairPosition(Number(lvl.price), candle.time, activeChartSeries());
      }
    });
  }

  function levelHitAtChartPoint(point, time) {
    if (!point || !state.candles.length || !state.levels.length) return -1;
    const clickedIndex = candleIndexOf(time);
    const price = Number(activeChartSeries().coordinateToPrice(point.y));
    if (!Number.isFinite(price)) return -1;
    let bestIndex = -1;
    let bestDistance = Infinity;
    state.levels.forEach((lvl, index) => {
      if (!state.renderedLevelKeys.includes(levelFocusKey(lvl))) return;
      const startIndex = candleIndexOf(Number(lvl.start_time || lvl.time));
      const startTime = Number(lvl.start_time || lvl.time);
      const endTime = lvl.end_time && Number(lvl.end_time) > startTime
        ? Number(lvl.end_time)
        : state.candles[Math.min(state.candles.length - 1, startIndex + 8)].time;
      const endIndex = candleIndexOf(endTime);
      if (clickedIndex < startIndex - 1 || clickedIndex > endIndex + 1) return;

      let distance;
      if (lvl.box_top != null && lvl.box_bottom != null) {
        const low = Math.min(Number(lvl.box_top), Number(lvl.box_bottom));
        const high = Math.max(Number(lvl.box_top), Number(lvl.box_bottom));
        distance = price >= low && price <= high
          ? 0
          : Math.min(Math.abs(Number(activeChartSeries().priceToCoordinate(low)) - point.y),
              Math.abs(Number(activeChartSeries().priceToCoordinate(high)) - point.y));
      } else {
        const y = Number(activeChartSeries().priceToCoordinate(Number(lvl.price)));
        if (!Number.isFinite(y)) return;
        distance = Math.abs(y - point.y);
      }
      if (Number.isFinite(distance) && distance <= 10 && distance < bestDistance) {
        bestDistance = distance;
        bestIndex = index;
      }
    });
    return bestIndex;
  }

  // =========================================================================
  // Manual drawings (ported from the backtest review page): draw your own
  // Luap levels on the live chart, annotate mistakes/corrections as notes,
  // and export/import them as JSON. Types are Luap-only: BOS / COCH / IDM.
  // Stored per symbol+timeframe in localStorage.
  // =========================================================================
  const DRAW_TYPES = ["BOS", "COCH", "IDM"];
  const DRAW_COLORS = { BOS: "#7aa2ff", COCH: "#ff9100", IDM: "#ffd600" };
  const drawLabelLayer = document.getElementById("drawLabelLayer");
  const drawButtons = document.querySelectorAll(".draw-btn[data-draw]");
  const btnDrawList = document.getElementById("btnDrawList");
  const btnDrawExport = document.getElementById("btnDrawExport");
  const btnDrawImport = document.getElementById("btnDrawImport");
  const btnMagnet = document.getElementById("btnMagnet");
  const drawImportFile = document.getElementById("drawImportFile");
  const drawList = document.getElementById("drawList");
  const chartSectionEl = document.querySelector(".chart-section");

  state.drawings = [];
  state.drawingSeries = [];
  state.drawingLabels = [];
  state.drawTool = null;
  state.magnet = true; // snap drawing start-time to the bar; off = free

  function syncCrosshairMode() {
    try {
      chart.applyOptions({
        crosshair: {
          mode: state.magnet
            ? LightweightCharts.CrosshairMode.Magnet
            : LightweightCharts.CrosshairMode.Normal,
        },
      });
    } catch (e) {}
  }
  syncCrosshairMode();

  function drawKey() {
    return `msnr_drawings_${state.symbol}_${state.timeframe}`;
  }

  function loadDrawings() {
    try {
      const raw = localStorage.getItem(drawKey());
      const arr = raw ? JSON.parse(raw) : [];
      state.drawings = Array.isArray(arr)
        ? arr.filter((d) => d && DRAW_TYPES.includes(d.type)
          && isFinite(d.price) && isFinite(d.time))
        : [];
    } catch (e) {
      state.drawings = [];
    }
  }

  function saveDrawings() {
    try {
      localStorage.setItem(drawKey(), JSON.stringify(state.drawings));
    } catch (e) {}
  }

  function clearDrawingSeries() {
    state.drawingSeries.forEach((s) => {
      try { chart.removeSeries(s); } catch (e) {}
    });
    state.drawingSeries = [];
    state.drawingLabels = [];
  }

  function renderDrawLabels() {
    if (!drawLabelLayer) return;
    drawLabelLayer.innerHTML = "";
    const frag = document.createDocumentFragment();
    (state.drawingLabels || []).forEach((lb) => {
      let x = null, y = null;
      try { x = chart.timeScale().timeToCoordinate(lb.tBar); } catch (e) {}
      try { y = activeChartSeries().priceToCoordinate(lb.price); } catch (e) {}
      const el = document.createElement("div");
      el.className = "chart-tag tag-plain draw-human";
      el.textContent = lb.text;
      if (x === null || x === undefined || y === null || y === undefined) {
        el.style.display = "none";
      } else {
        el.style.display = "block";
        el.style.transform = `translate(${x}px, ${y}px) translate(-50%, -50%)`;
        if (lb.color) el.style.color = lb.color;
      }
      frag.appendChild(el);
    });
    drawLabelLayer.appendChild(frag);
  }

  function renderDrawings() {
    clearDrawingSeries();
    if (!state.candles || state.candles.length === 0) return;
    const lastT = state.candles[state.candles.length - 1].time;
    state.drawings.forEach((d) => {
      const startT = state.candles[candleIndexOf(d.time)].time;
      const ray = chart.addLineSeries({
        color: DRAW_COLORS[d.type] || "#e6ebf2",
        lineWidth: 1,
        lineStyle: LightweightCharts.LineStyle.Dashed,
        crosshairMarkerVisible: false,
        priceLineVisible: false,
        lastValueVisible: false,
      });
      ray.setData([
        { time: startT, value: d.price },
        { time: lastT, value: d.price }
      ]);
      state.drawingSeries.push(ray);
      state.drawingLabels.push({
        tBar: startT, price: d.price,
        text: ("✎ " + d.type + (d.note ? ": " + d.note : "")).slice(0, 60),
        color: DRAW_COLORS[d.type],
      });
    });
    renderDrawLabels();
  }

  try {
    chart.timeScale().subscribeVisibleLogicalRangeChange(() => renderDrawLabels());
  } catch (e) {}

  function setDrawTool(type) {
    state.drawTool = state.drawTool === type ? null : type;
    drawButtons.forEach((b) => {
      b.classList.toggle("active", b.dataset.draw === state.drawTool);
    });
    if (chartSectionEl) chartSectionEl.classList.toggle("drawing", !!state.drawTool);
  }

  drawButtons.forEach((btn) => {
    btn.addEventListener("click", () => setDrawTool(btn.dataset.draw));
  });

  if (btnMagnet) {
    btnMagnet.addEventListener("click", () => {
      state.magnet = !state.magnet;
      btnMagnet.classList.toggle("active", state.magnet);
      syncCrosshairMode();
    });
  }

  chart.subscribeClick((param) => {
    if (!state.drawTool || !param || !param.point || param.time === undefined) return;
    const tNum = Number(param.time);
    if (!isFinite(tNum) || !state.candles.length) return;
    const bi = candleIndexOf(tNum);
    const barT = state.magnet
      ? state.candles[bi].time
      : Math.round(tNum);
    let price = null;
    try {
      const s = activeChartSeries();
      if (s && typeof s.coordinateToPrice === "function") {
        price = s.coordinateToPrice(param.point.y);
      }
    } catch (e) {}
    if (price === null || !isFinite(price)) {
      const c = state.candles[bi];
      price = c ? c.close : null;
    }
    if (price === null || !isFinite(price)) return;
    if (state.magnet) {
      const c = state.candles[bi];
      if (c) {
        const cands = [c.open, c.high, c.low, c.close];
        price = cands.reduce((a, b) =>
          (Math.abs(b - price) < Math.abs(a - price) ? b : a));
      }
    }
    state.drawings.push({
      id: `d${Date.now().toString(36)}${Math.floor(Math.random() * 1e4)}`,
      type: state.drawTool,
      price: Math.round(price * 1000) / 1000,
      time: barT,
      note: "",
      created_at: new Date().toISOString(),
    });
    saveDrawings();
    renderDrawings();
    renderDrawList();
    // Stay engaged (TradingView-style): click the tool again to stop.
  });

  function renderDrawList() {
    if (!drawList) return;
    if (!state.drawings.length) {
      drawList.innerHTML = `<div class="empty-state">No drawings yet. Pick a tool above, then click the chart.</div>`;
      return;
    }
    drawList.innerHTML = "";
    [...state.drawings].reverse().forEach((d) => {
      const row = document.createElement("div");
      row.className = "draw-row";
      const kind = document.createElement("span");
      kind.className = "draw-kind";
      kind.textContent = d.type;
      kind.style.color = DRAW_COLORS[d.type] || "";
      const pr = document.createElement("span");
      pr.className = "draw-price";
      pr.textContent = Number(d.price).toFixed(2);
      const note = document.createElement("span");
      note.className = "draw-note";
      note.textContent = d.note || "(no note — click to add)";
      note.title = "Click to edit note";
      note.addEventListener("click", () => {
        const next = window.prompt(`Note for this ${d.type} level:`, d.note || "");
        if (next === null) return;
        d.note = (next || "").slice(0, 140);
        saveDrawings();
        renderDrawings();
        renderDrawList();
      });
      const del = document.createElement("button");
      del.className = "draw-del";
      del.textContent = "✕";
      del.title = "Delete drawing";
      del.addEventListener("click", () => {
        state.drawings = state.drawings.filter((x) => x.id !== d.id);
        saveDrawings();
        renderDrawings();
        renderDrawList();
      });
      row.appendChild(kind);
      row.appendChild(pr);
      row.appendChild(note);
      row.appendChild(del);
      drawList.appendChild(row);
    });
  }

  if (btnDrawList) {
    btnDrawList.addEventListener("click", () => {
      if (!drawList) return;
      const open = drawList.style.display !== "none";
      drawList.style.display = open ? "none" : "block";
      if (!open) renderDrawList();
    });
  }

  if (btnDrawExport) {
    btnDrawExport.addEventListener("click", () => {
      const payload = {
        app: "MSNR Terminal drawings",
        version: 1,
        symbol: state.symbol,
        timeframe: state.timeframe,
        exported_at: new Date().toISOString(),
        count: state.drawings.length,
        drawings: state.drawings,
      };
      const blob = new Blob([JSON.stringify(payload, null, 2)],
        { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `drawings_${state.symbol}_${state.timeframe}.json`;
      document.body.appendChild(a);
      a.click();
      setTimeout(() => {
        URL.revokeObjectURL(a.href);
        a.remove();
      }, 500);
    });
  }

  if (btnDrawImport) {
    btnDrawImport.addEventListener("click", () => {
      if (drawImportFile) drawImportFile.click();
    });
  }

  if (drawImportFile) {
    drawImportFile.addEventListener("change", () => {
      const file = drawImportFile.files && drawImportFile.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        try {
          const data = JSON.parse(reader.result);
          const arr = Array.isArray(data) ? data : data.drawings;
          if (!Array.isArray(arr)) throw new Error("no drawings array");
          let added = 0;
          arr.forEach((d) => {
            if (!d || !DRAW_TYPES.includes(d.type)
                || !isFinite(Number(d.price)) || !isFinite(Number(d.time))) return;
            if (state.drawings.some((x) => x.id === d.id)) return;
            state.drawings.push({
              id: String(d.id || `d${Date.now().toString(36)}${added}`),
              type: d.type,
              price: Number(d.price),
              time: Number(d.time),
              note: String(d.note || "").slice(0, 140),
              created_at: String(d.created_at || new Date().toISOString()),
            });
            added++;
          });
          saveDrawings();
          renderDrawings();
          renderDrawList();
          alert(`Imported ${added} drawing(s).`);
        } catch (err) {
          alert(`Import failed: ${err.message}`);
        }
        drawImportFile.value = "";
      };
      reader.readAsText(file);
    });
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && state.drawTool
        && !/INPUT|TEXTAREA|SELECT/.test(e.target.tagName || "")) {
      setDrawTool(state.drawTool);
    }
  });

  chart.subscribeClick((param) => {
    if (state.drawTool) return; // clicks place drawings while a tool is active
    if (!param || !param.point || !param.time || !state.levels.length) return;
    const index = levelHitAtChartPoint(param.point, param.time);
    if (index >= 0) focusLevel(index, false);
  });

  // =========================================================================
  // Event Listeners & Filter Controls
  // =========================================================================

  symbolSelect.addEventListener("change", (e) => {
    state.symbol = e.target.value;
    refreshData();
  });

  tfButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      tfButtons.forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      state.timeframe = btn.dataset.tf;
      if (isAgenticPage && window.__agentDashboardState) {
        window.__agentDashboardState.timeframe = state.timeframe;
      }
      // Overflow dropdown: show the picked sub-TF on the toggle, close menu.
      if (tfMoreBtn && tfDropdownMenu) {
        const inMenu = btn.closest && btn.closest("#tfDropdownMenu");
        tfMoreBtn.textContent = inMenu ? (btn.textContent.trim() + " ▾") : "More ▾";
        tfMoreBtn.classList.toggle("active", !!inMenu);
        tfDropdownMenu.classList.remove("open");
      }
      refreshData();
    });
  });

  // Overflow dropdown open/close.
  if (tfMoreBtn && tfDropdownMenu) {
    tfMoreBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      tfDropdownMenu.classList.toggle("open");
    });
    document.addEventListener("click", () => tfDropdownMenu.classList.remove("open"));
  }

  if (btnCandles) btnCandles.addEventListener("click", () => {
    btnCandles.classList.add("active");
    btnLine.classList.remove("active");
    state.chartType = "candles";
    if (isAgenticPage && window.__agentDashboardState) window.__agentDashboardState.chartType = state.chartType;
    btnCandles.setAttribute("aria-pressed", "true");
    if (btnLine) btnLine.setAttribute("aria-pressed", "false");
    syncChartSeriesVisibility();
    renderVisualRaysAndMarkers();
  });

  if (btnLine) btnLine.addEventListener("click", () => {
    btnLine.classList.add("active");
    btnCandles.classList.remove("active");
    state.chartType = "line";
    if (isAgenticPage && window.__agentDashboardState) window.__agentDashboardState.chartType = state.chartType;
    btnLine.setAttribute("aria-pressed", "true");
    if (btnCandles) btnCandles.setAttribute("aria-pressed", "false");
    syncChartSeriesVisibility();
    renderVisualRaysAndMarkers();
  });

  if (btnRefresh) btnRefresh.addEventListener("click", () => refreshData());
  if (btnResetZoom) btnResetZoom.addEventListener("click", () => chart.timeScale().fitContent());

  // =========================================================================
  // Bot Settings drawer — entry modules (strategy library management).
  // =========================================================================

  function openSettings() {
    if (settingsDrawer) settingsDrawer.classList.add("open");
    if (settingsBackdrop) settingsBackdrop.classList.add("open");
    fetchModules();
    fetchFamilies();
  }

  function closeSettings() {
    if (settingsDrawer) settingsDrawer.classList.remove("open");
    if (settingsBackdrop) settingsBackdrop.classList.remove("open");
  }

  async function fetchModules() {
    if (!modulesList) return;
    try {
      const res = await fetch("/api/settings/modules");
      if (!res.ok) throw new Error("settings API unavailable");
      const data = await res.json();
      renderModulesList(data.modules || []);
    } catch (err) {
      modulesList.innerHTML = `<div class="empty-state">Could not load entry modules.</div>`;
    }
  }

  function renderModulesList(modules) {
    const on = modules.filter((m) => m.enabled).length;
    if (modulesCountBadge) modulesCountBadge.textContent = `${on} on`;
    if (!modules.length) {
      modulesList.innerHTML = `<div class="empty-state">No entry modules registered.</div>`;
      return;
    }
    modulesList.innerHTML = "";
    modules.forEach((mod) => {
      const row = document.createElement("div");
      row.className = "module-row";
      const info = document.createElement("div");
      info.className = "module-info";
      const name = document.createElement("span");
      name.className = "module-name";
      name.textContent = mod.name;
      const desc = document.createElement("span");
      desc.className = "module-desc";
      desc.textContent = mod.description || mod.engine;
      info.appendChild(name);
      info.appendChild(desc);
      const toggle = document.createElement("label");
      toggle.className = "switch";
      const input = document.createElement("input");
      input.type = "checkbox";
      input.checked = !!mod.enabled;
      input.addEventListener("change", () => toggleModule(mod.id, input.checked, input));
      const slider = document.createElement("span");
      slider.className = "slider round";
      toggle.appendChild(input);
      toggle.appendChild(slider);
      row.appendChild(info);
      row.appendChild(toggle);
      modulesList.appendChild(row);
    });
    if (window.lucide) lucide.createIcons();
  }

  async function toggleModule(id, enabled, input) {
    try {
      const res = await fetch(
        `/api/settings/modules/${encodeURIComponent(id)}?enabled=${enabled}`,
        { method: "POST" }
      );
      if (!res.ok) throw new Error("toggle failed");
      fetchModules();
      refreshData(); // entry zones + execution deck follow the registry
    } catch (err) {
      if (input) input.checked = !enabled;
    }
  }

  async function setAllModules(enabled) {
    try {
      const res = await fetch("/api/settings/modules");
      if (!res.ok) return;
      const data = await res.json();
      for (const mod of data.modules || []) {
        if (!!mod.enabled !== enabled) {
          await fetch(
            `/api/settings/modules/${encodeURIComponent(mod.id)}?enabled=${enabled}`,
            { method: "POST" }
          );
        }
      }
      fetchModules();
      refreshData();
    } catch (err) {}
  }

  // =========================================================================
  // Bot Settings drawer — agent indicator families (what the agent is offered)
  // =========================================================================

  async function fetchFamilies() {
    if (!familiesList) return;
    try {
      const res = await fetch("/api/settings/families");
      if (!res.ok) throw new Error("families API unavailable");
      const data = await res.json();
      renderFamiliesList(data.families || []);
    } catch (err) {
      familiesList.innerHTML = `<div class="empty-state">Could not load indicator families.</div>`;
    }
  }

  function renderFamiliesList(families) {
    const on = families.filter((f) => f.enabled).length;
    if (familiesCountBadge) familiesCountBadge.textContent = `${on} on`;
    if (!families.length) {
      familiesList.innerHTML = `<div class="empty-state">No indicator families registered.</div>`;
      return;
    }
    familiesList.innerHTML = "";
    families.forEach((fam) => {
      const row = document.createElement("div");
      row.className = "module-row";
      const info = document.createElement("div");
      info.className = "module-info";
      const name = document.createElement("span");
      name.className = "module-name";
      name.textContent = fam.name || fam.id;
      const desc = document.createElement("span");
      desc.className = "module-desc";
      desc.textContent = fam.description || fam.id;
      info.appendChild(name);
      info.appendChild(desc);
      const toggle = document.createElement("label");
      toggle.className = "switch";
      const input = document.createElement("input");
      input.type = "checkbox";
      input.checked = !!fam.enabled;
      input.addEventListener("change", () => toggleFamily(fam.id, input.checked, input));
      const slider = document.createElement("span");
      slider.className = "slider round";
      toggle.appendChild(input);
      toggle.appendChild(slider);
      row.appendChild(info);
      row.appendChild(toggle);
      familiesList.appendChild(row);
    });
  }

  async function toggleFamily(id, enabled, input) {
    try {
      const res = await fetch(
        `/api/settings/families/${encodeURIComponent(id)}?enabled=${enabled}`,
        { method: "POST" }
      );
      if (!res.ok) throw new Error("toggle failed");
      fetchFamilies();
    } catch (err) {
      if (input) input.checked = !enabled;
    }
  }

  if (btnSettings) btnSettings.addEventListener("click", openSettings);
  if (brandSection) brandSection.addEventListener("click", openSettings);
  if (btnCloseSettings) btnCloseSettings.addEventListener("click", closeSettings);
  if (settingsBackdrop) settingsBackdrop.addEventListener("click", closeSettings);
  // Single Escape handler for both drawers — prefer whichever is open so one
  // press never tears down both at once.
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (agentDrawer && agentDrawer.classList.contains("open")) {
      closeAgent();
    } else if (settingsDrawer && settingsDrawer.classList.contains("open")) {
      closeSettings();
    }
  });
  if (btnModulesAll) btnModulesAll.addEventListener("click", () => setAllModules(true));
  if (btnModulesNone) btnModulesNone.addEventListener("click", () => setAllModules(false));

  // =========================================================================
  // Agent Panel + Chat — reads the store, never duplicates it. Every section
  // is rendered from GET /api/agent/panel. Polling runs only while the drawer
  // is open, so a closed panel costs nothing.
  // =========================================================================

  let agentPollTimer = null;
  let agentLastPanel = null;
  let agentEventSource = null;
  let agentLastEventId = 0;

  function openAgent() {
    if (agentDrawer) agentDrawer.classList.add("open");
    if (agentBackdrop) agentBackdrop.classList.add("open");
    // Pre-fetch placeholder: AGENT_ENABLED mirrors config/settings.py's AGENT_ENABLED
    // autostart default, so the kill switch and status row are not blank before the
    // first GET. The /api/agent/panel fetch below corrects them to the store gate.
    if (!agentLastPanel) {
      if (agentEnableToggle) agentEnableToggle.checked = AGENT_ENABLED;
      renderAgentStatus({ enabled: AGENT_ENABLED, running: false, paused: false });
    }
    fetchAgentPanel();
    startAgentEventStream();
    if (!agentPollTimer) {
      agentPollTimer = setInterval(() => {
        if (agentDrawer && agentDrawer.classList.contains("open")) fetchAgentPanel();
      }, 10000);
    }
  }

  function closeAgent() {
    if (agentDrawer) agentDrawer.classList.remove("open");
    if (agentBackdrop) agentBackdrop.classList.remove("open");
    if (agentPollTimer) {
      clearInterval(agentPollTimer);
      agentPollTimer = null;
    }
    if (agentEventSource) {
      const lastId = Number(agentEventSource.lastEventId || 0);
      if (lastId > agentLastEventId) agentLastEventId = lastId;
      agentEventSource.close();
      agentEventSource = null;
    }
  }

  function agentShowError(message) {
    if (!agentError) return;
    agentError.textContent = message || "";
    agentError.hidden = !message;
  }

  // Server-supplied seconds_remaining only — never the browser clock.
  function formatCountdown(seconds) {
    const n = Number(seconds);
    if (seconds === null || seconds === undefined || !isFinite(n)) return "—";
    const total = Math.max(0, Math.floor(n));
    const d = Math.floor(total / 86400);
    const h = Math.floor((total % 86400) / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    const pad = (x) => String(x).padStart(2, "0");
    if (d > 0) return `${d}d ${pad(h)}h`;
    if (h > 0) return `${h}h ${pad(m)}m`;
    if (m > 0) return `${m}m ${pad(s)}s`;
    return `${s}s`;
  }

  function agentKvRow(key, value, container) {
    if (!container) return;
    const row = document.createElement("div");
    row.className = "agent-kv-row";
    const k = document.createElement("span");
    k.className = "agent-kv-key";
    k.textContent = key;
    const v = document.createElement("span");
    v.className = "agent-kv-val";
    v.textContent = value == null || value === "" ? "—" : String(value);
    row.appendChild(k);
    row.appendChild(v);
    container.appendChild(row);
  }

  function renderAgentView(view) {
    if (!agentView) return;
    const v = view || {};
    const families = Array.isArray(v.families) ? v.families.join(", ") : (v.families || "");
    agentView.textContent = "";
    agentKvRow("symbol", v.symbol, agentView);
    agentKvRow("timeframe", v.timeframe, agentView);
    agentKvRow("bars", v.bars, agentView);
    agentKvRow("families", families, agentView);
  }

  function renderAgentThesis(thesis) {
    if (!agentThesis) return;
    const t = thesis || {};
    const hasThesis = !!(t.storyline || (t.bias && t.bias !== "none") || t.invalidation);
    if (!hasThesis) {
      agentThesis.innerHTML = `<div class="empty-state">No thesis yet.</div>`;
      return;
    }
    agentThesis.textContent = "";
    const head = document.createElement("div");
    head.className = "agent-row-head";
    const bias = document.createElement("span");
    bias.className = "agent-bias";
    bias.textContent = t.bias || "none";
    head.appendChild(bias);
    if (t.confidence != null && !isNaN(Number(t.confidence))) {
      const conf = document.createElement("span");
      conf.className = "agent-confidence";
      conf.textContent = `${Math.round(Number(t.confidence) * 100)}%`;
      head.appendChild(conf);
    }
    agentThesis.appendChild(head);
    const story = document.createElement("p");
    story.className = "agent-storyline";
    story.textContent = t.storyline || "—";
    agentThesis.appendChild(story);
    if (t.invalidation) {
      const inv = document.createElement("p");
      inv.className = "agent-invalidation";
      inv.textContent = `Invalidation: ${t.invalidation}`;
      agentThesis.appendChild(inv);
    }
    if (t.updated_at) {
      const up = document.createElement("span");
      up.className = "agent-updated";
      up.textContent = `updated ${t.updated_at}`;
      agentThesis.appendChild(up);
    }
  }

  function renderAgentSubs(subs) {
    // Pins are rendered by renderAgentPins from the dedicated panel.pins projection,
    // so drop kind==="pin" rows here to avoid showing the same pin twice.
    const list = (Array.isArray(subs) ? subs : []).filter((s) => s.kind !== "pin");
    if (agentSubsCountBadge) agentSubsCountBadge.textContent = String(list.length);
    if (!agentSubs) return;
    if (!list.length) {
      agentSubs.innerHTML = `<div class="empty-state">No open subscriptions.</div>`;
      return;
    }
    agentSubs.textContent = "";
    list.forEach((sub) => {
      const row = document.createElement("div");
      row.className = "agent-row";
      const head = document.createElement("div");
      head.className = "agent-row-head";
      const kind = document.createElement("span");
      kind.className = "agent-kind";
      kind.textContent = sub.kind || "watch";
      const cond = document.createElement("span");
      cond.className = "agent-cond";
      cond.textContent = sub.condition || "";
      const state = document.createElement("span");
      state.className = "agent-state";
      state.textContent = sub.state || "";
      const rem = document.createElement("span");
      rem.className = "agent-countdown";
      rem.textContent = formatCountdown(sub.seconds_remaining);
      head.appendChild(kind);
      head.appendChild(cond);
      head.appendChild(state);
      head.appendChild(rem);
      row.appendChild(head);
      if (sub.summary) {
        const sum = document.createElement("div");
        sum.className = "agent-row-summary";
        sum.textContent = sub.summary;
        row.appendChild(sum);
      }
      agentSubs.appendChild(row);
    });
  }

  function renderAgentPins(pins) {
    const list = Array.isArray(pins) ? pins : [];
    if (agentPinsCountBadge) agentPinsCountBadge.textContent = String(list.length);
    if (!agentPins) return;
    if (!list.length) {
      agentPins.innerHTML = `<div class="empty-state">No pins.</div>`;
      return;
    }
    agentPins.textContent = "";
    list.forEach((pin) => {
      const row = document.createElement("div");
      row.className = "agent-row agent-row-pin";
      const head = document.createElement("div");
      head.className = "agent-row-head";
      const kind = document.createElement("span");
      kind.className = "agent-kind";
      kind.textContent = "pin";
      const level = document.createElement("span");
      level.className = "agent-cond";
      level.textContent = pin.level_key || "";
      const state = document.createElement("span");
      state.className = "agent-state";
      state.textContent = pin.status || "";
      head.appendChild(kind);
      head.appendChild(level);
      head.appendChild(state);
      row.appendChild(head);
      if (pin.note) {
        const note = document.createElement("div");
        note.className = "agent-row-summary";
        note.textContent = pin.note;
        row.appendChild(note);
      }
      agentPins.appendChild(row);
    });
  }

  function renderAgentProposals(proposals) {
    const list = Array.isArray(proposals) ? proposals : [];
    if (agentProposalsCountBadge) agentProposalsCountBadge.textContent = String(list.length);
    if (!agentProposals) return;
    if (!list.length) {
      agentProposals.innerHTML = `<div class="empty-state">No proposals.</div>`;
      return;
    }
    agentProposals.textContent = "";
    list.forEach((p) => {
      const row = document.createElement("div");
      row.className = "agent-row";
      const head = document.createElement("div");
      head.className = "agent-row-head";
      const bias = document.createElement("span");
      bias.className = "agent-bias";
      bias.textContent = p.bias || "none";
      const setup = document.createElement("span");
      setup.className = "agent-cond";
      setup.textContent = p.setup || "";
      const state = document.createElement("span");
      state.className = "agent-state";
      state.textContent = p.status || "";
      head.appendChild(bias);
      head.appendChild(setup);
      head.appendChild(state);
      row.appendChild(head);
      const parts = [];
      if (p.entry != null) parts.push(`entry ${p.entry}`);
      if (p.sl != null) parts.push(`SL ${p.sl}`);
      if (p.tp != null) parts.push(`TP ${p.tp}`);
      const detail = document.createElement("div");
      detail.className = "agent-row-summary";
      detail.textContent = parts.join(" · ") || (p.reason || "");
      row.appendChild(detail);
      agentProposals.appendChild(row);
    });
  }

  function renderAgentBudget(budget) {
    if (!agentBudget) return;
    const b = budget || {};
    const spend = b.spend_usd_today != null ? `$${Number(b.spend_usd_today).toFixed(4)}` : "—";
    agentBudget.textContent = "";
    agentKvRow("turns today", b.turns_today, agentBudget);
    agentKvRow("turns this hour", b.turns_this_hour, agentBudget);
    agentKvRow("renders today", b.renders_today, agentBudget);
    agentKvRow("spend today", spend, agentBudget);
    agentKvRow("last turn", b.last_turn_at, agentBudget);
  }

  function renderAgentTurns(turns) {
    const list = Array.isArray(turns) ? turns : [];
    if (!agentTurns) return;
    if (!list.length) {
      agentTurns.innerHTML = `<div class="empty-state">No turns logged.</div>`;
      return;
    }
    agentTurns.textContent = "";
    list.forEach((t) => {
      const row = document.createElement("div");
      row.className = "agent-turn";
      const head = document.createElement("div");
      head.className = "agent-row-head";
      const trig = document.createElement("span");
      trig.className = "agent-trigger";
      trig.textContent = t.trigger || "";
      const at = document.createElement("span");
      at.className = "agent-updated";
      at.textContent = t.started_at || "";
      head.appendChild(trig);
      head.appendChild(at);
      row.appendChild(head);
      const out = document.createElement("div");
      out.className = "agent-row-summary";
      out.textContent = t.summary || "";
      row.appendChild(out);
      agentTurns.appendChild(row);
    });
  }

  function renderAgentRender(lastRender) {
    if (!agentRender) return;
    const lr = lastRender || {};
    if (!lr.render_id) {
      agentRender.innerHTML = `<div class="empty-state">No render yet.</div>`;
      return;
    }
    agentRender.textContent = "";
    const preview = document.createElement("button");
    preview.type = "button";
    preview.className = "agent-render-preview";
    preview.title = "Click to expand chart preview";
    preview.setAttribute("aria-label", "Expand agent chart preview");
    const img = document.createElement("img");
    img.className = "agent-render-img";
    img.loading = "lazy";
    img.alt = `Render ${lr.render_id}`;
    img.src = `/api/agent/render?render_id=${encodeURIComponent(lr.render_id)}`;
    preview.appendChild(img);
    preview.addEventListener("click", () => openAgentRenderPreview(img.src, img.alt));
    agentRender.appendChild(preview);
    const m = lr.manifest || {};
    const meta = document.createElement("span");
    meta.className = "agent-updated";
    meta.textContent = [m.symbol, m.timeframe, m.rendered_at].filter(Boolean).join(" · ") || lr.render_id;
    agentRender.appendChild(meta);
  }

  function openAgentRenderPreview(src, alt) {
    if (!agentRenderModal || !agentRenderModalImage) return;
    agentRenderModalImage.src = src;
    agentRenderModalImage.alt = alt || "Expanded agent chart render";
    agentRenderModal.hidden = false;
    agentRenderModal.setAttribute("aria-hidden", "false");
    document.body.classList.add("agent-render-modal-open");
    if (btnCloseAgentRenderModal) btnCloseAgentRenderModal.focus();
  }

  function closeAgentRenderPreview() {
    if (!agentRenderModal) return;
    agentRenderModal.hidden = true;
    agentRenderModal.setAttribute("aria-hidden", "true");
    document.body.classList.remove("agent-render-modal-open");
    if (agentRenderModalImage) agentRenderModalImage.removeAttribute("src");
  }

  function startAgentEventStream() {
    if (agentEventSource || !window.EventSource) return;
    const source = new EventSource(`/api/agent/events?after=${encodeURIComponent(agentLastEventId)}`);
    agentEventSource = source;
    source.addEventListener("activity", (event) => {
      let item;
      try { item = JSON.parse(event.data); } catch (_) { return; }
      const seq = Number(event.lastEventId || item.id || 0);
      if (seq > agentLastEventId) agentLastEventId = seq;
      if (item.type === "drawing_created") {
        handleAgentDrawingCreated(item.data);
        appendAgentActivity(item);
        return;
      }
      if (item.type === "drawing_removed") {
        handleAgentDrawingRemoved(item.data);
        appendAgentActivity(item);
        return;
      }
      if (item.type === "drawings_cleared") {
        handleAgentDrawingsCleared(item.data);
        appendAgentActivity(item);
        return;
      }
      if (item.type === "drawing_lock_changed") {
        fetchAgentDrawings();
        const dashboard = window.__agentDashboardState;
        if (dashboard && window.__loadDashboard && window.__loadDashboard.loadDrawings) {
          window.__loadDashboard.loadDrawings();
        }
        appendAgentActivity(item);
        return;
      }
      appendAgentActivity(item);
    });
    // EventSource retries automatically; keep the panel usable during reconnects.
  }

  function appendAgentActivity(item) {
    if (!agentActivity) return;
    const empty = agentActivity.querySelector(".empty-state");
    if (empty) empty.remove();
    const data = item && item.data ? item.data : {};
    const row = document.createElement("div");
    row.className = `agent-activity-row${item.type === "tool_call" ? " is-tool-call" : ""}`;
    const at = document.createElement("span");
    at.className = "agent-updated";
    const date = item.at ? new Date(item.at) : null;
    at.textContent = date && !isNaN(date.getTime()) ? date.toLocaleTimeString() : "";
    const message = document.createElement("div");
    message.className = "agent-activity-message";
    if (item.type === "turn_started") {
      message.textContent = `Analysis started (${data.trigger || "turn"})`;
    } else if (item.type === "model_call_started") {
      message.textContent = `Agent thinking · model round ${data.round || "?"}`;
    } else if (item.type === "model_response") {
      const fields = Array.isArray(data.output_fields) && data.output_fields.length
        ? ` · output: ${data.output_fields.join(", ")}` : "";
      const finish = data.finish_reason ? ` · ${data.finish_reason}` : "";
      message.textContent = `Model returned ${data.tool_calls || 0} tool call(s)${finish}${fields}`;
    } else if (item.type === "tool_call") {
      const args = JSON.stringify(data.arguments || {});
      const source = data.source === "workflow_fallback" ? "Workflow fallback: " : "";
      message.textContent = `${source}calling ${data.name || "tool"}(${args.length > 420 ? `${args.slice(0, 420)}…` : args})`;
    } else if (item.type === "tool_result") {
      const source = data.source === "workflow_fallback" ? "Workflow fallback: " : "";
      message.textContent = `${source}${data.name || "Tool"} ${data.ok ? "completed" : "failed"}${data.preview ? ` · ${data.preview}` : ""}`;
    } else if (item.type === "turn_finished") {
      const status = data.analysis_status || (data.ok ? "complete" : "incomplete");
      const actions = ` · ${data.proposals || 0} proposal(s), ${data.pins || 0} pin(s), ${data.watches || 0} watch(es)`;
      const missing = Array.isArray(data.workflow_missing) && data.workflow_missing.length
        ? ` · missing: ${data.workflow_missing.join(", ")}` : "";
      message.textContent = `Analysis ${status} · ${data.tool_calls || 0} tool call(s)${actions}${missing}${data.reason ? ` · ${data.reason}` : ""}`;
    } else if (item.type === "turn_failed") {
      message.textContent = `Analysis failed · ${data.reason || "unknown error"}`;
    } else {
      message.textContent = item.type || "Agent activity";
    }
    row.appendChild(at);
    row.appendChild(message);
    agentActivity.appendChild(row);
    while (agentActivity.children.length > 80) agentActivity.firstElementChild.remove();
    agentActivity.scrollTop = agentActivity.scrollHeight;
  }

  function renderAgentStatus(panel) {
    const enabled = !!panel.enabled;
    const running = !!panel.running;
    const paused = !!panel.paused;
    if (agentEnableToggle) agentEnableToggle.checked = enabled;
    if (agentMode) agentMode.textContent = panel.mode || "—";
    if (agentModel) agentModel.textContent = panel.model || "—";
    let label = "stopped";
    let cls = "agent-off";
    if (paused) {
      label = "paused";
      cls = "agent-paused";
    } else if (running) {
      label = "running";
      cls = "agent-on";
    } else if (enabled) {
      label = "armed (idle)";
      cls = "agent-on";
    }
    if (agentRunState) agentRunState.textContent = label;
    if (agentRunDot) agentRunDot.className = `agent-dot ${cls}`;
    if (btnAgentPause) btnAgentPause.textContent = paused ? "Resume" : "Pause";
  }

  function renderAgentPanel(panel) {
    renderAgentStatus(panel);
    renderAgentView(panel.view);
    renderAgentThesis(panel.thesis);
    renderAgentSubs(panel.subscriptions);
    renderAgentPins(panel.pins);
    renderAgentProposals(panel.proposals);
    renderAgentBudget(panel.budget);
    renderAgentTurns(panel.recent_turns);
    renderAgentRender(panel.last_render);
    renderAgentPanelDrawingsFromPanel(panel.drawings || []);
    if (btnAgentRunNow) btnAgentRunNow.textContent = panel.resumable ? "Resume analysis" : "Run now";
  }

  function renderAgentPanelDrawingsFromPanel(drawings) {
    state.agentDrawings = Array.isArray(drawings) ? drawings : [];
    renderAgentDrawings();
    renderAgentPanelDrawings();
  }

  async function fetchAgentPanel() {
    try {
      const res = await fetch("/api/agent/panel");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const panel = await res.json();
      agentLastPanel = panel;
      renderAgentPanel(panel);
      agentShowError("");
    } catch (err) {
      renderAgentEmpty(err);
    }
  }

  function renderAgentEmpty(err) {
    const msg = "Agent panel unavailable.";
    if (agentThesis) agentThesis.innerHTML = `<div class="empty-state">${msg}</div>`;
    if (agentSubs) agentSubs.innerHTML = `<div class="empty-state">${msg}</div>`;
    if (agentPins) agentPins.innerHTML = `<div class="empty-state">${msg}</div>`;
    if (agentProposals) agentProposals.innerHTML = `<div class="empty-state">${msg}</div>`;
    if (agentTurns) agentTurns.innerHTML = `<div class="empty-state">${msg}</div>`;
    if (agentRender) agentRender.innerHTML = `<div class="empty-state">${msg}</div>`;
    if (agentView) agentView.textContent = "—";
    if (agentBudget) agentBudget.textContent = "—";
    // Reset the status chrome too so a failed poll shows a coherent empty panel
    // rather than stale mode/model/run-state and counts.
    if (agentMode) agentMode.textContent = "—";
    if (agentModel) agentModel.textContent = "—";
    if (agentRunState) agentRunState.textContent = "unknown";
    if (agentRunDot) agentRunDot.className = "agent-dot";
    if (agentEnableToggle) agentEnableToggle.checked = AGENT_ENABLED;
    if (agentSubsCountBadge) agentSubsCountBadge.textContent = "0";
    if (agentPinsCountBadge) agentPinsCountBadge.textContent = "0";
    if (agentProposalsCountBadge) agentProposalsCountBadge.textContent = "0";
    if (btnAgentPause) btnAgentPause.textContent = "Pause";
    agentShowError(`${msg} ${err && err.message ? `(${err.message})` : ""}`.trim());
  }

  async function agentSetEnabled(enabled, input) {
    try {
      const res = await fetch(`/api/agent/${enabled ? "enable" : "disable"}`, { method: "POST" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      await fetchAgentPanel();
      // Enabling/disabling the agent syncs the registry entry server-side, so the
      // Settings-tab module row and the dashboard entry zones go stale otherwise.
      fetchModules();
      refreshData();
    } catch (err) {
      if (input) input.checked = !enabled; // revert the optimistic toggle
      agentShowError(`Could not ${enabled ? "enable" : "disable"} the agent: ${err.message}`);
    }
  }

  async function agentTogglePause() {
    const paused = !!(agentLastPanel && agentLastPanel.paused);
    const action = paused ? "resume" : "pause";
    try {
      const res = await fetch(`/api/agent/${action}`, { method: "POST" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      // Drive the label/status from the POST response so it flips even if the
      // follow-up panel refresh below fails.
      const data = await res.json().catch(() => null);
      if (data && data.status) renderAgentStatus(data.status);
      await fetchAgentPanel();
    } catch (err) {
      agentShowError(`Could not ${action} the agent: ${err.message}`);
    }
  }

  async function agentResetContext() {
    const confirmed = window.confirm(
      "Reset the agent's analysis context? This clears its thesis, watches and pins, proposals, turn history, and last render. The chart view, enabled/paused state, and daily budget are kept."
    );
    if (!confirmed) return;
    if (btnAgentResetContext) btnAgentResetContext.disabled = true;
    try {
      const res = await fetch("/api/agent/reset-context", { method: "POST" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      await fetchAgentPanel();
    } catch (err) {
      agentShowError(`Could not reset agent context: ${err.message}`);
    } finally {
      if (btnAgentResetContext) btnAgentResetContext.disabled = false;
    }
  }

  async function agentRunNow(message, actionButton = btnAgentRunNow) {
    const text = (message || "").trim();
    const resumeRun = actionButton === btnAgentRunNow && !!(agentLastPanel && agentLastPanel.resumable);
    const oldLabel = actionButton ? actionButton.innerHTML : "";
    if (actionButton) {
      actionButton.disabled = true;
      actionButton.classList.add("is-loading");
      actionButton.innerHTML = '<span class="agent-spinner" aria-hidden="true"></span> Analyzing…';
    }
    if (actionButton === btnAgentSend && agentChatInput) agentChatInput.disabled = true;
    try {
      const url = resumeRun
        ? "/api/agent/resume-run"
        : text
          ? `/api/agent/run-now?message=${encodeURIComponent(text)}`
          : "/api/agent/run-now";
      const res = await fetch(url, { method: "POST" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (data.ok === false) {
        const outcome = data.outcome || {};
        const reason = outcome.reason || "the turn was refused";
        agentShowError(outcome.output && outcome.output.resumable
          ? `Analysis paused and can be resumed: ${reason}`
          : `Turn not run: ${reason}`);
      } else {
        agentShowError("");
      }
      await fetchAgentPanel();
    } catch (err) {
      agentShowError(`Run failed: ${err.message}`);
      if (actionButton === btnAgentRunNow) {
        await fetchAgentPanel();
        agentShowError(`Run failed: ${err.message}`);
      }
    } finally {
      if (actionButton) {
        actionButton.disabled = false;
        actionButton.classList.remove("is-loading");
        if (actionButton === btnAgentRunNow && agentLastPanel) {
          actionButton.textContent = agentLastPanel.resumable ? "Resume analysis" : "Run now";
        } else {
          actionButton.innerHTML = oldLabel;
        }
      }
      if (actionButton === btnAgentSend && agentChatInput) agentChatInput.disabled = false;
    }
  }

  // ------------------------------------------------------------------ agent chat slider panel

  let agentChatHistory = [];
  let agentChatSending = false;

  function openAgentChat() {
    if (agentChatSlider) agentChatSlider.hidden = false;
    document.body.style.overflow = "hidden";
    fetchAgentChatHistory();
  }

  function closeAgentChat() {
    if (agentChatSlider) agentChatSlider.hidden = true;
    document.body.style.overflow = "";
  }

  async function fetchAgentChatHistory() {
    if (!agentChatMessages) return;
    try {
      const res = await fetch("/api/agent/chat/history?limit=50");
      if (!res.ok) return;
      const data = await res.json();
      const messages = Array.isArray(data.messages) ? data.messages : [];
      agentChatHistory = messages;
      renderAgentChatHistory();
    } catch (err) {
      // Chat history is a nice-to-have; never block the panel.
    }
  }

  function renderAgentChatHistory() {
    if (!agentChatMessages) return;
    agentChatMessages.textContent = "";
    if (!agentChatHistory.length) {
      agentChatMessages.innerHTML = `<div class="agent-chat-empty">Ask the agent about the market. Same prompt, same tools — it can render charts, look up levels, set watches, and propose trades. Use it to refine your strategy prompt.</div>`;
      return;
    }
    // Newest first from the API; render oldest first. Every field shown here
    // comes from the durable turn log, so the conversation (texts, evidence,
    // render images) survives a server restart.
    [...agentChatHistory].reverse().forEach((turn) => {
      const output = turn.output || {};
      const summaryFallback = turn.summary || output.reasoning || output.analysis_error || output.conclusion || "";

      // The operator's message.
      const userText = (turn.message || "").trim();
      if (userText) {
        const userMsg = document.createElement("div");
        userMsg.className = "agent-chat-msg user";
        const meta = document.createElement("div");
        meta.className = "agent-chat-meta";
        const when = document.createElement("span");
        when.textContent = turn.started_at ? new Date(turn.started_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";
        meta.appendChild(when);
        userMsg.appendChild(meta);
        const bubble = document.createElement("div");
        bubble.className = "agent-chat-bubble";
        bubble.textContent = userText;
        userMsg.appendChild(bubble);
        agentChatMessages.appendChild(userMsg);
      }

      // The agent's reply.
      const agentMsg = document.createElement("div");
      agentMsg.className = "agent-chat-msg agent";
      const meta = document.createElement("div");
      meta.className = "agent-chat-meta";
      const when = document.createElement("span");
      when.textContent = turn.started_at ? new Date(turn.started_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";
      meta.appendChild(when);
      agentMsg.appendChild(meta);
      const bubble = document.createElement("div");
      bubble.className = "agent-chat-bubble";
      bubble.textContent = turn.chat_response || summaryFallback || "(no response)";
      agentMsg.appendChild(bubble);

      // Durable evidence: aggregate tool activity from the turn log.
      const calls = turn.calls || 0;
      if (calls > 0) {
        const ev = document.createElement("div");
        ev.className = "agent-chat-tool";
        const head = document.createElement("div");
        head.className = "agent-chat-tool-head";
        head.textContent = `evidence · ${calls} tool call${calls !== 1 ? "s" : ""}`;
        const body = document.createElement("div");
        body.className = "agent-chat-tool-body";
        body.textContent = `Renders: ${turn.renders || 0} · tokens: ${turn.tokens || 0} · ${turn.first_call || "—"}`;
        ev.appendChild(head);
        ev.appendChild(body);
        agentMsg.appendChild(ev);
      }

      // Durable render image: the turn's render_id is stored in the record and
      // the PNG is served from disk, so this survives a server restart.
      if (turn.render_id) {
        agentMsg.appendChild(makeAgentChatRender(
          `/api/agent/render?render_id=${encodeURIComponent(turn.render_id)}`,
          "Agent chart render · click to expand",
        ));
      }
      agentChatMessages.appendChild(agentMsg);
    });
    agentChatMessages.scrollTop = agentChatMessages.scrollHeight;
  }

  function renderAgentChatUserMessage(text) {
    if (!agentChatMessages) return;
    // Clear only the empty-state placeholder, not the conversation history.
    const empty = agentChatMessages.querySelector(".agent-chat-empty");
    if (empty) empty.remove();
    const msg = document.createElement("div");
    msg.className = "agent-chat-msg user";
    const meta = document.createElement("div");
    meta.className = "agent-chat-meta";
    const when = document.createElement("span");
    when.textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    meta.appendChild(when);
    msg.appendChild(meta);
    const bubble = document.createElement("div");
    bubble.className = "agent-chat-bubble";
    bubble.textContent = text;
    msg.appendChild(bubble);
    agentChatMessages.appendChild(msg);
    agentChatMessages.scrollTop = agentChatMessages.scrollHeight;
    return msg;
  }

  function appendAgentChatAgentBubble(container, text) {
    const bubble = document.createElement("div");
    bubble.className = "agent-chat-bubble";
    bubble.textContent = text || "(no response)";
    container.appendChild(bubble);
    return bubble;
  }

  // One chat chart render; the image opens the full-size preview modal on click.
  function makeAgentChatRender(src, caption) {
    const rd = document.createElement("div");
    rd.className = "agent-chat-render";
    const img = document.createElement("img");
    img.src = src;
    img.alt = "Agent chart render";
    img.loading = "lazy";
    img.title = "Click to expand";
    img.addEventListener("click", () => openAgentRenderPreview(img.src, img.alt));
    rd.appendChild(img);
    const cap = document.createElement("div");
    cap.className = "agent-chat-render-cap";
    cap.textContent = caption || "Agent chart render · click to expand";
    rd.appendChild(cap);
    return rd;
  }

  async function agentSendChat(message) {
    const input = agentChatInputSlider || agentChatInput;
    if (!input) return;
    const text = (message || input.value || "").trim();
    if (!text) return;
    if (agentChatSending) return;
    agentChatSending = true;

    renderAgentChatUserMessage(text);
    input.value = "";

    // Loading state: the Send button becomes a spinner, both inputs disable.
    const sendBtn = btnAgentSendSlider || btnAgentSend;
    const oldBtnLabel = sendBtn ? sendBtn.innerHTML : "";
    if (sendBtn) {
      sendBtn.disabled = true;
      sendBtn.classList.add("is-loading");
      sendBtn.innerHTML = '<span class="agent-spinner" aria-hidden="true"></span>';
    }
    input.disabled = true;

    const agentMsg = document.createElement("div");
    agentMsg.className = "agent-chat-msg agent";
    const meta = document.createElement("div");
    meta.className = "agent-chat-meta";
    const when = document.createElement("span");
    when.textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    meta.appendChild(when);
    agentMsg.appendChild(meta);
    const evidence = document.createElement("div");
    evidence.className = "agent-chat-evidence";
    agentMsg.appendChild(evidence);
    agentChatMessages.appendChild(agentMsg);
    agentChatMessages.scrollTop = agentChatMessages.scrollHeight;

    // Placeholder bubble replaced by the final reply.
    const placeholder = document.createElement("div");
    placeholder.className = "agent-chat-bubble agent-chat-thinking";
    placeholder.textContent = "thinking…";
    agentMsg.appendChild(placeholder);

    function scrollChatBottom() {
      agentChatMessages.scrollTop = agentChatMessages.scrollHeight;
    }

    function addEventRow(kind, lines) {
      const row = document.createElement("div");
      row.className = `agent-chat-evt is-${kind}`;
      row.textContent = lines.replace(/\s+/g, " ").slice(0, 220);
      evidence.appendChild(row);
      scrollChatBottom();
    }

    function addRender(data) {
      const renderId = data.render_id || "";
      if (!renderId || evidence.querySelector(`[data-render-id="${renderId}"]`)) {
        addEventRow("info", `chart rendered (${data.bars || "?"} tags)`);
        return;
      }
      const rd = makeAgentChatRender(
        `/api/agent/render?render_id=${encodeURIComponent(renderId)}`,
        "Agent chart render" + (data.timeframe ? ` · ${data.timeframe}` : "") + " · click to expand",
      );
      rd.dataset.renderId = renderId;
      evidence.appendChild(rd);
      scrollChatBottom();
    }

    function handleStreamEvent(evName, data) {
      if (evName === "model_call_started") {
        addEventRow("round", `model round ${data.round || "?"} — thinking`);
      } else if (evName === "model_response") {
        addEventRow("round", `model round ${data.round || "?"} done · finish=${data.finish_reason || "?"} · ${data.tool_calls || 0} tool call(s)`);
      } else if (evName === "tool_call") {
        const args = JSON.stringify(data.arguments || {});
        addEventRow("tool", `Δ ${data.name || "tool"}(${args})`);
      } else if (evName === "tool_result") {
        addEventRow(data.ok ? "ok" : "err", `${data.ok ? "✓" : "✗"} ${data.name || "tool"} — ${(data.preview || "").slice(0, 160)}`);
      } else if (evName === "chat_render") {
        addRender(data);
      }
      // "start" and "done"/"error" are handled by the caller.
    }

    let finalData = null;
    let ok = true;
    try {
      const res = await fetch(`/api/agent/chat?message=${encodeURIComponent(text)}`, {
        method: "POST",
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);

      const contentType = res.headers.get("content-type") || "";
      if (contentType.includes("text/event-stream") && res.body) {
        // Parse the SSE body progressively: blocks split on blank lines,
        // `event:` and `data:` fields per the SSE wire format.
        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        let started = false;
        while (true) {
          const { value, done: streamDone } = await reader.read();
          if (streamDone) break;
          buffer += decoder.decode(value, { stream: true });
          let blockEnd;
          while ((blockEnd = buffer.indexOf("\n\n")) >= 0) {
            const block = buffer.slice(0, blockEnd);
            buffer = buffer.slice(blockEnd + 2);
            let evName = "";
            const dataLines = [];
            for (const line of block.split("\n")) {
              if (line.startsWith("event:")) evName = line.slice(6).trim();
              else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
            }
            if (!evName || !dataLines.length) continue;
            let data = {};
            try { data = JSON.parse(dataLines.join("\n")); } catch (err) { data = {}; }
            if (evName === "start") {
              started = true;
              placeholder.textContent = "thinking… (agent is reading the chart)";
            } else if (evName === "done") {
              finalData = data;
            } else {
              handleStreamEvent(evName, data);
            }
          }
        }
        if (!started && !finalData) throw new Error("empty chat stream");
      } else {
        // Fallback: plain JSON body (an older server or an error payload).
        finalData = await res.json();
      }

      ok = !!(finalData && finalData.ok !== false);
      placeholder.remove();
      appendAgentChatAgentBubble(agentMsg, (finalData && finalData.response) || "(no response)");
      if (!ok) {
        const err = document.createElement("div");
        err.className = "agent-chat-tool-err";
        err.textContent = `turn not run: ${(finalData && finalData.reason) || "refused"}`;
        agentMsg.appendChild(err);
      }
      await fetchAgentChatHistory();
    } catch (exc) {
      placeholder.remove();
      const err = document.createElement("div");
      err.className = "agent-chat-tool-err";
      err.textContent = `chat failed: ${exc.message}`;
      agentMsg.appendChild(err);
    } finally {
      agentChatSending = false;
      if (sendBtn) {
        sendBtn.disabled = false;
        sendBtn.classList.remove("is-loading");
        sendBtn.innerHTML = oldBtnLabel;
      }
      input.disabled = false;
      scrollChatBottom();
    }
  }

  if (btnAgentChat) {
    btnAgentChat.addEventListener("click", openAgentChat);
  }
  if (agentChatSliderClose) {
    agentChatSliderClose.addEventListener("click", closeAgentChat);
  }
  if (btnAgentChatClose) {
    btnAgentChatClose.addEventListener("click", closeAgentChat);
  }
  if (btnAgentChatClear) {
    btnAgentChatClear.addEventListener("click", async () => {
      // "Clear context" must be durable, not cosmetic: the server moves the
      // store's clear marker so the history endpoint AND the agent's
      // briefing memory drop everything before it. Only on success do we
      // wipe the view — on failure the old conversation stays visible.
      try {
        const res = await fetch("/api/agent/chat/clear", { method: "POST" });
        if (!res.ok) throw new Error("clear failed");
        agentChatHistory = [];
        if (agentChatMessages) {
          agentChatMessages.innerHTML = `<div class="agent-chat-empty">Chat cleared. Start a new conversation.</div>`;
        }
      } catch (err) {
        fetchAgentChatHistory(); // nothing was cleared server-side
      }
    });
  }
  if (btnAgentSend) {
    btnAgentSend.addEventListener("click", () => agentSendChat(null));
  }
  if (btnAgentSendSlider) {
    btnAgentSendSlider.addEventListener("click", () => agentSendChat(null));
  }
  if (agentChatInput) {
    agentChatInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        agentSendChat(null);
      }
    });
  }
  if (agentChatInputSlider) {
    agentChatInputSlider.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        agentSendChat(null);
      }
    });
  }

  if (btnAgent) btnAgent.addEventListener("click", openAgent);
  if (btnCloseAgent) btnCloseAgent.addEventListener("click", closeAgent);
  if (agentBackdrop) agentBackdrop.addEventListener("click", closeAgent);
  if (btnCloseAgentRenderModal) btnCloseAgentRenderModal.addEventListener("click", closeAgentRenderPreview);
  if (agentRenderModal) {
    agentRenderModal.addEventListener("click", (event) => {
      if (event.target === agentRenderModal || event.target.closest("[data-agent-render-close]")) {
        closeAgentRenderPreview();
      }
    });
  }
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && agentRenderModal && !agentRenderModal.hidden) {
      closeAgentRenderPreview();
    }
  });
  if (agentEnableToggle) {
    agentEnableToggle.addEventListener("change", () =>
      agentSetEnabled(agentEnableToggle.checked, agentEnableToggle)
    );
  }
  if (btnAgentPause) btnAgentPause.addEventListener("click", agentTogglePause);
  if (btnAgentRunNow) btnAgentRunNow.addEventListener("click", () => agentRunNow(""));
  if (btnAgentResetContext) btnAgentResetContext.addEventListener("click", agentResetContext);
  if (btnAgentSend) {
    btnAgentSend.addEventListener("click", () => {
      agentRunNow(agentChatInput ? agentChatInput.value : "", btnAgentSend);
      if (agentChatInput) agentChatInput.value = "";
    });
  }
  if (agentChatInput) {
    agentChatInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        if (btnAgentSend) btnAgentSend.click();
      }
    });
  }

  modePills.forEach((pill) => {
    pill.addEventListener("click", () => {
      const mode = pill.dataset.mode;
      // Gated modes: ocl/apex need their flags (or the old stack).
      if (mode === "ocl" && !OCL_ENABLED && !INDICATORS_ENABLED) return;
      if (mode === "apex" && !APEX_ENABLED && !INDICATORS_ENABLED) return;
      if (mode === "sr" && !SR_ENABLED && !INDICATORS_ENABLED) return;
      if (mode === "qm" && !QM_ENABLED && !INDICATORS_ENABLED) return;
      if (mode === "idm" && !IDM_ENABLED) return;
      if (mode === "liq" && !LIQ_ENABLED) return;
      if (mode === "bos" && !BOS_ENABLED) return;
      if (mode === "fvg" && !FVG_ENABLED && !IFVG_ENABLED) return;
      if (mode === "ifvg" && !IFVG_ENABLED) return;
      if (mode === "ob" && !OB_ENABLED) return;
      if (mode === "crt" && !CRT_ENABLED) return;
      modePills.forEach(p => p.classList.remove("active"));
      pill.classList.add("active");
      state.inspectMode = mode;

      // Every mode assigns the full indicator set explicitly.
      const MODES = {
        ts:       { sr: false, ocl: false, qm: false, apex: false, ts: true, idm: false, bos: false, fvg: false, ifvg: false, ob: false },
        idm:      { sr: false, ocl: false, qm: false, apex: false, ts: false, idm: true, bos: false, fvg: false, ifvg: false, ob: false },
        liq:      { sr: false, ocl: false, qm: false, apex: false, ts: false, idm: false, bos: false, fvg: false, ifvg: false, ob: false, tl: false, liq: true },
        bos:      { sr: false, ocl: false, qm: false, apex: false, ts: false, idm: false, bos: true, fvg: false, ifvg: false, ob: false },
        fvg:      { sr: false, ocl: false, qm: false, apex: false, ts: false, idm: false, bos: false, fvg: true, ifvg: false, ob: false },
        ifvg:     { sr: false, ocl: false, qm: false, apex: false, ts: false, idm: false, bos: false, fvg: false, ifvg: true, ob: false },
        ob:       { sr: false, ocl: false, qm: false, apex: false, ts: false, idm: false, bos: false, fvg: false, ifvg: false, ob: true },
        crt:      { sr: false, ocl: false, qm: false, apex: false, ts: false, idm: false, bos: false, fvg: false, ifvg: false, ob: false, tl: false, crt: true },
        sr:       { sr: true, ocl: false, qm: false, apex: false, ts: false, idm: false, bos: false, fvg: false, ifvg: false, ob: false, tl: false },
        qm:       { sr: false, ocl: false, qm: true, apex: false, ts: false, idm: false, bos: false, fvg: false, ifvg: false, ob: false, tl: false },
        ocl:      { sr: false, ocl: true, qm: false, apex: false, ts: false, idm: false, bos: false, fvg: false, ifvg: false, ob: false, tl: false },
        apex:     { sr: false, ocl: false, qm: false, apex: true, ts: false, idm: false, bos: false, fvg: false, ifvg: false, ob: false, tl: false },
        all: {
          sr: SR_ENABLED || INDICATORS_ENABLED,
          ocl: OCL_ENABLED || INDICATORS_ENABLED,
          qm: QM_ENABLED || INDICATORS_ENABLED,
          apex: APEX_ENABLED || INDICATORS_ENABLED,
          ts: TS_ENABLED,
          idm: IDM_ENABLED,
          bos: BOS_ENABLED,
          fvg: FVG_ENABLED,
          ifvg: IFVG_ENABLED,
          ob: OB_ENABLED,
          tl: TL_ENABLED,
          liq: LIQ_ENABLED,
          crt: CRT_ENABLED,
          luap_smc: LUAP_SMC_ENABLED,
        },
      };
      const next = MODES[mode];
      if (!next) return;
      state.indicators = { liq: false, ...next };
      toggleSR.checked = next.sr;
      toggleOCL.checked = next.ocl;
      toggleQM.checked = next.qm;
      toggleApex.checked = next.apex;
      if (toggleTS) toggleTS.checked = next.ts;
      if (toggleIDM) toggleIDM.checked = next.idm;
      if (toggleBOS) toggleBOS.checked = next.bos;
      if (toggleFVG) toggleFVG.checked = next.fvg;
      if (toggleIFVG) toggleIFVG.checked = next.ifvg;
      if (toggleOB) toggleOB.checked = next.ob;
      if (toggleTL) toggleTL.checked = next.tl;
      if (toggleLIQ) toggleLIQ.checked = !!next.liq;
      if (toggleCRT) toggleCRT.checked = !!next.crt;
      if (toggleLUAP_SMC) toggleLUAP_SMC.checked = !!next.luap_smc;
      if (mode === "apex") btnLine.click();

      refreshData();
    });
  });

  segButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      segButtons.forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      state.freshness = btn.dataset.freshness;
      refreshData();
    });
  });

  if (toggleSR) toggleSR.addEventListener("change", (e) => {
    if (!INDICATORS_ENABLED && !SR_ENABLED) { e.target.checked = false; return; }
    state.indicators.sr = e.target.checked;
    refreshData();
  });
  if (toggleOCL) toggleOCL.addEventListener("change", (e) => {
    if (!INDICATORS_ENABLED && !OCL_ENABLED) { e.target.checked = false; return; }
    state.indicators.ocl = e.target.checked;
    refreshData();
  });
  if (toggleQM) toggleQM.addEventListener("change", (e) => {
    if (!INDICATORS_ENABLED && !QM_ENABLED) { e.target.checked = false; return; }
    state.indicators.qm = e.target.checked;
    refreshData();
  });
  if (toggleApex) toggleApex.addEventListener("change", (e) => {
    if (!INDICATORS_ENABLED && !APEX_ENABLED) { e.target.checked = false; return; }
    state.indicators.apex = e.target.checked;
    refreshData();
  });
  if (toggleTS) {
    toggleTS.addEventListener("change", (e) => {
      state.indicators.ts = e.target.checked;
      refreshData();
    });
  }
  if (toggleIDM) {
    toggleIDM.addEventListener("change", (e) => {
      if (!IDM_ENABLED) { e.target.checked = false; return; }
      state.indicators.idm = e.target.checked;
      refreshData();
    });
  }
  if (toggleBOS) {
    toggleBOS.addEventListener("change", (e) => {
      if (!BOS_ENABLED) { e.target.checked = false; return; }
      state.indicators.bos = e.target.checked;
      refreshData();
    });
  }
  if (toggleFVG) {
    toggleFVG.addEventListener("change", (e) => {
      if (!FVG_ENABLED) { e.target.checked = false; return; }
      state.indicators.fvg = e.target.checked;
      refreshData();
    });
  }
  if (toggleIFVG) {
    toggleIFVG.addEventListener("change", (e) => {
      if (!IFVG_ENABLED) { e.target.checked = false; return; }
      state.indicators.ifvg = e.target.checked;
      refreshData();
    });
  }
  if (toggleOB) {
    toggleOB.addEventListener("change", (e) => {
      if (!OB_ENABLED) { e.target.checked = false; return; }
      state.indicators.ob = e.target.checked;
      refreshData();
    });
  }
  if (toggleTL) {
    toggleTL.addEventListener("change", (e) => {
      if (!TL_ENABLED) { e.target.checked = false; return; }
      state.indicators.tl = e.target.checked;
      refreshData();
    });
  }
  if (toggleLIQ) {
    toggleLIQ.addEventListener("change", (e) => {
      if (!LIQ_ENABLED) { e.target.checked = false; return; }
      state.indicators.liq = e.target.checked;
      refreshData();
    });
  }
  if (toggleCRT) {
    toggleCRT.addEventListener("change", (e) => {
      if (!CRT_ENABLED) { e.target.checked = false; return; }
      state.indicators.crt = e.target.checked;
      refreshData();
    });
  }
  if (toggleLUAP_SMC) {
    toggleLUAP_SMC.checked = state.indicators.luap_smc;
    toggleLUAP_SMC.addEventListener("change", (e) => {
      if (!LUAP_SMC_ENABLED) { e.target.checked = false; return; }
      state.indicators.luap_smc = e.target.checked;
      refreshData();
    });
  }
  loadSymbols().then(() => {
    syncChartSeriesVisibility();
    refreshData();
  });

  // Expose for the standalone agentic dashboard (agenticdashboard.html).
  window.refreshChartData = refreshData;

  setInterval(() => {
    // Skip the tick while a refresh is still in flight — piling requests
    // onto a slow MT5 connection is what wedges the dashboard.
    if (!activeRefreshController) refreshData();
  }, 10000);

  window.addEventListener("error", (event) => {
    console.error("[MSNR UI] uncaught error", event.error || event.message || event);
    setConnectionStatus("error", "ERROR", event.message || "Unhandled error");
  });

  window.addEventListener("unhandledrejection", (event) => {
    console.error("[MSNR UI] unhandled promise rejection", event.reason);
    const msg = event.reason && event.reason.message ? event.reason.message : "Unhandled async error";
    setConnectionStatus("error", "ERROR", msg);
  });
});
