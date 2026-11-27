"""Unit tests for the reusable A/B helpers, on small hand-built tables."""
import numpy as np
import pandas as pd
import pytest
from statsmodels.stats.proportion import proportions_ztest

from src.ab_test import (decide, deduplicate_users, mde_at_power, power_two_proportions,
                         remove_assignment_mismatches, sample_size_per_group, srm_check,
                         two_proportion_test, users_with_mismatches)

EXPECTED = {"control": "old_page", "treatment": "new_page"}


def small_log():
    return pd.DataFrame({
        "user_id": [1, 2, 3, 3, 4, 4],
        "timestamp": ["2017-01-02 10:00", "2017-01-02 11:00", "2017-01-03 09:00",
                      "2017-01-02 08:00", "2017-01-04 12:00", "2017-01-05 12:00"],
        "group": ["control", "treatment", "control", "control", "treatment", "treatment"],
        "landing_page": ["old_page", "new_page", "new_page", "old_page", "new_page", "new_page"],
        "converted": [0, 1, 1, 0, 0, 1],
    })


def test_mismatches_removed_and_counted():
    out, rep = remove_assignment_mismatches(small_log(), "group", "landing_page", EXPECTED)
    assert rep["mismatched_rows"] == 1 and len(out) == 5
    assert (out["landing_page"] == out["group"].map(EXPECTED)).all()


def test_users_with_mismatches():
    assert users_with_mismatches(small_log(), "group", "landing_page", "user_id", EXPECTED) == {3}


def test_dedup_keeps_first_exposure():
    out, rep = deduplicate_users(small_log(), "user_id", "timestamp")
    assert rep["duplicate_rows_removed"] == 2 and out["user_id"].is_unique
    assert out.loc[out.user_id == 3, "timestamp"].item() == "2017-01-02 08:00"


def test_z_test_matches_statsmodels():
    res = two_proportion_test(120, 1000, 150, 1000)
    z, p = proportions_ztest([150, 120], [1000, 1000])
    assert res["z"] == pytest.approx(z) and res["p_value"] == pytest.approx(p)
    assert res["abs_ci"][0] < 0.03 < res["abs_ci"][1]


def test_srm_flags_a_lopsided_split():
    assert srm_check({"control": 5000, "treatment": 5010})["p_value"] > 0.5
    assert srm_check({"control": 5000, "treatment": 5600})["p_value"] < 1e-6


def test_power_sample_size_and_mde_agree():
    n = sample_size_per_group(0.12, 0.01)
    assert power_two_proportions(0.12, 0.01, n, n) == pytest.approx(0.8, abs=0.01)
    assert mde_at_power(0.12, n, n) == pytest.approx(0.01, abs=2e-4)


@pytest.mark.parametrize("conv_c,conv_t,n,expected", [
    (1000, 1300, 10_000, "ship"),                 # +3 pts, low end clears 0.5 pts
    (1000, 800, 10_000, "keep old page"),         # significantly worse
    (12_000, 12_000, 100_000, "keep old page"),   # tight null: upper end below 0.5 pts
    (1000, 1000, 10_000, "keep testing"),         # null, but range still includes 0.5 pts
])
def test_decide(conv_c, conv_t, n, expected):
    test = two_proportion_test(conv_c, n, conv_t, n)
    assert decide(test, mde_abs=0.005).verdict == expected
