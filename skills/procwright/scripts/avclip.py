#!/usr/bin/env python3
"""avclip.py: turn a WAV plus its event list into an H.264+AAC MP4 whose video
lights up each part as it sounds. Standard library plus the ffmpeg binary.

Any tool that renders audio from a seeded event list can hand the same list
here, so the picture is cut from the very events that made the sound and sync
is exact.

Home: skills/procwright/scripts/avclip.py in https://github.com/m4bwav/procwright
(MIT), tested there. musicwright (mw.py render --mp4) and sfxwright (sfx.py
--mp4) ship the same file, byte for byte: change it at home, then copy it.

Views
  roll  piano roll / drum grid / chord strip over the whole piece. Rows come
        from the events: pitched rows (events with "midi") high to low, then
        drum rows, with a chord strip on top for group "chord" events. The
        event under the playhead is lit, and the current chord symbol is shown
        large in the top right.
  wave  the full waveform with a moving playhead; the played part is tinted
        apart from the unplayed part. Events, if given, are drawn as a strip.

Timing: duration = WAV frames / rate (the audio's own sample count). Frame k
shows time k/fps; an event is lit while t <= now < t+d; the playhead x is
round(now / duration * width) inside the plot area.

Event JSON (a list): {"t": start_s, "d": dur_s, "row": "kick" | "C5" | "chord",
  "label": "I", "group": "note" | "drum" | "chord" | "bass", "midi": 72 or null}

CLI: python avclip.py --wav in.wav [--events ev.json] [--view roll|wave]
                      [--title TEXT] [--fps 30] --out out.mp4
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import wave

VERSION = "0.1.2"
W, H = 640, 360
X0, X1 = 70, 630          # plot area, x
TOP, BOT = 74, 350        # roll / wave area, y
STRIP = (36, 64)          # chord strip, y
BG = (18, 20, 28)
GRID = (34, 38, 50)
COL = {"note": ((58, 82, 128), (255, 205, 70)), "bass": ((60, 100, 90), (110, 240, 170)),
       "drum": ((72, 70, 84), (255, 95, 95)), "chord": ((44, 54, 76), (255, 205, 70))}
WAVE_UNPLAYED, WAVE_PLAYED, HEAD = (90, 96, 112), (80, 210, 255), (255, 255, 255)
FONTS = ["C:/Windows/Fonts/consola.ttf", "C:/Windows/Fonts/arial.ttf",
         "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/usr/share/fonts/TTF/DejaVuSansMono.ttf",
         "/usr/share/fonts/dejavu/DejaVuSansMono.ttf"]


def read_wav(path):
    """Mono float samples (first channel) and rate from a 16-bit PCM WAV."""
    with wave.open(path, "rb") as w:
        n, ch, sw, rate = w.getnframes(), w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(n)
    if sw != 2:
        raise ValueError("avclip reads 16-bit PCM WAV only")
    import array
    a = array.array("h")
    a.frombytes(raw)
    if sys.byteorder == "big":
        a.byteswap()
    return [a[i] / 32768.0 for i in range(0, len(a), ch)], rate


def playhead_x(t, nsamples, rate, x0=X0, x1=X1):
    """x of the playhead at time t: t / duration * width, duration from the sample count."""
    dur = nsamples / float(rate)
    return x0 + min(x1 - x0 - 1, max(0, int(round(t / dur * (x1 - x0)))))


def active(events, now):
    """Indices of events sounding at time now (t <= now < t + d)."""
    return [i for i, e in enumerate(events) if e["t"] <= now < e["t"] + e["d"]]


def frame_times(nsamples, rate, fps, pad=0.0):
    """Frame k shows time k/fps; pad adds held frames (silence) after the end."""
    n = int(math.ceil((nsamples / float(rate) + pad) * fps))
    return [k / float(fps) for k in range(n)]


def rows_of(events):
    """Row order for the roll: pitched rows high to low, then bass, then drums."""
    pitched = {}
    drums = []
    for e in events:
        if e["group"] == "chord":
            continue
        if e.get("midi") is not None:
            pitched[e["row"]] = max(pitched.get(e["row"], -1), e["midi"])
        elif e["row"] not in drums:
            drums.append(e["row"])
    order = sorted(pitched, key=lambda r: -pitched[r]) + drums
    return order


class Canvas:
    def __init__(self, base=None):
        self.b = bytearray(base) if base is not None else bytearray(bytes(BG) * (W * H))

    def rect(self, x0, y0, x1, y1, c):
        x0, x1 = max(0, int(x0)), min(W, int(x1))
        y0, y1 = max(0, int(y0)), min(H, int(y1))
        if x1 <= x0:
            return
        row = bytes(c) * (x1 - x0)
        for y in range(y0, y1):
            o = (y * W + x0) * 3
            self.b[o:o + len(row)] = row


def _layout(events, dur):
    rows = rows_of(events)
    rh = (BOT - TOP) / float(max(1, len(rows)))
    ri = {r: i for i, r in enumerate(rows)}
    boxes = []
    for e in events:
        xa = X0 + e["t"] / dur * (X1 - X0)
        xb = max(xa + 2, X0 + (e["t"] + e["d"]) / dur * (X1 - X0))
        if e["group"] == "chord":
            boxes.append((xa + 1, STRIP[0], xb - 1, STRIP[1]))
        else:
            y = TOP + ri[e["row"]] * rh
            boxes.append((xa, y + 1, xb - 1, y + max(2, rh - 1)))
    return rows, rh, boxes


def _font():
    for f in FONTS:
        if os.path.exists(f):
            return f
    return None


def _esc(t):
    return str(t).replace("\\", "\\\\").replace("'", "\u2019").replace(":", "\\:").replace("%", "\\%").replace(",", "\\,")


def _text_filters(events, rows, rh, title, dur, view):
    f = _font()
    if not f:
        return []
    ff = f.replace(":", "\\:")
    out = []

    def dt(text, x, y, size, color, enable=None):
        s = "drawtext=fontfile='%s':text='%s':x=%s:y=%d:fontsize=%d:fontcolor=%s" % (ff, _esc(text), x, y, size, color)
        if enable:
            s += ":enable='%s'" % enable
        out.append(s)
    dt(title, 8, 8, 16, "0xC8CCD8")
    if view == "roll":
        for i, r in enumerate(rows):
            if rh >= 9:
                dt(r, 6, int(TOP + i * rh + rh / 2 - 6), min(13, int(rh)), "0x9AA0B0")
    for e in events:
        if e["group"] != "chord":
            continue
        xa = X0 + e["t"] / dur * (X1 - X0)
        en = "gte(t\\,%.6f)*lt(t\\,%.6f)" % (e["t"], e["t"] + e["d"])
        if e["d"] / dur * (X1 - X0) >= 8 * len(str(e["label"])) + 6:  # small label only where it fits its box
            dt(e["label"], int(xa + 4), STRIP[0] + 7, 14, "0xB0B8CC")
            dt(e["label"], int(xa + 4), STRIP[0] + 7, 14, "0x12141C", en)
        dt(e["label"], "min(560\\,w-tw-8)" if len(str(e["label"])) > 4 else 560, 4, 30, "0xFFCD46", en)
    return out


def frames(wav_samples, rate, events, view, fps, pad=0.0):
    """Yield (now, rgb bytes) for every frame; pure, so tests can inspect them."""
    n = len(wav_samples)
    dur = n / float(rate)
    rows, rh, boxes = _layout(events, dur)
    base = Canvas()
    for i in range(len(rows) + 1):
        y = TOP + i * rh
        base.rect(X0, y, X1, y + 1, GRID)
    if view == "wave":
        cols = X1 - X0
        mid, amp = (TOP + BOT) // 2, (BOT - TOP) // 2 - 4
        played = Canvas(base.b)
        for c in range(cols):
            a, b = int(c * n / cols), max(int((c + 1) * n / cols), int(c * n / cols) + 1)
            seg = wav_samples[a:b]
            lo, hi = min(seg), max(seg)
            y0, y1 = mid - int(hi * amp), mid - int(lo * amp) + 1
            base.rect(X0 + c, y0, X0 + c + 1, y1, WAVE_UNPLAYED)
            played.rect(X0 + c, y0, X0 + c + 1, y1, WAVE_PLAYED)
    for e, bx in zip(events, boxes):
        if view == "roll" or e["group"] == "chord":
            base.rect(*bx, c=COL.get(e["group"], COL["note"])[0])
    for now in frame_times(n, rate, fps, pad):
        cv = Canvas(base.b)
        x = playhead_x(now, n, rate)
        if view == "wave":
            for y in range(TOP, BOT):
                o, p = (y * W + X0) * 3, (y * W + x) * 3
                cv.b[o:p] = played.b[o:p]
        for i in active(events, now):
            if view == "roll" or events[i]["group"] == "chord":
                cv.rect(*boxes[i], c=COL.get(events[i]["group"], COL["note"])[1])
        cv.rect(x, STRIP[0] - 2, x + 2, BOT, HEAD)
        yield now, bytes(cv.b)


_DRAWTEXT = {}


def has_drawtext(ff):
    """True when this ffmpeg has the drawtext filter (some builds, e.g. Homebrew's, lack freetype)."""
    if ff not in _DRAWTEXT:
        try:
            out = subprocess.run([ff, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=30).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        _DRAWTEXT[ff] = " drawtext " in out
    return _DRAWTEXT[ff]


def render(wav, out, events=None, view="roll", title="", fps=30, pad=None):
    """Write out (MP4, H.264 yuv420p + AAC, faststart) from wav and its events."""
    ff = shutil.which("ffmpeg")
    if not ff:
        raise RuntimeError("avclip needs ffmpeg on PATH")
    events = sorted(events or [], key=lambda e: (e["t"], e["row"]))
    samples, rate = read_wav(wav)
    if pad is None:                       # short one-shots get a held tail so the picture can be seen
        pad = max(0.0, 1.2 - len(samples) / float(rate)) + (0.3 if view == "wave" else 0.0)
    dur = len(samples) / float(rate)
    rows, rh, _ = _layout(events, dur)
    chain = _text_filters(events, rows, rh, title, dur, view) if has_drawtext(ff) else []
    vf = "[0:v]" + (",".join(chain) if chain else "null") + "[v]"
    cmd = [ff, "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H),
           "-r", str(fps), "-i", "pipe:0", "-i", wav, "-filter_complex", vf, "-map", "[v]", "-map", "1:a",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "23", "-preset", "medium",
           "-af", "apad=pad_dur=%.3f" % pad, "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
           "-shortest", out]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    nf = 0
    try:
        for _, fr in frames(samples, rate, events, view, fps, pad):
            p.stdin.write(fr)
            nf += 1
    finally:
        p.stdin.close()
    if p.wait() != 0 or not os.path.exists(out):
        raise RuntimeError("ffmpeg failed writing " + out)
    res = {"mp4": out, "frames": nf, "fps": fps, "seconds": round(dur, 3), "pad": round(pad, 3), "events": len(events),
           "view": view, "bytes": os.path.getsize(out)}
    if not chain and (rows or title):
        res["warning"] = "this ffmpeg has no drawtext filter (built without freetype): labels left off, highlighting kept"
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--wav", required=True)
    ap.add_argument("--events", help="JSON list of events (see the module docstring)")
    ap.add_argument("--view", choices=["roll", "wave"], default="roll")
    ap.add_argument("--title", default="")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--out", required=True)
    ap.add_argument("--version", action="version", version=VERSION)
    a = ap.parse_args(argv)
    ev = json.load(open(a.events, encoding="utf-8")) if a.events else []
    print(json.dumps(render(a.wav, a.out, ev, a.view, a.title, a.fps)))


if __name__ == "__main__":
    main()
