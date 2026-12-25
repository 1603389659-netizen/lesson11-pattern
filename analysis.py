"""第 11 课：用客户和交易的公开字段复算指标、关联规则与五题答案。"""

import csv
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
DAY = "白天 07–18 时"
EVENING = "晚间 19–23 时"
EARLY = "凌晨 00–06 时"


def read_columns(filename, fields):
    """只取业务所需的列，按列名定位，允许 CSV 调整列序。"""
    with (DATA / filename).open(encoding="utf-8-sig", newline="") as source:
        rows = csv.reader(source)
        header = next(rows)
        positions = [header.index(field) for field in fields]
        for row in rows:
            yield {name: row[i] for name, i in zip(fields, positions)}


def load_data():
    customer_fields = ["customer_id", "city", "balance", "loan_flag", "overdue_count", "risk_level"]
    customers = {}
    for row in read_columns("bank_customers.csv", customer_fields):
        cid = row["customer_id"]
        if cid in customers:
            raise ValueError(f"客户编号重复：{cid}")
        row["city"] = row["city"] or "未记录"
        row["balance"] = Decimal(row["balance"])
        row["loan_flag"] = row["loan_flag"] == "1"
        row["overdue_count"] = int(row["overdue_count"])
        customers[cid] = row

    fields = ["txn_id", "customer_id", "txn_date", "txn_hour", "amount", "channel", "merchant_type"]
    transactions = list(read_columns("transactions.csv", fields))
    for row in transactions:
        if row["customer_id"] not in customers:
            raise ValueError(f"找不到交易对应的客户：{row['txn_id']}")
        row["txn_hour"] = int(row["txn_hour"])
        row["amount"] = Decimal(row["amount"])
    summary = json.loads((DATA / "dashboard_data.json").read_text(encoding="utf-8-sig"),
                         parse_float=Decimal)
    return customers, transactions, summary


def period(hour):
    if hour < 7:
        return EARLY
    if hour >= 19:
        return EVENING
    return DAY


def mean(values):
    return sum(values) / len(values)


def check(label, actual, expected):
    if actual != expected:
        raise ValueError(f"{label} 与汇总数据不符：复算 {actual}，汇总 {expected}")


def check_patterns(baskets, summary):
    """同一客户同一类别只计一次。关联规则以有交易的客户作为分母。"""
    matrix = summary["cooccur_matrix"]
    for left, counts in matrix.items():
        for right, expected in counts.items():
            both = sum({left, right} <= basket for basket in baskets.values())
            check(f"共现 {left} × {right}", both, expected)

    for rule in summary["strong_rules_top"]:
        left, right = rule["rule"].split("→")
        before = set(left.strip("{}").split(","))
        after = set(right.strip("{}").split(","))
        n_left = sum(before <= basket for basket in baskets.values())
        n_right = sum(after <= basket for basket in baskets.values())
        n_both = sum((before | after) <= basket for basket in baskets.values())
        support = Decimal(n_both) / len(baskets)
        confidence = Decimal(n_both) / n_left
        lift = confidence * len(baskets) / n_right
        for metric, value in [("support", support), ("confidence", confidence), ("lift", lift)]:
            check(f"{rule['rule']} {metric}", round(value, 4), rule[metric])


def compute(customers, transactions, summary):
    amounts = [row["amount"] for row in transactions]
    kpi = {
        "customers": len(customers),
        "tx_total": len(transactions),
        "tx_amount_sum": sum(amounts),
        "tx_amount_avg": round(mean(amounts), 2),
        "balance_sum": sum(c["balance"] for c in customers.values()),
    }
    for name, value in kpi.items():
        check(name, value, summary["kpi"][name])

    baskets = defaultdict(set)
    monthly = Counter()
    periods = {DAY: [], EVENING: [], EARLY: []}
    for row in transactions:
        baskets[row["customer_id"]].add(row["merchant_type"])
        monthly[row["txn_date"][:7]] += 1
        periods[period(row["txn_hour"])].append(row["amount"])
    check("各月笔数", dict(monthly), {r["month"]: r["count"] for r in summary["monthly_trend"]})
    check_patterns(baskets, summary)
    evening = periods[EVENING]
    check("晚间笔数", len(evening), summary["evening_profile"]["evening_tx"])
    check("晚间笔均", round(mean(evening), 2), summary["evening_profile"]["evening_avg"])
    top = sorted(transactions, key=lambda row: row["amount"], reverse=True)[:10]
    check("大额前十", [(r["txn_id"], r["amount"]) for r in top],
          [(r["txn_id"], r["amount"]) for r in summary["large_tx_top10"]])
    return kpi, baskets, periods, top


def describe(counts, unit, limit=None):
    return "、".join(f"{label} {n:,} {unit}" for label, n in counts.most_common(limit))


def business_answers(customers, transactions, baskets, periods, top):
    categories = {"娱乐", "购物", "转账"}
    targets = [cid for cid, basket in baskets.items() if categories <= basket]
    cities = Counter(customers[cid]["city"] for cid in targets)
    leaders = "、".join(city for city, n in cities.most_common() if n == max(cities.values()))
    yield "营销｜联名卡目标客群", (
        f"同时有娱乐、购物和转账记录的客户有 {len(targets)} 人，优先考虑在{leaders}试点。"
        f"按客户去重后，{describe(cities, '人')}。"
    )

    high = [c for c in customers.values() if c["risk_level"] == "高"]
    borrowers = sum(c["loan_flag"] for c in high)
    overdue = sum(c["overdue_count"] > 0 for c in high)
    outside = sum(c["overdue_count"] > 0 and c["risk_level"] != "高" for c in customers.values())
    yield "信贷｜风险等级与逾期", (
        f"高风险客户共 {len(high)} 人，{borrowers} 人持有信贷（{borrowers/len(high):.2%}），"
        f"{overdue} 人有逾期记录。其他风险等级中也有 {outside} 人逾期，"
        "因此仅筛选高风险等级会漏掉部分逾期客户。"
    )

    night = periods[EVENING] + periods[EARLY]
    day = periods[DAY]
    hours = [t["txn_hour"] for t in top]
    channels = Counter(t["channel"] for t in top)
    yield "反欺诈｜夜间与大额交易", (
        f"夜间 {len(night):,} 笔，笔均 {mean(night):,.2f} 元，高于白天的 "
        f"{mean(day):,.2f} 元（{len(day):,} 笔）。金额前十的交易均发生在"
        f"凌晨 {min(hours):02}:00 至 {max(hours):02}:59，其中{describe(channels, '笔')}。"
    )

    app = [row for row in transactions if row["channel"] == "APP"]
    app_times = Counter(period(row["txn_hour"]) for row in app)
    app_hours = Counter(row["txn_hour"] for row in app)
    app_types = Counter(row["merchant_type"] for row in app)
    peak, count = app_hours.most_common(1)[0]
    yield "渠道｜APP 使用画像", (
        f"APP 共 {len(app):,} 笔，占 {len(app)/len(transactions):.2%}，"
        f"单小时峰值在 {peak:02}:00–{peak:02}:59（{count} 笔）。"
        f"{describe(app_times, '笔')}。按笔数排在前三的是{describe(app_types, '笔', 3)}。"
    )

    wealthy = [c for c in customers.values() if c["balance"] >= 200000]
    loans = [c["balance"] for c in wealthy if c["loan_flag"]]
    others = [c["balance"] for c in wealthy if not c["loan_flag"]]
    yield "客群｜余额 20 万元及以上", (
        f"{len(wealthy)} 位高余额客户中，{len(loans)} 人持有信贷（{len(loans)/len(wealthy):.2%}）。"
        f"信贷组人均余额 {mean(loans):,.2f} 元，非信贷组 {mean(others):,.2f} 元，"
        f"信贷组低 {mean(others)-mean(loans):,.2f} 元。两组规模接近，可结合信贷需求细分服务。"
    )
