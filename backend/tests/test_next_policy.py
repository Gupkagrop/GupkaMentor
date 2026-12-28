"""Проверка резервирования, групп и временного переключения моделей."""

import pytest

from app.core.concurrency import RuntimeLocks
from app.services.quotas import PlatformPolicy, PolicyStatus


def test_rates_and_reserve():
    config = PlatformPolicy(
        input_rate=10,
        output_rate=20,
        budget=3,
        reserve_input=10000,
        reserve_output=5000,
        rates=[dict(model="pro", input_rate=100, output_rate=200)],
    )
    assert config.estimate("pro", 1000, 1000) == pytest.approx(0.3)
    assert config.estimate("other", 1000, 1000) == pytest.approx(0.03)
    assert config.reserve() == pytest.approx(2)
    assert not PolicyStatus(config=config, spent=0, incomplete=0, reserved=2).can_start()
    assert PolicyStatus(config=config, spent=1, incomplete=0, reserved=0).can_start()


def test_duplicate_member():
    group = dict(name="Группа", limit=10, users=["alice"])
    with pytest.raises(ValueError):
        PlatformPolicy(groups=[group, dict(group, name="Другая")])


def test_recovery():
    locks = RuntimeLocks()
    for _ in range(3):
        locks.provider_failure("cloudru", 100)
    assert locks.provider_paused("cloudru", 150)
    assert not locks.provider_paused("cloudru", 161)
    locks.provider_success("cloudru")
    assert not locks.provider_paused("cloudru", 162)
