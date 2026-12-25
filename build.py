"""在任意工作目录运行此文件，生成可离线打开的 index.html。"""

from collections import Counter
from html import escape
from pathlib import Path

from analysis import EVENING, business_answers, compute, load_data, mean

ROOT = Path(__file__).resolve().parent


def cells(values, tag):
    return "".join(f"<{tag}>{escape(str(value))}</{tag}>" for value in values)


def table(headers, rows):
    body = "\n".join(f"<tr>{cells(row, 'td')}</tr>" for row in rows)
    return (
        '<div class="scroll"><table>'
        f'<thead><tr>{cells(headers, "th")}</tr></thead>\n'
        f"<tbody>{body}</tbody></table></div>"
    )


def panel(title, content):
    return f"<section>\n<h2>{escape(title)}</h2>\n{content}\n</section>"


def bars(items):
    maximum = max(items.values())
    return "\n".join(
        f'<div class="bar"><span>{escape(name)}</span>'
        f'<div><i style="width:{value/maximum:.1%}"></i></div>'
        f'<strong>{value:,}</strong></div>'
        for name, value in items.items()
    )


def trend(months):
    max_count = max(row["count"] for row in months)
    max_amount = max(row["amount"] for row in months)
    parts = ["<p>青色为笔数，金色为金额（万元）。各系列按当月值占本系列峰值的比例绘制。</p>"]
    for row in months:
        n, amount = row["count"], row["amount"]
        parts.append(
            f'<div class="month"><span>{escape(row["month"])}</span><div>'
            f'<i style="width:{n/max_count:.1%}">{n:,} 笔</i>'
            f'<i style="width:{amount/max_amount:.1%}">{amount/10000:,.2f} 万</i>'
            "</div></div>"
        )
    return "\n".join(parts)


def heatmap(matrix):
    header = cells(["类别", *matrix], "th")
    rows = []
    maximum = max(matrix[name][name] for name in matrix)
    for name, counts in matrix.items():
        values = []
        for col in matrix:
            count = counts[col]
            opacity = 0.8 * count / maximum
            values.append(f'<td style="background:rgba(34,211,187,{opacity:.2f})">{count}</td>')
        rows.append(f"<tr><th>{escape(name)}</th>{''.join(values)}</tr>")
    return (
        f'<div class="scroll"><table class="heat"><thead><tr>{header}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div>"
        "<p>每格为两类交易共同出现的客户数。对角线为该类别的客户数。</p>"
    )


def metric_cards(kpi):
    cards = [
        ("客户总数", kpi["customers"], "位"),
        ("交易总笔数", kpi["tx_total"], "笔"),
        ("交易总额", round(kpi["tx_amount_sum"]), "元"),
        ("笔均金额", kpi["tx_amount_avg"], "元"),
        ("余额池", round(kpi["balance_sum"]), "元"),
    ]
    return "\n".join(
        f'<div class="tile"><span>{label}</span><strong>{value:,}</strong><small>{unit}</small></div>'
        for label, value, unit in cards
    )


def charts(customers, transactions, summary, kpi, periods, top):
    yield panel("月度交易趋势", trend(summary["monthly_trend"]))
    cities = table(
        ["城市", "客户", "交易笔数", "人均余额（元）"],
        [(r["city"], r["customers"], r["tx_count"], f'{r["balance_avg"]:,.2f}')
         for r in summary["city_dist"]],
    )
    missing = sum(c["city"] == "未记录" for c in customers.values())
    yield panel("六城分布", cities + f"<p>另有 {missing} 位客户未记录城市。</p>")
    merchants = table(
        ["类别", "笔数", "金额（元）"],
        [(r["type"], r["count"], f'{r["amount"]:,.2f}') for r in summary["merchant_dist"]],
    )
    yield panel("商户类别", merchants)
    yield panel("渠道分布（笔）", bars({r["channel"]: r["count"] for r in summary["channel_dist"]}))
    ages = {r["band"]: r["count"] for r in summary["age_dist"]}
    balances = {r["band"]: r["count"] for r in summary["balance_dist"]}
    yield panel("客群画像（人）", (
        f"<h3>年龄分布</h3>{bars(ages)}"
        f"<p>{len(customers) - sum(ages.values())} 位客户未计入年龄分档。</p>"
        f"<h3>余额分布</h3>{bars(balances)}"
    ))
    risk = Counter(c["risk_level"] for c in customers.values())
    overdue = Counter(c["risk_level"] for c in customers.values() if c["overdue_count"] > 0)
    n_overdue = sum(overdue.values())
    risk_table = table(
        ["风险等级", "客户数", "逾期人数", "组内逾期率"],
        [(level, risk[level], overdue[level], f"{overdue[level]/risk[level]:.2%}")
         for level in ("高", "中", "低")],
    )
    yield panel("风险画像", (
        f'<p class="metric">{n_overdue} 位逾期客户，占 {n_overdue/len(customers):.2%}</p>'
        + risk_table
    ))
    yield panel("商户共现矩阵", heatmap(summary["cooccur_matrix"]))
    rules = table(
        ["规则", "支持度", "置信度", "提升度"],
        [(r["rule"], f'{r["support"]:.2%}', f'{r["confidence"]:.2%}', f'{r["lift"]:.2f}')
         for r in summary["strong_rules_top"]],
    )
    yield panel("强关联规则", rules)
    evening = periods[EVENING]
    timing = table(
        ["时段", "笔数", "金额（元）", "笔均（元）"],
        [(name, len(values), f"{sum(values):,.2f}", f"{mean(values):,.2f}")
         for name, values in periods.items()],
    )
    yield panel("晚间交易观察", (
        f"<p>19 时起 {len(evening)} 笔，占 {len(evening)/len(transactions):.2%}，"
        f"金额占 {sum(evening)/kpi['tx_amount_sum']:.2%}。"
        f"晚间笔均 {mean(evening):,.2f} 元，全天 {kpi['tx_amount_avg']:,.2f} 元。</p>"
        + timing
    ))
    hours = Counter(r["txn_hour"] for r in transactions if r["channel"] == "APP")
    yield panel("APP 小时分布（笔）", bars({f"{h:02}:00": n for h, n in sorted(hours.items())}))
    details = table(
        ["交易", "日期", "小时", "金额（元）", "渠道", "商户"],
        [(r["txn_id"], r["txn_date"], f'{r["txn_hour"]:02}:00', f'{r["amount"]:,.2f}',
          r["channel"], r["merchant_type"]) for r in top],
    )
    yield panel("大额交易 TOP10", details)


def main():
    customers, transactions, summary = load_data()
    kpi, baskets, periods, top = compute(customers, transactions, summary)
    answers = business_answers(customers, transactions, baskets, periods, top)
    questions = "\n".join(
        panel(f"Q{i} {title}", f"<p>{escape(text)}</p>")
        for i, (title, text) in enumerate(answers, 1)
    )
    figures = "\n".join(charts(customers, transactions, summary, kpi, periods, top))
    style = (ROOT / "style.css").read_text(encoding="utf-8")
    page = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>零售银行经营与风控大屏</title>
<style>
{style}</style>
</head>
<body>
<main>
<header>
  <h1>零售银行经营与风控大屏</h1>
  <p>教学模拟数据 · 2026H1</p>
  <nav><a href="#overview">经营总览</a><a href="#business">业务五题</a><a href="#detail">分析图表</a></nav>
</header>
<div class="kpis" id="overview">
{metric_cards(kpi)}
</div>
<h2 id="business">业务五题</h2>
<div class="answers">
{questions}
</div>
<h2 id="detail">分析图表</h2>
<div class="grid">
{figures}
</div>
<footer>教学虚构数据 · 来源 dashboard_data.json 与两份 CSV 的公开字段 · 静态版</footer>
</main>
</body>
</html>
"""
    (ROOT / "index.html").write_bytes(page.encode("utf-8"))
    print("已核对交易指标、共现矩阵和关联规则，生成 index.html。")


if __name__ == "__main__":
    main()
