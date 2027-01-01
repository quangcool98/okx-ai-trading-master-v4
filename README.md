# OKX AI Trading Master V4.2

Safety-first PAPER-only OKX USDT perpetual trading engine. Live trading is disabled. Initial paper equity: 100 USDT. Adaptive leverage is rule-based and capped at 10x. Explicit arming is required; restarts start disarmed.

## Checks

`python -m unittest discover -s tests -p 'test_*.py' -v`

## Limitations

Not approved for live trading. Contract lot-size rounding, order-book depth, partial fills, liquidation, exchange-side protection orders, funding accrual during holding and exchange reconciliation are not fully modeled. Validate public OKX market data and complete backtesting/out-of-sample tests before considering a separate live release. Never commit API secrets.

## Research-agent foundation

The `okx_ai.agents` module provides deterministic, independent data-quality, spread/liquidity, and momentum reports. It consumes caller-supplied observations only; it does not fetch data, infer wallet activity, or place orders. Missing or invalid evidence blocks directional consensus. The current module is analysis-only and explicitly reports `onchain: not_connected` and `execution: disabled`.

Run the focused tests with:

```bash
python -m unittest discover -s tests -p 'test_*.py' -v
```

The repository currently contains this research foundation and documentation only; a production API service, live dashboard, streaming adapter, persistence layer, backtest engine, and real on-chain provider are still outstanding.
