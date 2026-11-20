"""Unit tests for the Sentinel Agent Kernel TCP Parser."""

from __future__ import annotations

import os
import unittest

from agent.proc_parser import get_tcp_metrics, parse_tcp_file


class TestProcParser(unittest.TestCase):
    def setUp(self) -> None:
        self.mock_file = os.path.join(os.path.dirname(__file__), "mock_proc_net_tcp.txt")

    def test_parse_mock_file(self) -> None:
        """Verify accurate parsing and counting of socket states from mock proc file."""
        counts = parse_tcp_file(self.mock_file)

        self.assertEqual(counts["listen"], 2)
        self.assertEqual(counts["established"], 2)
        self.assertEqual(counts["time_wait"], 1)
        self.assertEqual(counts["close_wait"], 1)
        self.assertEqual(counts["syn_sent"], 1)
        self.assertEqual(counts["syn_recv"], 1)
        self.assertEqual(counts["other"], 1)  # FIN_WAIT1 (04)
        self.assertEqual(counts["total"], 9)

    def test_missing_file_returns_zeros(self) -> None:
        """Verify non-existent path gracefully returns zeroed dictionary."""
        counts = parse_tcp_file("/non/existent/path/tcp")

        self.assertEqual(counts["total"], 0)
        self.assertEqual(counts["established"], 0)
        self.assertEqual(counts["close_wait"], 0)

    def test_get_tcp_metrics_aggregation(self) -> None:
        """Verify IPv4 and IPv6 aggregation function."""
        # Using mock file for IPv4 and empty/non-existent for IPv6
        aggregated = get_tcp_metrics(custom_tcp4_path=self.mock_file, custom_tcp6_path="/dev/null")

        self.assertEqual(aggregated["total"], 9)
        self.assertEqual(aggregated["established"], 2)
        self.assertEqual(aggregated["close_wait"], 1)


if __name__ == "__main__":
    unittest.main()
