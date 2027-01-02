# OKX API compatibility notes

Checked against the official OKX API V5 changelog on 2027-01-02.

## Current repository boundary

This application uses public REST and public/business WebSocket market-data endpoints only. It does not authenticate, read private account/order/fill channels, or submit exchange orders. Therefore, account-level order categories and corporate-action records are not currently ingested into the PAPER ledger.

## WebSocket transport

Use the standard secure WebSocket URLs on port 443:

- Public: `wss://ws.okx.com/ws/v5/public`
- Business: `wss://ws.okx.com/ws/v5/business`

Do not configure port 8443. OKX states that public internet and Colo connections on 8443 will stop being accepted on 2027-01-11. The current `okx_ai/okx_ws.py` constants already omit that port.

## Instrument metadata cache

OKX changed the Instruments WebSocket channel on 2026-09-30: pushes may be incremental and contain only changed instruments. Any future Instruments-channel consumer must merge each update by `instId`; it must not replace the entire cache with each message unless the message is explicitly known to be a full snapshot.

The current adapter obtains instruments through the public REST endpoint and does not yet maintain an Instruments WebSocket cache.

## Corporate-action rebase records

OKX announced that from 2027-01-05, affected stock-backed positions can produce two order records with `category=rebase`: one closing the old position and one opening the adjusted position. Each has a distinct `ordId`; the orders channel can deliver them separately. These records represent completed adjustments, do not enter the order book, do not incur additional fees, and are not pushed on the WebSocket fills channel.

The current V4 intentionally has no private order/fill ingestion. If private account data is ever added in a separately approved scope, rebase handling must:

1. preserve `category=rebase` as a corporate-action event, not a strategy entry/exit;
2. deduplicate each record by `ordId`;
3. correlate the close/open adjustment pair without charging extra execution fees;
4. keep the feature disabled until its schema and replay/idempotency tests pass.

Do not synthesize rebase events from public market prices or treat them as ordinary PAPER fills.

## Official references

- https://www.okx.com/docs-v5/log_en/
- https://www.okx.com/docs-v5/en/
