import unittest
from okx_ai.contract_valuation import value_derivative_position
from okx_ai.okx_public import Instrument

def make_instrument(kind="linear", value=0.01, value_ccy="BTC", settle="USDT"):
    return Instrument("BTC-USDT-SWAP" if kind == "linear" else "BTC-USD-SWAP",
        "SWAP", "live", 0.1, 1.0, 1.0, value, 1.0, value_ccy, kind, settle, 1800000000000)

class ContractValuationTests(unittest.TestCase):
    def test_linear_long_uses_contract_face_value(self):
        r=value_derivative_position(make_instrument(),"long",5,60000,61000,1800000000000,1800000000100)
        self.assertAlmostEqual(r["gross_unrealized_pnl"],50)
        self.assertAlmostEqual(r["underlying_exposure"],0.05)
        self.assertAlmostEqual(r["notional"],3050)
        self.assertEqual(r["pnl_currency"],"USDT")
    def test_linear_short_sign_is_reversed(self):
        r=value_derivative_position(make_instrument(),"short",5,60000,61000,1800000000000,1800000000100)
        self.assertAlmostEqual(r["gross_unrealized_pnl"],-50)
    def test_inverse_long_returns_settlement_coin_pnl(self):
        r=value_derivative_position(make_instrument("inverse",100,"USD","BTC"),"long",2,60000,61000,1800000000000,1800000000100)
        self.assertAlmostEqual(r["gross_unrealized_pnl"],200*(1/60000-1/61000))
        self.assertEqual(r["pnl_currency"],"BTC")
        self.assertEqual(r["notional_unit"],"USD")
    def test_stale_and_future_marks_are_rejected(self):
        with self.assertRaises(ValueError):
            value_derivative_position(make_instrument(),"long",1,100,101,1800000000000,1800000040000)
        with self.assertRaises(ValueError):
            value_derivative_position(make_instrument(),"long",1,100,101,1800000000200,1800000000100)
    def test_invalid_contract_step_is_rejected(self):
        with self.assertRaises(ValueError):
            value_derivative_position(make_instrument(),"long",1.5,100,101,1800000000000,1800000000100)
    def test_missing_contract_metadata_fails_closed(self):
        row=make_instrument()
        from dataclasses import replace
        with self.assertRaises(ValueError):
            value_derivative_position(replace(row,contract_type=None),"long",1,100,101,1800000000000,1800000000100)

if __name__ == "__main__":
    unittest.main()
