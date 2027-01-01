import unittest
from cost_calculator import calculate


class Cost(unittest.TestCase):
    def test_example(self):
        result = calculate(8, 6, 1000, 800, 200, 0, 0)
        self.assertEqual(result["Recurring annual savings"], 12000)
        self.assertEqual(result["Year-one ROI (%)"], 100)
        self.assertEqual(result["Break-even cache budget / month"], 1800)

    def test_loss(self):
        self.assertIsNone(calculate(2, 2, 500, 200, 0, 0, 0)["Payback (months)"])

    def test_setup(self):
        result = calculate(2, 1, 500, 200, 0, 0, 600)
        self.assertEqual(result["Payback (months)"], 2)
        self.assertEqual(result["Year-one savings after setup"], 3000)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            calculate(2, 1, 500, float("nan"), 0, 0, 0)
