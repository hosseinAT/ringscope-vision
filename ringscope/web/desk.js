"use strict";
const $ = (id) => document.getElementById(id);
const snapshots = window.BUNDLE;
const labels = {
  pass: "In Ordnung",
  review: "Nachprüfung",
  reject: "Ausschuss",
};
const colors = { pass: "#64e9c4", review: "#ffd278", reject: "#ff836d" };
const num = (n, k = 2) =>
  n.toLocaleString("de-DE", {
    minimumFractionDigits: k,
    maximumFractionDigits: k,
  });
const idOf = (n) => "R-" + String(n).padStart(2, "0");
const tag = (name, text, cls = "") => {
  const el = document.createElement(name);
  el.className = cls;
  el.textContent = text;
  return el;
};
let inspection,
  chosen,
  comparison,
  timer,
  loading = false,
  renderId = 0;
const point = $("frame"),
  ctx = point.getContext("2d");
if (snapshots) {
  $("mode").textContent = "Offline-Demo";
  $("open").hidden = true;
  $("footer").textContent = "Gespeicherte Prüfläufe · Synthetische Daten";
}
function info(message = "", error = false) {
  $("message").textContent = message;
  $("message").hidden = !message;
  $("message").className = error ? "error" : "";
}
function stop() {
  clearTimeout(timer);
  timer = null;
  $("play").textContent = "▶";
}
function scene(tick) {
  const data = inspection;
  const version = ++renderId;
  const time = Number(tick);
  let use = time;
  while (use > 0 && !data.timeline[use].preview) use--;
  // Draw boxes at the same timestamp as the preview, never at an interpolated location.
  const frame = data.timeline[use];
  $("time").value = time;
  $("clock").textContent =
    num(frame.time, 1) + " / " + num(data.duration, 1) + " s";
  $("tick").textContent = "Bild " + (use + 1) + " / " + data.frames;
  const pixels = new Image();
  pixels.onload = () => {
    if (version !== renderId) return;
    point.width = pixels.naturalWidth;
    point.height = pixels.naturalHeight;
    ctx.drawImage(pixels, 0, 0);
    const sx = point.width / data.width,
      sy = point.height / data.height;
    if (data.kind === "video") {
      ctx.strokeStyle = "#ffffff99";
      ctx.setLineDash([6, 6]);
      ctx.lineWidth = 1.5;
      for (const f of [0.425, 0.575]) {
        ctx.beginPath();
        ctx.moveTo(point.width * f, 0);
        ctx.lineTo(point.width * f, point.height);
        ctx.stroke();
      }
      ctx.setLineDash([]);
    }
    for (const [id, x1, y1, x2, y2] of frame.boxes) {
      const item = data.events.find((x) => x.id === id);
      const color = item ? colors[item.state] : "#c5d2d7";
      ctx.strokeStyle = color;
      ctx.lineWidth = id === chosen ? 3 : 1.6;
      ctx.strokeRect(
        x1 * sx - 3,
        y1 * sy - 3,
        (x2 - x1) * sx + 6,
        (y2 - y1) * sy + 6,
      );
      const text = idOf(id) + (item ? "  ·  " + num(item.score) : "");
      ctx.font = "bold 14px system-ui";
      const tw = ctx.measureText(text).width + 16;
      ctx.fillStyle = color;
      const px = Math.max(0, Math.min(x1 * sx - 3, point.width - tw));
      const py = Math.max(0, y1 * sy - 29);
      ctx.fillRect(px, py, tw, 25);
      ctx.fillStyle = "#132935";
      ctx.fillText(text, px + 8, py + 17);
    }
    point.dataset.painted = String(use);
  };
  pixels.src = frame.preview;
}
function buttons() {
  const show = $("filter").value;
  $("parts").replaceChildren();
  for (const evt of inspection.events) {
    if (show !== "all" && evt.state !== show) continue;
    const btn = tag(
      "button",
      idOf(evt.id),
      evt.state + (chosen === evt.id ? " current" : ""),
    );
    btn.setAttribute("aria-label", idOf(evt.id) + " · " + labels[evt.state]);
    btn.append(tag("span", num(evt.score)));
    btn.onclick = () => {
      stop();
      select(evt, true);
    };
    $("parts").append(btn);
  }
  if (!$("parts").childElementCount)
    $("parts").append(tag("p", "Keine Treffer für diesen Filter."));
}
function select(evt, jump) {
  chosen = evt.id;
  $("part").textContent = "Bauteil " + idOf(evt.id);
  $("badge").className = "tag " + evt.state;
  $("badge").textContent = labels[evt.state];
  $("crop").src = evt.crop;
  $("heat").src = evt.map;
  $("scores").replaceChildren();
  for (const [title, score] of [
    ["ViT · PatchCore", evt.patchcore],
    ["Autoencoder", evt.autoencoder],
    ["Kombinierter Wert", evt.score],
  ]) {
    const line = tag("div", "", "metric");
    line.append(tag("span", title), tag("b", num(score, 3)));
    $("scores").append(line);
  }
  $("explain").textContent =
    evt.observations.length +
    " Messungen · " +
    (evt.observations.length === 1
      ? "Einzelbild"
      : "Median der kombinierten Werte") +
    " · Warme Farben zeigen lokale Abweichungen.";
  buttons();
  if (jump) scene(evt.tick);
}
function follow(t) {
  const events = inspection.events;
  const closest = events.reduce((a, b) =>
    Math.abs(a.tick - t) <= Math.abs(b.tick - t) ? a : b,
  );
  if (closest.id !== chosen) select(closest, false);
  scene(t);
}
$("time").oninput = () => {
  stop();
  follow(Number($("time").value));
};
$("play").onclick = () => {
  if (!inspection || inspection.frames === 1) return;
  if (timer) {
    stop();
    return;
  }
  $("play").textContent = "Ⅱ";
  function advance() {
    let current = Number($("time").value);
    const next =
      current >= inspection.frames - 1
        ? 0
        : Math.min(inspection.frames - 1, current + 2);
    follow(next);
    if (next === inspection.frames - 1) {
      stop();
      return;
    }
    const interval =
      1000 *
      (inspection.timeline[next + 1]?.time - inspection.timeline[next].time);
    timer = setTimeout(
      advance,
      Math.max(48, Math.min(750, interval * 2 || 150)),
    );
  }
  advance();
};
$("filter").onchange = buttons;
async function request(path, options) {
  const r = await fetch(path, options);
  const body = await r.json();
  if (!r.ok) throw Error(body.detail || "Anfrage fehlgeschlagen.");
  return body;
}
async function load(file) {
  if (loading) return;
  stop();
  loading = true;
  const mode = $("demo").value;
  info("Aufnahme wird dekodiert und geprüft …");
  document
    .querySelectorAll("button,select,input")
    .forEach((el) => (el.disabled = true));
  try {
    if (file?.size > 25 * 1024 * 1024)
      throw Error("Die Datei überschreitet 25 MiB.");
    const report = file
      ? await request("/api/inspect", {
          method: "POST",
          headers: { "Content-Type": "application/octet-stream" },
          body: file,
        })
      : snapshots
        ? snapshots[mode]
        : await request("/api/demo/" + mode);
    inspection = report;
    $("summary").replaceChildren();
    for (const [title, n, status] of [
      ["Bauteile", report.events.length, ""],
      ...Object.keys(labels).map((k) => [labels[k], report.counts[k], k]),
    ]) {
      const pill = tag("div", "", "stat " + status);
      pill.append(tag("i", ""), tag("strong", String(n)), tag("span", title));
      $("summary").append(pill);
    }
    $("time").max = report.frames - 1;
    $("filter").value = "all";
    $("capture").textContent = file
      ? "Eigene Aufnahme"
      : mode === "glare"
        ? "Grenzfall · Dauerreflexion"
        : mode === "stress"
          ? "Prüfkamera · Störlicht"
          : mode === "image"
            ? "Einzelbild · Kratzer"
            : "Prüfkamera · Standardlicht";
    $("videoMeta").textContent =
      report.width +
      " × " +
      report.height +
      " px · " +
      report.measurements +
      " Messungen";
    $("fingerprint").textContent = "Modell " + report.model;
    document.querySelector(".playbar").hidden = report.kind === "image";
    document.querySelector(".caption span").textContent =
      report.kind === "image"
        ? "Rechteck der erkannten Ringfläche."
        : "Gestrichelte Linien markieren das Messfenster.";
    select(
      report.events.find((x) => x.state === "reject") || report.events[0],
      true,
    );
    info(
      report.batch_review === "no_conforming_parts"
        ? "Prüflauf manuell prüfen. Kein Ring wurde als einwandfrei bewertet. Beleuchtung, Kamerafokus und Referenzteile prüfen. Die Einzelwerte bleiben sichtbar."
        : report.unmeasured_tracks
          ? report.unmeasured_tracks +
            " Spuren lagen außerhalb des Messfensters."
          : "",
      report.batch_review !== "none",
    );
  } catch (err) {
    info(
      err.message +
        (inspection ? " Der vorherige Prüflauf bleibt sichtbar." : ""),
      true,
    );
  } finally {
    document
      .querySelectorAll("button,select,input")
      .forEach((el) => (el.disabled = false));
    loading = false;
    $("export").disabled = !inspection;
    $("play").disabled = !inspection;
    $("time").disabled = !inspection;
  }
}
$("demo").onchange = () => load();
$("open").onclick = () => $("file").click();
$("file").onchange = () => {
  const f = $("file").files[0];
  if (f) load(f);
  $("file").value = "";
};
$("export").onclick = () => {
  if (!inspection) return;
  const rows = [
    [
      "id",
      "status",
      "frame",
      "seconds",
      "patchcore",
      "autoencoder",
      "score",
      "samples",
      "model",
      "batch_review",
    ],
  ];
  for (const e of inspection.events)
    rows.push([
      e.id,
      e.state,
      e.tick,
      e.seconds,
      e.patchcore,
      e.autoencoder,
      e.score,
      e.observations.length,
      inspection.model,
      inspection.batch_review,
    ]);
  const href = URL.createObjectURL(
    new Blob([rows.map((x) => x.join(",")).join("\r\n") + "\r\n"], {
      type: "text/csv",
    }),
  );
  const a = document.createElement("a");
  a.href = href;
  a.download = "ringscope-" + inspection.source.slice(0, 10) + ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(href), 3000);
};
function showMetrics() {
  $("results").replaceChildren();
  const set = $("set").value;
  for (const [group, caption] of [
    ["base", "Basis"],
    ["augmented", "Erweitert"],
  ]) {
    const data = comparison[group][set];
    for (const [mode, label] of [
      ["patchcore", "ViT · PatchCore"],
      ["autoencoder", "Autoencoder"],
      ["fusion", "Kombination"],
    ]) {
      const x = data.decisions[mode];
      const row = tag("tr", "", mode === "fusion" ? "emphasis" : "");
      for (const text of [
        caption,
        label,
        x.tp + " / 48",
        x.fp + " / 48",
        num(x.f1, 3),
        num(x.auc, 3),
      ])
        row.append(tag("td", text));
      $("results").append(row);
    }
  }
  $("interpret").textContent =
    set === "images_shift"
      ? "Erweitertes Training mit veränderten Gutbildern senkte die Zahl der Fehlalarme der Kombination von 25 auf 0. Zwei Haarrisse erforderten eine Nachprüfung. Dieser Datensatz wurde bei der Entwicklung berücksichtigt."
      : "Bei Standardlicht hat der Autoencoder zwölf Haarrisse unterhalb der Ausschussgrenze bewertet. Die Kombination erkennt alle 48 Fehlerfälle.";
  $("compare").replaceChildren();
  for (const [k, name] of [
    ["maximum", "Höchster Wert eines Bildes"],
    ["median", "Median pro Bauteil"],
  ]) {
    const m = comparison.augmented.video_shift[k];
    const box = tag("div", name);
    box.append(
      tag("b", m.fp + " von 7 Gutteilen aussortiert"),
      tag("span", m.tp + " von 5 Fehlerteilen erkannt"),
    );
    $("compare").append(box);
  }
}
async function tab(metrics) {
  stop();
  $("message").hidden = metrics || !$("message").textContent;
  $("review").hidden = metrics;
  $("metrics").hidden = !metrics;
  $("mainTab").classList.toggle("selected", !metrics);
  $("metricTab").classList.toggle("selected", metrics);
  document.querySelector(".controls").hidden = metrics;
  $("pageTitle").textContent = metrics
    ? "Modellvergleich"
    : "Sichtprüfung am Förderband";
  if (metrics) {
    try {
      comparison ??= snapshots
        ? snapshots.metrics
        : await request("/api/comparison");
      showMetrics();
    } catch (err) {
      info(err.message, true);
    }
  }
}
$("set").onchange = showMetrics;
$("mainTab").onclick = () => tab(false);
$("metricTab").onclick = () => tab(true);
load();
