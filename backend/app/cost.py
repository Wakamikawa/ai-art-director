from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlmodel import Session, select

from app.config import AppConfig
from app.models import CostLedger

# 参考定价（USD / 次），以官方当期价格为准
TIER_UNIT_PRICE_USD: dict[str, float] = {
    "agent_zero_api": 0.0,
    "mock": 0.0,
    "draft_1k": 0.039,
    "standard_2k": 0.134,
    "final_4k": 0.240,
}

VLM_CALL_ESTIMATE_USD: dict[str, float] = {
    "agent": 0.0,
    "mock": 0.0,
    "gemini": 0.008,
    "openai": 0.015,
}


def estimate_generation_cost(
    engine_mode: str,
    tier: str,
    num_variants: int = 1,
    include_review: bool = True,
    max_review_rounds: int = 1,
    review_provider: str = "agent",
) -> dict[str, Any]:
    if engine_mode in ("agent", "mock"):
        return {
            "unit_image_usd": 0.0,
            "generation_usd": 0.0,
            "review_usd": 0.0,
            "total_usd": 0.0,
            "note": "Agent/Mock 模式不消耗云端 API 费用",
        }
    unit_img = TIER_UNIT_PRICE_USD.get(tier, 0.134)
    gen_cost = round(unit_img * max(1, num_variants), 4)
    rev_unit = VLM_CALL_ESTIMATE_USD.get(review_provider, 0.008)
    rev_cost = (
        round(rev_unit * max(1, num_variants) * max(1, max_review_rounds), 4)
        if include_review
        else 0.0
    )
    return {
        "unit_image_usd": unit_img,
        "generation_usd": gen_cost,
        "review_usd": rev_cost,
        "total_usd": round(gen_cost + rev_cost, 4),
        "note": f"按 {tier} × {num_variants} 变体估算（实际费用以账单为准）",
    }


def get_monthly_spend(session: Session) -> float:
    now = datetime.now(timezone.utc)
    month_start = datetime(now.year, now.month, 1, tzinfo=timezone.utc)
    rows = session.exec(
        select(CostLedger).where(CostLedger.created_at >= month_start)
    ).all()
    return round(sum(r.cost_usd for r in rows), 4)


def check_budget_guard(
    session: Session,
    cfg: AppConfig,
    estimated_cost: float,
    force_confirm: bool = False,
) -> dict[str, Any]:
    monthly_spent = get_monthly_spend(session)
    projected_month = round(monthly_spent + estimated_cost, 4)
    exceeds_single = estimated_cost > cfg.single_job_limit_usd
    exceeds_month = projected_month > cfg.monthly_budget_usd
    blocked = (exceeds_single or exceeds_month) and not force_confirm
    reasons: list[str] = []
    if exceeds_single:
        reasons.append(
            f"预估单次费用 ${estimated_cost:.3f} 超过单次上限 ${cfg.single_job_limit_usd:.2f}"
        )
    if exceeds_month:
        reasons.append(
            f"本次执行后本月累计 ${projected_month:.3f} 将超过月度预算 ${cfg.monthly_budget_usd:.2f}"
        )
    return {
        "allowed": not blocked,
        "requires_confirm": exceeds_single or exceeds_month,
        "monthly_spent_usd": monthly_spent,
        "monthly_budget_usd": cfg.monthly_budget_usd,
        "single_job_limit_usd": cfg.single_job_limit_usd,
        "estimated_cost_usd": estimated_cost,
        "reasons": reasons,
    }


def record_cost(
    session: Session,
    job_id: int | None,
    provider: str,
    model: str,
    operation: str,
    cost_usd: float,
    input_tokens: int = 0,
    output_tokens: int = 0,
) -> CostLedger:
    entry = CostLedger(
        job_id=job_id,
        provider=provider,
        model=model,
        operation=operation,
        cost_usd=round(float(cost_usd), 5),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )
    session.add(entry)
    session.commit()
    session.refresh(entry)
    return entry
