/* Open Source Contribution Analyzer: draws the dashboard from the JSON files in data/.
 *
 * No libraries and no build step. Every piece of text that comes from GitHub
 * (titles, logins) is added with textContent, never as HTML.
 */
(() => {
  "use strict";

  const DATA_DIR = "data/";
  const STALE_HOURS = 48;
  const GROUPS = [
    { key: "team", name: "Team" },
    { key: "community", name: "Community" },
  ];
  const SVG_NS = "http://www.w3.org/2000/svg";

  const state = { index: null, repos: new Map(), current: null, width: 0 };
  const $ = (id) => document.getElementById(id);

  // ---------- Formatting ----------

  function trimNumber(value) {
    return value < 10 ? value.toFixed(1).replace(/\.0$/, "") : String(Math.round(value));
  }

  function formatHours(hours) {
    if (hours === null || hours === undefined) return "-";
    if (hours < 1) return `${Math.max(1, Math.round(hours * 60))} min`;
    if (hours < 48) return `${trimNumber(hours)} h`;
    return `${trimNumber(hours / 24)} days`;
  }

  function formatDays(days) {
    if (days < 1) return formatHours(days * 24);
    const text = trimNumber(days);
    return `${text} ${text === "1" ? "day" : "days"}`;
  }

  function formatPercent(value) {
    return value === null || value === undefined ? "-" : `${Math.round(value)}%`;
  }

  function formatCount(value) {
    return Number(value).toLocaleString("en-US");
  }

  function formatWeek(isoDate) {
    return new Date(`${isoDate}T00:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
  }

  function formatDateTime(iso) {
    const text = new Date(iso).toLocaleString("en-US", {
      month: "short", day: "numeric", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "UTC",
    });
    return `${text} UTC`;
  }

  function timeAgo(iso) {
    const hours = (Date.now() - Date.parse(iso)) / 36e5;
    if (hours < 1) return "less than an hour ago";
    if (hours < 24) {
      const h = Math.round(hours);
      return `${h} ${h === 1 ? "hour" : "hours"} ago`;
    }
    const days = Math.round(hours / 24);
    return `${days} ${days === 1 ? "day" : "days"} ago`;
  }

  function githubUrl(url) {
    return typeof url === "string" && url.startsWith("https://github.com/") ? url : null;
  }

  // ---------- DOM helpers ----------

  function el(tag, props = {}, children = []) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(props)) {
      if (key === "className") node.className = value;
      else if (key === "text") node.textContent = value;
      else node.setAttribute(key, value);
    }
    for (const child of [].concat(children)) {
      if (child !== null && child !== undefined) node.append(child); // strings become text nodes
    }
    return node;
  }

  function svg(tag, attrs = {}, text) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function cell(text, numeric = true) {
    return el("td", { className: numeric ? "num" : "", text });
  }

  // ---------- Tooltip ----------

  const tooltip = $("tooltip");

  function showTooltip(title, lines, point) {
    tooltip.replaceChildren(el("strong", { text: title }), ...lines.map((line) => el("span", { text: line })));
    tooltip.hidden = false;
    const pad = 12;
    const box = tooltip.getBoundingClientRect();
    let left = point.x + pad;
    let top = point.y - box.height - pad;
    if (left + box.width > window.innerWidth - 8) left = Math.max(8, point.x - box.width - pad);
    if (top < 8) top = point.y + pad;
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${top}px`;
  }

  function hideTooltip() {
    tooltip.hidden = true;
  }

  function centerOf(node) {
    const box = node.getBoundingClientRect();
    return { x: box.left + box.width / 2, y: box.top };
  }

  /* Hover, touch and keyboard focus all show the same tooltip. */
  function addHover(target, getContent, onShow, onHide) {
    const show = (point) => {
      const { title, lines } = getContent();
      if (onShow) onShow();
      showTooltip(title, lines, point);
    };
    const hide = () => {
      if (onHide) onHide();
      hideTooltip();
    };
    target.addEventListener("pointerenter", (event) => show({ x: event.clientX, y: event.clientY }));
    target.addEventListener("pointermove", (event) => show({ x: event.clientX, y: event.clientY }));
    target.addEventListener("pointerleave", (event) => {
      if (event.pointerType !== "touch") hide();
    });
    target.addEventListener("focus", () => show(centerOf(target)));
    target.addEventListener("blur", hide);
  }

  window.addEventListener("scroll", hideTooltip, { passive: true });
  document.addEventListener("pointerdown", (event) => {
    if (!event.target.closest(".chart")) hideTooltip();
  });

  // ---------- Chart pieces ----------

  /* Bar with a rounded data end and a square end on the baseline. */
  function barRight(x, y, width, height, radius = 4) {
    const r = Math.min(radius, width, height / 2);
    return `M${x},${y}H${x + width - r}A${r},${r} 0 0 1 ${x + width},${y + r}V${y + height - r}`
      + `A${r},${r} 0 0 1 ${x + width - r},${y + height}H${x}Z`;
  }

  function barUp(x, y, width, height, radius = 4) {
    const r = Math.min(radius, height, width / 2);
    return `M${x},${y + height}V${y + r}A${r},${r} 0 0 1 ${x + r},${y}H${x + width - r}`
      + `A${r},${r} 0 0 1 ${x + width},${y + r}V${y + height}Z`;
  }

  function niceTicks(max, wholeNumbers) {
    if (!(max > 0)) return [0, 1];
    const rough = max / 4;
    const power = 10 ** Math.floor(Math.log10(rough));
    let step = [1, 2, 2.5, 5, 10].map((factor) => factor * power).find((candidate) => candidate >= rough);
    if (wholeNumbers) step = Math.max(1, Math.ceil(step));
    const top = Math.ceil(max / step) * step;
    const ticks = [];
    for (let value = 0; value <= top + step / 1000; value += step) ticks.push(Number(value.toFixed(6)));
    return ticks;
  }

  function emptyChart(container, message) {
    const width = container.clientWidth || 400;
    const root = svg("svg", { width, height: 60, viewBox: `0 0 ${width} 60`, role: "img", "aria-label": message });
    root.append(svg("text", { x: 0, y: 30, class: "empty" }, message));
    container.replaceChildren(root);
  }

  // ---------- Charts ----------

  function drawGroups(container, data) {
    const rows = GROUPS.map((group) => ({ ...group, stats: data[group.key] }));
    const width = container.clientWidth || 400;
    const rowHeight = 56;
    const barHeight = 18;
    const height = rows.length * rowHeight;
    const max = Math.max(1, ...rows.map((row) => row.stats.median_hours_to_first_response || 0));
    const usable = Math.max(40, width - 80); // room for the value after the longest bar

    const summary = rows.map((row) => `${row.name}: ${formatHours(row.stats.median_hours_to_first_response)}`).join(". ");
    const root = svg("svg", { width, height, viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": `Bar chart. ${summary}.` });

    rows.forEach((row, i) => {
      const value = row.stats.median_hours_to_first_response;
      const top = i * rowHeight;
      const barY = top + 24;
      root.append(svg("text", { x: 0, y: top + 15, class: "label" }, row.name));

      if (value === null || value === undefined) {
        root.append(svg("text", { x: 0, y: barY + 13, class: "empty" }, "No replies yet"));
      } else {
        const barWidth = Math.max(2, (value / max) * usable);
        root.append(svg("path", { d: barRight(0, barY, barWidth, barHeight), class: "bar" }));
        root.append(svg("text", { x: barWidth + 8, y: barY + 13, class: "value" }, formatHours(value)));
      }
      root.append(svg("line", { x1: 0.5, x2: 0.5, y1: barY - 4, y2: barY + barHeight + 4, class: "baseline" }));

      const stats = row.stats;
      const lines = [
        `Median first reply: ${formatHours(value)}`,
        `${formatCount(stats.with_response)} of ${formatCount(stats.opened)} pull requests got a reply`,
      ];
      const hit = svg("rect", {
        x: 0, y: top, width, height: rowHeight, class: "hit", tabindex: 0, role: "img",
        "aria-label": `${row.name}. ${lines.join(". ")}.`,
      });
      addHover(hit, () => ({ title: row.name, lines }));
      root.append(hit);
    });

    container.replaceChildren(root);
  }

  /* Columns or a line, one value per week. */
  function drawWeekly(container, weeks, { key, kind, label, wholeNumbers, format }) {
    const values = weeks.map((week) => week[key]);
    const present = values.filter((value) => value !== null && value !== undefined);
    if (!present.length) {
      emptyChart(container, "No data for this window yet.");
      return;
    }

    const width = container.clientWidth || 400;
    const height = 220;
    const margin = { top: 16, right: kind === "line" ? 56 : 8, bottom: 28, left: 48 };
    const plotWidth = Math.max(40, width - margin.left - margin.right);
    const plotHeight = height - margin.top - margin.bottom;

    // Long waits read better in days on the axis.
    const max = Math.max(...present);
    const inDays = kind === "line" && max > 72;
    const unit = inDays ? 24 : 1;
    const ticks = niceTicks(max / unit, wholeNumbers);
    const topTick = ticks[ticks.length - 1];
    const y = (value) => margin.top + plotHeight - (value / unit / topTick) * plotHeight;
    const band = plotWidth / weeks.length;
    const cx = (i) => margin.left + band * (i + 0.5);
    const tickText = (tick) => {
      if (wholeNumbers) return formatCount(tick);
      return `${tick}${inDays ? " d" : " h"}`;
    };

    const summary = weeks.map((week) => `Week of ${formatWeek(week.week)}: ${format(week[key])}`).join(". ");
    const root = svg("svg", { width, height, viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": `${label} per week. ${summary}.` });

    for (const tick of ticks) {
      const ty = y(tick * unit);
      if (tick > 0) root.append(svg("line", { x1: margin.left, x2: margin.left + plotWidth, y1: ty, y2: ty, class: "gridline" }));
      root.append(svg("text", { x: margin.left - 8, y: ty + 4, "text-anchor": "end" }, tickText(tick)));
    }

    const labelEvery = band < 48 ? 2 : 1;
    weeks.forEach((week, i) => {
      if (i % labelEvery === 0) {
        root.append(svg("text", { x: cx(i), y: height - 8, "text-anchor": "middle" }, formatWeek(week.week)));
      }
    });

    const hoverBand = svg("rect", { x: 0, y: margin.top, width: band, height: plotHeight, class: "hover-band", visibility: "hidden" });
    const crosshair = svg("line", { x1: 0, x2: 0, y1: margin.top, y2: margin.top + plotHeight, class: "crosshair", visibility: "hidden" });
    root.append(kind === "bars" ? hoverBand : crosshair);

    if (kind === "bars") {
      const barWidth = Math.min(24, band * 0.6);
      weeks.forEach((week, i) => {
        const value = week[key];
        if (!value) return;
        root.append(svg("path", { d: barUp(cx(i) - barWidth / 2, y(value), barWidth, y(0) - y(value)), class: "bar" }));
      });
    } else {
      let d = "";
      let penDown = false;
      weeks.forEach((week, i) => {
        const value = week[key];
        if (value === null || value === undefined) {
          penDown = false;
          return;
        }
        d += `${penDown ? "L" : "M"}${cx(i)},${y(value)}`;
        penDown = true;
      });
      root.append(svg("path", { d, class: "line" }));
      weeks.forEach((week, i) => {
        const value = week[key];
        if (value !== null && value !== undefined) root.append(svg("circle", { cx: cx(i), cy: y(value), r: 4, class: "dot" }));
      });
      const last = weeks.map((week, i) => [week[key], i]).filter(([value]) => value !== null && value !== undefined).pop();
      root.append(svg("text", { x: cx(last[1]) + 10, y: y(last[0]) + 4, class: "value" }, format(last[0])));
    }

    root.append(svg("line", { x1: margin.left, x2: margin.left + plotWidth, y1: y(0) + 0.5, y2: y(0) + 0.5, class: "baseline" }));

    weeks.forEach((week, i) => {
      const lines = [`${label}: ${format(week[key])}`];
      const title = `Week of ${formatWeek(week.week)}`;
      const hit = svg("rect", {
        x: margin.left + band * i, y: margin.top, width: band, height: plotHeight,
        class: "hit", tabindex: 0, role: "img", "aria-label": `${title}. ${lines[0]}.`,
      });
      addHover(
        hit,
        () => ({ title, lines }),
        () => {
          hoverBand.setAttribute("x", margin.left + band * i);
          hoverBand.setAttribute("visibility", "visible");
          crosshair.setAttribute("x1", cx(i));
          crosshair.setAttribute("x2", cx(i));
          crosshair.setAttribute("visibility", "visible");
        },
        () => {
          hoverBand.setAttribute("visibility", "hidden");
          crosshair.setAttribute("visibility", "hidden");
        },
      );
      root.append(hit);
    });

    container.replaceChildren(root);
  }

  // ---------- Page sections ----------

  function renderHeader() {
    const { generated_at: generated, window_days: days } = state.index;
    const node = $("updated");
    node.textContent = `Updated ${timeAgo(generated)} (${formatDateTime(generated)}). Covers pull requests opened in the last ${days} days.`;
    if ((Date.now() - Date.parse(generated)) / 36e5 > STALE_HOURS) {
      node.classList.add("stale");
      node.textContent += " This is older than usual, so the daily update may have failed.";
    }
    document.querySelectorAll(".window-days").forEach((span) => { span.textContent = days; });
    $("overview-hint").textContent = `Pull requests opened in the last ${days} days. Times are medians. Pick a project to see more.`;
  }

  function renderOverview() {
    const body = $("overview").tBodies[0];
    body.replaceChildren();
    for (const entry of state.index.repos) {
      const data = state.repos.get(entry.repo);
      if (!data) continue;
      const waiting = data.waiting_for_response_count ?? data.waiting_for_response.length;
      const row = el("tr", { "data-repo": data.repo }, [
        el("th", { scope: "row" }, el("button", { className: "row-button", type: "button", "aria-controls": "panel", text: data.repo })),
        cell(formatCount(data.all.opened)),
        cell(formatCount(data.community.opened)),
        cell(formatPercent(data.all.merge_rate_percent)),
        cell(formatHours(data.team.median_hours_to_first_response)),
        cell(formatHours(data.community.median_hours_to_first_response)),
        cell(formatCount(waiting)),
      ]);
      row.addEventListener("click", () => selectRepo(data.repo, { scroll: true }));
      body.append(row);
    }
  }

  function tabId(repo) {
    return `tab-${repo.replace(/[^A-Za-z0-9]/g, "-")}`;
  }

  function renderTabs() {
    const tabs = $("tabs");
    tabs.replaceChildren();
    for (const entry of state.index.repos) {
      if (!state.repos.has(entry.repo)) continue;
      const tab = el("button", {
        className: "tab", type: "button", role: "tab", id: tabId(entry.repo), "aria-controls": "panel",
        "aria-selected": "false", tabindex: "-1", title: entry.repo, "data-repo": entry.repo,
        text: entry.repo.split("/")[1],
      });
      tab.addEventListener("click", () => selectRepo(entry.repo));
      tabs.append(tab);
    }
    tabs.addEventListener("keydown", (event) => {
      const list = [...tabs.querySelectorAll(".tab")];
      const i = list.indexOf(document.activeElement);
      if (i < 0) return;
      const moves = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: list.length - 1 };
      if (!(event.key in moves)) return;
      event.preventDefault();
      const next = list[(moves[event.key] + list.length) % list.length];
      next.focus();
      selectRepo(next.dataset.repo);
    });
  }

  function tile(label, value, note) {
    return el("div", { className: "tile" }, [
      el("p", { className: "tile-label", text: label }),
      el("p", { className: "tile-value", text: value }),
      el("p", { className: "tile-note", text: note }),
    ]);
  }

  function renderTiles(data) {
    const { all, team, community } = data;
    const waiting = data.waiting_for_response_count ?? data.waiting_for_response.length;
    $("tiles").replaceChildren(
      tile("Pull requests opened", formatCount(all.opened), `Plus ${formatCount(data.bot_pull_requests)} by bots, not counted`),
      tile("Merge rate", formatPercent(all.merge_rate_percent),
        `${formatCount(all.merged)} merged, ${formatCount(all.closed_unmerged)} closed, ${formatCount(all.still_open)} still open`),
      tile("First reply to community", formatHours(community.median_hours_to_first_response),
        `Team pull requests: ${formatHours(team.median_hours_to_first_response)}`),
      tile("Community, no reply yet", formatCount(waiting), "Open pull requests still waiting"),
    );
  }

  function renderGroupsTable(data) {
    const body = $("groups-table").tBodies[0];
    body.replaceChildren(...GROUPS.map((group) => {
      const stats = data[group.key];
      return el("tr", {}, [
        el("th", { scope: "row", text: group.name }),
        cell(formatCount(stats.opened)),
        cell(formatCount(stats.with_response)),
        cell(formatHours(stats.median_hours_to_first_response)),
        cell(formatCount(stats.merged)),
        cell(formatPercent(stats.merge_rate_percent)),
        cell(formatHours(stats.median_hours_to_merge)),
        cell(formatCount(stats.still_open)),
      ]);
    }));
  }

  /* One plain sentence that says what the two bars mean. */
  function groupsNote(data) {
    const team = data.team.median_hours_to_first_response;
    const community = data.community.median_hours_to_first_response;
    if (!team || !community) return "";
    const ratio = community / team;
    if (ratio >= 1.5) {
      const times = ratio < 10 ? ratio.toFixed(1).replace(/\.0$/, "") : String(Math.round(ratio));
      return `A community pull request waits about ${times} times as long as a team one for its first reply.`;
    }
    if (ratio <= 1 / 1.5) return "Community pull requests get their first reply faster than team ones here.";
    return "Team and community pull requests wait about the same time for a first reply.";
  }

  function renderWeeklyTables(data) {
    const rows = (key, format) => data.weekly.map((week) => el("tr", {}, [
      el("td", { text: formatWeek(week.week) }), cell(format(week[key])),
    ]));
    $("opened-table").tBodies[0].replaceChildren(...rows("opened", formatCount));
    $("reply-table").tBodies[0].replaceChildren(...rows("median_hours_to_first_response", formatHours));
  }

  function renderWaiting(data) {
    const list = $("waiting");
    const items = data.waiting_for_response;
    const total = data.waiting_for_response_count ?? items.length;
    const base = "Open, not a draft, and no comment or review from another person.";
    $("waiting-hint").textContent = total > items.length
      ? `${base} Showing the ${items.length} oldest of ${formatCount(total)}.`
      : `${base} Oldest first.`;

    if (!items.length) {
      list.replaceChildren(el("li", { className: "empty-state", text: "Every open community pull request in this window has a reply." }));
      return;
    }
    list.replaceChildren(...items.map((item) => {
      const titleParts = [el("span", { className: "pr-number", text: `#${item.number} ` }), item.title];
      const url = githubUrl(item.url);
      const title = url ? el("a", { href: url, rel: "noopener" }, titleParts) : el("span", {}, titleParts);
      const who = item.author ? `by ${item.author}` : "by a deleted account";
      return el("li", {}, [title, el("span", { className: "meta", text: `${who}, waiting ${formatDays(item.age_days)}` })]);
    }));
  }

  function renderReviewers(data) {
    const list = $("reviewers");
    const people = data.top_reviewers;
    if (!people.length) {
      list.replaceChildren(el("li", { className: "empty-state", text: "No replies in this window yet." }));
      return;
    }
    const max = Math.max(...people.map((person) => person.pull_requests));
    list.replaceChildren(...people.map((person) => {
      const meter = el("div", { className: "meter" });
      meter.style.width = `${(person.pull_requests / max) * 100}%`;
      return el("li", {}, [
        el("a", { href: `https://github.com/${encodeURIComponent(person.login)}`, rel: "noopener", text: person.login }),
        el("div", { className: "meter-track", "aria-hidden": "true" }, meter),
        el("span", { className: "count", text: formatCount(person.pull_requests) }),
      ]);
    }));
  }

  function renderCharts(data) {
    drawGroups($("groups-chart"), data);
    drawWeekly($("opened-chart"), data.weekly, {
      key: "opened", kind: "bars", label: "Opened", wholeNumbers: true, format: formatCount,
    });
    drawWeekly($("reply-chart"), data.weekly, {
      key: "median_hours_to_first_response", kind: "line", label: "Median first reply", wholeNumbers: false, format: formatHours,
    });
  }

  function selectRepo(repo, { scroll = false, updateHash = true } = {}) {
    const data = state.repos.get(repo);
    if (!data) return;
    state.current = repo;
    hideTooltip();

    for (const tab of $("tabs").querySelectorAll(".tab")) {
      const selected = tab.dataset.repo === repo;
      tab.setAttribute("aria-selected", String(selected));
      tab.setAttribute("tabindex", selected ? "0" : "-1");
    }
    for (const row of $("overview").tBodies[0].rows) {
      row.classList.toggle("current", row.dataset.repo === repo);
    }
    $("panel").setAttribute("aria-labelledby", tabId(repo));
    if (updateHash && decodeURIComponent(location.hash.slice(1)) !== repo) {
      history.replaceState(null, "", `#${repo}`);
    }

    renderTiles(data);
    renderGroupsTable(data);
    const note = groupsNote(data);
    $("groups-note").textContent = note;
    $("groups-note").hidden = !note;
    renderWaiting(data);
    renderWeeklyTables(data);
    renderReviewers(data);
    renderCharts(data);

    if (scroll) {
      const smooth = window.matchMedia("(prefers-reduced-motion: no-preference)").matches;
      $("detail-title").scrollIntoView({ behavior: smooth ? "smooth" : "auto", block: "start" });
      $("panel").focus({ preventScroll: true });
    }
  }

  function repoFromHash() {
    const wanted = decodeURIComponent(location.hash.slice(1)).toLowerCase();
    return [...state.repos.keys()].find((repo) => repo.toLowerCase() === wanted) || null;
  }

  function showError(error, stage = "load") {
    const box = $("error");
    box.hidden = false;
    if (stage === "draw") {
      box.textContent = "Something went wrong while drawing the page. Please reload it with Ctrl + F5.";
    } else if (location.protocol === "file:") {
      box.textContent = "Browsers do not load data for a page opened straight from a file. "
        + "Run: py -m http.server 8000 --directory site and open http://localhost:8000";
    } else {
      box.textContent = "The data could not be loaded. If this is a fresh copy, run the analyzer first. The README explains how.";
      $("updated").textContent = "No data loaded.";
    }
    console.error(error);
  }

  async function getJson(path) {
    const response = await fetch(path, { cache: "no-cache" });
    if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
    return response.json();
  }

  async function start() {
    try {
      state.index = await getJson(`${DATA_DIR}index.json`);
      const files = await Promise.all(state.index.repos.map((entry) => getJson(DATA_DIR + encodeURIComponent(entry.file))));
      for (const data of files) state.repos.set(data.repo, data);
      if (!state.repos.size) throw new Error("index.json lists no repositories");
    } catch (error) {
      showError(error);
      return;
    }

    try {
      renderHeader();
      renderOverview();
      renderTabs();
      selectRepo(repoFromHash() || state.index.repos[0].repo, { updateHash: false });
    } catch (error) {
      showError(error, "draw");
      return;
    }

    window.addEventListener("hashchange", () => {
      const repo = repoFromHash();
      if (repo && repo !== state.current) selectRepo(repo, { updateHash: false });
    });

    // Charts are drawn at the real pixel width, so redraw them when the layout changes size.
    let frame = 0;
    new ResizeObserver((entries) => {
      const width = Math.round(entries[0].contentRect.width);
      if (width === state.width) return;
      state.width = width;
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => renderCharts(state.repos.get(state.current)));
    }).observe($("panel"));
  }

  start();
})();
