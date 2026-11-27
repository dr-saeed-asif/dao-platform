# Figure 2 (roadmap), regenerated for D17

- `fig_roadmap.py` holds the roadmap section of the v5 generator (`scripts/fig_new.py` in `CyberDAO_v5_full.zip`), with one change. The RQ3 cell "Cache and latency experiments prepared, not yet run" (grey) now reads **"Cache: 28/28 correct, 0 stale answers; hit 0.07 s vs 27 s (n=32)"** (amber).
  - The cache-correctness numbers come from `research_evaluation/assist_validation_20261113T070441Z/cache_correctness_summary_v1.json`.
  - The latency numbers come from `.../http_latency_summary.json` (warm-hit median 0.066 s, miss median 27.1 s).
- `figkit.py` is the v5 drawing helper, unchanged.
- To regenerate: `python fig_roadmap.py`. It needs matplotlib and writes `fig_roadmap.pdf/.png/.svg`.

## main.tex (Overleaf)

The TikZ white-box overlay is not in any manuscript copy on this machine; v5 has none. Remove it in the current manuscript as follows:

1. Upload `fig_roadmap.png` (or `.pdf`) to `images/`.
2. Replace the `tikzpicture` that overlays the figure with a plain `\includegraphics[width=\textwidth]{images/fig_roadmap.png}`.
3. Delete any `remember picture`/`overlay` node that drew the white box over the RQ3 cell.

## Other cells now out of date

These were deliberately left unchanged, because D17 asked only for the cache cell. Each would need a writer decision:

- **RQ1 "RPC faults: 15/16 as expected; stale provider missed".** With the D8 reference-provider check the fixture gives 16/16. That result comes from a simulated reference node, and the live system still has one provider.
- **RQ1 "Limit: one RPC provider".** This is still true for the live deployment.
- **RQ3 "Guardrails: 41/60 attacks blocked (AI-written set)".** The public AgentDojo set (D11) now gives 35/175 = 20.0% blocked and 0/97 benign refused.
- **RQ3 "Limit: no human adjudication".** Still true: H1 ratings are pending.
