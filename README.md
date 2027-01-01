# OKX AI Trading Master V4.2

Safety-first PAPER-only OKX USDT perpetual trading engine. Live trading is disabled. Initial paper equity: 100 USDT. Adaptive leverage is rule-based and capped at 10x. Explicit arming is required; restarts start disarmed.

## Checks

`python -m unittest discover -s tests -p 'test_*.py' -v`

## Limitations

Not approved for live trading. Contract lot-size rounding, order-book depth, partial fills, liquidation, exchange-side protection orders, funding accrual during holding and exchange reconciliation are not fully modeled. Validate public OKX market data and complete backtesting/out-of-sample tests before considering a separate live release. Never commit API secrets.