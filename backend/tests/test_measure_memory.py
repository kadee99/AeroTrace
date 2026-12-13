from types import SimpleNamespace

import pytest

from scripts.measure_memory import LIMIT_BYTES, sample_tree, summarize


class Gone(Exception):
    pass


class Process:
    def __init__(self, pid, rss, children=(), running=True, vanished=False):
        self.pid = pid
        self.rss = rss
        self.descendants = children
        self.running = running
        self.vanished = vanished

    def is_running(self):
        return self.running

    def children(self, recursive):
        assert recursive is True
        return self.descendants

    def memory_info(self):
        if self.vanished:
            raise Gone()
        return SimpleNamespace(rss=self.rss)


def test_process_tree_counts_children_once():
    child = Process(2, 200)
    root = Process(1, 100, [child, child, Process(3, 300)])
    assert sample_tree(root, SimpleNamespace(NoSuchProcess=Gone)) == {
        "rss_bytes": 600, "process_count": 3
    }


def test_process_exit_is_not_a_valid_measurement():
    for root in (Process(1, 0, running=False),
                 Process(1, 10, [Process(2, 0, vanished=True)])):
        with pytest.raises(RuntimeError):
            sample_tree(root, SimpleNamespace(NoSuchProcess=Gone))


def test_memory_threshold_and_percentile():
    samples = [{"rss_bytes": size, "process_count": count}
               for size, count in [(10, 1), (20, 2), (LIMIT_BYTES, 3)]]
    report = summarize(samples)
    assert report["observed_samples_within_limit"]
    assert report["p95_rss_bytes"] == LIMIT_BYTES
    assert report["maximum_process_count"] == 3
    samples[-1]["rss_bytes"] += 1
    assert not summarize(samples)["observed_samples_within_limit"]


def test_empty_or_invalid_samples_rejected():
    with pytest.raises(ValueError):
        summarize([])
    with pytest.raises(ValueError):
        summarize([{"rss_bytes": -1, "process_count": 1}])
