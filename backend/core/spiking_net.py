"""
CORVUS Spiking Network — STDP Learning Engine.

Implements Spike-Timing Dependent Plasticity (STDP):

  Pre fires BEFORE post:  Δw = +A⁺ · exp(−Δt / τ⁺)   [LTP — strengthen]
  Pre fires AFTER post:   Δw = −A⁻ · exp(−Δt / τ⁻)   [LTD — weaken]
  where Δt = t_post − t_pre

Temporal associations emerge naturally:
  - Concepts that co-occur → strong bidirectional synapses
  - Concepts that reliably PRECEDE others → directed prediction synapses
  - Rarely paired concepts → weights decay toward zero (forgetting)

Additional biology:
  - Homeostatic threshold adaptation (keeps network in sparse-active regime)
  - Multiplicative weight decay (unused synapses weaken over time)
  - Winner-Take-All per step (sparse coding, biologically realistic)
  - Activity trace for online STDP (O(synapses) per event, not O(neurons²))
  - Refractory period (prevents re-entrant loops)
  - Assembly detection (recurring co-activation → named concept clusters)
  - Pattern completion (partial activation → full attractor state)

Storage: local SQLite only. All weights are live and evolve continuously.
No static embeddings. The knowledge IS the weight matrix.
"""

import math
import random
import sqlite3
import json
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

NET_DIR = Path.home() / "Documents" / "CORVUS"
DB_PATH = NET_DIR / "spiking_net.db"

# ── STDP hyperparameters ──────────────────────────────────────────────────────
A_PLUS       = 0.018   # LTP amplitude
A_MINUS      = 0.021   # LTD amplitude (slightly stronger — matches biology)
TAU_PLUS     = 14.0    # LTP time window (in steps)
TAU_MINUS    = 14.0    # LTD time window
TRACE_DECAY  = 0.88    # eligibility trace decay per step (0.88^14 ≈ 0.17)
W_MAX        = 1.0     # ceiling on excitatory weight
W_MIN        = -0.30   # floor (mild inhibition allowed)
W_INIT       = 0.05    # initial weight for new synapses
W_DECAY      = 0.00015 # multiplicative weight decay per step
THRESHOLD    = 0.42    # default firing threshold
HOMEO_RATE   = 0.006   # homeostatic threshold adaptation rate
TARGET_RATE  = 0.08    # target: ~8% of neurons fire per step (sparse coding)
REFRACTORY   = 3       # steps a neuron cannot re-fire after spiking
WTA_K        = 14      # max neurons that fire per step (Winner-Take-All)
STDP_WINDOW  = 22      # how many past steps to search for STDP pairs
NOISE_SIGMA  = 0.04    # Gaussian noise on activation (prevents dead neurons)
ASSEMBLY_W   = 0.42    # min weight to count as an assembly edge
ASSEMBLY_MIN = 3       # min neurons to name an assembly


@dataclass
class Neuron:
    nid: str
    label: str
    threshold: float = THRESHOLD
    pre_trace: float = 0.0    # STDP eligibility trace (pre-synaptic)
    post_trace: float = 0.0   # STDP eligibility trace (post-synaptic)
    activation: float = 0.0   # current membrane potential
    last_fired: int = -9999   # step of last spike
    total_fires: int = 0
    fire_rate: float = 0.0    # exponential moving average of firing rate
    birth_step: int = 0
    source: str = "learned"   # 'seed', 'learned', 'composite'


@dataclass
class Synapse:
    pre: str
    post: str
    weight: float = W_INIT
    update_count: int = 0
    last_step: int = 0


class SpikingNetwork:
    """
    Discrete-event STDP spiking network.

    Each CORVUS event (utterance, observation, command) = one "step".
    Neurons represent concepts. Synapses encode temporal associations.
    The network learns which concepts reliably co-occur or predict each other.
    """

    def __init__(self):
        NET_DIR.mkdir(parents=True, exist_ok=True)
        self._db: Optional[sqlite3.Connection] = None
        self.neurons: dict[str, Neuron] = {}       # nid → Neuron
        self.synapses: dict[tuple, Synapse] = {}   # (pre,post) → Synapse
        self._label_index: dict[str, str] = {}     # normalized_label → nid
        self._out: dict[str, list[str]] = defaultdict(list)   # nid → [post nids]
        self._in: dict[str, list[str]] = defaultdict(list)    # nid → [pre nids]
        self._step: int = 0
        self._fire_history: deque[tuple[int, str]] = deque(maxlen=STDP_WINDOW * WTA_K * 2)
        self._assemblies: dict[str, list[str]] = {}  # assembly_name → [nids]
        self._nid_counter: int = 0
        self._dirty_neurons: set[str] = set()
        self._dirty_synapses: set[tuple] = set()
        self._init_db()
        self._load()

    # ── Persistence ───────────────────────────────────────────────────────────

    def _init_db(self):
        self._db = sqlite3.connect(str(DB_PATH), check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.executescript("""
            CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS neurons (
                nid TEXT PRIMARY KEY,
                label TEXT NOT NULL,
                threshold REAL,
                total_fires INTEGER,
                fire_rate REAL,
                birth_step INTEGER,
                source TEXT
            );
            CREATE TABLE IF NOT EXISTS synapses (
                pre TEXT NOT NULL,
                post TEXT NOT NULL,
                weight REAL NOT NULL,
                update_count INTEGER,
                last_step INTEGER,
                PRIMARY KEY (pre, post)
            );
            CREATE TABLE IF NOT EXISTS assemblies (
                name TEXT PRIMARY KEY,
                members TEXT,
                formed_step INTEGER
            );
            CREATE INDEX IF NOT EXISTS idx_syn_pre ON synapses(pre);
            CREATE INDEX IF NOT EXISTS idx_syn_post ON synapses(post);
        """)
        self._db.commit()

    def _load(self):
        row = self._db.execute("SELECT value FROM meta WHERE key='step'").fetchone()
        self._step = int(row[0]) if row else 0

        row2 = self._db.execute("SELECT value FROM meta WHERE key='nid_counter'").fetchone()
        self._nid_counter = int(row2[0]) if row2 else 0

        for r in self._db.execute("SELECT nid,label,threshold,total_fires,fire_rate,birth_step,source FROM neurons"):
            n = Neuron(nid=r[0], label=r[1], threshold=r[2], total_fires=r[3],
                       fire_rate=r[4], birth_step=r[5], source=r[6])
            self.neurons[n.nid] = n
            self._label_index[self._norm(n.label)] = n.nid

        for r in self._db.execute("SELECT pre,post,weight,update_count,last_step FROM synapses"):
            s = Synapse(pre=r[0], post=r[1], weight=r[2], update_count=r[3], last_step=r[4])
            self.synapses[(r[0], r[1])] = s
            self._out[r[0]].append(r[1])
            self._in[r[1]].append(r[0])

        for r in self._db.execute("SELECT name,members FROM assemblies"):
            self._assemblies[r[0]] = json.loads(r[1])

        print(f"[SpikingNet] Loaded — {len(self.neurons)} neurons, "
              f"{len(self.synapses)} synapses, step={self._step}")

    def _flush(self):
        """Write dirty neurons and synapses to SQLite."""
        if self._dirty_neurons:
            for nid in self._dirty_neurons:
                n = self.neurons.get(nid)
                if n:
                    self._db.execute(
                        "INSERT OR REPLACE INTO neurons VALUES (?,?,?,?,?,?,?)",
                        (n.nid, n.label, n.threshold, n.total_fires, n.fire_rate, n.birth_step, n.source)
                    )
            self._dirty_neurons.clear()

        if self._dirty_synapses:
            for key in self._dirty_synapses:
                s = self.synapses.get(key)
                if s:
                    self._db.execute(
                        "INSERT OR REPLACE INTO synapses VALUES (?,?,?,?,?)",
                        (s.pre, s.post, s.weight, s.update_count, s.last_step)
                    )
            self._dirty_synapses.clear()

        self._db.execute("INSERT OR REPLACE INTO meta VALUES ('step', ?)", (str(self._step),))
        self._db.execute("INSERT OR REPLACE INTO meta VALUES ('nid_counter', ?)", (str(self._nid_counter),))
        self._db.commit()

    # ── Neuron management ─────────────────────────────────────────────────────

    def _norm(self, label: str) -> str:
        return label.lower().strip()

    def get_or_create_neuron(self, label: str, source: str = "learned") -> Neuron:
        key = self._norm(label)
        if key in self._label_index:
            return self.neurons[self._label_index[key]]
        self._nid_counter += 1
        nid = f"n{self._nid_counter:06d}"
        n = Neuron(nid=nid, label=label, birth_step=self._step, source=source)
        self.neurons[nid] = n
        self._label_index[key] = nid
        self._dirty_neurons.add(nid)
        return n

    def get_neuron_by_label(self, label: str) -> Optional[Neuron]:
        nid = self._label_index.get(self._norm(label))
        return self.neurons.get(nid) if nid else None

    # ── Synapse management ────────────────────────────────────────────────────

    def _get_or_create_synapse(self, pre: str, post: str) -> Synapse:
        key = (pre, post)
        if key not in self.synapses:
            s = Synapse(pre=pre, post=post, weight=W_INIT, last_step=self._step)
            self.synapses[key] = s
            self._out[pre].append(post)
            self._in[post].append(pre)
        return self.synapses[key]

    # ── Core step: stimulate → propagate → STDP → homeostasis ────────────────

    def stimulate(self, labels: list[str], strength: float = 0.85, source: str = "input") -> list[str]:
        """
        Inject activation into a set of labeled neurons.
        Creates neurons if they don't exist.
        Returns nids of stimulated neurons.
        """
        nids = []
        for lbl in labels:
            if not lbl:
                continue
            n = self.get_or_create_neuron(lbl, source=source)
            n.activation = min(1.0, n.activation + strength)
            nids.append(n.nid)
        return nids

    def step(self, n_substeps: int = 3) -> list[str]:
        """
        Advance the network by n_substeps of spreading activation.
        Returns the labels of neurons that fired.
        All fired neurons participate in STDP.
        """
        self._step += 1
        fired_this_step: list[str] = []

        # ── Decay traces ──────────────────────────────────────────────────
        for n in self.neurons.values():
            n.pre_trace *= TRACE_DECAY
            n.post_trace *= TRACE_DECAY
            n.activation *= 0.85  # passive membrane decay

        # ── Spreading activation (n_substeps) ────────────────────────────
        for _ in range(n_substeps):
            incoming: dict[str, float] = defaultdict(float)
            for (pre, post), syn in self.synapses.items():
                pre_n = self.neurons.get(pre)
                if pre_n and pre_n.activation > 0.01:
                    incoming[post] += pre_n.activation * syn.weight

            for nid, delta in incoming.items():
                n = self.neurons.get(nid)
                if n:
                    noise = random.gauss(0, NOISE_SIGMA)
                    n.activation = min(1.0, max(0.0, n.activation + delta * 0.6 + noise))

        # ── Winner-Take-All: top-K fire ───────────────────────────────────
        candidates = [
            n for n in self.neurons.values()
            if n.activation >= n.threshold
            and (self._step - n.last_fired) > REFRACTORY
        ]
        candidates.sort(key=lambda n: n.activation, reverse=True)
        winners = candidates[:WTA_K]

        for n in winners:
            n.last_fired = self._step
            n.total_fires += 1
            n.fire_rate = 0.9 * n.fire_rate + 0.1  # EMA
            n.pre_trace += 1.0
            n.post_trace += 1.0
            n.activation = 0.0  # fire → reset
            fired_this_step.append(n.nid)
            self._fire_history.append((self._step, n.nid))
            self._dirty_neurons.add(n.nid)

        # Cooling for neurons that did NOT fire
        for n in self.neurons.values():
            if n.nid not in [w.nid for w in winners]:
                n.fire_rate = 0.9 * n.fire_rate

        # ── STDP update ───────────────────────────────────────────────────
        if fired_this_step:
            self._apply_stdp(fired_this_step)

        # ── Homeostatic threshold adaptation ─────────────────────────────
        for n in self.neurons.values():
            error = n.fire_rate - TARGET_RATE
            n.threshold += HOMEO_RATE * error
            n.threshold = max(0.10, min(0.95, n.threshold))

        # ── Weight decay ──────────────────────────────────────────────────
        if self._step % 5 == 0:
            self._weight_decay()

        # ── Auto-flush every 20 steps ─────────────────────────────────────
        if self._step % 20 == 0:
            self._flush()
            self._detect_assemblies()

        return fired_this_step

    # ── STDP ──────────────────────────────────────────────────────────────────

    def _apply_stdp(self, fired_nids: list[str]):
        """
        Online STDP using eligibility traces.

        When neuron j fires:
          For each incoming synapse (i→j): dw += A+ * pre_trace[i]  (i fired before j → LTP)
          For each outgoing synapse (j→k): dw -= A- * post_trace[k] (k fired before j → LTD)
        """
        for post_nid in fired_nids:
            post_n = self.neurons[post_nid]

            # LTP: strengthen synapses from recently-active pre-neurons
            for pre_nid in self._in.get(post_nid, []):
                pre_n = self.neurons.get(pre_nid)
                if not pre_n or pre_n.pre_trace < 0.001:
                    continue
                key = (pre_nid, post_nid)
                syn = self._get_or_create_synapse(pre_nid, post_nid)
                dw = A_PLUS * pre_n.pre_trace
                syn.weight = min(W_MAX, syn.weight + dw)
                syn.update_count += 1
                syn.last_step = self._step
                self._dirty_synapses.add(key)

            # LTD: weaken synapses to recently-active post-neurons
            for pre_nid in fired_nids:
                if pre_nid == post_nid:
                    continue
                for k_nid in self._out.get(post_nid, []):
                    k_n = self.neurons.get(k_nid)
                    if not k_n or k_n.post_trace < 0.001:
                        continue
                    key = (post_nid, k_nid)
                    if key in self.synapses:
                        syn = self.synapses[key]
                        dw = -A_MINUS * k_n.post_trace * 0.5   # scale down LTD slightly
                        syn.weight = max(W_MIN, syn.weight + dw)
                        syn.last_step = self._step
                        self._dirty_synapses.add(key)

        # Also create new synapses between co-firing neurons (Hebbian seeding)
        for i, pre_nid in enumerate(fired_nids):
            for post_nid in fired_nids[i+1:]:
                if pre_nid == post_nid:
                    continue
                for (p, q) in [(pre_nid, post_nid), (post_nid, pre_nid)]:
                    if (p, q) not in self.synapses and len(self.synapses) < 200_000:
                        s = self._get_or_create_synapse(p, q)
                        s.weight = W_INIT * 2  # seeded above baseline
                        self._dirty_synapses.add((p, q))

    def _weight_decay(self):
        """Multiplicative decay — synapses that aren't used tend toward zero."""
        dead = []
        for key, syn in self.synapses.items():
            if syn.weight > 0:
                syn.weight = max(0.0, syn.weight - W_DECAY * syn.weight)
            elif syn.weight < 0:
                syn.weight = min(0.0, syn.weight + W_DECAY * abs(syn.weight))
            # Prune effectively-zero synapses
            if abs(syn.weight) < 0.005 and syn.update_count < 3:
                dead.append(key)
            else:
                self._dirty_synapses.add(key)

        for key in dead:
            pre, post = key
            self.synapses.pop(key, None)
            try:
                self._out[pre].remove(post)
            except ValueError:
                pass
            try:
                self._in[post].remove(pre)
            except ValueError:
                pass
            if self._db:
                self._db.execute("DELETE FROM synapses WHERE pre=? AND post=?", (pre, post))

    # ── Pattern completion ────────────────────────────────────────────────────

    def complete_pattern(self, seed_labels: list[str], steps: int = 3) -> list[tuple[str, float]]:
        """
        Given seed concepts, propagate activation through the learned weight matrix.
        Returns (label, score) for neurons that fire, excluding seeds.

        Fast path: only touches neurons within 2 hops of seeds.
        Saves/restores only the reachable subgraph, not the full network.
        """
        # ── Find reachable neurons (2-hop neighbourhood) ──────────────────
        seed_nids: set[str] = set()
        for lbl in seed_labels:
            nid = self._label_index.get(self._norm(lbl))
            if nid:
                seed_nids.add(nid)

        reachable: set[str] = set(seed_nids)
        frontier = set(seed_nids)
        for _ in range(2):          # 2 hops
            next_front: set[str] = set()
            for nid in frontier:
                for post in self._out.get(nid, []):
                    if post not in reachable:
                        reachable.add(post)
                        next_front.add(post)
                for pre in self._in.get(nid, []):
                    if pre not in reachable:
                        reachable.add(pre)
                        next_front.add(pre)
            frontier = next_front
            if not frontier:
                break

        if not reachable:
            return []

        # ── Snapshot only reachable neurons ──────────────────────────────
        saved: dict[str, tuple[float, int, float, float]] = {}
        for nid in reachable:
            n = self.neurons[nid]
            saved[nid] = (n.activation, n.last_fired, n.pre_trace, n.post_trace)

        # Seed with high activation
        for nid in seed_nids:
            n = self.neurons[nid]
            n.activation = 0.88
            n.last_fired = self._step - REFRACTORY - 1

        # ── Propagate (subgraph only, no STDP, no DB flush) ──────────────
        all_fired: dict[str, int] = defaultdict(int)
        prev_fired_count = 0

        for _ in range(steps):
            incoming: dict[str, float] = defaultdict(float)
            for nid in reachable:
                n = self.neurons[nid]
                if n.activation < 0.02:
                    continue
                for post in self._out.get(nid, []):
                    if post in reachable:
                        syn = self.synapses.get((nid, post))
                        if syn:
                            incoming[post] += n.activation * syn.weight

            for nid, delta in incoming.items():
                n = self.neurons.get(nid)
                if n:
                    n.activation = min(1.0, max(0.0, n.activation + delta * 0.55))

            # Fire: WTA within subgraph
            candidates = [
                self.neurons[nid] for nid in reachable
                if self.neurons[nid].activation >= self.neurons[nid].threshold
                and (self._step - self.neurons[nid].last_fired) > REFRACTORY
            ]
            candidates.sort(key=lambda n: n.activation, reverse=True)
            winners = candidates[:WTA_K]

            fired_this = 0
            for n in winners:
                if n.nid not in seed_nids:
                    all_fired[n.nid] += 1
                    fired_this += 1
                n.last_fired = self._step
                n.activation = 0.0

            # Early exit if activity has plateaued
            if fired_this == 0 and prev_fired_count == 0:
                break
            prev_fired_count = fired_this

        # ── Restore subgraph state ────────────────────────────────────────
        for nid, (act, lf, pt, pot) in saved.items():
            n = self.neurons.get(nid)
            if n:
                n.activation = act
                n.last_fired = lf
                n.pre_trace = pt
                n.post_trace = pot

        results = sorted(all_fired.items(), key=lambda x: x[1], reverse=True)
        return [(self.neurons[nid].label, count / steps) for nid, count in results if nid in self.neurons]

    def get_active_neurons(self, top_k: int = 20) -> list[Neuron]:
        """Return recently-fired neurons sorted by recency and rate."""
        recent = self._step - STDP_WINDOW
        active = [n for n in self.neurons.values() if n.last_fired >= recent]
        active.sort(key=lambda n: (n.last_fired, n.fire_rate), reverse=True)
        return active[:top_k]

    def get_strong_connections(self, label: str, top_k: int = 8) -> list[tuple[str, float]]:
        """Return labels most strongly connected to the given neuron."""
        nid = self._label_index.get(self._norm(label))
        if not nid:
            return []
        out_syns = [(self.neurons[post].label, self.synapses[(nid, post)].weight)
                    for post in self._out.get(nid, [])
                    if post in self.neurons and abs(self.synapses.get((nid, post), Synapse('','',0)).weight) > 0.1]
        out_syns.sort(key=lambda x: x[1], reverse=True)
        return out_syns[:top_k]

    # ── Assembly detection ────────────────────────────────────────────────────

    def _detect_assemblies(self):
        """
        Find cliques of strongly mutually connected neurons — these represent
        composite concepts / recurring experiential patterns.
        """
        # Build adjacency for strong connections only
        adj: dict[str, set[str]] = defaultdict(set)
        for (pre, post), syn in self.synapses.items():
            if syn.weight >= ASSEMBLY_W:
                adj[pre].add(post)
                adj[post].add(pre)

        # Simple greedy clique finder
        visited: set[str] = set()
        new_assemblies: dict[str, list[str]] = {}

        for nid in sorted(adj, key=lambda n: len(adj[n]), reverse=True):
            if nid in visited:
                continue
            clique = [nid]
            for candidate in adj[nid]:
                if candidate in visited:
                    continue
                if all(candidate in adj[m] for m in clique):
                    clique.append(candidate)
            if len(clique) >= ASSEMBLY_MIN:
                labels = sorted(self.neurons[n].label for n in clique if n in self.neurons)
                name = " · ".join(labels[:3])
                new_assemblies[name] = clique
                visited.update(clique)

        # Persist
        for name, members in new_assemblies.items():
            if name not in self._assemblies:
                self._assemblies[name] = members
                if self._db:
                    self._db.execute(
                        "INSERT OR REPLACE INTO assemblies VALUES (?,?,?)",
                        (name, json.dumps(members), self._step)
                    )
        if new_assemblies and self._db:
            self._db.commit()

    def get_assemblies_for(self, nids: list[str]) -> list[str]:
        """Return names of assemblies that include any of the given nids."""
        nid_set = set(nids)
        return [name for name, members in self._assemblies.items()
                if nid_set.intersection(members)]

    # ── Stats / export ────────────────────────────────────────────────────────

    def stats(self) -> dict:
        if not self.neurons:
            return {"neurons": 0, "synapses": 0, "step": self._step, "assemblies": 0}

        weights = [s.weight for s in self.synapses.values()]
        avg_w = sum(weights) / len(weights) if weights else 0.0
        active = len([n for n in self.neurons.values() if n.last_fired >= self._step - STDP_WINDOW])
        top = sorted(self.neurons.values(), key=lambda n: n.total_fires, reverse=True)[:5]

        return {
            "neurons": len(self.neurons),
            "synapses": len(self.synapses),
            "assemblies": len(self._assemblies),
            "step": self._step,
            "active_recently": active,
            "avg_weight": round(avg_w, 4),
            "top_neurons": [{"label": n.label, "fires": n.total_fires} for n in top],
            "assembly_names": list(self._assemblies.keys())[:10],
        }

    def save(self):
        self._flush()


net = SpikingNetwork()
