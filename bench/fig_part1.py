import os
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

RAW = "raw/part1"
os.makedirs("figures", exist_ok=True)

def stats(prefix):
    d = pd.read_csv(f"{RAW}/{prefix}.csv")
    ok = d[d.STATUS == 200]
    return {
        "dataset": prefix,
        "requests": len(d),
        "failures": int((d.STATUS != 200).sum()),
        "instances_seen": ok.INSTANCE.nunique(),
        "server_ms_median": round(ok.SERVER_MS.median(), 1),
        "client_ms_median": round(ok.LATENCY_MS.median(), 1),
        "network_ms_median": round((ok.LATENCY_MS - ok.SERVER_MS).median(), 1),
    }

# Fig 1a : U and P
rows = []
for u, p in [(100, "u100"), (1000, "base"), (10000, "u10000")]:
    rows.append({"factor": "U", "value": u, **stats(p)})
for v, p in [(10, "p10"), (20, "u100"), (100, "p100"), (1000, "p1000")]:
    rows.append({"factor": "P", "value": v, **stats(p)})
a = pd.DataFrame(rows)
a.to_csv("figures/fig1a.csv", index=False)

fig, ax = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
for i, (f, title) in enumerate([("U", "Factor U (P=20, F=20)"), ("P", "Factor P (U=100, F=20)")]):
    s = a[a.factor == f]
    ax[i].plot(s.value, s.server_ms_median, "o-")
    ax[i].set_xscale("log")
    ax[i].set_xlabel(f)
    ax[i].set_title(title)
    ax[i].grid(alpha=.3)
ax[0].set_ylabel("Median server time (ms)")
ax[0].set_ylim(bottom=0)
fig.suptitle("Fig 1a - fixed1 (1 instance), 1 concurrent user")
fig.tight_layout()
fig.savefig("figures/fig1a.png", dpi=120)

# Fig 1b : F
rows = [{"F": f, **stats(f"f{f:02d}")} for f in range(5, 101, 5)]
b = pd.DataFrame(rows)
b.to_csv("figures/fig1b.csv", index=False)

fig, ax = plt.subplots(figsize=(7, 4))
ax.plot(b.F, b.server_ms_median, "o-", label="server (Server-Timing)")
ax.plot(b.F, b.client_ms_median, "s-", label="client latency")
ax.set_xlabel("F (followees per user)")
ax.set_ylabel("Median time (ms)")
ax.set_ylim(bottom=0)
ax.set_title("Fig 1b - fixed1, 1 concurrent user, U=120, P=20")
ax.grid(alpha=.3)
ax.legend()
fig.tight_layout()
fig.savefig("figures/fig1b.png", dpi=120)

pd.set_option("display.width", 200)
print(a.drop(columns="dataset").to_string(index=False))
print()
print(b.drop(columns="dataset").to_string(index=False))
