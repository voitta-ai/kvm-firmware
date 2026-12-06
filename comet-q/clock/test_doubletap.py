import sys
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
from clock import DoubleTap, EV_SYN, EV_KEY, EV_ABS, BTN_TOUCH, ABS_MT_TRACKING_ID, ABS_MT_POSITION_X as X, ABS_MT_POSITION_Y as Y

def down(x, y, tid=1):
    return [(EV_ABS, ABS_MT_TRACKING_ID, tid), (EV_ABS, X, x), (EV_ABS, Y, y), (EV_KEY, BTN_TOUCH, 1), (EV_SYN, 0, 0)]

def move(x, y):
    return [(EV_ABS, X, x), (EV_ABS, Y, y), (EV_SYN, 0, 0)]

def up():
    return [(EV_ABS, ABS_MT_TRACKING_ID, -1), (EV_KEY, BTN_TOUCH, 0), (EV_SYN, 0, 0)]

def play(steps):
    d = DoubleTap()
    return [d.feed(evs, t) for t, evs in steps]

assert play([(0.00, down(100, 100)), (0.08, up()), (0.25, down(105, 98)), (0.33, up())]) == [False, False, False, True], "double tap"
assert not any(play([(0.00, down(100, 100)), (0.08, up()), (1.20, down(100, 100)), (1.28, up())])), "two slow taps"
assert not any(play([(0.00, down(50, 180)), (0.05, move(120, 180)), (0.10, move(200, 180)), (0.15, up()),
                     (0.30, down(60, 180)), (0.35, move(200, 180)), (0.40, up())])), "two swipes"
assert not any(play([(0.00, down(100, 100)), (0.90, up()), (1.00, down(100, 100)), (1.08, up())])), "long press then tap"
assert not any(play([(0.00, down(40, 40)), (0.08, up()), (0.25, down(300, 300)), (0.33, up())])), "two taps far apart"
assert play([(0.0, down(100, 100) + up()), (0.2, down(101, 101) + up())]) == [False, True], "each tap read in one batch"
assert play([(0.00, down(100, 100)), (0.08, up()), (0.25, down(100, 100)), (0.33, up()),
             (0.50, down(100, 100)), (0.58, up())]) == [False, False, False, True, False, False], "a third tap is not another"
print("all double-tap cases pass")
