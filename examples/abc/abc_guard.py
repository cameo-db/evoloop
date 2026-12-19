"""An optional, label-free proposal check for Activity-by-Contact searches."""

from pathlib import Path
import re

import numpy as np


class ABCGuard:
    """Compare normalized predictions using the project's trusted parser and predictor.

    Use one instance per controller with a fixed set of features. Only samples are
    cached. A sample match always triggers a comparison of both full vectors.
    """

    FEATURES = ("a", "dhs", "d", "pl", "hic", "gene")
    ACTIVE = ("designed", "queued", "running", "done")

    def __init__(self, data_path, parse_rule, predict, read_blocks):
        with np.load(data_path, allow_pickle=False) as data:
            self.inputs = {key: data[key] for key in self.FEATURES}
        shape = self.inputs["a"].shape
        if len(shape) != 1 or not shape[0] or any(x.shape != shape for x in self.inputs.values()):
            raise ValueError("Expected nonempty, aligned, one-dimensional ABC features")
        self.parse, self.predict, self.blocks = parse_rule, predict, read_blocks
        self.index = np.linspace(0, shape[0] - 1, min(128, shape[0]), dtype=int)
        self.samples = {}
        self._history = {}

    def add_history(self, run_dir, data_path):
        """Register successful formulas from a prior run after importing any intended seeds.

        Check the previous feature file row by row, then recompute samples with the
        current trusted evaluator. Return the number of newly registered sources.
        """
        from evoloop.store import Store, finite_number, read_json

        run_dir = Path(run_dir)
        if not (run_dir / "runs.jsonl").is_file():
            raise ValueError(f"No run records in {run_dir}")
        with np.load(data_path, allow_pickle=False) as prior:
            for name, current in self.inputs.items():
                if name not in prior:
                    raise ValueError(f"Missing prior ABC feature: {name}")
                old = prior[name]
                if old.dtype != current.dtype or not np.array_equal(old, current, equal_nan=current.dtype.kind in "fc"):
                    raise ValueError(f"Prior ABC feature differs: {name}")

        # Stage the entire run so a broken record cannot leave half its formulas active.
        sources, samples = {}, {}
        for run in Store(str(run_dir)).merged("runs").values():
            perf = run.get("performance") or {}
            if perf.get("status") != "done" or not finite_number(perf.get("score")):
                continue
            cid = run.get("candidate")
            if not isinstance(cid, str) or not re.fullmatch(r"C[0-9]+", cid):
                raise ValueError(f"Invalid prior candidate ID in {run_dir.name}")
            blocks = read_json(run_dir / "candidates" / cid / "blocks.json")
            source = blocks.get("numerator") if isinstance(blocks, dict) else None
            if not isinstance(source, str) or not source.strip():
                raise ValueError(f"Missing prior numerator for {run_dir.name}/{cid}")
            if source in self._history or source in sources:
                continue
            sources[source] = f"{run_dir.name}/{cid}"
            samples[source] = self.vectors(source)[:, self.index]
        self.samples.update(samples)
        self._history.update(sources)
        return len(sources)

    def vectors(self, source):
        rule = self.parse(source)
        with np.errstate(divide="raise", invalid="raise", over="raise"):
            values = np.stack([self.predict(self.inputs, rule, use_hic) for use_hic in (True, False)])
        if values.shape != (2, len(self.inputs["a"])) or not np.isfinite(values).all() or (values < 0).any():
            raise ValueError("Expected one finite, nonnegative prediction per row and contact condition")
        return values

    @staticmethod
    def equal(one, two):
        return np.allclose(one, two, rtol=1e-12, atol=0)

    def _references(self, view):
        # Prefer the local candidate ID when a saved seed is also in the history.
        for cid, candidate in view.cands.items():
            if not any(view.runs[r].get("period", 0) == view.period and
                       view.runs[r]["performance"]["status"] in self.ACTIVE for r in candidate["runs"]):
                continue
            other = (self.blocks(cid) or {}).get("numerator")
            if other:
                yield other, cid
        yield from self._history.items()

    def __call__(self, blocks, view):
        source = blocks.get("numerator")
        if not isinstance(source, str) or not source.strip():
            return "Missing numerator block"
        try:
            vectors = self.vectors(source)
        except (SyntaxError, ValueError, ArithmeticError) as exc:
            return f"ABC parser or input check failed. {exc}"
        sample = vectors[:, self.index]
        for other, cid in self._references(view):
            previous = None
            if other not in self.samples:
                try:
                    previous = self.vectors(other)
                except (SyntaxError, ValueError, ArithmeticError):
                    continue  # A design saved before this check was installed may be invalid.
                self.samples[other] = previous[:, self.index]
            if not self.equal(sample, self.samples[other]):
                continue
            if previous is None:
                previous = self.vectors(other)
            if self.equal(vectors, previous):
                return f"Same normalized predictions as {cid} across all rows in both contact conditions"
        return None
