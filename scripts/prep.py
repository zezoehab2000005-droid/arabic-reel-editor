#!/usr/bin/env python3
"""Step 1 - Prep the raw recording.

    python prep.py <raw video> <reel project dir>
    python prep.py <raw video> <reel project dir> --hires        also 02_analysis/talk_hi.mp4 (patch 150)
    python prep.py <raw video> <reel project dir> --hires-only   ONLY talk_hi.mp4; talk.mp4 and everything else is left alone

Writes <project>/02_analysis/talk.mp4: 1080x1920, 30 fps, H.264 (NVENC when
available) with the VOICE loudness-normalised to -14 LUFS / -1.5 dBTP
(two-pass loudnorm), after a gentle hiss/rumble cleanup (REEL_NO_DENOISE=1 to skip). Everything later (SFX levels, music ducking, QA) assumes
this voice level, so never lift the finished mix afterwards.

Portrait phone files carry a rotation tag; ffmpeg auto-rotates. Landscape
sources are centre-cropped to 9:16 (say so to the user: a reframe may be better).

--hires (patch 150, reel.json "hires": true): 02_analysis/talk_hi.mp4 = the SAME picture (same filter chain: tone-map, grade.txt,
crop, fps, colour tags) at the source resolution, capped at 2160x3840, video only (the voice stays in talk.mp4). Never an upscale:
a source of 1080x1920 or less writes no file. cut.py then writes 05_build/talk_cut_hi.mp4 and build.py plays it in #aroll, so a
punch-in / shot up to x2.0 samples real pixels instead of upsampling the 1080 file.
"""
import json
import os
import sys

from _common import FPS, H, VOICE_LUFS, VOICE_TP, W, die, duration, loudness, need, proj_paths, probe, run, video_encoder, video_fps


HI_MAX = 2.0     # talk_hi.mp4 is at most 2x the reel frame (2160x3840)
HI_MIN = 1.15    # under +15 % of 1080x1920 there is nothing to gain: no hi-res file


def hi_size(w, h):
    """(width, height) of talk_hi.mp4 for a source of w x h (after rotation), or None when the source has no more pixels than the
    1080x1920 reel frame (never an upscale). Same 9:16 crop as talk.mp4: portrait = cover, landscape = the centre 9:16 column."""
    k = min(w / W, h / H) if w < h else h / H
    k = min(HI_MAX, k)
    if k < HI_MIN:
        return None
    return int(W * k / 2 + 1e-6) * 2, int(H * k / 2 + 1e-6) * 2


def hi_encoder():
    """The reel's encoder with room for 4x the pixels (NVENC / AMF were capped at 16M / 24M for 1080x1920)."""
    return [{"16M": "48M", "24M": "64M"}.get(x, x) for x in video_encoder()]


def main():
    flags = {x for x in sys.argv[1:] if x.startswith("--")}
    argv = [x for x in sys.argv[1:] if not x.startswith("--")]
    if len(argv) != 2 or flags - {"--hires", "--hires-only"}:
        die(__doc__)
    src, proj = argv
    hires, hi_only = bool(flags), "--hires-only" in flags
    if not os.path.exists(src):
        die(f"not found: {src}")
    P = proj_paths(proj)
    for k in ("raw", "analysis", "plan", "assets", "build", "out"):
        os.makedirs(P[k], exist_ok=True)
    out = os.path.join(P["analysis"], "talk.mp4")

    info = probe(src)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    w, h = v["width"], v["height"]
    rot = 0
    for sd in v.get("side_data_list", []) or []:
        rot = max(rot, abs(int(sd.get("rotation", 0) or 0)))
    if rot in (90, 270):
        w, h = h, w
    sfps = video_fps(src)
    print(f"source {w}x{h} rotation={rot} duration={duration(src):.2f}s fps={sfps:.3f}" if sfps else
          f"source {w}x{h} rotation={rot} duration={duration(src):.2f}s fps=?")
    # patch 131: a 24 / 25 fps talking head becomes 30 fps by repeating every 4th / 5th frame: every head move and gesture stutters
    # a little. The reel stays 30 fps (graphics, captions, the cut grid); the fix is at the shoot.
    if sfps and 23 <= sfps < 26:
        print(f"WARNING: the talking head was filmed at {sfps:.3f} fps: talk.mp4 is 30 fps, so about {round(30 - sfps)} frames a second "
              "are repeats (a small stutter on head / hand moves). Ask the client to film at 30 fps (iPhone: Settings > Camera > "
              "Record Video > 1080p/4K at 30 fps; not Cinematic 24/25).")
    try:
        if hi_only:
            raise OSError
        with open(os.path.join(P["analysis"], "source.json"), "w", encoding="utf-8") as f:
            json.dump({"file": os.path.basename(src), "width": w, "height": h, "rotation": rot,
                       "fps": round(sfps, 3) if sfps else None, "reel_fps": FPS}, f, indent=1)
    except OSError:
        pass
    if w < h:
        vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS}"
    else:
        vf = f"crop=ih*9/16:ih,scale={W}:{H},fps={FPS}"
        print("WARNING: landscape source, centre-cropped to 9:16. Check framing on the contact sheet.")

    # iPhone HDR (HLG/PQ): tone-map to SDR bt709 so every layer (A-roll, cut-outs, browser) shows the same colours
    ct = run([need("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=color_transfer",
              "-of", "default=nw=1:nk=1", src], capture=True).stdout.strip()
    hdr = ct in ("arib-std-b67", "smpte2084")
    if hdr:
        vf = ("zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,"
              "zscale=t=bt709:m=bt709:r=tv,format=yuv420p," + vf)
        print("HDR source: tone-mapped to SDR bt709")
    # optional colour grade (ffmpeg filter chain in 03_plan/grade.txt), baked in so cut-outs match the A-roll
    gp = os.path.join(os.path.dirname(P["analysis"]), "03_plan", "grade.txt")
    if os.path.exists(gp):
        g = open(gp, encoding="utf8").read().strip()
        if g:
            vf = vf + "," + g
            print("grade:", g)
    ff = need("ffmpeg")
    if hires:
        # patch 150: the same chain at the source resolution (the first W:H pair is the scale / crop to the reel frame), video only
        hs = hi_size(w, h)
        hi_out = os.path.join(P["analysis"], "talk_hi.mp4")
        if not hs:
            print(f"HIRES: the source is {w}x{h}: no more pixels than the {W}x{H} reel frame, so NO talk_hi.mp4 (never an upscale); "
                  'the reel uses talk.mp4 ("hires" in reel.json then only warns)')
        else:
            vf_hi = vf.replace(f"scale={W}:{H}", f"scale={hs[0]}:{hs[1]}").replace(f"crop={W}:{H}", f"crop={hs[0]}:{hs[1]}")
            run([ff, "-v", "error", "-y", "-i", src, "-vf", vf_hi, *hi_encoder(), "-pix_fmt", "yuv420p", "-color_primaries", "bt709",
                 "-color_trc", "bt709", "-colorspace", "bt709", "-bsf:v",
                 "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1", "-g", str(FPS), "-an",
                 "-movflags", "+faststart", hi_out])
            print(f"-> {hi_out}  ({hs[0]}x{hs[1]}, video only; cut.py writes 05_build/talk_cut_hi.mp4 when reel.json has \"hires\": true)")
        if hi_only:
            return
    # gentle voice cleanup before loudness: rumble cut + FFT denoise of the steady mic/room hiss ("وش").
    # REEL_NO_DENOISE=1 turns it off; REEL_DENOISE=<dB> sets the strength (default 12, max ~20 before it sounds watery)
    nr = os.environ.get("REEL_DENOISE", "12")
    clean = "" if os.environ.get("REEL_NO_DENOISE") else f"highpass=f=75,afftdn=nr={nr}:nf=-50:tn=1,"
    r = run([ff, "-hide_banner", "-nostats", "-i", src, "-vn", "-af",
             f"{clean}loudnorm=I={VOICE_LUFS}:TP={VOICE_TP}:LRA=11:print_format=json", "-f", "null", "-"],
            capture=True)
    js = r.stderr[r.stderr.rfind("{"): r.stderr.rfind("}") + 1]
    m = json.loads(js)
    print(f"voice in: {m['input_i']} LUFS, TP {m['input_tp']} dBTP")
    try:
        silent = float(m["input_i"]) < -70
    except (TypeError, ValueError):
        silent = True
    if silent:   # no voice at all (a music-only motion reel starts from a silent black clip): nothing to normalise
        print("no voice in this file (silent): loudness left as is")
        af = "aresample=48000"
    else:
        af = (f"{clean}loudnorm=I={VOICE_LUFS}:TP={VOICE_TP}:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
              f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,"
              f"aresample=48000")
    run([ff, "-v", "error", "-y", "-i", src, "-vf", vf, *video_encoder(), "-pix_fmt", "yuv420p", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-bsf:v", "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1", "-g", str(FPS),
         "-af", af, "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-movflags", "+faststart", out])
    i, tp = loudness(out)
    print(f"-> {out}\nvoice out: {i} LUFS, TP {tp} dBTP")
    # quick-look sheet: 1 frame / 2 s
    sheet = os.path.join(P["analysis"], "sheet_raw.jpg")
    run([ff, "-v", "error", "-y", "-i", out, "-vf", "fps=1/2,scale=216:384,tile=8x6", "-frames:v", "1", sheet])
    print(f"-> {sheet}  (look at it: right person? framing? where is the face?)")


if __name__ == "__main__":
    main()
