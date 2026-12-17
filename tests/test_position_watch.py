import json

from app.alerts import position_watch as pw
from app.integrations.delta_orders import OpenPosition


def order(sym, kind, price, oid=1):
    return {"id": oid, "product_id": 84, "product_symbol": sym, "reduce_only": True, "stop_order_type": kind,
            "stop_price": str(price), "state": "pending"}


class Fake:
    def __init__(self, positions=None, orders=None, mark=45_000.0):
        self.positions, self.orders, self.mark = positions or [], orders or [], mark

    def open_positions(self):
        return self.positions

    def open_orders(self):
        return self.orders

    def mark_price(self, symbol):
        return self.mark


LONG = lambda size=1: OpenPosition(84, "BTCUSD", size, 45_000.0, 40_000.0)
STOP = lambda p=44_000, i=1: order("BTCUSD", "stop_loss_order", p, i)
TP = lambda p=46_000, i=2: order("BTCUSD", "take_profit_order", p, i)


def watch(tmp_path, fake, sent, now):
    return pw.run(fake, send=sent.append, path=tmp_path / "w.json", now=now)


def test_first_run_only_remembers(tmp_path):
    sent = []
    assert watch(tmp_path, Fake([LONG()], [STOP(), TP()]), sent, 0) == [] and sent == []


def test_opening_says_stop_and_profit_line(tmp_path):
    sent = []
    watch(tmp_path, Fake(), sent, 0)
    watch(tmp_path, Fake([LONG()], [STOP(), TP()]), sent, 60)
    assert len(sent) == 1
    m = sent[0]
    assert "opened a LONG position of 1 lot at 45,000.0" in m and "Stop-loss: 44,000.0" in m and "Profit line: 46,000.0" in m


def test_open_without_stop_says_nothing_protects_it(tmp_path):
    sent = []
    watch(tmp_path, Fake(), sent, 0)
    watch(tmp_path, Fake([LONG()]), sent, 60)
    assert "none set, nothing protects this position" in sent[0]


def test_closed_by_stop_loss(tmp_path):
    sent = []
    watch(tmp_path, Fake([LONG()], [STOP(), TP()], mark=44_010.0), sent, 0)
    watch(tmp_path, Fake([LONG()], [STOP(), TP()], mark=44_010.0), sent, 60)
    watch(tmp_path, Fake(), sent, 120)
    assert len(sent) == 1 and "is closed" in sent[0] and "stop-loss at 44,000.0 was hit" in sent[0]
    assert "-$0.99" in sent[0]


def test_closed_at_profit_line(tmp_path):
    sent = []
    watch(tmp_path, Fake([LONG()], [STOP(), TP()], mark=46_000.0), sent, 0)
    watch(tmp_path, Fake(), sent, 60)
    assert "profit line at 46,000.0 was reached" in sent[0] and "+$1.00" in sent[0]


def test_closed_by_hand_in_the_middle(tmp_path):
    sent = []
    watch(tmp_path, Fake([LONG()], [STOP(), TP()], mark=45_100.0), sent, 0)
    watch(tmp_path, Fake(), sent, 60)
    assert "probably sold or closed by hand" in sent[0]


def test_trailing_stop_moves_are_not_spammed(tmp_path):
    sent = []
    watch(tmp_path, Fake([LONG()], [STOP(44_000), TP()]), sent, 0)
    watch(tmp_path, Fake([LONG()], [STOP(44_100), TP()]), sent, 60)
    watch(tmp_path, Fake([LONG()], [STOP(44_600), TP()]), sent, 120)
    assert sent == []
    watch(tmp_path, Fake([LONG()], [STOP(44_600), TP()]), sent, 700)
    assert len(sent) == 1 and "stop-loss moved to 44,600.0" in sent[0]


def test_losing_the_stop_is_a_warning_and_a_new_profit_line_is_told(tmp_path):
    sent = []
    watch(tmp_path, Fake([LONG()], [STOP()]), sent, 0)
    watch(tmp_path, Fake([LONG()], [TP(47_000)]), sent, 60)
    assert len(sent) == 2 and "your stop-loss is gone" in sent[0] and "profit line is set at 47,000.0" in sent[1]


def test_lot_change_and_no_repeat_messages(tmp_path):
    sent = []
    watch(tmp_path, Fake([LONG(1)], [STOP()]), sent, 0)
    watch(tmp_path, Fake([LONG(2)], [STOP()]), sent, 60)
    assert "changed from 1 lot to 2 lots" in sent[0]
    watch(tmp_path, Fake([LONG(2)], [STOP()]), sent, 120)
    assert len(sent) == 1


def test_short_position_and_options_are_handled(tmp_path):
    sent = []
    short = OpenPosition(84, "BTCUSD", -2, 45_000.0, 50_000.0)
    opt = OpenPosition(99, "C-BTC-50000-171226", 1, 100.0, None)
    watch(tmp_path, Fake(), sent, 0)
    watch(tmp_path, Fake([short, opt], [order("BTCUSD", "stop_loss_order", 46_000)]), sent, 60)
    assert len(sent) == 1 and "SHORT position of 2 lots" in sent[0] and "C-BTC" not in sent[0]
    assert "Stop-loss: 46,000.0 (2.2% above the price)" in sent[0]


def test_state_file_is_valid_json(tmp_path):
    watch(tmp_path, Fake([LONG()], [STOP()]), [], 0)
    assert json.loads((tmp_path / "w.json").read_text())["BTCUSD"]["stop"] == 44_000.0


def test_loop_tick_does_nothing_in_tests(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "x")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    assert pw.enabled() is False
