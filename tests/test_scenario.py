from labs.health import Health
from labs.scenario import Progress, done

UP = [Health("tenant-a", True)]
DOWN = [Health("tenant-a", False, "webserver fora (HTTP 503)")]


def test_scenario_does_not_end_at_the_start():
    assert not done(Progress(protected=False), UP, 2)
    assert not done(Progress(protected=True), UP, 2)
    assert not done(Progress(protected=False, base_removed=2, slowdown_finished=True), [], 2)


def test_without_protection_it_ends_after_both_removals_the_slowdown_and_the_recovery():
    progress = Progress(protected=False, burst_created=True, burst_present=True, base_removed=2)
    assert not done(progress, UP, 2)
    progress.slowdown_finished = True
    assert not done(progress, DOWN, 2)
    assert done(progress, UP, 2)


def test_with_protection_it_ends_when_the_burst_node_is_gone():
    progress = Progress(protected=True, burst_created=True, burst_present=True)
    assert not done(progress, UP, 2)
    progress.burst_present = False
    assert done(progress, UP, 2)
