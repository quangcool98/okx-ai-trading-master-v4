import unittest

from okx_ai.risk import RiskInputError, RiskLimits, RiskMetrics, assess_paper_risk


class PaperRiskTests(unittest.TestCase):
    def metrics(self, **changes):
        values = dict(equity=1000.0, peak_equity=1020.0,
                      realized_day_pnl=-2.0, open_positions=0,
                      proposed_risk_amount=2.0)
        values.update(changes)
        return RiskMetrics(**values)

    def test_approves_only_when_all_baselines_and_limits_pass(self):
        result = assess_paper_risk(self.metrics())
        self.assertEqual(result["decision"], "approved")
        self.assertTrue(result["entry_approval"])
        self.assertEqual(result["execution"], "disabled")

    def test_missing_daily_pnl_fails_closed(self):
        result = assess_paper_risk(self.metrics(realized_day_pnl=None))
        self.assertEqual(result["decision"], "blocked")
        self.assertEqual(result["reason"], "required_baseline_unavailable")

    def test_missing_high_water_mark_fails_closed(self):
        result = assess_paper_risk(self.metrics(peak_equity=None))
        self.assertFalse(result["entry_approval"])

    def test_daily_loss_limit_blocks(self):
        result = assess_paper_risk(self.metrics(realized_day_pnl=-10.0))
        self.assertEqual(result["reason"], "risk_limit_exceeded")

    def test_drawdown_limit_blocks(self):
        result = assess_paper_risk(self.metrics(equity=940.0, peak_equity=1000.0))
        self.assertFalse(result["entry_approval"])

    def test_per_trade_risk_and_position_limit_block(self):
        self.assertFalse(assess_paper_risk(self.metrics(proposed_risk_amount=2.51))["entry_approval"])
        self.assertFalse(assess_paper_risk(self.metrics(open_positions=1))["entry_approval"])

    def test_invalid_limits_and_bool_inputs_rejected(self):
        with self.assertRaises(RiskInputError):
            RiskLimits(risk_per_trade_fraction=True)
        with self.assertRaises(RiskInputError):
            assess_paper_risk(self.metrics(open_positions=True))

    def test_peak_cannot_be_below_equity(self):
        with self.assertRaises(RiskInputError):
            assess_paper_risk(self.metrics(equity=1001.0, peak_equity=1000.0))


if __name__ == "__main__":
    unittest.main()
