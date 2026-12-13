import json
from decimal import Decimal

import pytest

from app.data.exness_readonly_runtime import load_verified_specification


SPEC = {
    "trade_contract_size": "100",
    "digits": 3,
    "point": "0.001",
    "trade_tick_size": "0.001",
    "trade_tick_value": "0.1",
    "volume_min": "0.01",
    "volume_max": "200",
    "volume_step": "0.01",
    "currency_base": "XAU",
    "currency_profit": "USD",
    "currency_margin": "XAU",
    "trade_calc_mode": ทอง,
    "trade_mode": 4,
}


def test_load_verified_specification_accepts_complete_exact_contract(tmp_path):
    path = tmp_path / "verified.json"
    path.write_text(json.dumps(SPEC), encoding="utf-8")
    result = load_verified_specification(path)
    assert result.trade_contract_size == Decimal("100")
    assert result.currency_profit == "USD"
    assert result.trade_mode == 4


@pytest.mark.parametrize("mutate", [
    lambda value: value.pop("trade_tick_value"),
    lambda value: value.update({"unexpected": "field"}),
    lambda value: value.update({"digits": True}),
])
def test_load_verified_specification_rejects_missing_extra_or_invalid_fields(tmp_path, mutate):
    value = dict(SPEC)
    mutate(value)
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises((ValueError, RuntimeError)):
        load_verified_specification(path)
