import unittest

from okx_ai.agents import MarketSnapshot, analyze_market


class AgentTests(unittest.TestCase):
    def test_missing_data_never_becomes_trade_signal(self):
        result = analyze_market(MarketSnapshot(instrument="BTC-USDT-SWAP"))
        self.assertEqual(result["decision"], "research_only")
        self.assertIsNone(result["consensus_score"])
        self.assertEqual(result["execution"], "disabled")

    def test_valid_market_produces_research_bias_only(self):
        s = MarketSnapshot(instrument="BTC-USDT-SWAP", last=100, bid=99.9, ask=100.1,
                           volume_24h_quote=1_000_000, returns=(0.01, 0.02),
                           source="okx_public_rest", observed_at_ms=1_800_000_000_000)
        result = analyze_market(s)
        self.assertEqual(result["decision"], "positive_bias")
        self.assertEqual(result["mode"], "analysis_only")
        self.assertEqual(result["execution"], "disabled")
        self.assertEqual(result["onchain"], "not_connected")

    def test_crossed_quote_blocks_consensus(self):
        s = MarketSnapshot(instrument="ETH-USDT-SWAP", last=100, bid=101, ask=99,
                           returns=(0.01, 0.02), source="okx_public_rest", observed_at_ms=1)
        self.assertEqual(analyze_market(s)["decision"], "research_only")

    def test_non_finite_input_rejected(self):
        with self.assertRaises(ValueError):
            MarketSnapshot.from_mapping({"instrument": "BTC", "last": "nan"})

    def test_momentum_requires_two_observations(self):
        s = MarketSnapshot(instrument="BTC", bid=99, ask=101, source="okx", observed_at_ms=1, returns=(0.01,))
        self.assertEqual(analyze_market(s)["decision"], "research_only")


if __name__ == "__main__":
    unittest.main()
