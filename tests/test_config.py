from delivery_copilot.config import Settings


def test_defaults():
    s = Settings()
    assert s.max_revision_loops == 2
    assert s.gen_model == "gpt-4o-mini"