# Demo: CBMP Bank

The demo has two parts:

- **Part 1, recorded tonight:** three short clips (30–40 seconds each) for the parts that take too long to wait
  for live: (a) Helm, (b) GitOps with Argo CD, and (c) traces and logs. Play them from the slides.
- **Part 2, live (about 3 minutes):** the main point of the project. Kubernetes is an orchestration tool: when
  traffic arrives it adds copies of our service across the machines in the cluster, keeps the bank working,
  and replaces any copy that dies. This also covers (d) autoscaling on custom metrics and (e) dashboards.

Every command runs in a terminal from the `bank-platform` folder. Open a terminal and run this first:

```bash
cd ~/DSO202-final/bank-platform
```

Make the terminal text big enough for the projector: press **Ctrl + Shift + =** a few times (Ctrl + - makes it
smaller again).

## Addresses and sign-in

| What | Address | Sign in |
|---|---|---|
| Bank portal | http://bank.localtest.me/login | Demo customer from `scripts/demo-customers.sh` (see Part 2) |
| Grafana | http://grafana.localtest.me | Username `admin`, password `dso202-admin` |
| Argo CD | http://argocd.localtest.me | Username `admin`, password from the command below |

```bash
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d; echo
```

Type the addresses into the browser's address bar exactly as shown, starting with `http://`. They only work on
this laptop, because the cluster runs here.

---

## Part 1 · Record tonight

Record each clip on its own with any screen recorder (for example OBS). Speed up the waiting parts when
editing.

### Clip 1 · (a) Helm (about 30 s, terminal only)

```bash
helm template cbmp-bank deploy/helm/cbmp-bank | grep '^kind:' | sort | uniq -c
kubectl -n cbmp-bank get deploy,sts
```

**Narration:** "Helm is a packaging tool for Kubernetes. Instead of writing a separate set of files for each of
our 16 services, we wrote one Helm chart: templates plus one settings file. The first command fills in the
templates and counts what they produce: 17 Deployments, which keep our services running, 2 StatefulSets for
the database and etcd, 5 autoscalers and 14 jobs that create the database tables. The second command shows
all of them running in the cluster."

### Clip 2 · (b) GitOps with Argo CD (about 40 s, speed up the wait)

**Set up the browser first:**

1. Open http://argocd.localtest.me and sign in: Username `admin`, Password from the command above.
2. Click the **cbmp-bank** tile. You now see the bank's resource tree.

**Record:** in the terminal, run:

```bash
kubectl -n cbmp-bank get deploy web-portal
sed -i '/^webPortal:/,/replicas:/ s/replicas: 2/replicas: 3/' deploy/helm/cbmp-bank/values.yaml
git commit -m "demo: run 3 copies of the web portal" deploy/helm/cbmp-bank/values.yaml
git push fork main
kubectl -n cbmp-bank get deploy web-portal -w
```

The first line shows READY `2/2`. The last command keeps watching: press **Ctrl + C** once READY shows `3/3`
(about a minute). Then switch to the Argo CD tab and click **HISTORY AND ROLLBACK** in the button row at the
top. The top entry is your commit "demo: run 3 copies of the web portal".

**Narration:** "We never change the cluster by hand. Argo CD runs inside the cluster and keeps it the same as
our GitHub repository. Here I change one setting, the number of web-portal copies from 2 to 3, and push it to
Git. I don't run any deploy command. Argo CD sees the new commit and updates the cluster on its own, and the
history shows which commit was deployed and when. To undo a change, we revert the commit."

**After recording, put it back to 2:**

```bash
git revert --no-edit HEAD && git push fork main
```

### Clip 3 · (c) Traces and logs (about 30 s)

**Set up first:** make some bank activity so there are fresh traces (takes about 20 seconds and must end with
`All 30 checks passed`):

```bash
GW=http://api.localtest.me ./scripts/smoke-test.sh
```

**Record:**

1. Open http://grafana.localtest.me/d/cbmp-logs-traces?orgId=1&from=now-30m&to=now (sign in with `admin` /
   `dso202-admin` if asked).
2. Scroll down to the table **Recent API requests (traces)**.
3. Find a row whose **Name** is `POST /v1/transfers` and click its blue **Trace ID**. The trace opens: a list
   of steps with a coloured bar for how long each took.
4. Click **Related logs** at the top right of the trace. The log lines of this same request appear.

**Narration:** "Every request leaves a trace. This one money transfer went from the gateway to the transfer
service, then to the fraud, account and ledger services, down to each database query, with the time each step
took. One click takes us to the log lines of the same request. Prometheus collects the numbers, Loki stores
the logs and Tempo stores the traces, all shown in Grafana."

---

## Part 2 · Live demo (about 3 minutes)

### Before you start (15 minutes earlier)

**1. Check the cluster and clear old test runs** (in the terminal):

```bash
cd ~/DSO202-final/bank-platform
sudo systemctl stop logstash
kubectl -n argocd get applications
kubectl -n cbmp-bank delete job gateway-load --ignore-not-found
```

All 10 applications must say `Synced` and `Healthy`. If not, see [If something goes wrong](#if-something-goes-wrong).

**2. Prepare the demo customers:**

```bash
cd ~/DSO202-final/bank-platform
GW=http://api.localtest.me ./scripts/demo-customers.sh
```

This creates (or reuses) two customers with identity checks approved and bank accounts opened, and makes sure
the sender has money. It prints what you need, for example:

Keep this output on screen or copy the **receiver's account number** into a note; you need it in Step 3.

**3. Open three browser tabs, in this order:**

*Tab 1 · Bank portal*

**One-time Chrome setting (do this tonight).** The portal's Review, Confirm and Pay buttons need a browser
feature that Chrome only allows on secure pages (HTTPS or `localhost`), and `http://bank.localtest.me` is
neither, so those buttons silently do nothing. Tell Chrome to treat the bank address as secure:

1. Open `chrome://flags/#unsafely-treat-insecure-origin-as-secure` in the address bar.
2. In the text box, type `http://bank.localtest.me`
3. Set the drop-down next to it to **Enabled**.
4. Click **Relaunch** at the bottom. Chrome restarts with your tabs.

(Backup if the setting is not possible, for example on a different browser: run
`kubectl -n cbmp-bank port-forward svc/web-portal 3100:3000` in a second terminal, leave it running, and use
http://localhost:3100/login instead of the address below.)

1. Go to http://bank.localtest.me/login
2. **Email:** `demo.sender@example.com`, **Password:** `Passw0rd!`, then click **Sign in**.
3. The **Overview** page opens and shows the balance (about Nu. 100,000).
4. Click **Transfer** in the menu on the left, so the transfer form is ready for Step 3.

*Tab 2 · Grafana, gateway traffic*

1. Go to http://grafana.localtest.me/d/cbmp-services?orgId=1&from=now-15m&to=now&refresh=10s
2. If asked, sign in with `admin` / `dso202-admin`.
3. This is **CBMP Bank / 2. Services (RED)**. The top row of boxes is what you will point at:
   **Requests / s**, **5xx ratio** (share of failed requests), **p95 latency** (how long almost every request
   takes) and **Gateway pods**. The page refreshes itself every 10 seconds.

*Tab 3 · Grafana, autoscaling*

1. Go to http://grafana.localtest.me/d/cbmp-autoscaling?orgId=1&from=now-15m&to=now&refresh=10s
2. This is **CBMP Bank / 3. Autoscaling & capacity**. You will point at two graphs:
   **Replicas: current vs desired** (how many copies of each service) and
   **Gateway: requests/s per pod (HPA metric, target 10)** (traffic per copy).

**4. Arrange the screen** so you can switch quickly between the terminal and the browser
(**Alt + Tab** switches windows; **Ctrl + 1/2/3** jumps to browser tab 1, 2 or 3).

### Step 1 · The bank at rest (15 s, terminal)

```bash
kubectl -n cbmp-bank get hpa api-gateway
```

**You'll see:** REPLICAS `2`, TARGETS near `0/10`.

**Say:** "This is the API gateway, the front door every request goes through. Right now it runs 2 copies,
called pods, and receives almost no traffic. An autoscaler watches it, and its target is 10 requests per
second per copy."

### Step 2 · Traffic arrives (15 s, terminal)

```bash
kubectl -n cbmp-bank apply -f deploy/loadtest/gateway-load.yaml
```

**You'll see:** `job.batch/gateway-load created`. (If it says `unchanged`, an old run still exists; see
[If something goes wrong](#if-something-goes-wrong).)

**What it does:** starts 3 pods running a load-testing tool called fortio. Each pod sends 20 requests per
second to the gateway for 6 minutes, so together they send 60 requests per second.

**Say:** "Now we send real traffic: three test pods, each sending 20 requests a second, so 60 in total. Our
autoscaling rule says each gateway copy should handle about 10 requests a second, so 60 a second calls for 6
copies instead of 2. Let's see Kubernetes react, and meanwhile check that the bank still works."

### Step 3 · The bank keeps working under load (40 s, browser)

In **Tab 1 (bank portal)**, on the **Transfer** form:

1. **From account:** leave it as the account shown (Main).
2. Make sure the **Account number** button is selected (it is by default).
3. **Beneficiary account number:** enter the receiver's 12-digit account number (`101024600639`, or the one
   the script printed). Either type it, or in the terminal double-click the number to select only the
   digits, copy with **Ctrl + Shift + C** and paste with **Ctrl + V**. Do not copy any spaces with it: the
   box keeps only the first 12 characters, so a space in front cuts off the last digits. Check that the box
   shows all 12 digits and that a green **✓** with the receiver's name appears under it (the name is partly
   hidden for privacy, for example `T***i D***i`). The **Review** button only turns on after that.
4. **Amount (Nu.):** `500`
5. **Reference:** `Demo`
6. Click **Review**, then click **Confirm and send Nu. 500.00**.
7. The result screen shows the heading **Transfer complete**, the amount, and a list called **Saga steps**.

The fraud check holds a transfer for review instead of completing it if it is Nu. 100,000 or more, or if the
same account has made more than 5 transfers in the last 10 minutes. So keep the amount small, and do not
rehearse transfers from the demo sender in the 10 minutes before you present.

**Say:** "Even with 60 requests a second hitting the gateway, a customer's transfer goes through normally. This
list shows each step of a transfer: check the daily limit, run the fraud check, put a hold on the money, post
it to the ledger, and release the hold."

Switch to **Tab 2 (Services)** and point at the top row.

**Say:** "This is the gateway from the outside. Requests per second have jumped to about 60, almost every
request still takes only a few milliseconds, and the failed-request ratio is 0 %."

### Step 4 · Kubernetes scales out (45 s, terminal then browser)

```bash
kubectl -n cbmp-bank get hpa api-gateway
kubectl -n cbmp-bank get pods -l app.kubernetes.io/name=api-gateway -o wide
```

**You'll see:** REPLICAS `6` (or 4–5 if it is still growing) and TARGETS near `10/10`. In the pod list, the
**NODE** column shows the copies on both `worker-node-1` and `worker-node-2`.

**Say:** "Kubernetes noticed each copy was getting far more than 10 requests a second and grew the gateway
from 2 copies to 6, its maximum, all on its own. It also spread them over both worker machines, so losing one
machine would not take the gateway down. That is orchestration: we set the rules, Kubernetes does the work."

Switch to **Tab 3 (Autoscaling)**.

**Say:** "The same thing as graphs. The **Replicas** graph shows the gateway going from 2 to 6 copies. The
**requests per pod** graph shows the traffic now shared out at about 10 requests a second each. We scale on
requests per second, a custom number from Prometheus, not just on CPU."

(Copies added in the last minute show lower numbers at first; that is normal.)

### Step 5 · Kubernetes heals itself (40 s, terminal then browser)

Delete one gateway pod while the traffic is still running:

```bash
kubectl -n cbmp-bank delete $(kubectl -n cbmp-bank get pods -l app.kubernetes.io/name=api-gateway -o name | head -1) --wait=false
kubectl -n cbmp-bank get pods -l app.kubernetes.io/name=api-gateway -w
```

**You'll see:** the first command prints `pod "api-gateway-…" deleted`. The second keeps watching the list:
the deleted pod shows `Terminating` and a new one appears, going from `ContainerCreating` to `1/1 Running`.
Press **Ctrl + C** to stop watching once the new pod is running.

**Say:** "I just killed one copy, as if it had crashed. Kubernetes saw there should be 6, started a new one
straight away, and only sent it traffic once it was ready."

Switch to **Tab 2 (Services)** and point at **5xx ratio**.

**Say:** "The failed-request ratio is still 0 %. In our failure test we killed five different services while
sending 3,000 requests, and all 3,000 succeeded."

### Step 6 · Traffic stops (10 s, terminal)

```bash
kubectl -n cbmp-bank delete -f deploy/loadtest/gateway-load.yaml
```

**You'll see:** `job.batch "gateway-load" deleted`.

**Say:** "When traffic stops, Kubernetes scales back down to 2 copies after about two minutes, so we only use
the resources we need."

---

## If something goes wrong

| Problem | Fix |
|---|---|
| After a reboot, apps are not `Synced`/`Healthy`, or pods crash with `too many open files` | `sudo sysctl -w fs.inotify.max_user_instances=512` then `kubectl -n kube-system delete pod -l k8s-app=kube-proxy`, and wait about 2 minutes |
| A `*.localtest.me` page does not open | Add the names once: `echo "127.0.0.1 bank.localtest.me api.localtest.me grafana.localtest.me argocd.localtest.me mail.localtest.me" \| sudo tee -a /etc/hosts` |
| `apply` says `job.batch/gateway-load unchanged` and nothing scales | An old run still exists: `kubectl -n cbmp-bank delete job gateway-load` and run the apply again |
| HPA TARGETS show `<unknown>` | Wait one minute; the metrics adapter needs a minute of data after a restart |
| **Review** is blue but clicking it does nothing | Chrome is not treating the page as secure. Do the one-time Chrome setting in "Tab 1 · Bank portal", or use the `localhost:3100` backup described there |
| **Review** stays grey, or no ✓ name appears | Clear the account-number box and type the 12 digits by hand (a pasted space cuts off the last digits). Also check the amount is a plain number such as `500` |
| The transfer shows **Held for security review** | The fraud check caught it (too large, or too many recent transfers). Say so — it is the fraud service working — and carry on. Wait 10 minutes before the next transfer from this sender |
| The portal shows "Insufficient funds" | Run `GW=http://api.localtest.me ~/DSO202-final/bank-platform/scripts/demo-customers.sh` again; it tops the sender back up |
| `No such file or directory` for a `./scripts/...` or `deploy/...` path | The terminal is in the wrong folder. Run `cd ~/DSO202-final/bank-platform` and try again |
| Anything else breaks on stage | Do not debug live. Show the matching screenshot from `report/screenshots/` (30, 31, 22) and keep going |
