"""Render SVG comparison charts from the measured benchmark JSON files only."""
import json
import math
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/assets"
LOAD_JSON = ROOT / "docs/preuves/validation/postgres_load.json"
ETL_JSON = ROOT / "docs/preuves/validation/etl_benchmark.json"


def svg_header(width, height, title):
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<text x="{width/2}" y="26" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" '
        f'font-size="16" font-weight="600" fill="#111827">{escape(title)}</text>',
    ]


def nice_max(value):
    if value <= 0:
        return 1
    exponent = math.floor(math.log10(value))
    fraction = value / (10 ** exponent)
    if fraction <= 1:
        nice = 1
    elif fraction <= 2:
        nice = 2
    elif fraction <= 5:
        nice = 5
    else:
        nice = 10
    return nice * (10 ** exponent)


def grouped_bar_chart(title, categories, series, y_label, output):
    width, height = 760, 400
    left, right, top, bottom = 86, 28, 56, 84
    plot_w = width - left - right
    plot_h = height - top - bottom
    max_value = max(max(values) for _, values, _ in series)
    y_max = nice_max(max_value * 1.12)
    parts = svg_header(width, height, title)
    parts.append(
        f'<text x="18" y="{top + plot_h/2}" transform="rotate(-90 18 {top + plot_h/2})" '
        f'text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="12" fill="#4b5563">'
        f"{escape(y_label)}</text>"
    )
    ticks = 5
    for i in range(ticks + 1):
        value = y_max * i / ticks
        y = top + plot_h - plot_h * i / ticks
        parts.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{left+plot_w}" y2="{y:.1f}" stroke="#e5e7eb"/>'
        )
        label = f"{value:.0f}" if y_max >= 100 else f"{value:.1f}"
        parts.append(
            f'<text x="{left-8}" y="{y+4:.1f}" text-anchor="end" '
            f'font-family="Segoe UI, Arial, sans-serif" font-size="11" fill="#4b5563">{label}</text>'
        )
    group_w = plot_w / len(categories)
    bar_gap = 8
    bar_w = (group_w - 2 * 16 - bar_gap * (len(series) - 1)) / len(series)
    for c_index, category in enumerate(categories):
        x0 = left + c_index * group_w + 16
        for s_index, (name, values, color) in enumerate(series):
            value = values[c_index]
            bar_h = plot_h * value / y_max
            x = x0 + s_index * (bar_w + bar_gap)
            y = top + plot_h - bar_h
            parts.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" '
                f'fill="{color}" rx="2"/>'
            )
            parts.append(
                f'<text x="{x+bar_w/2:.1f}" y="{y-6:.1f}" text-anchor="middle" '
                f'font-family="Segoe UI, Arial, sans-serif" font-size="10" fill="#111827">'
                f"{value:,.0f}</text>"
            )
        parts.append(
            f'<text x="{left + c_index*group_w + group_w/2:.1f}" y="{top+plot_h+22}" '
            f'text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="12" '
            f'fill="#111827">{escape(category)}</text>'
        )
    legend_x = left
    legend_y = height - 28
    for name, _, color in series:
        parts.append(f'<rect x="{legend_x}" y="{legend_y-12}" width="14" height="14" fill="{color}" rx="2"/>')
        parts.append(
            f'<text x="{legend_x+20}" y="{legend_y}" font-family="Segoe UI, Arial, sans-serif" '
            f'font-size="12" fill="#111827">{escape(name)}</text>'
        )
        legend_x += 22 + 8 * len(name) + 22
    parts.append("</svg>")
    output.write_text("\n".join(parts) + "\n", encoding="utf-8")


def log_line_chart(title, x_labels, series, y_label, output):
    width, height = 760, 420
    left, right, top, bottom = 86, 28, 56, 96
    plot_w = width - left - right
    plot_h = height - top - bottom
    all_values = [v for _, values, _ in series for v in values if v > 0]
    y_min = 10 ** math.floor(math.log10(min(all_values)))
    y_max = 10 ** math.ceil(math.log10(max(all_values)))
    if y_min == y_max:
        y_min /= 10
        y_max *= 10

    def y_pos(value):
        fraction = (math.log10(value) - math.log10(y_min)) / (math.log10(y_max) - math.log10(y_min))
        return top + plot_h - plot_h * fraction

    parts = svg_header(width, height, title)
    parts.append(
        f'<text x="18" y="{top + plot_h/2}" transform="rotate(-90 18 {top + plot_h/2})" '
        f'text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="12" fill="#4b5563">'
        f"{escape(y_label)} (échelle log)</text>"
    )
    decade = math.log10(y_min)
    while 10 ** decade <= y_max * 1.0001:
        value = 10 ** decade
        y = y_pos(value)
        parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left+plot_w}" y2="{y:.1f}" stroke="#e5e7eb"/>')
        parts.append(
            f'<text x="{left-8}" y="{y+4:.1f}" text-anchor="end" '
            f'font-family="Segoe UI, Arial, sans-serif" font-size="11" fill="#4b5563">{value:g}</text>'
        )
        decade += 1
    step = plot_w / max(1, len(x_labels) - 1)
    for index, label in enumerate(x_labels):
        x = left + index * step
        parts.append(f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{top+plot_h}" stroke="#f3f4f6"/>')
        parts.append(
            f'<text x="{x:.1f}" y="{top+plot_h+22}" text-anchor="middle" '
            f'font-family="Segoe UI, Arial, sans-serif" font-size="12" fill="#111827">{escape(label)}</text>'
        )
    for name, values, color in series:
        points = []
        for index, value in enumerate(values):
            x = left + index * step
            points.append(f"{x:.1f},{y_pos(value):.1f}")
        parts.append(
            f'<polyline points="{" ".join(points)}" fill="none" stroke="{color}" stroke-width="2.5"/>'
        )
        for index, value in enumerate(values):
            x = left + index * step
            y = y_pos(value)
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{color}"/>')
            parts.append(
                f'<text x="{x:.1f}" y="{y-9:.1f}" text-anchor="middle" '
                f'font-family="Segoe UI, Arial, sans-serif" font-size="9" fill="#111827">{value:g}</text>'
            )
    legend_x = left
    legend_y = height - 30
    for name, _, color in series:
        parts.append(f'<rect x="{legend_x}" y="{legend_y-12}" width="14" height="14" fill="{color}" rx="2"/>')
        parts.append(
            f'<text x="{legend_x+20}" y="{legend_y}" font-family="Segoe UI, Arial, sans-serif" '
            f'font-size="12" fill="#111827">{escape(name)}</text>'
        )
        legend_x += 22 + 8 * len(name) + 22
    parts.append("</svg>")
    output.write_text("\n".join(parts) + "\n", encoding="utf-8")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    load = json.loads(LOAD_JSON.read_text(encoding="utf-8"))
    etl = json.loads(ETL_JSON.read_text(encoding="utf-8"))
    scenarios = [
        s for s in load["scenarios"] if not s["smoke"] and s["mode"] in ("read", "write")
    ]
    clients = sorted({s["clients"] for s in scenarios})
    by_key = {(s["clients"], s["mode"]): s for s in scenarios}

    grouped_bar_chart(
        "PostgreSQL concurrent load — pgbench TPS (10 s per scenario)",
        [f"{c} client(s)" for c in clients],
        [
            ("Lecture (SELECT)", [by_key[(c, "read")]["tps"] for c in clients], "#2563eb"),
            ("Écriture (INSERT)", [by_key[(c, "write")]["tps"] for c in clients], "#dc2626"),
        ],
        "Transactions par seconde (TPS)",
        OUT / "postgres_load_tps.svg",
    )
    log_line_chart(
        "PostgreSQL — latences par transaction (ms, échelle log)",
        [f"{c} client(s)" for c in clients],
        [
            ("Lecture p50", [by_key[(c, "read")]["latency_p50_ms"] for c in clients], "#93c5fd"),
            ("Lecture p95", [by_key[(c, "read")]["latency_p95_ms"] for c in clients], "#2563eb"),
            ("Lecture p99", [by_key[(c, "read")]["latency_p99_ms"] for c in clients], "#1e3a8a"),
            ("Écriture p50", [by_key[(c, "write")]["latency_p50_ms"] for c in clients], "#fca5a5"),
            ("Écriture p95", [by_key[(c, "write")]["latency_p95_ms"] for c in clients], "#dc2626"),
            ("Écriture p99", [by_key[(c, "write")]["latency_p99_ms"] for c in clients], "#7f1d1d"),
        ],
        "Latence (ms)",
        OUT / "postgres_load_latency.svg",
    )

    order = [
        ("insert_individual", "INSERT individuel", "#dc2626"),
        ("insert_batch_1000", "INSERT par lots (1000)", "#f59e0b"),
        ("copy", "COPY", "#16a34a"),
    ]
    etl_summary = etl["summary"]
    grouped_bar_chart(
        "Olist order_items — temps médian de chargement (112 650 lignes)",
        [label for _, label, _ in order],
        [
            (
                "Temps médian (s)",
                [etl_summary[key]["median_sec"] for key, _, _ in order],
                "#2563eb",
            )
        ],
        "Secondes",
        OUT / "etl_load_time.svg",
    )
    grouped_bar_chart(
        "Olist order_items — débit médian de chargement (112 650 lignes)",
        [label for _, label, _ in order],
        [
            (
                "Débit médian (lignes/s)",
                [etl_summary[key]["median_rows_per_sec"] for key, _, _ in order],
                "#16a34a",
            )
        ],
        "Lignes par seconde",
        OUT / "etl_load_throughput.svg",
    )
    print("Charts written to", OUT)


if __name__ == "__main__":
    main()
