import json, unittest
from okx_ai.okx_public import BASE_URL, OKXPublicREST, OKXPublicError

class Response:
    def __init__(self, payload): self.payload = payload
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self): return json.dumps(self.payload).encode()

class PublicAdapterTests(unittest.TestCase):
    def test_default_rest_domain_is_okx_recommended_openapi_host(self):
        self.assertEqual(BASE_URL, "https://openapi.okx.com")

    def test_ticker_normalization_and_source(self):
        p={"code":"0","data":[{"instId":"BTC-USDT-SWAP","last":"100","bidPx":"99","askPx":"101","volCcy24h":"9000","ts":"1800000000000"}]}
        ticker=OKXPublicREST(opener=lambda *a,**k:Response(p)).get_tickers()[0]
        self.assertEqual(ticker.instrument_id,"BTC-USDT-SWAP"); self.assertAlmostEqual(ticker.spread_fraction,.02)
        self.assertEqual(ticker.source,"okx_public_rest")

    def test_crossed_ticker_is_skipped(self):
        p={"code":"0","data":[{"instId":"BTC-USDT-SWAP","last":"100","bidPx":"102","askPx":"101","volCcy24h":"9","ts":"1"}]}
        self.assertEqual(OKXPublicREST(opener=lambda *a,**k:Response(p)).get_tickers(),[])

    def test_api_error_is_not_silently_accepted(self):
        a=OKXPublicREST(opener=lambda *a,**k:Response({"code":"500","msg":"bad","data":[]}))
        with self.assertRaises(OKXPublicError): a.get_tickers()

    def test_orderbook_rejects_crossed_levels(self):
        p={"code":"0","data":[{"ts":"10","bids":[["101","2"]],"asks":[["100","3"]]}]}
        with self.assertRaises(OKXPublicError): OKXPublicREST(opener=lambda *a,**k:Response(p)).get_order_book("BTC-USDT-SWAP")

    def test_orderbook_normalizes_levels(self):
        p={"code":"0","data":[{"ts":"10","bids":[["99","2"]],"asks":[["101","3"]]}]}
        book=OKXPublicREST(opener=lambda *a,**k:Response(p)).get_order_book("BTC-USDT-SWAP")
        self.assertEqual(book.bids,((99.0,2.0),)); self.assertEqual(book.source,"okx_public_rest")

    def test_candle_uses_quote_volume_field_and_confirmation(self):
        p={"code":"0","data":[["1800000000000","100","110","95","105","12","1200","1260","1"]]}
        candle=OKXPublicREST(opener=lambda *a,**k:Response(p)).get_candles("BTC-USDT-SWAP")[0]
        self.assertEqual(candle.timestamp_ms,1800000000000)
        self.assertEqual((candle.open,candle.high,candle.low,candle.close),(100.0,110.0,95.0,105.0))
        self.assertEqual(candle.volume,12.0)
        self.assertEqual(candle.quote_volume,1260.0)
        self.assertTrue(candle.confirmed)
        self.assertEqual(candle.source,"okx_public_rest")

    def test_unconfirmed_candle_is_preserved_as_unconfirmed(self):
        p={"code":"0","data":[["1800000000000","100","110","95","105","12","1200","1260","0"]]}
        candle=OKXPublicREST(opener=lambda *a,**k:Response(p)).get_candles("BTC-USDT-SWAP")[0]
        self.assertFalse(candle.confirmed)

    def test_limit_validation(self):
        a=OKXPublicREST(opener=lambda *a,**k:Response({"code":"0","data":[]}))
        with self.assertRaises(ValueError): a.get_order_book("BTC",0)
        with self.assertRaises(ValueError): a.get_recent_trades("BTC",501)


    def test_instrument_metadata_normalizes_contract_and_precision_fields(self):
        p={"code":"0","data":[{"instId":"BTC-USDT-SWAP","instType":"SWAP","state":"live","tickSz":"0.1","lotSz":"1","minSz":"1","ctVal":"0.01","ctMult":"1","ctValCcy":"BTC","ctType":"linear","settleCcy":"USDT"}]}
        a=OKXPublicREST(opener=lambda *a,**k:Response(p),clock_ms=lambda:1800000000123)
        row=a.get_instruments("SWAP")[0]
        self.assertEqual(row.instrument_id,"BTC-USDT-SWAP")
        self.assertEqual(row.tick_size,0.1)
        self.assertEqual(row.lot_size,1.0)
        self.assertEqual(row.contract_value,0.01)
        self.assertEqual(row.contract_multiplier,1.0)
        self.assertEqual(row.contract_value_currency,"BTC")
        self.assertEqual(row.contract_type,"linear")
        self.assertEqual(row.settlement_currency,"USDT")
        self.assertEqual(row.fetched_at_ms,1800000000123)
        self.assertEqual(row.source,"okx_public_rest")

    def test_mark_price_normalization_preserves_exchange_timestamp(self):
        p={"code":"0","data":[{"instId":"BTC-USDT-SWAP","markPx":"61000","ts":"1800000000123"}]}
        row=OKXPublicREST(opener=lambda *a,**k:Response(p)).get_mark_price("SWAP","BTC-USDT-SWAP")
        self.assertEqual(row.mark_price,61000.0)
        self.assertEqual(row.timestamp_ms,1800000000123)
        self.assertEqual(row.source,"okx_public_rest")

    def test_mark_price_rejects_unsupported_instrument_type(self):
        with self.assertRaises(ValueError):
            OKXPublicREST(opener=lambda *a,**k:Response({"code":"0","data":[]})).get_mark_price("SPOT","BTC-USDT")

    def test_instrument_type_validation(self):
        a=OKXPublicREST(opener=lambda *a,**k:Response({"code":"0","data":[]}))
        with self.assertRaises(ValueError): a.get_instruments("INVALID")

if __name__=="__main__": unittest.main()
