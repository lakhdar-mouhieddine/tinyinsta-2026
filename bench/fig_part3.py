import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

def summarize(folder, label):
    rows = []
    for c in [1, 2, 4, 8, 16, 32, 64]:
        d = pd.read_csv(f"{folder}/c{c}.csv")
        t0 = d.T_START.min()
        w = d[d.T_START >= t0 + 5]
        ok = w[w.STATUS == 200]
        thr = len(ok) / (w.T_START.max() - (t0 + 5))
        rows.append({"version": label, "C_users": c, "requests": len(w),
                     "failures": int((w.STATUS != 200).sum()),
                     "instances_seen": ok.INSTANCE.nunique(),
                     "throughput_req_s": round(thr, 1),
                     "latency_ms_median": round(ok.LATENCY_MS.median(), 1),
                     "server_ms_median": round(ok.SERVER_MS.median(), 1)})
    return pd.DataFrame(rows)

df = pd.concat([summarize("raw/part3/before", "before: 1 sync worker"),
                summarize("raw/part3/after", "after: 1 worker, 8 threads"),
                summarize("raw/part3/after_b4", "after: 8 threads + B4 (4x CPU)")])
df.to_csv("figures/fig3.csv", index=False)

fig, ax = plt.subplots(1, 2, figsize=(11, 4))
for label, s in df.groupby("version", sort=False):
    ax[0].plot(s.C_users, s.throughput_req_s, "o-", label=label)
    ax[1].plot(s.C_users, s.latency_ms_median, "o-", label=label)
for a in ax:
    a.set_xscale("log", base=2)
    a.set_xlabel("C (concurrent Locust users)")
    a.grid(alpha=.3)
    a.legend()
ax[0].set_ylabel("Throughput (successful req/s)")
ax[0].set_ylim(bottom=0)
ax[1].set_ylabel("Median latency (ms)")
ax[1].set_yscale("log")
fig.suptitle("Fig 3 - before/after, N=1 instance (B1), dataset base (U=1000, P=20, F=20)")
fig.tight_layout()
fig.savefig("figures/fig3.png", dpi=120)

pd.set_option("display.width", 250)
print(df.to_string(index=False))
