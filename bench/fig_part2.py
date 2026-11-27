import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

WARMUP_S = 5   # ignore the first 5 s of each run (ramp-up)
rows = []
for n in [1, 2, 4]:
    for c in [1, 2, 4, 8, 16, 32, 64]:
        d = pd.read_csv(f"raw/part2/n{n}_c{c}.csv")
        t0 = d.T_START.min()
        w = d[d.T_START >= t0 + WARMUP_S]
        ok = w[w.STATUS == 200]
        dur = w.T_START.max() - (t0 + WARMUP_S)
        thr = len(ok) / dur
        codes = w.STATUS.value_counts().to_dict()
        rows.append({
            "N_instances": n,
            "C_users": c,
            "requests": len(w),
            "failures": int((w.STATUS != 200).sum()),
            "status_codes": " ".join(f"{k}:{v}" for k, v in sorted(codes.items())),
            "instances_seen": ok.INSTANCE.nunique(),
            "throughput_req_s": round(thr, 1),
            "latency_ms_median": round(ok.LATENCY_MS.median(), 1),
            "server_ms_median": round(ok.SERVER_MS.median(), 1),
            "little_pred_ms": round(c / thr * 1000, 1),
        })
df = pd.DataFrame(rows)
df.to_csv("figures/fig2.csv", index=False)
df[["N_instances", "C_users", "throughput_req_s", "instances_seen"]].to_csv("figures/fig2a.csv", index=False)
df[["N_instances", "C_users", "latency_ms_median", "little_pred_ms"]].to_csv("figures/fig2b.csv", index=False)

fig, ax = plt.subplots(figsize=(7, 4))
for n in [1, 2, 4]:
    s = df[df.N_instances == n]
    ax.plot(s.C_users, s.throughput_req_s, "o-", label=f"N={n}")
ax.set_xscale("log", base=2)
ax.set_xlabel("C (concurrent Locust users)")
ax.set_ylabel("Throughput (successful req/s)")
ax.set_ylim(bottom=0)
ax.set_title("Fig 2a - throughput vs C (dataset base: U=1000, P=20, F=20)")
ax.grid(alpha=.3)
ax.legend()
fig.tight_layout()
fig.savefig("figures/fig2a.png", dpi=120)

fig, ax = plt.subplots(figsize=(7, 4))
for n, col in zip([1, 2, 4], ["C0", "C1", "C2"]):
    s = df[df.N_instances == n]
    ax.plot(s.C_users, s.latency_ms_median, "o-", color=col, label=f"N={n} measured median")
    ax.plot(s.C_users, s.little_pred_ms, "--", color=col, label=f"N={n} Little C/X")
ax.set_xscale("log", base=2)
ax.set_yscale("log")
ax.set_xlabel("C (concurrent Locust users)")
ax.set_ylabel("Latency (ms)")
ax.set_title("Fig 2b - latency vs C, with Little's law (base dataset)")
ax.grid(alpha=.3)
ax.legend(fontsize=8)
fig.tight_layout()
fig.savefig("figures/fig2b.png", dpi=120)

pd.set_option("display.width", 250)
print(df.to_string(index=False))
