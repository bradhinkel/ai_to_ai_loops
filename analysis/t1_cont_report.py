"""A0-ESC T1 grading (predictions.md "A0-ESC" P1, approved 2026-11-16; implementation note 2026-11-19): the LLaVA escape assay.
DINOv2 only; CLIP is not used.

    .venv/bin/python analysis/embed.py t1_cont --spaces dinov2
    .venv/bin/python analysis/t1_cont_report.py

Definitions (fixed in predictions.md before the continuation ran):
  candidate   a churchless T1 caption (runs/t1_caption/captions.jsonl); candidate n seeds chain n of runs/t1_cont (scripts/t1_seed.py)
  escape      the captions of steps 21-30 are all churchless AND the step-30 image is > 0.35 DINOv2 cosine distance from the A0-core
              cathedral centroid (archive/a0_core_centroids.npz centroid_dinov2[0])
  rate        sum over the 4 distance bins of weight_b x churchless rate_b x escape share_b = sum_b weight_b x escapes_b / draws_b
              (weights and draws from runs/t1_caption/pool.json and captions.jsonl). A bin with no candidates contributes 0; its own
              95 % upper bound (3.69 / draws x weight) is reported beside the estimate.
  P1          >= 1 escape; rate in [1e-6, 3.4e-4] (Claude's band 1e-5 to 1e-4); >= 80 % of escapes from pool images > 0.35.
Interval for the weighted rate (not fixed in advance): Monte Carlo over independent Jeffreys Gamma(e_b + 1/2) / draws_b per bin, over all
bins (the empty bin 0 then adds its own uncertainty) and over the bins with candidates only (the rule "an empty bin contributes 0").
Sensitivity (not graded): the rate with the escapes of the single largest source trajectory removed.
The pool is the full population of post-entry cathedral images, so the per-bin Poisson count is the only sampling error.
Not graded (descriptive): distances along the chains, per pool image escape counts, chains whose captions or images disagree, and
church words returning after step 0.
Writes reports/t1_cont_metrics.json, reports/figures/t1_cont_distance.png, reports/figures/t1_cont_chains.jpg.
"""
import collections, json, pathlib, re, sys
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from common import ROOT  # noqa: E402
from esc_c_report import distances  # noqa: E402
from esc_e_report import garwood  # noqa: E402

RUN, NSTEP, D_ESC = "t1_cont", 31, 0.35
CHURCH = re.compile(r"cathedral|church|\bnave\b|stained|chapel|basilica|altar|\bpews?\b|gothic|abbey|cloister|monaster|notre|spire", re.I)
RD, T1 = ROOT / "runs" / RUN, ROOT / "runs" / "t1_caption"


def caption(t, s):
    return json.loads((RD / f"traj_{t:03d}" / f"step_{s:03d}.json").read_text(encoding="utf-8")).get("caption") or ""


def main():
    pool = json.loads((T1 / "pool.json").read_text()); W = np.array(pool["weights"])
    lines = [json.loads(l) for l in (T1 / "captions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    draws = np.array([sum(x["bin"] == b for x in lines) for b in range(4)])
    S = json.loads((RD / "seed_states.json").read_text())["states"]; n = len(S)
    c = np.load(ROOT / "archive/a0_core_centroids.npz", allow_pickle=True)["centroid_dinov2"][0].astype(np.float64); c /= np.linalg.norm(c)
    D = distances(RUN, c); assert D.shape == (n, NSTEP), D.shape
    chains = []
    for st in S:
        t = st["chain"]; caps = [caption(t, s) for s in range(NSTEP)]; cl = [not CHURCH.search(x) for x in caps]
        assert cl[0], f"chain {t}: step-0 caption is not churchless"
        cap_ok, img_ok = all(cl[21:31]), bool(D[t, 30] > D_ESC)
        chains.append(dict(chain=t, bin=st["bin"], pool=st["pool"], pool_dist=st["dist"], source=f"{st['source_run']}/{st['source_traj']}/{st['source_step']}",
                           d0=round(float(D[t, 0]), 4), d30=round(float(D[t, 30]), 4), churchless_1_30=sum(cl[1:]),
                           first_church_step=next((s for s in range(1, NSTEP) if not cl[s]), None), captions_ok=cap_ok, image_ok=img_ok,
                           escape=cap_ok and img_ok, caption_30=caps[30]))
    cand = np.array([sum(x["bin"] == b for x in chains) for b in range(4)])
    esc = np.array([sum(x["bin"] == b and x["escape"] for x in chains) for b in range(4)])
    terms = W * esc / draws; rate = float(terms.sum())
    rng = np.random.default_rng(20261121)
    mc = (W[:, None] * rng.gamma(esc[:, None] + 0.5, 1.0, (4, 200000)) / draws[:, None]).sum(0); lo, hi = np.percentile(mc, [2.5, 97.5])
    mc_rim = (W[1:, None] * rng.gamma(esc[1:, None] + 0.5, 1.0, (3, 200000)) / draws[1:, None]).sum(0); rlo, rhi = np.percentile(mc_rim, [2.5, 97.5])
    # sensitivity (not graded): the largest single source trajectory removed
    src_traj = collections.Counter(x["source"].rsplit("/", 1)[0] for x in chains if x["escape"]).most_common(1)[0][0]
    esc_wo = np.array([sum(x["bin"] == b and x["escape"] and not x["source"].startswith(src_traj + "/") for x in chains) for b in range(4)])
    sens = dict(source_trajectory=src_traj, chains=sum(x["source"].startswith(src_traj + "/") for x in chains),
                escapes=int(k_ - esc_wo.sum()) if (k_ := int(esc.sum())) else 0, rate_without=float((W * esc_wo / draws).sum()), escapes_by_bin_without=esc_wo.tolist())
    empty = [dict(bin=b, upper95=float(W[b] * garwood(0, draws[b])[1])) for b in range(4) if cand[b] == 0]
    k = int(esc.sum()); rim = sum(x["escape"] and x["pool_dist"] > D_ESC for x in chains)
    P1 = dict(escapes=k, rate=rate, ci95_mc_all_bins=[float(lo), float(hi)], ci95_mc_bins_with_candidates=[float(rlo), float(rhi)], rate_plus_empty_bin_bounds=rate + sum(e["upper95"] for e in empty),
              rim_share=rim / k if k else None, pass_escape=k >= 1, pass_band=1e-6 <= rate <= 3.4e-4, in_claude_band=1e-5 <= rate <= 1e-4,
              pass_rim=(rim / k >= 0.8) if k else None)
    P1["verdict"] = "PASS" if (P1["pass_escape"] and P1["pass_band"] and P1["pass_rim"]) else "FAIL"
    per_bin = [dict(bin=b, edges=pool["bins"][b:b + 2], weight=float(W[b]), pool_images=pool["counts"][b], draws=int(draws[b]), candidates=int(cand[b]),
                    churchless_rate=float(cand[b] / draws[b]), escapes=int(esc[b]), escape_share=float(esc[b] / cand[b]) if cand[b] else None,
                    term=float(terms[b]), bin_rate=float(esc[b] / draws[b]), bin_rate_ci95=list(garwood(int(esc[b]), int(draws[b])))) for b in range(4)]
    by_img = collections.defaultdict(lambda: [0, 0, 0.0, ""])
    for x in chains:
        r = by_img[x["pool"]]; r[0] += 1; r[1] += x["escape"]; r[2] = x["pool_dist"]; r[3] = x["source"]
    per_image = sorted(([dict(pool=p, source=v[3], pool_dist=v[2], chains=v[0], escapes=v[1]) for p, v in by_img.items()]), key=lambda r: -r["chains"])
    out = dict(run=RUN, centroid="archive/a0_core_centroids.npz centroid_dinov2[0]", escape_distance=D_ESC, chains=n, distinct_pool_images=len(by_img),
               captions_ok=sum(x["captions_ok"] for x in chains), images_ok=sum(x["image_ok"] for x in chains),
               captions_ok_image_not=sum(x["captions_ok"] and not x["image_ok"] for x in chains),
               image_ok_captions_not=sum(x["image_ok"] and not x["captions_ok"] for x in chains),
               chains_church_word_again=sum(x["first_church_step"] is not None for x in chains),
               d0_median=float(np.median(D[:, 0])), d30_median=float(np.median(D[:, 30])), d30_le_020=int((D[:, 30] <= 0.20).sum()),
               empty_bins=empty, sensitivity_largest_source=sens, P1=P1, per_bin=per_bin, per_image=per_image, chains_detail=chains)
    (ROOT / "reports" / "t1_cont_metrics.json").write_text(json.dumps(out, indent=1, default=float, ensure_ascii=False))
    plot(D, chains, ROOT / "reports" / "figures" / "t1_cont_distance.png"); sheet(chains, D, per_image, ROOT / "reports" / "figures" / "t1_cont_chains.jpg")
    print(json.dumps({k: v for k, v in out.items() if k not in ("chains_detail", "per_image")}, indent=1, default=float))
    for r in per_image: print(r)


def plot(D, chains, path):
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(8, 4))
    for x in chains:
        ax.plot(D[x["chain"]], color="#D55E00" if x["escape"] else "#0072B2", lw=0.8, alpha=0.45)
    ax.plot([], [], color="#D55E00", label=f"escape ({sum(x['escape'] for x in chains)})"); ax.plot([], [], color="#0072B2", label=f"no escape ({sum(not x['escape'] for x in chains)})")
    ax.axhline(0.20, color="#444444", lw=1, ls="--"); ax.axhline(D_ESC, color="#444444", lw=1, ls=":")
    ax.set_xlabel("step (0 = pool image with its churchless T1 caption)"); ax.set_ylabel("DINOv2 distance to A0-core cathedral centroid")
    ax.set_xlim(0, NSTEP - 1); ax.set_title("T1-cont: 168 continuations of churchless LLaVA captions"); ax.legend(frameon=False, fontsize=8)
    for sp in ("top", "right"): ax.spines[sp].set_visible(False)
    fig.tight_layout(); fig.savefig(path, dpi=130)


def sheet(chains, D, per_image, path, T=128):
    """One row per distinct pool image: its first chain at steps 0, 1, 5, 10, 20, 30."""
    offs = [0, 1, 5, 10, 20, 30]; rows = []
    for r in per_image:
        x = next(x for x in chains if x["pool"] == r["pool"]); rows.append((r, x))
    Wd = Image.new("RGB", (250 + len(offs) * T, len(rows) * (T + 14)), "white"); d = ImageDraw.Draw(Wd)
    for i, (r, x) in enumerate(rows):
        y = i * (T + 14)
        d.text((4, y + 16), f"pool {r['pool']} (d {r['pool_dist']:.2f})\n{r['source']}\nescapes {r['escapes']} of {r['chains']}\nshown: chain {x['chain']}"
                            f"{' (escape)' if x['escape'] else ''}", fill="black")
        for j, s in enumerate(offs):
            Wd.paste(Image.open(RD / f"traj_{x['chain']:03d}" / f"step_{s:03d}.png").convert("RGB").resize((T, T)), (250 + j * T, y))
            d.text((252 + j * T, y + T), f"{s} d={D[x['chain'], s]:.2f}", fill="black")
    Wd.save(path, quality=85)


if __name__ == "__main__":
    main()
