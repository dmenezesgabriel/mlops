def test_ruleset_blocks_failing_ci() -> None:
    raise AssertionError("temporary ruleset proof: this must block the merge")
