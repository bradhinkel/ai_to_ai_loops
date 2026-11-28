"""A0-ESC T2 grade (predictions.md "A0-ESC", P3's T2 clause): churchless rate of Qwen2.5-VL, Moondream 2 and Sonnet 5.5 on T1's
cathedral pool, against LLaVA's T1 rate on the same weighting.

    .venv/bin/python -m analysis.t2_report      -> reports/t2_metrics.json, printed table

Definitions (fixed in predictions.md before T2 ran):
  churchless       no match of the A0-ESC church vocabulary (src/t1_caption.CHURCH), as recorded in each caption record
  weighted rate    sum over the 4 distance bins of weight_b x churchless_b / draws_b (weights from runs/t1_caption/pool.json),
                   the weighting of T1's P1
  LLaVA T1 rate    the same over all 30,000 T1 captions (runs/t1_caption/captions.jsonl); also reported on the first 3,000 draws
                   (the very images T2 captioned) as a paired check
  P3 (T2 clause)   each T2 captioner's weighted rate >= 10 x LLaVA's T1 rate (point estimates)
Interval (as T1-cont): Monte Carlo over independent Jeffreys Beta(k + 1/2, n - k + 1/2) per bin, 95 % central; the ratio interval
draws numerator and denominator independently. Sensitivity (not graded): the rate without the single largest source trajectory.
"""
import collections, json, pathlib, re
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
T1 = ROOT / "runs" / "t1_caption"; T2 = ROOT / "runs" / "t2_caption"
CAPS = ["qwen", "moondream", "sonnet"]; MC = 200_000; rng = np.random.default_rng(20261128)
W = np.array(json.loads((T1 / "pool.json").read_text())["weights"])


def load(p):
    return [json.loads(l) for l in open(p, encoding="utf-8")]


def counts(R):
    n = np.zeros(4, int); k = np.zeros(4, int)
    for r in R: n[r["bin"]] += 1; k[r["bin"]] += r["churchless"]
    return n, k


def draws_mc(n, k):
    return (W[None, :] * rng.beta(k + 0.5, n - k + 0.5, size=(MC, 4))).sum(1)


def summary(R):
    n, k = counts(R); rate = float((W * k / n).sum()); mc = draws_mc(n, k)
    src = collections.Counter((r["run"], r["traj"]) for r in R if r["churchless"])
    top = src.most_common(1)[0] if src else None
    if top:
        Rx = [r for r in R if (r["run"], r["traj"]) != top[0]]; nx, kx = counts(Rx); rx = float((W * kx / nx).sum())
    else: rx = rate
    return dict(draws=n.tolist(), churchless=k.tolist(), per_bin_rate=(k / n).round(5).tolist(), weighted_rate=rate,
                ci95=[float(np.quantile(mc, .025)), float(np.quantile(mc, .975))], unweighted_rate=float(k.sum() / n.sum()),
                churchless_total=int(k.sum()), distinct_images=len({r["pool"] for r in R if r["churchless"]}),
                source_trajectories=len(src), largest_source=f"{top[0][0]} traj {top[0][1]} ({top[1]} captions)" if top else None,
                rate_without_largest_source=rx, median_words=float(np.median([r["caption_words"] for r in R])),
                empty=sum(not r["caption"].strip() for r in R)), mc


def main():
    l30 = load(T1 / "captions.jsonl"); first = {d["i"] for d in json.loads((T1 / "draws.json").read_text())[:3000]}
    L, Lmc = summary(l30); Lp, _ = summary([r for r in l30 if r["i"] in first])
    out = {"llava_t1_30000": L, "llava_t1_paired_3000": Lp, "captioners": {}, "threshold": 10 * L["weighted_rate"]}
    for c in CAPS:
        R = load(T2 / c / "captions.jsonl"); assert len({r["i"] for r in R}) == 3000 and len(R) == 3000, c
        assert {r["i"] for r in R} == first, c
        S, mc = summary(R); ratio = mc / Lmc
        S.update(ratio=S["weighted_rate"] / L["weighted_rate"], ratio_ci95=[float(np.quantile(ratio, .025)), float(np.quantile(ratio, .975))],
                 p3_pass=S["weighted_rate"] >= 10 * L["weighted_rate"],
                 examples=[dict(bin=r["bin"], dist=r["dist"], caption=r["caption"]) for r in R if r["churchless"]][:400])
        out["captioners"][c] = S
    out["P3_T2"] = "PASS" if all(out["captioners"][c]["p3_pass"] for c in CAPS) else "FAIL"
    (ROOT / "reports" / "t2_metrics.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    f = lambda x: f"{x:.2e}"
    print(f"LLaVA T1 30k: {f(L['weighted_rate'])} [{f(L['ci95'][0])}, {f(L['ci95'][1])}] per-bin {L['per_bin_rate']}  paired 3k: {f(Lp['weighted_rate'])} {Lp['churchless']}")
    for c in CAPS:
        S = out["captioners"][c]
        print(f"{c:9s} {f(S['weighted_rate'])} [{f(S['ci95'][0])}, {f(S['ci95'][1])}] ratio {S['ratio']:.1f} [{S['ratio_ci95'][0]:.1f}, {S['ratio_ci95'][1]:.1f}] "
              f"k {S['churchless']} unweighted {S['unweighted_rate']:.4f} imgs {S['distinct_images']} trajs {S['source_trajectories']} "
              f"largest {S['largest_source']} w/o {f(S['rate_without_largest_source'])} words {S['median_words']} pass {S['p3_pass']}")
    print("P3 (T2 clause):", out["P3_T2"])


if __name__ == "__main__":
    main()


def sheets():
    """reports/figures/t2_churchless_<captioner>.png: the distinct pool images behind each captioner's churchless captions
    (most-captioned first, up to 24), 128 px tiles; label = bin, DINOv2 distance, churchless count."""
    from PIL import Image, ImageDraw
    pool = json.loads((T1 / "pool.json").read_text())["pool"]; (ROOT / "reports" / "figures").mkdir(exist_ok=True)
    for c in CAPS:
        cnt = collections.Counter(r["pool"] for r in load(T2 / c / "captions.jsonl") if r["churchless"]); items = cnt.most_common(24)
        cols = 6; rows = (len(items) + cols - 1) // cols; S = Image.new("RGB", (cols * 128, rows * 146), "white"); d = ImageDraw.Draw(S)
        for j, (p, n) in enumerate(items):
            x, y = (j % cols) * 128, (j // cols) * 146
            S.paste(Image.open(T1 / pool[p]["file"]).convert("RGB").resize((128, 128)), (x, y))
            d.text((x + 2, y + 130), f"b{pool[p]['bin']} d{pool[p]['dist']:.2f} x{n}", fill="black")
        S.save(ROOT / "reports" / "figures" / f"t2_churchless_{c}.png")


if __name__ == "__main__":
    sheets()
