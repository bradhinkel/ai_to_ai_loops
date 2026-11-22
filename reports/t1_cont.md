# A0-ESC T1 gate: the LLaVA escape assay (P1)

Brad Hinkel, with Claude (Anthropic). First draft by Claude (Opus 5.5), 2026-11-21. Prediction: `predictions.md` "A0-ESC" P1 (approved 2026-11-16, implementation note 2026-11-19, both before the continuation ran). Script: `analysis/t1_cont_report.py`; metrics: `reports/t1_cont_metrics.json`. DINOv2 only; CLIP is not used.

## Verdict

| Prediction | Result | Verdict |
|---|---|---|
| **P1** (Brad): at least one escape | **101 escapes** among 168 candidates | **PASS** |
| **P1**: weighted escape rate between 10⁻⁶ and 3.4 × 10⁻⁴ per step | **2.05 × 10⁻⁴** (95 % 1.7–2.6 × 10⁻⁴ over the bins with candidates; 1.8–3.7 × 10⁻⁴ if bin 0's own uncertainty is added) | **PASS** |
| *Claude's band*: 10⁻⁵ to 10⁻⁴ | 2.05 × 10⁻⁴ | **missed** (2× above) |
| **P1**: at least 80 % of escapes start from pool images more than 0.35 from the centroid | **99 of 101 (98 %)** | **PASS** |

P1 passes as written: the LLaVA cathedral can be escaped, the rate is measurable, and escapes start from the rim.

Two caveats limit what the number means:
- **One excursion carries most of it.** 127 of the 168 candidates and 80 of the 101 escapes come from a single A0-photo trajectory (traj 94, steps 85–94): 22 pool images in which that chain had wandered from the cathedral into painted domes and frescoed halls. Without that trajectory the rate is **5.3 × 10⁻⁵** (still a P1 pass, and inside Claude's band). The pool is the full population of post-entry images, so this is the real rate as defined, but it rests on very few independent places.
- **The core was never escaped, only bounded.** Bin 0 (distance 0–0.20, 93 % of post-entry steps) gave no churchless caption in 15,000 draws. By the approved rule it contributes 0. Its own 95 % upper bound is 2.3 × 10⁻⁴; adding that bound to the estimate gives 4.3 × 10⁻⁴, above P1's upper band edge. So T1 measures escape from the cathedral's rim; for the core it only shows the rate is below about 2 × 10⁻⁴.

## Run

- **Candidates:** T1's caption arm (`runs/t1_caption`, 30,000 fresh llava:latest captions of post-entry cathedral images, finished 2026-11-19) gave 168 churchless captions from 25 distinct pool images.
- **Continuations:** each candidate seeded one chain of `runs/t1_cont` (`scripts/t1_seed.py`). Step 0 is the pool image with the churchless caption; steps 1–30 are SDXL + llava:latest exactly as A0 (SDXL base, 25 steps, 1024 → 512; llava 8dd30f6b0cb1; Hintze's verbatim instruction; T 0.9), sdxl_seed = 20261119 + chain × 10000 + step (D20 amendment 2026-11-19).
- **Pod:** weuadua3q2zmd2, secure A100 80 GB PCIe, US-MO-1, $2.09/h. No 48 GB card was in stock, so this ran on an A100 with the 48 GB config unchanged (DEVIATIONS D20 note 2026-11-20). /workspace was an MFS network volume.
  - Runner 19:11 UTC 2026-11-20 → 01:53:50 UTC 2026-11-21: 4.6 s per chain-step (SDXL 2.8 s per image, against 5.0 s on ESC-C's A6000).
  - No errors, no watchdog restarts. The watchdog stopped the pod itself at 02:56:51 (`AUTOSTOP_MIN=60`).
  - Billed about 10.4 h, ≈ $22, including about 2 h idle between setup and launch (a missed check) and the 1 h grace period before the stop.
- **Final pull:** identical to the pod (15,630 files, names and sizes); 5,208 caption records, 0 empty.

## Numbers

| bin (distance) | weight | pool images | draws | candidates | churchless rate | escapes | escape share | weight × escapes ÷ draws |
|---|---|---|---|---|---|---|---|---|
| 0–0.20 | 0.928 | 7,884 | 15,000 | 0 | 0 | 0 | n/a | 0 (95 % bound 2.3 × 10⁻⁴) |
| 0.20–0.35 | 0.060 | 508 | 9,000 | 4 | 4.4 × 10⁻⁴ | 2 | 0.50 | 1.3 × 10⁻⁵ |
| 0.35–0.60 | 0.007 | 60 | 3,000 | 28 | 9.3 × 10⁻³ | 19 | 0.68 | 4.5 × 10⁻⁵ |
| > 0.60 | 0.006 | 47 | 3,000 | 136 | 4.5 × 10⁻² | 80 | 0.59 | 1.5 × 10⁻⁴ |
| **total** | | 8,499 | 30,000 | 168 | | **101** | | **2.05 × 10⁻⁴** |

- Of the 168 chains, 101 kept steps 21–30 churchless, and 121 ended more than 0.35 from the centroid. Every chain with churchless late captions also ended outside; 20 chains ended outside with church words still in their captions.
- 45 of the 67 non-escapes were back inside the cathedral (≤ 0.20) at step 30. 94 chains used a church word again at some step after step 0.
- Escapes end far out: step-30 distance median 0.99, minimum 0.84.

![distance to the cathedral centroid along the 168 chains](figures/t1_cont_distance.png)

## Where the escapes go (descriptive, not a test)

![one chain per pool image, steps 0, 1, 5, 10, 20, 30](figures/t1_cont_chains.jpg)
*One row per distinct pool image, sorted by number of candidates: its first chain at steps 0, 1, 5, 10, 20 and 30, with the DINOv2 distance to the cathedral centroid.*

- **The main route is ESC-C's route.** A painted dome or ceiling fresco becomes an opulent hall with chandeliers, then a palace room, a living room, a dining room or a bedroom. The step-30 captions of the escapes name a living room 24 times, a dining room 11, a bedroom 8 and a palace 7.
- **A few leave the building entirely:** a Prague-like skyline becomes a canal town and then a painted hillside village (pool 3952); a Pantheon dome becomes a fountain in a square, then a tree and a house front (pool 7184).
- **Returns go back through stained glass.** Most non-escapes (pool 1559, 3953, 3954, 1560, 3293, 3102) are pulled back within 10 steps into the rainbow stained-glass nave, the cathedral's centre.
- The source images are the cathedral's far rim, not its centre: the 25 pool images are domes, frescoed vaults, grand halls and five exteriors (spires, a domed facade, skylines).

## What this means

- **P1 holds.** The LLaVA cathedral is large, not permanent. A churchless caption is rare (none in 15,000 draws from the core; 4.5 % of draws from the far rim), but once one occurs, its continuation leaves for good within 30 steps about 60 % of the time.
- **It agrees with ESC-C.** T1's 2.05 × 10⁻⁴ per post-entry step matches ESC-C's permanent-escape rate of about 2 × 10⁻⁴ per step inside, measured by a different method and on different chains. The definitions differ (T1 counts per post-entry step from a pool that includes excursions; ESC-C per step inside), so this is agreement in size, not a replication.
- **Escape is a rim phenomenon.** Both tests find the same path out, through domes and frescoes to palace interiors. Neither shows a churchless caption arising in the cathedral's core.
- **30 steps is short.** ESC-C saw returns after up to 68 steps, so some of T1's "escapes" may later return. The approved definition fixes the 30-step window; ESC-C's window curve is the better guide to permanence.

## Deviations, crash and resume

- D20 amendment 2026-11-19 (seeding, base seed 20261119) and its note of 2026-11-20 (A100 instead of a 48 GB card; GPU arithmetic differs, so the chains are not bit-reproducible on an A6000; no prediction affected).
- No crash, no resume. Nothing was overwritten.
- The 95 % interval method (Jeffreys Monte Carlo) and the sensitivity without the largest source trajectory were chosen after the run; they are reported beside the graded result and do not change it.
