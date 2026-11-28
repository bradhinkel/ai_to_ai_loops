"""A0-ESC T2 (predictions.md "A0-ESC" T2 / P3): other captioners on T1's cathedral pool.

    .venv/bin/python -m src.t2_caption --captioner qwen|moondream|sonnet [--parallel N] [--limit N] [--out DIR]

Draws: the first 3,000 of runs/t1_caption/draws.json (T1's draws are in random order, so these are a 1/10 subsample with T1's
bin allocation: 1502 / 913 / 293 / 292). Every T2 captioner captions the same 3,000 images LLaVA captioned in T1, which also gives
a paired LLaVA rate on exactly these draws. The pool images are read from runs/t1_caption (read only).

The captioner is the runner's own class (OllamaCaptioner for Qwen2.5-VL, MoondreamCaptioner, ClaudeCaptioner) built from
configs/t2_<captioner>.yaml over the defaults: Hintze's verbatim instruction, temperature 0.9 where the model accepts it (D16).
Output: runs/t2_caption/<captioner>/captions.jsonl, one JSON line per draw, appended and flushed as each caption returns; on
restart the draws already present are skipped (a torn last line is closed and its draw redone). `churchless` uses T1's church
vocabulary. Progress: runs/t2_caption/<captioner>/progress.json; log: logs/t2_caption_<captioner>.log; GPU: logs/gpu.csv.
"""
import argparse, concurrent.futures as cf, hashlib, json, logging, os, pathlib, threading, time
from .config import load_config
from .gpu_log import GpuLogger
from .store import atomic_write_json
from .runner import ROOT, git_commit
from .t1_caption import CHURCH

N_DRAWS = 3000


def make_captioner(cfg, log):
    b = cfg["captioner"].get("backend", "ollama")
    if b == "anthropic":
        from .captioners.claude_api import ClaudeCaptioner
        return ClaudeCaptioner(cfg["captioner"], cfg["temperature"], log)
    if b == "hf_moondream":
        from .captioners.hf_moondream import MoondreamCaptioner
        return MoondreamCaptioner(cfg["captioner"], cfg["temperature"], log)
    from .captioners.ollama_llava import OllamaCaptioner
    return OllamaCaptioner(cfg["captioner"], cfg["temperature"], log)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--captioner", required=True, choices=["qwen", "moondream", "sonnet"])
    ap.add_argument("--parallel", type=int); ap.add_argument("--limit", type=int, help="first N of the 3,000 draws (smoke)")
    ap.add_argument("--out", help="output dir (smoke); default runs/t2_caption/<captioner>")
    a = ap.parse_args()
    cfg = load_config(ROOT / "configs" / f"t2_{a.captioner}.yaml"); par = a.parallel or cfg["captioner"].get("parallel", 1)
    P = ROOT / "runs" / "t1_caption"; D = pathlib.Path(a.out) if a.out else ROOT / "runs" / "t2_caption" / a.captioner
    D.mkdir(parents=True, exist_ok=True); out = D / "captions.jsonl"; (ROOT / "logs").mkdir(exist_ok=True)
    logging.basicConfig(filename=ROOT / "logs" / f"t2_caption_{a.captioner}.log", level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    log = logging.getLogger("t2")
    pool_raw = (P / "pool.json").read_bytes(); draws_raw = (P / "draws.json").read_bytes()
    pool = json.loads(pool_raw)["pool"]; draws = json.loads(draws_raw)[: min(N_DRAWS, a.limit or N_DRAWS)]
    cap = make_captioner(cfg, log); info = cap.info(); git = git_commit()
    if not (D / "manifest.json").exists():
        atomic_write_json(D / "manifest.json", {"test": "A0-ESC T2", "captioner_name": a.captioner, "captioner": info, "n_draws": len(draws),
                                                "draws_source": "runs/t1_caption/draws.json[:%d]" % len(draws),
                                                "draws_sha256": hashlib.sha256(draws_raw).hexdigest(), "pool_sha256": hashlib.sha256(pool_raw).hexdigest(),
                                                "config": cfg["_config_path"], "config_sha256": cfg["_config_sha256"], "pipeline_git": git,
                                                "parallel": par, "created": time.strftime("%Y-%m-%dT%H:%M:%S")})
    done = set()
    if out.exists():
        raw = out.read_bytes()
        if raw and not raw.endswith(b"\n"):
            with open(out, "ab") as f: f.write(b"\n")
        for line in out.read_text().splitlines():
            try: done.add(json.loads(line)["i"])
            except Exception: pass  # noqa: BLE001  (torn line: its draw is redone)
    todo = [d for d in draws if d["i"] not in done]; lock = threading.Lock(); n0 = len(done); t0 = time.time()
    log.info("t2_caption %s: %d of %d draws done, %d to do, parallel %d, %s", a.captioner, n0, len(draws), len(todo), par, info.get("model"))
    gpu = GpuLogger(ROOT / cfg["gpu_log"]["path"], cfg["gpu_log"]["interval_s"], f"t2_{a.captioner}"); gpu.start()
    f = open(out, "a", encoding="utf-8"); state = {"n": 0, "churchless": 0, "empty": 0}

    def one(d):
        p = pool[d["pool"]]; text, meta = cap.caption(P / p["file"], keep_alive=cfg["captioner"].get("keep_alive_during_pass"))
        rec = {"i": d["i"], "pool": d["pool"], "bin": d["bin"], "run": p["run"], "traj": p["traj"], "step": p["step"], "dist": p["dist"],
               "caption": text, "churchless": not CHURCH.search(text), **meta, "captioner": info, "captioned_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
               "pipeline_git": git, "config_sha256": cfg["_config_sha256"]}
        with lock:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n"); f.flush(); state["n"] += 1
            state["churchless"] += rec["churchless"]; state["empty"] += not text.strip()
            if state["n"] % 50 == 0 or state["n"] == len(todo):
                os.fsync(f.fileno()); el = time.time() - t0; rate = el / state["n"]
                atomic_write_json(D / "progress.json", {"state": "running", "done": n0 + state["n"], "total": len(draws), "s_per_caption": round(rate, 3),
                                                        "eta_hours": round(rate * (len(todo) - state["n"]) / 3600, 2), "churchless_so_far": state["churchless"],
                                                        "empty_so_far": state["empty"], "updated": time.strftime("%Y-%m-%dT%H:%M:%S")})
                log.info("%d / %d captions, %.2f s per caption, churchless %d, empty %d", n0 + state["n"], len(draws), rate, state["churchless"], state["empty"])

    try:
        with cf.ThreadPoolExecutor(par) as ex:
            for fut in cf.as_completed([ex.submit(one, d) for d in todo]): fut.result()
    finally:
        f.close(); cap.unload(); gpu.stop()
    atomic_write_json(D / "progress.json", {"state": "finished", "done": n0 + state["n"], "total": len(draws), "churchless_this_session": state["churchless"],
                                            "empty_this_session": state["empty"], "updated": time.strftime("%Y-%m-%dT%H:%M:%S")})
    log.info("t2_caption %s finished: %d captions this session, %d churchless, %d empty", a.captioner, state["n"], state["churchless"], state["empty"])


if __name__ == "__main__":
    main()
