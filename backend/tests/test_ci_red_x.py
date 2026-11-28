"""Throwaway test for #30: proves a failing test turns the backend check red. Never merge."""


def test_ci_shows_a_red_x():
    assert False, "Deliberate failure to prove CI catches broken tests (#30). Close this PR."
