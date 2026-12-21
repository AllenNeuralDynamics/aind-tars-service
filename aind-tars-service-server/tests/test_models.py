"""Tests methods in models module"""

import unittest

from aind_tars_service_server.models import (
    HealthCheck,
    Titers,
)


class TestHealthCheck(unittest.TestCase):
    """Tests for HealthCheck class"""

    def test_constructor(self):
        """Basic test for class constructor"""

        health_check = HealthCheck()
        self.assertEqual("OK", health_check.status)


class TestTiters(unittest.TestCase):
    """Tests for Titers class"""

    def test_result_accepts_int_and_float(self):
        """Titer results can be whole or fractional numbers."""
        self.assertEqual(41300000000000, Titers(result=41300000000000).result)
        self.assertEqual(
            37830661181640.6, Titers(result=37830661181640.6).result
        )


if __name__ == "__main__":
    unittest.main()
