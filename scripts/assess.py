#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
小微企业财务报表真实性 · 确定性评估引擎

立场：概率由规则计算，不由模型心算。缺数据 = 置信度下降，不是"有问题"。
输出：JSON（概率/等级/命中信号/依据/反事实/待取证清单）

用法：
  python3 assess.py input.json
  python3 assess.py input.json --format md
  python3 assess.py --example > input.json
"""

import json
import sys
import os
import argparse
from typing import Any, Dict, List, Optional, Tuple

# ---------------- 行业先验（与 references/01-industry-priors.md 保持一致） ----------------
INDUSTRY_PRIORS = {
    "micro_processing": {
        "label": "微型加工/简单制造（化工分装、食品小加工、机械配件）",
        "ar_rev":          (0.25, 0.5,  1.0, 2.0),   # 正常下限,正常上限,存疑线,高度存疑线
        "ap_cost_months":  (1.0, 3.0,   0.5, 6.0),
        "inv_cost_months": (1.0, 2.0,   0.3, 4.0),
        "fixed_new_ratio": (30.0, 100.0, 10.0, 0.0),
        "mgmt_rev":        (5.0, 15.0,  25.0, 40.0),
        "sell_rev":        (1.0, 100.0, 0.0, 0.0),   # 下限1%，为0即红旗
        "entert_rev":      (0.0, 1.0,   3.0, 6.0),
        "taxsur_rev":      (0.5, 2.0,   0.3, 0.0),
        "cash_loan":       (50.0, 200.0, 30.0, 0.0),
        "note_cl":         (0.0, 20.0,  40.0, 60.0),
        "othar_assets":    (0.0, 2.0,   10.0, 20.0),
        "pre_rev":         (0.0, 20.0,  50.0, 80.0),
        "fin_debt":        (3.0, 6.0,   1.0, 0.3),   # 实际利率区间(%)
        "income_tax":      (3.0, 8.0,   0.5, 0.0),
    },
    "construction": {
        "label": "建筑安装/工程施工（沥青路面、装修、市政、土方）",
        "ar_rev":          (0.5, 1.5,   2.0, 3.0),
        "ap_cost_months":  (1.0, 4.0,   0.5, 8.0),
        "inv_cost_months": (1.0, 6.0,   0.5, 12.0),
        "fixed_new_ratio": (25.0, 100.0, 10.0, 0.0),
        "mgmt_rev":        (3.0, 12.0,  20.0, 35.0),
        "sell_rev":        (0.0, 100.0, 0.0, 0.0),
        "entert_rev":      (0.0, 1.0,   3.0, 6.0),
        "taxsur_rev":      (0.3, 2.0,   0.2, 0.0),
        "cash_loan":       (40.0, 200.0, 20.0, 0.0),
        "note_cl":         (0.0, 30.0,  40.0, 60.0),
        "othar_assets":    (0.0, 5.0,   10.0, 20.0),
        "pre_rev":         (0.0, 30.0,  50.0, 80.0),
        "fin_debt":        (3.0, 6.0,   1.0, 0.3),
        "income_tax":      (3.0, 8.0,   0.5, 0.0),
    },
    "trading": {
        "label": "贸易流通/批发零售",
        "ar_rev":          (0.1, 0.3,   0.5, 1.0),
        "ap_cost_months":  (1.0, 3.0,   0.5, 6.0),
        "inv_cost_months": (0.5, 2.0,   0.2, 4.0),
        "fixed_new_ratio": (30.0, 100.0, 10.0, 0.0),
        "mgmt_rev":        (2.0, 10.0,  18.0, 30.0),
        "sell_rev":        (1.0, 100.0, 0.0, 0.0),
        "entert_rev":      (0.0, 1.0,   3.0, 6.0),
        "taxsur_rev":      (0.3, 1.5,   0.2, 0.0),
        "cash_loan":       (50.0, 200.0, 30.0, 0.0),
        "note_cl":         (0.0, 20.0,  40.0, 60.0),
        "othar_assets":    (0.0, 2.0,   8.0, 15.0),
        "pre_rev":         (0.0, 20.0,  50.0, 80.0),
        "fin_debt":        (3.0, 6.0,   1.0, 0.3),
        "income_tax":      (3.0, 8.0,   0.5, 0.0),
    },
    "service": {
        "label": "服务业/咨询/技术",
        "ar_rev":          (0.05, 0.3,  0.6, 1.2),
        "ap_cost_months":  (0.5, 2.0,   0.2, 4.0),
        "inv_cost_months": (0.0, 0.3,   1.0, 3.0),   # 几乎无存货
        "fixed_new_ratio": (30.0, 100.0, 10.0, 0.0),
        "mgmt_rev":        (20.0, 45.0, 60.0, 80.0), # 人工成本在管理费
        "sell_rev":        (0.0, 100.0, 0.0, 0.0),
        "entert_rev":      (0.0, 2.0,   5.0, 10.0),
        "taxsur_rev":      (0.3, 2.0,   0.2, 0.0),
        "cash_loan":       (50.0, 200.0, 30.0, 0.0),
        "note_cl":         (0.0, 20.0,  40.0, 60.0),
        "othar_assets":    (0.0, 3.0,   10.0, 20.0),
        "pre_rev":         (0.0, 30.0,  60.0, 90.0),
        "fin_debt":        (3.0, 6.0,   1.0, 0.3),
        "income_tax":      (3.0, 8.0,   0.5, 0.0),
    },
}

# ---------------- 反事实模板 ----------------
COUNTERFACTUALS = {
    "ar_rev": "提供应收账款账龄表；若1年以内占比>80%且前五大客户可函证，可下调本项",
    "ap_cost_months": "提供供应商账期协议与付款流水；若现款现货有合理商业理由，可下调本项",
    "inv_cost_months": "提供存货明细、库龄与出入库记录；若确为周转快或已完工未结算，可下调本项",
    "fixed_new_ratio": "提供固定资产清单、实物盘点与购置发票；若设备真实且已提足折旧仍可用，可下调本项",
    "mgmt_rev": "提供管理费用明细、工资表与社保人数；若费用真实且与企业规模匹配，可下调本项",
    "sell_rev": "提供销售费用明细（运输/包装/人工）；若由关联方代垫且有协议，可下调本项",
    "entert_rev": "提供招待费发票明细；若系正常业务招待且有真实交易，可下调本项",
    "taxsur_rev": "提供增值税与所得税申报表、发票开具总额；若收入已全额申报，可解除本项",
    "cash_loan": "提供银行对账单与授信合同；若资金受限或已安排还款来源，可下调本项",
    "note_cl": "提供票据台账、承兑协议与保证金凭证；若保证金充足且到期分散，可下调本项",
    "othar_assets": "提供其他应收款明细与关联方清单；若系正常保证金且可收回，可下调本项",
    "pre_rev": "提供预收项目合同与工程进度；若对应真实在执行项目，可下调本项",
    "fin_debt": "提供借款合同、付息流水与征信；若利息由关联方代付且有协议，可下调；否则融资真实性存疑",
    "income_tax": "提供企业所得税申报表；若存在以前年度亏损可弥补，可解除本项",
    "ar_ap_ratio": "提供上下游账期协议；若上下游地位差异有合理商业解释，可下调本项",
    "net_gap_loan": "提供完整资金来源说明与银行流水；若能解释资金缺口如何覆盖，可下调本项",
    "l0_altered": "提供无任何涂改的原始报表电子件；若能出示财务软件导出件且数字一致，可解除",
    "l0_two_sets": "提供财务软件导出的原始报表；若与其中一套一致且另一套来源可解释，可解除",
    "l0_copy": "提供账务系统原始报表；若两个科目数字相同系合理巧合且账务可核，可解除",
    "l0_imbalance": "提供更正后的报表与差异调节表；若勾稽恢复平衡且原因合理，可解除",
    "l0_contradiction": "提供执行案卷与结案文书；若强制执行状态已消除且与准入结论一致，可解除",
    "l0_auditclaim": "提供盘点记录、函证回函与账证核对底稿；若四相符有底稿支撑，可解除",
    "l0_missingmax": "补充对最大负债科目的专项分析（票据种类、保证金、到期分布、交易对手）",
    "single_ar": "提供该笔欠款的合同、结算单与账龄；若确已收回/核销并有凭证，可解除",
}

EVIDENCE = {
    "ar_rev": "应收账款账龄表、前五大客户合同/对账单、近12个月回款流水",
    "ap_cost_months": "原料采购合同、付款流水、供应商对账",
    "inv_cost_months": "存货明细、库龄表、出入库记录",
    "fixed_new_ratio": "固定资产清单、实物盘点、购置发票",
    "mgmt_rev": "管理费用明细、工资表、社保缴纳人数",
    "sell_rev": "销售费用明细、运输/包装合同",
    "entert_rev": "业务招待费发票明细",
    "taxsur_rev": "增值税/所得税申报表、发票开具总额",
    "cash_loan": "银行对账单、授信合同、受限资金说明",
    "note_cl": "票据台账、承兑协议、保证金凭证、征信",
    "othar_assets": "其他应收款明细、关联方清单、资金流向",
    "pre_rev": "预收项目合同、工程进度表、预收款用途说明",
    "fin_debt": "借款合同、付息流水、征信报告",
    "income_tax": "企业所得税申报表、亏损弥补证明",
    "ar_ap_ratio": "上下游账期协议、供应商/客户结构说明",
    "net_gap_loan": "完整资金来源说明、全账户流水",
    "l0_altered": "无涂改的原始报表电子件、财务软件导出件",
    "l0_two_sets": "财务软件导出的原始报表、数据修改记录",
    "l0_copy": "账务系统原始报表",
    "l0_imbalance": "更正报表、差异调节表",
    "l0_contradiction": "执行案卷、结案文书、执行状态证明",
    "l0_auditclaim": "盘点记录、函证回函、账证核对底稿",
    "l0_missingmax": "最大负债科目专项分析",
    "single_ar": "单笔欠款合同、结算单、账龄与催收记录",
}

# ---------------- 工具函数 ----------------
def div(a, b):
    try:
        if a is None or b is None or float(b) == 0:
            return None
        return float(a) / float(b)
    except (TypeError, ValueError):
        return None

def mul(a, b):
    try:
        if a is None or b is None:
            return None
        return float(a) * float(b)
    except (TypeError, ValueError):
        return None

def pct(x):
    return None if x is None else round(x * 100, 2)

def gt(x, v):
    return x is not None and x > v

def lt(x, v):
    return x is not None and x < v

def make_sig(sig_id, level, desc, evidence_value, flip_key, direction):
    return {
        "id": sig_id,
        "level": level,
        "status": "HIT",
        "description": desc,
        "evidence": evidence_value,
        "counterfactual": COUNTERFACTUALS.get(flip_key, "提供原始凭证核实后重新评估"),
        "evidence_to_collect": EVIDENCE.get(flip_key, "相关原始凭证"),
        "direction": direction,
    }

# ---------------- 2026 官方绩效标准值对照 ----------------
# 来源：《企业绩效评价标准值 2026》国务院国资委考核分配局编，经济科学出版社 2026.9
# 样本为全国国有企业；仅作"水平定位"参照，不参与概率计分
STD_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "standards-core.json")
_INDUSTRY_TO_STD = {
    "micro_processing": ["基础化学原料制造业", "化学工业", "工业", "全国国有企业"],
    "construction": ["建筑安装业", "房屋和土木工程建筑业", "建筑业", "全国国有企业"],
    "trading": ["全国国有企业"],
    "service": ["全国国有企业"],
}
_METRIC_ALIASES = {
    "应收÷年收入": "应收账款周转率(次)",
    "存货月数": "存货周转率(次)",
    "资产负债率": "资产负债率(%)",
    "总资产报酬率": "总资产报酬率(%)",
    "速动比率": "速动比率",
    "营业收入利润率": "营业收入利润率(%)",
    "净资产收益率": "净资产收益率(%)",
}
GRADE_NAMES = ["优秀值", "良好值", "中等值", "较低值", "较差值"]

def load_standards():
    try:
        with open(STD_PATH, encoding="utf-8") as fp:
            return json.load(fp)
    except Exception:
        return {}

def grade_of(value, standards, metric_key, higher_is_better=True):
    """把实际值定位到五档中的一档，返回 (档名, 五档数组)。"""
    arr = standards.get(metric_key)
    if not arr or value is None:
        return None, arr
    if higher_is_better:
        for name, threshold in zip(GRADE_NAMES, arr):
            if value >= threshold:
                return name, arr
        return "较差值以下", arr
    else:
        for name, threshold in zip(GRADE_NAMES, arr):
            if value <= threshold:
                return name, arr
        return "较差值以上", arr

def build_benchmark(industry, scale, figures):
    """生成官方标准值对照（只定位水平，不计入概率）。"""
    lib = load_standards()
    if not lib:
        return {"available": False, "reason": "标准值数据文件未找到"}
    candidates = _INDUSTRY_TO_STD.get(industry, ["全国国有企业"])
    chosen = None
    for c in candidates:
        if c in lib and scale in lib[c]:
            chosen = (c, lib[c][scale])
            break
    if chosen is None:
        # 退回全行业口径
        for c in candidates:
            if c in lib and "全行业" in lib[c]:
                chosen = (c, lib[c]["全行业"], "全行业(规模缺失回退)")
                break
    if chosen is None:
        return {"available": False, "reason": "未找到对应行业标准值"}
    ind_name, std = chosen[0], chosen[1]
    used_scale = chosen[2] if len(chosen) > 2 else scale
    rev, cost, ta = figures.get("annual_revenue"), figures.get("annual_cogs"), figures.get("total_assets")
    ca, cl, inv = figures.get("cash"), figures.get("current_liabilities"), figures.get("inventory")
    rows = []
    def add(label, value, higher=True):
        if value is None:
            return
        mkey = _METRIC_ALIASES.get(label, label)
        grade, arr = grade_of(value, std, mkey, higher)
        if arr:
            rows.append({"metric": label, "actual": round(value, 3), "grade": grade,
                         "grade_values": dict(zip(GRADE_NAMES, arr))})
    add("应收÷年收入", div(figures.get("accounts_receivable"), rev))
    add("存货月数", mul(div(inv, cost), 12))
    add("资产负债率", div(figures.get("total_liabilities"), ta) * 100 if figures.get("total_liabilities") and ta else None, False)
    add("总资产报酬率", div(figures.get("total_profit"), ta) * 100 if figures.get("total_profit") and ta else None)
    add("速动比率", div((ca or 0) - (inv or 0), cl))
    add("营业收入利润率", div(figures.get("operating_profit"), rev) * 100 if figures.get("operating_profit") and rev else None)
    return {
        "available": True,
        "source": "《企业绩效评价标准值2026》国务院国资委考核分配局编（样本：全国国有企业，基于2025年度数据）",
        "industry": ind_name,
        "scale": used_scale,
        "note": "标准值仅用于水平定位，样本为国有企业；民营小微直接套用会误判，不参与概率计分。",
        "rows": rows,
    }

# ---------------- 主评估 ----------------
def assess(data: Dict[str, Any]) -> Dict[str, Any]:
    industry = data.get("industry", "micro_processing")
    # 规模：默认小型（用户约定：不输入规模即按小型处理）
    scale = data.get("scale", "小型企业")
    if scale not in ("大型企业", "中型企业", "小型企业", "全行业"):
        scale = "小型企业"
    prior = INDUSTRY_PRIORS.get(industry, INDUSTRY_PRIORS["micro_processing"])
    f = data.get("figures", {})
    flags = data.get("flags", {})

    signals: List[Dict[str, Any]] = []
    no_data: List[str] = []

    # ===== L0 硬否决（来自人工标记的客观事实） =====
    l0_map = [
        ("l0_altered", "关键科目被手写涂改或印章覆盖", "形式真实性"),
        ("l0_two_sets", "同一报告两套数据并存且互相矛盾", "数据一致性"),
        ("l0_copy", "两个不同科目多期数字完全相同（复制粘贴）", "数据一致性"),
        ("l0_imbalance", "资产 ≠ 负债 + 权益，差额无法用四舍五入解释", "勾稽"),
        ("l0_contradiction", "结论与自身披露直接冲突（如被执行却称无强制执行）", "合规"),
        ("l0_auditclaim", "报表未审计却称账账账实账表账证四相符", "尽调质量"),
        ("l0_missingmax", "第一大负债科目在报告中零分析", "审查完整性"),
    ]
    for key, desc, direction in l0_map:
        if flags.get(key) is True:
            signals.append(make_sig(key, "L0", desc, "人工核实：已确认存在", key, direction))

    # 借款有、利息无（L0-7，用数据算）
    debt = f.get("interest_bearing_debt")
    fin = f.get("finance_expense")
    months = data.get("period_months", 12)
    if debt and fin is not None:
        annual_fin = fin * 12.0 / months
        rate = div(annual_fin, debt)
        if rate is not None and rate < 0.01:
            signals.append(make_sig(
                "l0_no_interest", "L0",
                "有息负债金额较大但年化财务费用÷有息负债 <1%",
                f"有息负债{debt}万，年化财务费用{annual_fin:.2f}万，实际利率{pct(rate)}%",
                "fin_debt", "资金真实性"))

    # ===== L1 比值信号 =====
    # 应收/年收入
    ar_rev = div(f.get("accounts_receivable"), f.get("annual_revenue"))
    if ar_rev is None:
        no_data.append("应收账款或年收入缺失 → 无法检查应收收入比")
    elif ar_rev > prior["ar_rev"][3]:
        signals.append(make_sig("ar_rev", "L1", "应收÷年收入达到高度存疑区间",
            f"{ar_rev:.2f}倍（行业上限{prior['ar_rev'][1]}，高度存疑线{prior['ar_rev'][3]}）",
            "ar_rev", "资金占用"))
    elif ar_rev > prior["ar_rev"][2]:
        signals.append(make_sig("ar_rev", "L1", "应收÷年收入超行业存疑线",
            f"{ar_rev:.2f}倍（行业存疑线{prior['ar_rev'][2]}）", "ar_rev", "资金占用"))

    # 应付账期
    ap_m = mul(div(f.get("accounts_payable"), f.get("annual_cogs")), 12)
    if ap_m is None:
        no_data.append("应付账款或年营业成本缺失 → 无法检查付款账期")
    elif ap_m < prior["ap_cost_months"][2]:
        signals.append(make_sig("ap_cost_months", "L1", "付款账期过短（接近现款现货）",
            f"{ap_m:.1f}个月（行业正常{prior['ap_cost_months'][0]}–{prior['ap_cost_months'][1]}个月）",
            "ap_cost_months", "议价地位"))

    # 应收/应付倍数
    ar_ap = div(f.get("accounts_receivable"), f.get("accounts_payable"))
    if ar_ap is not None and ar_ap > 5:
        signals.append(make_sig("ar_ap_ratio", "L1", "应收/应付倍数严重倒挂",
            f"{ar_ap:.0f}倍（下游欠款远超上游欠款）", "ar_ap_ratio", "议价地位"))

    # 净资金占用/借款
    ar, ap, loan = f.get("accounts_receivable"), f.get("accounts_payable"), f.get("short_term_loan")
    net_gap = None
    if ar is not None and ap is not None:
        net_gap = ar - ap
        cov = div(net_gap, loan)
        if cov is not None and cov > 1.5:
            signals.append(make_sig("net_gap_loan", "L1", "净资金占用远超借款规模",
                f"净占用{net_gap:.2f}万，借款{loan:.2f}万，倍数{cov:.2f}（警戒1.5）",
                "net_gap_loan", "资金缺口"))

    # 存货月数
    inv_m = mul(div(f.get("inventory"), f.get("annual_cogs")), 12)
    if inv_m is None:
        no_data.append("存货或年成本缺失 → 无法检查存货月数")
    elif inv_m > prior["inv_cost_months"][3]:
        signals.append(make_sig("inv_cost_months", "L1", "存货月数超行业上限",
            f"{inv_m:.1f}个月（行业上限{prior['inv_cost_months'][1]}个月）",
            "inv_cost_months", "资产质量"))
    elif inv_m < prior["inv_cost_months"][2]:
        signals.append(make_sig("inv_cost_months", "L1", "存货异常偏低（不像在经营）",
            f"{inv_m:.2f}个月（行业下限{prior['inv_cost_months'][0]}个月）",
            "inv_cost_months", "经营真实性"))

    # 固定资产成新率
    new = div(f.get("fixed_net"), f.get("fixed_cost"))
    if new is None:
        no_data.append("固定资产原值或净值缺失 → 无法检查成新率")
    elif new * 100 < prior["fixed_new_ratio"][2]:
        signals.append(make_sig("fixed_new_ratio", "L1", "固定资产成新率过低",
            f"{pct(new)}%（行业警戒{prior['fixed_new_ratio'][2]}%）",
            "fixed_new_ratio", "账实脱节"))

    # 管理费用率
    mg = div(f.get("mgmt_expense"), f.get("annual_revenue"))
    if mg is None:
        no_data.append("管理费用或年收入缺失 → 无法检查管理费用率")
    elif mg * 100 > prior["mgmt_rev"][2]:
        signals.append(make_sig("mgmt_rev", "L1", "管理费用率超行业上限",
            f"{pct(mg)}%（行业警戒{prior['mgmt_rev'][2]}%）", "mgmt_rev", "费用结构"))

    # 销售费用为0
    sell = f.get("selling_expense")
    if sell is not None and sell == 0 and industry not in ("service",):
        signals.append(make_sig("sell_rev", "L1", "销售费用为0（加工/贸易企业不成立）",
            "销售费用 0", "sell_rev", "费用结构"))

    # 招待费率
    ent = div(f.get("entertainment"), f.get("annual_revenue"))
    if ent is not None and ent * 100 > prior["entert_rev"][2]:
        signals.append(make_sig("entert_rev", "L1", "业务招待费占收入比过高",
            f"{pct(ent)}%（行业警戒{prior['entert_rev'][2]}%）", "entert_rev", "费用结构"))

    # 税金附加率
    ts = div(f.get("tax_surcharge"), f.get("annual_revenue"))
    if ts is not None and ts * 100 < prior["taxsur_rev"][2]:
        signals.append(make_sig("taxsur_rev", "L1", "税金及附加占收入比偏低",
            f"{pct(ts)}%（行业下限{prior['taxsur_rev'][2]}%）", "taxsur_rev", "税务匹配"))

    # 货币资金/短借
    cl = div(f.get("cash"), f.get("short_term_loan"))
    if cl is None:
        no_data.append("货币资金或短期借款缺失 → 无法检查现金覆盖")
    elif cl * 100 < prior["cash_loan"][2]:
        signals.append(make_sig("cash_loan", "L1", "货币资金对短期借款覆盖不足",
            f"{pct(cl)}%（行业警戒{prior['cash_loan'][2]}%）", "cash_loan", "兑付压力"))

    # 应付票据/流动负债
    nc = div(f.get("notes_payable"), f.get("current_liabilities"))
    if nc is not None and nc * 100 > prior["note_cl"][2]:
        signals.append(make_sig("note_cl", "L1", "应付票据占流动负债过高",
            f"{pct(nc)}%（行业警戒{prior['note_cl'][2]}%）", "note_cl", "负债结构"))

    # 其他应收款/总资产
    oa = div(f.get("other_receivables"), f.get("total_assets"))
    if oa is not None and oa * 100 > prior["othar_assets"][2]:
        signals.append(make_sig("othar_assets", "L1", "其他应收款占总资产过高",
            f"{pct(oa)}%（行业警戒{prior['othar_assets'][2]}%）", "othar_assets", "关联占用"))

    # 预收/年收入
    pr = div(f.get("advances_from_customers"), f.get("annual_revenue"))
    if pr is not None and pr * 100 > prior["pre_rev"][2]:
        signals.append(make_sig("pre_rev", "L1", "预收账款占收入过高",
            f"{pct(pr)}%（行业警戒{prior['pre_rev'][2]}%）", "pre_rev", "现金流模式"))

    # 单笔欠款 > 应收
    single = f.get("single_large_receivable")
    ar_val = f.get("accounts_receivable")
    if single is not None and ar_val is not None and single > ar_val:
        signals.append(make_sig("single_ar", "L1", "单笔欠款大于全部应收账款余额",
            f"单笔{single}万 > 应收{ar_val}万", "single_ar", "叙述与报表冲突"))

    # 所得税为0但盈利
    tax, profit = f.get("income_tax_expense"), f.get("net_profit")
    if tax is not None and tax == 0 and profit is not None and profit > 0:
        signals.append(make_sig("income_tax", "L1", "盈利年度所得税费用为0",
            f"净利润{profit}万，所得税0", "income_tax", "税务匹配"))

    # ===== L2 关注（人工标记） =====
    l2_map = [
        ("l2_mixed_standards", "报表体系混用（准则/表式不一致）"),
        ("l2_zombie_account", "科目余额两期几乎不动"),
        ("l2_period_confusion", "报表期次口径混乱"),
        ("l2_product_name", "产品名称混用"),
        ("l2_boilerplate", "结论套话、无量化"),
        ("l2_dual_role", "一人多岗、双人调查形式化"),
    ]
    for key, desc in l2_map:
        if flags.get(key) is True:
            signals.append(make_sig(key, "L2", desc, "人工核实：已确认存在",
                key, "文档质量"))

    # ===== 概率计算 =====
    n_l0 = sum(1 for s in signals if s["level"] == "L0")
    n_l1 = sum(1 for s in signals if s["level"] == "L1")
    n_l2 = sum(1 for s in signals if s["level"] == "L2")

    score = 8
    # L0 递减计分：第1项+30，第2项+20，第3项+15，之后每项+8
    # 避免多项L0时分数溢出失去区分度；有L0时下限85保证严重性
    l0_points = 0
    for i in range(n_l0):
        l0_points += [30, 20, 15][i] if i < 3 else 8
    score += l0_points
    score += n_l1 * 12
    score += n_l2 * 5

    # 方向一致性加成
    dirs = {}
    for s in signals:
        dirs[s["direction"]] = dirs.get(s["direction"], 0) + 1
    max_dir = max(dirs.values()) if dirs else 0
    consistency_bonus = 8 if max_dir >= 3 else 0
    score += consistency_bonus
    if len(signals) >= 6:
        score += 5

    if n_l0 > 0:
        score = max(85, score)

    # 缺数据降置信度（不升概率）
    total_checks = 14
    missing_rate = len(no_data) / total_checks
    if missing_rate > 0.3:
        score = score * 0.9

    prob = int(min(95, max(8, round(score))))

    if prob < 30:
        level, action = "低度关注", "正常核查即可"
    elif prob < 60:
        level, action = "需核实", "调取证据但不宜先下结论"
    elif prob < 80:
        level, action = "高度可疑", "逐项取证，暂停采信"
    else:
        level, action = "极可能不真实", "未澄清前不采信，全面取证"

    return {
        "input": {
            "industry": industry,
            "industry_label": prior["label"],
            "scale": scale,
            "scale_note": "未指定规模时默认小型企业",
            "period_months": months,
        },
        "result": {
            "authenticity_concern_probability": prob,
            "level": level,
            "recommended_action": action,
            "score_breakdown": {
                "base": 8,
                "l0_count": n_l0, "l0_points": l0_points,
                "l1_count": n_l1, "l1_points": n_l1 * 12,
                "l2_count": n_l2, "l2_points": n_l2 * 5,
                "consistency_bonus": consistency_bonus,
                "missing_data_penalty": round(missing_rate, 2),
            },
        },
        "signals": signals,
        "no_data": no_data,
        "derived_ratios": {
            "ar_revenue": round(ar_rev, 3) if ar_rev is not None else None,
            "ap_months": round(ap_m, 2) if ap_m is not None else None,
            "ar_ap_multiple": round(ar_ap, 1) if ar_ap is not None else None,
            "net_gap_wan": round(net_gap, 2) if net_gap is not None else None,
            "net_gap_over_loan": round(div(net_gap, loan), 2) if (net_gap is not None and loan) else None,
            "inventory_months": round(inv_m, 2) if inv_m is not None else None,
            "fixed_new_ratio_pct": pct(new),
            "mgmt_revenue_pct": pct(mg),
            "finance_expense_rate_pct": pct(div(fin * 12.0 / months, debt)) if (debt and fin is not None) else None,
            "cash_over_loan_pct": pct(cl),
            "notes_over_current_liabilities_pct": pct(nc),
            "other_ar_over_assets_pct": pct(oa),
        },
        "benchmark_2026": build_benchmark(industry, scale, f),
        "disclaimer": "本结果为筛查性概率判断，基于用户提供数据与行业经验区间，不构成审计结论或造假认定。须以原始凭证验证后方可定性。",
    }

# ---------------- 输出格式 ----------------
def to_markdown(r: Dict[str, Any]) -> str:
    res = r["result"]
    inp = r["input"]
    out = []
    out.append("# 小微企业报表真实性筛查报告\n")
    out.append(f"**行业**：{inp['industry_label']}  ")
    out.append(f"**疑似编造概率**：{res['authenticity_concern_probability']}% — **{res['level']}**  ")
    out.append(f"**建议动作**：{res['recommended_action']}\n")
    b = res["score_breakdown"]
    out.append("## 评分构成\n")
    out.append(f"- 基础分 {b['base']}；L0 {b['l0_count']}项 ×30 = {b['l0_points']}")
    out.append(f"- L1 {b['l1_count']}项 ×12 = {b['l1_points']}；L2 {b['l2_count']}项 ×5 = {b['l2_points']}")
    out.append(f"- 方向一致性加成 +{b['consistency_bonus']}；数据缺失率 {int(b['missing_data_penalty']*100)}%\n")
    out.append("## 命中信号\n")
    if not r["signals"]:
        out.append("无命中项。\n")
    for s in r["signals"]:
        out.append(f"### [{s['level']}] {s['description']}")
        out.append(f"- **依据**：{s['evidence']}")
        out.append(f"- **方向**：{s['direction']}")
        out.append(f"- **反事实翻转点**：{s['counterfactual']}")
        out.append(f"- **待取证**：{s['evidence_to_collect']}\n")
    if r["no_data"]:
        out.append("## 证据不足项（不计分，仅列待取证）\n")
        for n in r["no_data"]:
            out.append(f"- {n}")
        out.append("")
    out.append("## 关键比率\n")
    out.append("| 指标 | 数值 |")
    out.append("|---|---|")
    for k, v in r["derived_ratios"].items():
        out.append(f"| {k} | {v if v is not None else '数据不足'} |")
    out.append("")
    # 官方绩效标准值对照
    bm = r.get("benchmark_2026", {})
    if bm.get("available"):
        out.append("## 官方标准值对照（2026版·仅定位水平，不计分）\n")
        out.append(f"- 对照口径：**{bm['industry']} / {bm['scale']}**（样本为全国国有企业）")
        out.append(f"- {bm['note']}\n")
        out.append("| 指标 | 实际值 | 所处档次 | 优秀 | 良好 | 中等 | 较低 | 较差 |")
        out.append("|---|---:|---|---:|---:|---:|---:|---:|")
        for row in bm["rows"]:
            gv = row["grade_values"]
            out.append(f"| {row['metric']} | {row['actual']:g} | **{row['grade']}** | " +
                       " | ".join(f"{gv.get(g, '—'):g}" if isinstance(gv.get(g),(int,float)) else "—" for g in GRADE_NAMES) + " |")
        out.append("")
    else:
        out.append(f"## 官方标准值对照\n- 未取得：{bm.get('reason', '未知')}\n")
    out.append("> " + r["disclaimer"])
    return "\n".join(out)

def example():
    return {
        "industry": "micro_processing",
        "period_months": 12,
        "figures": {
            "accounts_receivable": 240.00,
            "annual_revenue": 234.19,
            "accounts_payable": 4.66,
            "annual_cogs": 136.57,
            "short_term_loan": 126.60,
            "interest_bearing_debt": 126.60,
            "finance_expense": 0.12,
            "cash": 30.07,
            "inventory": 5.11,
            "fixed_net": 5.57,
            "fixed_cost": 172.67,
            "mgmt_expense": 105.16,
            "selling_expense": 0,
            "entertainment": 14.96,
            "tax_surcharge": 0.96,
            "notes_payable": 0,
            "current_liabilities": 147.12,
            "other_receivables": 0.22,
            "total_assets": 280.97,
            "advances_from_customers": 0,
            "single_large_receivable": 394.39,
            "income_tax_expense": 0,
            "net_profit": 6.43
        },
        "flags": {
            "l2_mixed_standards": True,
            "l2_zombie_account": True
        }
    }

def main():
    ap = argparse.ArgumentParser(description="小微企业报表真实性确定性评估")
    ap.add_argument("input", nargs="?", help="输入JSON文件路径")
    ap.add_argument("--format", choices=["json", "md"], default="json")
    ap.add_argument("--example", action="store_true", help="输出示例输入")
    args = ap.parse_args()

    if args.example:
        print(json.dumps(example(), ensure_ascii=False, indent=2))
        return

    if not args.input:
        ap.error("请提供输入JSON文件，或使用 --example")

    with open(args.input, encoding="utf-8") as fp:
        data = json.load(fp)

    result = assess(data)
    if args.format == "md":
        print(to_markdown(result))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
