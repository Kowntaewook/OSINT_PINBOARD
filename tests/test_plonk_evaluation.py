from scripts.evaluate_plonk import rank_samples


def test_density_ranked_candidates_prefer_supported_cluster_and_keep_distant_mode():
    # A single early outlier must not become top-1 simply because PLONK sampled it first.
    samples = [[-10, -10], [50.000, 20.000], [50.010, 20.010],
               [50.005, 20.005], [40.000, 10.000], [40.010, 10.010]]
    ranked = rank_samples(samples)
    assert ranked[0]["sample_support"] == 3
    assert ranked[0]["sample_index"] == 3
    assert ranked[1]["sample_support"] == 2
    assert len(ranked) == 3
