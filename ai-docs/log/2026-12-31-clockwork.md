# 2026-12-31: clocks that keep time, `scripts/clockwork.py` (0.110.0)

- Source: the Everyclock by @badpantssituation, a clip and a caption with the numbers of one clock; no method and no code. Everything else is our own.
- Decision: list every exact tooth count and draw one, instead of rolling teeth and testing. The hour side has only 8 solutions, the second side 144; a roll would almost never hit them.
- Decision: the pendulum comes last and takes up whatever ratio is left, so every seed gives a clock at the first try (0 rerolls in 1,000 seeds).
- First drawings hid the escape wheel behind the great wheel and showed covered arbors through the wheels in front. Layouts now prefer an escapement in view, and an arbor is drawn with its front gear.
- Open: a ticking escapement, weight and drum, a moon phase or date wheel (29.5 and 31 as exact steps), 3D output.

## A second look before the release

A rerun with separate code (300 clocks) found the ratios, teeth, meshes and arbors right and the picture and SVG wrong in places. Fixed:

- Browsers round an SVG duration to microseconds, and the error came back every turn: at `--speed 60` a wheel was 6.8 degrees off after an hour. A duration now spans as many turns as it takes to be a whole number of microseconds. In Chrome the wheels are exact after an hour at 60 times the speed.
- The pendulum is no longer held to 0.05 s when the clock runs fast, which had put it out of step with its escape wheel.
- The dark edge behind a wheel closed the openings between its spokes; escape teeth now lean the way the wheel turns; an anchor rocks over the escape wheel; the second dial stays off the minute ring (0 of 200 on it, was about 8 in 10); escape wheel and bob both in view in 163 of 200.
