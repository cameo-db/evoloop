"""An optional, label-free proposal check for Activity-by-Contact searches."""

import ast
import math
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

    def add_history(self, run_dir, data_path, *, include_proposals=False):
        """Register scored formulas and, optionally, every valid writer proposal.

        Import any intended seeds first. Check the previous feature file row by
        row, then recompute samples with the current trusted evaluator. Return
        the number of newly registered sources, including any new proposals.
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
        store = Store(str(run_dir))
        sources, samples = {}, {}
        for run in store.merged("runs").values():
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
        if include_proposals:
            for source, reference in self._writer_proposals(store, run_dir):
                if source in self._history or source in sources:
                    continue
                try:
                    samples[source] = self.vectors(source)[:, self.index]
                except (SyntaxError, ValueError, ArithmeticError, RecursionError):
                    continue  # Earlier writers may have suggested invalid formulas.
                sources[source] = reference
        self.samples.update(samples)
        self._history.update(sources)
        return len(sources)

    @staticmethod
    def _writer_proposals(store, run_dir):
        """Read complete numerator blocks in reply order. Never run saved code."""
        from evoloop.store import read_json

        for call in store.read("calls"):
            if call.get("role") != "writer" or call.get("error"):
                continue
            aid = call.get("id")
            if not isinstance(aid, str) or not re.fullmatch(r"A[0-9]+(?:_[A-Za-z0-9_-]+)?", aid):
                continue
            path = run_dir / "replies" / f"{aid}.json"
            try:
                reply = read_json(path)
            except RecursionError:
                continue  # Excessively nested JSON.
            proposals = reply.get("proposals") if isinstance(reply, dict) else None
            if not isinstance(proposals, list):
                continue
            for position, proposal in enumerate(proposals, 1):
                if not isinstance(proposal, dict) or proposal.get("edits"):
                    continue  # A diff needs its original parent and cannot be replayed here.
                blocks = proposal.get("blocks")
                if not isinstance(blocks, dict) or set(blocks) != {"numerator"}:
                    continue
                source = blocks["numerator"]
                if isinstance(source, str) and source.strip():
                    yield source, f"{run_dir.name}/replies/{path.name}#{position}"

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

    @staticmethod
    def refusal_feedback(blocks, reason):
        """Give a writer an arithmetic variant to avoid, never a raw reply or error."""
        if not isinstance(reason, str) or not isinstance(blocks, dict):
            return None
        if reason.startswith(("Same normalized predictions as ", "an exact copy of ")) or reason == "duplicate predictions":
            label = "duplicate predictions"
        elif reason.startswith("ABC parser or input check failed.") or reason == "invalid formula":
            label = "invalid formula"
        else:
            return None
        source = blocks.get("numerator")
        if not isinstance(source, str) or len(source) > 512:
            return None
        try:
            body = ast.parse(source).body
        except (SyntaxError, ValueError, RecursionError):
            return None
        if len(body) != 1 or not isinstance(body[0], ast.Assign):
            return None
        stmt = body[0]
        if len(stmt.targets) != 1 or not isinstance(stmt.targets[0], ast.Name) or stmt.targets[0].id != "num":
            return None
        # Reconstruct only this example's arithmetic, even if a caller's parser
        # accepts a broader language. Allow slightly overlong rejected variants.
        for i, node in enumerate(ast.walk(stmt.value), 1):
            if i > 64:
                return None
            if isinstance(node, ast.Name) and node.id in ("a", "c", "d", "dhs", "sqrt", "log1p"):
                continue
            if isinstance(node, ast.Constant) and type(node.value) in (int, float) and len(str(node.value)) <= 16 \
                    and math.isfinite(node.value):
                continue
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("sqrt", "log1p") \
                    and len(node.args) == 1 and not node.keywords:
                continue
            if not isinstance(node, (ast.Load, ast.BinOp, ast.Add, ast.Mult, ast.Div)):
                return None
        variant = ast.unparse(stmt)
        if len(variant) <= 200:
            return {"reason": label, "blocks": {"numerator": variant}}
        return None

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
