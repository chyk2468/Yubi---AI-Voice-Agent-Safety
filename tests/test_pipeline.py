from src.generator import Config
from src.pipeline import run


def test_in_distribution_run_is_exact_and_reproducible():
    cfg = Config(calls=3000, seed=7, batch_customers=500)
    first = run(cfg)
    second = run(cfg)
    assert first["flags_sha256"] == second["flags_sha256"]
    assert first["ground_truth_violations"] > 0
    for rule, counts in first["per_rule"].items():
        assert counts["fp"] == 0, rule
        assert counts["fn"] == 0, rule
    delays = first["detection_delay_events"]
    assert delays["on_time"] == delays["matched"]


def test_heldout_paraphrases_show_the_gap_without_false_alarms():
    result = run(Config(calls=3000, seed=8, variant="heldout", batch_customers=500))
    assert sum(counts["fn"] for counts in result["per_rule"].values()) > 0
    assert all(counts["fp"] == 0 for counts in result["per_rule"].values())
