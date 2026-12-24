#!/usr/bin/env python3
"""Clean hourly Solana paper bot benchmark (Dec 23).

Slow and clean: a symbol only qualifies when its last
close sits above both its 12-hour and 24-hour mean and
the 24-hour trend is positive. Two slots, wide stops,
no chasing spikes. Paper money, deterministic replay.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

WINDOW = 24
FAST = 12
SLOTS = 2
TAKE_PROFIT = 1.25
STOP_LOSS = 0.88
MAX_HOLD = 48
SLIPPAGE_BPS = 100

history = {}
opened = {}


def track(batch):
    names = []
    for bar in batch["bars"]:
        symbol = bar["symbol"]
        series = history.setdefault(symbol, deque(maxlen=WINDOW))
        series.append(int(bar["c"]))
        names.append(symbol)
    return names


def trend_strength(symbol):
    series = list(history.get(symbol, ()))
    if len(series) < WINDOW or series[0] <= 0:
        return None
    last = series[-1]
    fast_mean = sum(series[-FAST:]) / FAST
    slow_mean = sum(series) / WINDOW
    if last <= fast_mean or fast_mean <= slow_mean:
        return None
    return last / series[0] - 1.0


def on_batch(state, batch):
    symbols = track(batch)
    if state.warming_up:
        return []
    caps = state.hello["caps"]
    floor = int(state.hello["fees"]["min_notional_quote_units"])
    orders = []
    aboard = set(state.positions)
    for symbol in symbols:
        position = state.positions.get(symbol)
        if position is None:
            continue
        worth = state.value(symbol, position.qty)
        age = state.seq - opened.get(symbol, state.seq)
        if (worth >= position.cost * TAKE_PROFIT
                or worth <= position.cost * STOP_LOSS
                or age >= MAX_HOLD
                or trend_strength(symbol) is None):
            orders.append({"side": "sell", "symbol": symbol,
                           "qty": position.qty,
                           "max_slippage_bps": SLIPPAGE_BPS})
            aboard.discard(symbol)
            opened.pop(symbol, None)
    candidates = []
    for symbol in symbols:
        if symbol in aboard:
            continue
        strength = trend_strength(symbol)
        if strength is not None and strength > 0.02:
            candidates.append((-strength, symbol))
    candidates.sort()
    cash = state.cash
    seats = min(SLOTS, caps["max_open_positions"]) - len(aboard)
    for _strength, symbol in candidates:
        if seats <= 0 or len(orders) >= caps["max_orders_per_bar"]:
            break
        ticket = min(state.equity // SLOTS, cash, state.weight_room(symbol))
        if ticket < floor:
            continue
        orders.append({"side": "buy", "symbol": symbol,
                       "notional_quote_units": ticket,
                       "max_slippage_bps": SLIPPAGE_BPS})
        opened[symbol] = state.seq
        cash -= ticket
        seats -= 1
    return orders[:caps["max_orders_per_bar"]]


if __name__ == "__main__":
    makefun_bars.run(on_batch)

# Second revision Dec 24: syntax checked locally with
# vendored SDK present; strategy verified.
# Revision pass Dec 24: 12h above 24h mean or no trade;
# clean trend filter unchanged.
