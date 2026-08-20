(function () {
  if (!window.Chart) return;

  const ink = "#16241e", muted = "#5d6b62", line = "#e2e6e1";
  const pitch = "#1b7a46", amber = "#c9750e", blue = "#34618e";

  Chart.defaults.font.family = "'Source Sans 3', sans-serif";
  Chart.defaults.font.size = 12;
  Chart.defaults.color = muted;
  Chart.defaults.plugins.legend.labels.boxWidth = 10;
  Chart.defaults.plugins.legend.labels.boxHeight = 10;
  Chart.defaults.plugins.legend.labels.usePointStyle = true;
  Chart.defaults.plugins.tooltip.backgroundColor = ink;
  Chart.defaults.plugins.tooltip.padding = 10;
  Chart.defaults.plugins.tooltip.cornerRadius = 6;
  Chart.defaults.maintainAspectRatio = false;

  const axis = (opts) => Object.assign({
    grid: { color: line, drawTicks: false },
    border: { display: false },
    ticks: { padding: 6 }
  }, opts || {});

  window.SM = {
    colors: { ink, muted, line, pitch, amber, blue },

    line: function (id, labels, series) {
      const el = document.getElementById(id);
      if (!el) return;
      return new Chart(el, {
        type: "line",
        data: {
          labels: labels,
          datasets: series.map((s, i) => ({
            label: s.label,
            data: s.data,
            borderColor: s.color || [pitch, amber, blue][i % 3],
            backgroundColor: (s.color || [pitch, amber, blue][i % 3]) + "22",
            borderWidth: 2,
            pointRadius: 2.5,
            pointHoverRadius: 4,
            tension: 0.28,
            fill: s.fill !== false,
            yAxisID: s.axis || "y"
          }))
        },
        options: {
          interaction: { mode: "index", intersect: false },
          scales: {
            x: axis(),
            y: axis({ beginAtZero: true }),
            y1: series.some(s => s.axis === "y1") ? axis({
              position: "right", beginAtZero: true,
              grid: { display: false }
            }) : undefined
          },
          plugins: { legend: { display: series.length > 1, position: "bottom" } }
        }
      });
    },

    bars: function (id, labels, series, horizontal) {
      const el = document.getElementById(id);
      if (!el) return;
      return new Chart(el, {
        type: "bar",
        data: {
          labels: labels,
          datasets: series.map((s, i) => ({
            label: s.label,
            data: s.data,
            backgroundColor: s.color || [pitch, amber, blue][i % 3],
            borderRadius: 3,
            barPercentage: 0.8,
            categoryPercentage: 0.78
          }))
        },
        options: {
          indexAxis: horizontal ? "y" : "x",
          scales: { x: axis({ beginAtZero: !!horizontal }), y: axis({ beginAtZero: !horizontal }) },
          plugins: { legend: { display: series.length > 1, position: "bottom" } }
        }
      });
    },

    radar: function (id, labels, series) {
      const el = document.getElementById(id);
      if (!el) return;
      return new Chart(el, {
        type: "radar",
        data: {
          labels: labels,
          datasets: series.map((s, i) => ({
            label: s.label,
            data: s.data,
            borderColor: i === 0 ? pitch : muted,
            backgroundColor: i === 0 ? "rgba(27,122,70,.18)" : "rgba(93,107,98,.10)",
            borderWidth: i === 0 ? 2 : 1.2,
            borderDash: i === 0 ? [] : [4, 4],
            pointRadius: i === 0 ? 3 : 0
          }))
        },
        options: {
          scales: {
            r: {
              min: 20, max: 85,
              ticks: { stepSize: 15, backdropColor: "transparent", font: { size: 10 } },
              grid: { color: line },
              angleLines: { color: line },
              pointLabels: { color: ink, font: { size: 12, weight: "600" } }
            }
          },
          plugins: { legend: { position: "bottom" } }
        }
      });
    },

    doughnut: function (id, labels, data, colors) {
      const el = document.getElementById(id);
      if (!el) return;
      return new Chart(el, {
        type: "doughnut",
        data: {
          labels: labels,
          datasets: [{
            data: data,
            backgroundColor: colors || [pitch, blue, amber, muted],
            borderWidth: 0
          }]
        },
        options: { cutout: "62%", plugins: { legend: { position: "bottom" } } }
      });
    },

    ring: function (id, value) {
      const el = document.getElementById(id);
      if (!el) return;
      const v = Math.max(0, Math.min(100, value));
      return new Chart(el, {
        type: "doughnut",
        data: {
          datasets: [{
            data: [v, 100 - v],
            backgroundColor: [pitch, "#e7eae6"],
            borderWidth: 0
          }]
        },
        options: {
          cutout: "76%",
          rotation: -90,
          circumference: 360,
          plugins: { legend: { display: false }, tooltip: { enabled: false } }
        }
      });
    },

    scatter: function (id, groups, xLabel, yLabel) {
      const el = document.getElementById(id);
      if (!el) return;
      const palette = [pitch, blue, amber, muted];
      return new Chart(el, {
        type: "scatter",
        data: {
          datasets: groups.map((g, i) => ({
            label: g.label,
            data: g.points,
            backgroundColor: palette[i % palette.length],
            pointRadius: 5,
            pointHoverRadius: 7
          }))
        },
        options: {
          scales: {
            x: axis({ title: { display: true, text: xLabel, color: muted } }),
            y: axis({ title: { display: true, text: yLabel, color: muted } })
          },
          plugins: {
            legend: { position: "bottom" },
            tooltip: {
              callbacks: {
                label: (c) => c.raw.name + " (" + c.parsed.x + " / " + c.parsed.y + ")"
              }
            }
          }
        }
      });
    }
  };
})();
