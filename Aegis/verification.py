"""Begrenzte, unabhängige Referenzrechnung für tägliche Long/Cash-Ausführung."""

import numpy as np
import pandas as pd


def sma_signals(data, period):
    index = next(iter(data.values())).index
    output = pd.DataFrame(0.0, index=index, columns=list(data))
    for symbol, frame in data.items():
        close = frame["Close"].to_numpy()
        for day in range(period - 1, len(close)):
            average = sum(close[day - period + 1:day + 1]) / period
            if close[day] > average and not np.isclose(close[day], average, atol=1e-12, rtol=1e-14):
                output.iloc[day, output.columns.get_loc(symbol)] = 1 / len(data)
    return output


def reference(data, weights, costs):
    """Schlussentscheidung, nächstes Open, Gebühren in Kontowährung und Tagesabrechnung."""
    array = weights.ffill().fillna(0).to_numpy()
    if (array < 0).any() or (array.sum(axis=1) > 1 + 1e-12).any():
        raise ValueError("Referenz unterstützt ausschließlich Long/Cash ohne Zielhebel")
    open_ = np.column_stack([data[s].loc[weights.index, "Open"] for s in weights.columns])
    close = np.column_stack([data[s].loc[weights.index, "Close"] for s in weights.columns])
    current = np.zeros(array.shape[1])
    previous_target = np.zeros_like(current)
    result = []
    cash, prior_equity, prior_nominal = costs.konto, costs.konto, 0.0
    rate = costs.gebuehr_prozent + costs.spread / 2 + costs.slippage
    for i, day in enumerate(weights.index):
        target = array[i - 1] if i else np.zeros_like(current)
        days = (day - weights.index[i - 1]).days if i else 0
        swap = prior_nominal * costs.swap_pa * days / 365
        if len(current) == 1:
            overnight = open_[i, 0] / close[i - 1, 0] - 1 if i else 0.0
            intraday = close[i, 0] / open_[i, 0] - 1
            gross = (1 + previous_target[0] * overnight) * (1 + target[0] * intraday) - 1
            turnover = abs(target[0] - previous_target[0])
            orders = int(turnover > 1e-9)
            charge = turnover * rate + orders * costs.gebuehr_fix / costs.konto + swap
            result.append((gross - charge, gross, charge, orders))
            prior_nominal = target[0]
        else:
            orders, fee = 0, 0.0
            if not np.array_equal(target, previous_target):
                market_value = current * open_[i]
                equity_open = cash + market_value.sum()
                trade = target * equity_open - market_value
                orders = int(np.count_nonzero(np.abs(trade) > equity_open * 1e-9))
                fee = np.abs(trade).sum() * rate + orders * costs.gebuehr_fix
                buy = trade > 0
                unfunded = max(0.0, trade.sum() + fee - cash)
                if buy.any() and unfunded:
                    trade[buy] *= 1 - min(1.0, unfunded / ((1 + rate) * trade[buy].sum()))
                    fee = np.abs(trade).sum() * rate + orders * costs.gebuehr_fix
                cash -= trade.sum() + fee
                current += trade / open_[i]
            financing = max(0.0, -cash) * costs.finanzierung_pa / 252
            cash -= financing + swap
            prior_nominal = float(current @ close[i])
            equity = cash + prior_nominal
            charge = (fee + financing + swap) / prior_equity
            net = equity / prior_equity - 1
            result.append((net, net + charge, charge, orders))
            prior_equity = equity
        previous_target = target
    return pd.DataFrame(result, index=weights.index, columns=["net", "gross", "cost", "orders"])


def compare_execution(data, weights, cost, simulated):
    ref = reference(data, weights, cost)
    frame = pd.DataFrame({"net": simulated.renditen, "gross": simulated.brutto, "cost": simulated.kosten,
                          "orders": simulated.orders_je_tag})
    difference = (ref - frame).abs().max().to_dict()
    difference["equity"] = float(((1 + ref["net"]).cumprod() - (1 + frame["net"]).cumprod()).abs().max())
    return {name: float(value) for name, value in difference.items()}
