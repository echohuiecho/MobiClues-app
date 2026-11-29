from app.core.tiers import tier_for, weighted_aggregate
from hypothesis import given
from hypothesis import strategies as st

ORDER = {"N": 0, "R": 1, "SR": 2, "SSR": 3, "UR": 4}


def test_known_boundaries() -> None:
    assert tier_for(0.0) == "N"
    assert tier_for(2.9) == "N"
    assert tier_for(3.0) == "R"
    assert tier_for(4.9) == "R"
    assert tier_for(5.0) == "SR"
    assert tier_for(6.9) == "SR"
    assert tier_for(7.0) == "SSR"
    assert tier_for(8.4) == "SSR"
    assert tier_for(8.5) == "UR"
    assert tier_for(10.0) == "UR"
    assert weighted_aggregate(7.0, 6.5, 4.0) == 6.1


@given(
    st.floats(min_value=0, max_value=10, allow_nan=False, allow_infinity=False),
    st.floats(min_value=0, max_value=10, allow_nan=False, allow_infinity=False),
)
def test_mapping_is_monotonic_and_covers_the_scale(low: float, high: float) -> None:
    left, right = sorted((round(low, 1), round(high, 1)))
    assert ORDER[tier_for(left)] <= ORDER[tier_for(right)]
    assert tier_for(left) in ORDER
