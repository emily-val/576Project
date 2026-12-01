from experiments.run_experiments import create_tasks, run_one_experiment


def test_mission_has_20_cells_with_5_sensitive():
    tasks = create_tasks()
    assert len(tasks) == 20
    assert sum(task.sensitive for task in tasks) == 5


def test_one_mixed_run_uses_real_tpm_tiers():
    rows = {row["policy"]: row for row in run_one_experiment(num_drifted=1, num_tampered=2, seed=0)}

    assert set(rows) == {"baseline", "strict", "gated"}

    # Tiers came from the TPM quotes: tampered drones untrusted, drifted degraded.
    assert rows["gated"]["tampered_untrusted"] == 2
    assert rows["gated"]["drifted_degraded"] == 1

    # Baseline: tampered drones underbid, win tasks and abandon them.
    assert rows["baseline"]["abandoned"] > 0
    assert rows["baseline"]["coverage"] < 1.0

    # Gated and strict: nothing abandoned, no sensitive task outside a trusted drone.
    for policy in ("gated", "strict"):
        assert rows[policy]["abandoned"] == 0
        assert rows[policy]["sensitive_exposure"] == 0
        assert rows[policy]["coverage"] == 1.0
