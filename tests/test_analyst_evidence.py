"""Only replicated, measured observations can become supported lessons."""
import json
from pathlib import Path
from unittest.mock import patch

from evoloop import audit, space, strategist, study
from evoloop.store import Store
from test_core import Scratch, row, view_of


class AnalystEvidence(Scratch):
    def setUp(self):
        super().setUp()
        self.c = self.controller()

    def save(self, run, **blocks):
        directory = Path(self.c.store.dir) / "candidates" / run["candidate"]
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "blocks.json").write_text(json.dumps(blocks))

    def pair(self, first, before=.4, after=.6, *, setting=False):
        parent, child = row(first, before), row(first + 1, after)
        child["history"].update(lineage=parent["history"]["lineage"], parent=parent["id"],
                                change_summary="A claim from the writer")
        for run, value in ((parent, 1), (child, 2)):
            run.update(data_fraction=1, inherited_checkpoint=False, charge=1, job={"id": run["id"]}, variables={})
            run["sources"] = dict(frozen="v1", adapter="a", command="run", model=run["model"])
            if setting:
                run["settings"] = {"config.size": value, "config.offset": first}
                self.save(run, config="PARAMS = %r" % dict(size=value, offset=first))
            else:
                self.save(run, compute="x = %d" % value, other="y = %d" % first)
        return parent, child

    def analyse(self, view, since=0):
        def select(role, system, user, schema, context):
            fact, = context["replicated_changes"]
            selection = dict(status="supported", statement=fact["statement"], evidence=fact["evidence"])
            ids = selection["evidence"]
            return {"lessons": [selection, dict(selection, statement="An invented causal explanation"),
                                dict(selection, evidence=ids[1:]), dict(selection, evidence=ids + ["R999"]),
                                dict(selection, evidence=ids + ids[:1]), dict(selection, status="tentative")]}, {}

        c = self.c
        with patch.object(c.agents.client.backend, "call", side_effect=select):
            assert audit.analyse(c.store, c.agents, c.designer, view, c.settings, since)
        rows = audit.lessons(c.store, view)
        assert [r["status"] for r in rows] == ["supported"] + ["tentative"] * 4
        assert c.store.read("calls")[-1]["output"]["lessons"][3]["evidence"][-1] == "R999"
        return rows[0]

    def test_cross_batch_pairs_shown_in_full_even_below_leaderboard(self):
        old = self.pair(1)
        old[0]["performance"]["test"] = {"private_metric": 200}
        others = [row(i, .9) for i in range(3, 15)]
        view = view_of(*old, *others, *self.pair(15))
        lesson = self.analyse(view, since=15)
        assert "improved" in lesson["statement"] and "x = 1" in lesson["statement"]
        assert "private_metric" not in json.dumps(lesson)
        assert lesson["evidence"] == ["R1", "R2", "R15", "R16"]
        assert set(lesson["evidence"]) <= set(self.c.store.read("calls")[0]["runs_shown"])
        assert [p["lineage"] for p in lesson["comparisons"]] == ["L1", "L15"]

    def test_below_leaderboard_comparisons_link_runs_to_their_saved_designs(self):
        old, current = self.pair(1), self.pair(15)
        view = view_of(*old, *(row(i, .9) for i in range(3, 15)), *current)
        c = self.c
        with patch.object(c.agents, "call", return_value={"lessons": []}) as backend:
            assert audit.analyse(c.store, c.agents, c.designer, view, c.settings, 15)
        context = backend.call_args.args[1]
        assert context["comparison_candidates"] == {"R1": "C1", "R2": "C2", "R15": "C15"}
        assert context["recorded_blocks"] == {r["candidate"]: {"compute": f"x = {n}"}
                                              for pair in (old, current) for n, r in enumerate(pair, 1)}
        assert set(audit.analyst_runs_shown(context)) == {"R1", "R2", "R15", "R16", *(f"R{i}" for i in range(3, 13))}

    def test_writer_and_strategist_cannot_mistake_drafts_for_stored_blocks(self):
        c = self.c
        old, current = self.pair(1)
        current["history"]["change_summary"] = "Discarded draft"
        old["history"]["change_summary"] = "Old description"
        view = view_of(old, current)
        req = dict(allowed={"compute": "structure"}, move="structural_change", mode="local")
        writer = c.designer.context(req, view, c.settings, ["C2"])
        assert writer["parents"][0]["blocks"] == {"compute": "x = 2"}
        assert "Discarded draft" not in json.dumps(writer)
        assert writer["recent"][0]["unverified_writer_summary"] == "Old description"
        assert writer["leaderboard"][1]["unverified_writer_summary"] == "Old description"
        with patch.object(c.agents, "call", return_value={"decisions": []}) as backend:
            strategist.meet(c.store, c.agents, view, c.settings, "review")
        leader = backend.call_args.args[1]["leading_changes"][0]
        assert leader == {"candidate": "C2", "score": .6, "unverified_writer_summary": "Discarded draft"}
        assert current["history"]["change_summary"] == "Discarded draft"

    def test_analyst_sees_the_committed_design_instead_of_a_discarded_draft(self):
        old, current = self.pair(1)
        old["history"]["change_summary"] = "Discarded draft"
        current["history"]["change_summary"] = "Another discarded draft"
        self.save(old, compute="x = 1", private="do not show this")
        self.save(current, compute="x = 2", private="do not show this")
        c = self.c
        with patch.object(c.agents, "call", return_value={"lessons": []}) as backend:
            assert audit.analyse(c.store, c.agents, c.designer, view_of(old, current), c.settings, 1)
        context = backend.call_args.args[1]
        assert context["recorded_blocks"] == {"C1": {"compute": "x = 1"}, "C2": {"compute": "x = 2"}}
        assert "discarded draft" not in json.dumps(context).lower()
        assert "do not show this" not in json.dumps(context)

    def test_analyst_labels_fallback_summaries_and_bounds_the_code_in_one_call(self):
        c = self.c
        runs = [row(i, .1) for i in range(1, 22)]
        for run in runs:
            run["history"]["change_summary"] = "Writer description"
            self.save(run, compute="x" * (1500 if run is runs[0] else 850))
        with patch.object(c.agents, "call", return_value={"lessons": []}) as backend:
            assert audit.analyse(c.store, c.agents, c.designer, view_of(*runs), c.settings, 0)
        context = backend.call_args.args[1]
        assert context["results"][0]["unverified_writer_summary"] == "Writer description"
        assert "C1" not in context["recorded_blocks"] and "C2" in context["recorded_blocks"]
        assert sum(len(json.dumps(b)) for b in context["recorded_blocks"].values()) <= 12000

    def test_analyst_sees_both_sides_of_a_substitution_in_open_blocks_only(self):
        c = self.c
        old, new = self.pair(1)
        self.save(old, compute="score = time + cost + 1e-9", private="hidden = 1")
        self.save(new, compute="score = cost + cost + 1e-8", private="hidden = 2")
        with patch.object(c.agents, "call", return_value={"lessons": []}) as backend:
            assert audit.analyse(c.store, c.agents, c.designer, view_of(old, new), c.settings, 1)
        result, = backend.call_args.args[1]["results"]
        assert "-score = time + cost + 1e-9" in result["parent_diff"]
        assert "+score = cost + cost + 1e-8" in result["parent_diff"]
        assert "hidden" not in result["parent_diff"]

    def test_replicated_losses_and_single_setting_changes_in_minimization(self):
        view = view_of(*self.pair(1, setting=True), *self.pair(3, setting=True), direction="minimize")
        lesson = self.analyse(view)
        assert "worsened" in lesson["statement"] and "config.size" in lesson["statement"]
        assert all(p["gain"] < 0 for p in lesson["comparisons"])

    def test_only_comparable_pairs_are_eligible(self):
        first = self.pair(1)
        for field, value in [("purpose", "baseline"), ("purpose", "import"), ("purpose", "recheck"),
                             ("purpose", "reference"), ("charge", 0), ("period", 1), ("allowance", 20),
                             ("seed", 1), ("variables", {"size": 3}), ("sources.frozen", "v2"),
                             ("sources.adapter", "v2"), ("sources.command", "run -x"), ("job", None),
                             ("data_fraction", .8), ("inherited_checkpoint", True),
                             ("key", "key1"), ("candidate", "C3"), ("history.lineage", "L1"),
                             ("history.mode", "cross"), ("history.second_parent", {"run": "R1"}),
                             ("performance.status", "stopped_early"), ("performance.status", "failed"),
                             ("performance.score", .41), ("performance.score", .3)]:
            with self.subTest(field=field, value=value):
                parent, child = self.pair(3)
                target, _, key = field.rpartition(".")
                (child[target] if target else child)[key] = value
                assert not audit._replications(self.c.store, view_of(*first, parent, child))

    def test_missing_protocol_cannot_verify_even_if_missing_from_every_fit(self):
        runs = [*self.pair(1), *self.pair(3)]
        for run in runs:
            run.pop("sources")
        assert not audit._replications(self.c.store, view_of(*runs))

    def test_matching_summaries_do_not_substitute_for_matching_edits(self):
        first, second = self.pair(1), self.pair(3)
        view = view_of(*first, *second)
        for edit in [dict(compute="x = 3", other="y = 3"), dict(compute="x = 2", other="y = 4"), {}]:
            self.save(second[1], **edit)
            assert not audit._replications(self.c.store, view)

    def test_one_block_can_replicate_an_edit_on_distinct_backgrounds(self):
        def example(first, prefix, after=.6):
            parent, child = self.pair(first, after=after)
            for run, limit in ((parent, 4), (child, 8)):
                self.save(run, compute=f"score = {prefix} (width + {limit})\n")
            return parent, child

        runs = [*example(1, "speed *"), *example(3, "length /")]
        lesson = self.analyse(view_of(*runs))
        assert "width + 4" in lesson["statement"] and "width + 8" in lesson["statement"]
        assert "length" not in lesson["statement"] and "speed" not in lesson["statement"]
        for score in (.395, .405, .41):
            newer = view_of(*runs, *example(5, "offset +", after=score))
            assert audit.lessons(self.c.store, newer)[0]["status"] == "tentative"

    def test_reverse_edits_measure_the_same_preference_and_keep_the_actual_scores(self):
        first, second = self.pair(1), self.pair(3, before=.6, after=.4)
        for pair, names, factor in ((first, ("slow", "fast"), "x"), (second, ("fast", "slow"), "y")):
            for run, name in zip(pair, names):
                self.save(run, compute=f"result = scale * {name}(value) / {factor}")
        runs = [*first, *second]
        lesson = self.analyse(view_of(*runs))
        assert "favored 'scale * fast(value)' over 'scale * slow(value)'" in lesson["statement"]
        forward, reverse = lesson["comparisons"]
        assert forward["gain"] > 0 and reverse["gain"] < 0 and reverse["reversed"]
        assert (reverse["parent"], reverse["child"], reverse["before"], reverse["after"]) == ("R3", "R4", .6, .4)
        opposite, = audit._replications(self.c.store, view_of(*runs, direction="minimize"))
        assert "favored 'scale * slow(value)' over 'scale * fast(value)'" in opposite["statement"]
        for score in (.595, .6, .7):
            second[1]["performance"]["score"] = score
            assert not audit._replications(self.c.store, view_of(*runs))
            assert audit.lessons(self.c.store, view_of(*runs))[0]["status"] == "tentative"

    def test_reverse_confirmation_preserves_a_previous_one_direction_finding(self):
        runs = [*self.pair(3), *self.pair(5)]
        original = self.analyse(view_of(*runs))
        reverse = self.pair(1, before=.6, after=.4)
        reverse[1]["ended"] = 7  # Launched first, completed last.
        for run, value in zip(reverse, (2, 1)):
            self.save(run, compute=f"x = {value}", other="y = 1")
        current = view_of(*runs, *reverse)
        assert audit.lessons(self.c.store, current)[0] == original
        reverse[1]["performance"]["score"] = .7
        assert audit.lessons(self.c.store, view_of(*runs, *reverse))[0]["status"] == "tentative"

    def test_earlier_records_in_run_id_order_remain_verifiable(self):
        runs = [*self.pair(1), *self.pair(3)]
        original = self.analyse(view_of(*runs))
        runs[1]["ended"] = 5
        assert audit.lessons(self.c.store, view_of(*runs))[0] == original

    def test_same_constant_changed_at_different_sites_is_not_a_replication(self):
        first, second = self.pair(1), self.pair(3)
        for pair, field in ((first, "width"), (second, "height")):
            for run, size in zip(pair, (4, 8)):
                self.save(run, compute=f"score = scale * ({field} + {size})")
        assert not audit._replications(self.c.store, view_of(*first, *second))

    def edited_pair(self, first, template, *, reverse=False):
        pair = self.pair(first)
        for run, size in zip(pair, (8, 4) if reverse else (4, 8)):
            self.save(run, compute=template.format(size))
        return pair

    def test_unrelated_fields_calls_and_argument_positions_cannot_replicate(self):
        for a, b in [
            ("left.width = {}", "right.width = {}"),
            ("obj.width = scale * (size + {})", "obj.height = scale * (size + {})"),
            ("config['min'] = scale * (size + {})", "config['max'] = scale * (size + {})"),
            ("train(x, y, {})", "split(x, y, {})"),
            ("fit(a, width={})", "sample(a, width={})"),
            ("first.fit(a, width={})", "second.fit(b, width={})"),
            ("fit(a, alpha=x * (width + {}))", "fit(b, beta=x * (width + {}))"),
            ("fit(a, x, {})", "fit(b, c, x, {})"),
            ("fit(a, width={})  # first", "fit(a, width={})  # second"),
        ]:
            with self.subTest(a=a, b=b):
                runs = [*self.edited_pair(1, a), *self.edited_pair(3, b)]
                assert not audit._replications(self.c.store, view_of(*runs))

    def test_spacing_cannot_hide_conflicting_reverse_edit(self):
        runs = [*self.edited_pair(1, "fit(a, width={})"), *self.edited_pair(3, "fit(b, width={})")]
        self.analyse(view_of(*runs))
        for replacement in ("fit(c, width = 4)", "fit(c,width=4)", "fit(c, width=4)  # narrower"):
            reverse = self.edited_pair(5, "fit(c, width={})", reverse=True)
            self.save(reverse[1], compute=replacement)
            current = view_of(*runs, *reverse)
            assert not audit._replications(self.c.store, current)
            assert audit.lessons(self.c.store, current)[0]["status"] == "tentative"

    def test_assignment_cannot_reuse_the_same_intermediate_design(self):
        runs = [*self.pair(1), *self.pair(3)]
        for run, text in zip(runs, ("score = x", "score = x / cost",
                                    "score=x/cost  # same", "score=x/cost/cost")):
            self.save(run, compute=text)
        assert not audit._replications(self.c.store, view_of(*runs))

    def test_literal_veto_preserves_parentheses_when_precedence_changes(self):
        runs = [*self.edited_pair(1, "score = (width + {}) * x"),
                *self.edited_pair(3, "score = (width + {}) * y"),
                *self.edited_pair(5, "score = (width+{}) + z", reverse=True)]
        assert not audit._replications(self.c.store, view_of(*runs))

    def test_assignment_and_literal_comparisons_cannot_hide_a_reversal(self):
        for multiline in (True, False):
            runs = []
            for i, factor in enumerate(("x", "y", "z")):
                pair = self.pair(2 * i + 1)
                tail = "\nprior_value = 1" if (i < 2) == multiline else "  # prior_value"
                for run, suffix in zip(pair, ("", " / cost") if i < 2 else (" / cost", "")):
                    self.save(run, compute=f"result = {factor} * time{suffix}{tail}")
                runs.extend(pair)
            assert len(audit._replications(self.c.store, view_of(*runs[:4]))) == 1
            assert not audit._replications(self.c.store, view_of(*runs))

    def test_same_operation_on_distinct_complete_expressions(self):
        def example(first, expression, *, factor="cost", score=.6):
            pair = self.pair(first, after=score)
            self.save(pair[0], compute=f"score = {expression}")
            self.save(pair[1], compute=f"score = ({expression}) / (1 + {factor})")
            return pair

        runs = [*example(1, "x + y"), *example(3, "max(p, q)"), *example(5, "z", factor="delay")]
        lesson = self.analyse(view_of(*runs), since=3)
        assert lesson["evidence"] == ["R1", "R2", "R3", "R4"]
        assert "prior_value / (1 + cost)" in lesson["statement"]
        assert "delay" not in lesson["statement"]
        assert audit.lessons(Store(self.c.store.dir), view_of(*runs))[0] == lesson
        assert audit.lessons(self.c.store, view_of(*runs, *example(7, "a * b", score=.39)))[0]["status"] == "tentative"

    def test_matching_an_outer_operation_requires_a_unique_unchanged_operand(self):
        for old, new in [
            ("v = a + b", "v = a + b * weight"),
            ("v = a + b", "v = (a - b) * weight"),
            ("v = a", "v = a + a"),
            ("v = a", "other = normalize(a)"),
            ("v = a", "v = normalize(a)\nx = 1"),
            ("v = a", "v = a * prior_value"),
        ]:
            assert space.expression_edit(old, new) is None
        forward = space.expression_edit("v = a + b", "v = normalize(a + b)")
        reverse = space.expression_edit("v = normalize(a + b)", "v = a + b")
        assert forward and reverse and forward[0] == tuple(reversed(reverse[0]))

    def test_text_fragment_cannot_bypass_disagreement_on_the_same_outer_operation(self):
        runs = []
        for i, name in enumerate(("x", "y", "z")):
            pair = self.pair(2 * i + 1)
            expr = f"{name} * time"
            versions = (expr, f"{expr} / cost") if i < 2 else (f"({expr}) / cost", expr)
            for run, value in zip(pair, versions):
                self.save(run, compute=f"result = {value}")
            runs.extend(pair)
        assert len(audit._replications(self.c.store, view_of(*runs[:4]))) == 1
        assert not audit._replications(self.c.store, view_of(*runs))

    def test_non_python_comments_cannot_become_division_evidence(self):
        self.c.store.block_files["compute"] = "rule.js"
        runs = []
        for i, name in enumerate(("x", "y")):
            pair = self.pair(2 * i + 1)
            for run, suffix in zip(pair, ("", " // increase")):
                self.save(run, compute=f"result = {name}{suffix}")
            runs.extend(pair)
        assert not audit._replications(self.c.store, view_of(*runs))

    def test_line_breaks_cannot_hide_a_reverse_block_change(self):
        self.c.store.block_files["compute"] = "rule.js"
        runs = []
        for i in (1, 3, 5):
            pair = self.pair(i)
            for run, size in zip(pair, ("4", "8") if i < 5 else ("\n 8\n", "\n 4\n")):
                self.save(run, compute=f"fit({size});", other=f"offset = {i}")
            runs.extend(pair)
        assert len(audit._replications(self.c.store, view_of(*runs[:4]))) == 1
        assert not audit._replications(self.c.store, view_of(*runs))

    def test_whole_block_repetition_needs_a_real_difference_elsewhere(self):
        self.c.store.block_files["other"] = "other.py"
        first, second = self.pair(1), self.pair(3)
        for run, value in zip(second, (1, 2)):
            self.save(run, compute=f"x = {value}", other="y=1  # copy")
        assert not audit._replications(self.c.store, view_of(*first, *second))

    def test_new_confirmation_replaces_previous_version_for_readers_only(self):
        runs = [*self.pair(1), *self.pair(3)]
        self.analyse(view_of(*runs))
        current = view_of(*runs, *self.pair(5))
        fact, = audit._replications(self.c.store, current)
        self.c.store.append("knowledge", dict(fact, id="K6", status="supported"))
        lessons = audit.lessons(self.c.store, current)
        assert [l["id"] for l in lessons if l["status"] == "supported"] == ["K6"]
        assert len(lessons) == 5
        assert len(self.c.store.read("knowledge")) == 6
        assert study.build(self.c, current)["experiment"]["conclusions"]["findings"] == [fact["statement"]]

    def test_spacing_alone_cannot_create_a_second_background(self):
        first, second = self.pair(1), self.pair(3)
        for pair, assignment in ((first, "score = scale * "), (second, "score=scale*")):
            for run, size in zip(pair, (4, 8)):
                self.save(run, compute=f"{assignment}(width + {size})")
        assert not audit._replications(self.c.store, view_of(*first, *second))

    def test_fragment_must_be_unique_and_reproduce_the_entire_child(self):
        old, new = "scale * (value + bias)", "scale * (value + 2 * bias)"
        before, after = space.local_edit(old, new)
        assert old.replace(before, after) == new
        assert space.local_edit(new, old) == (after, before)
        assert space.local_edit(old + old, old + new) is None
        assert space.local_edit(old + new, new + new) is None
        assert space.local_edit(old, new.replace("scale", "weight")) is None
        assert space.local_edit(old, new.replace("scale ", "scale  ")) is None
        assert space.local_edit(old, old + " ") is None
        assert space.local_edit("1 + 2", "1 + 3") is None

    def test_fragment_context_stops_at_line_boundaries_and_keeps_numbers_intact(self):
        for tail in ("return speed", "print(length)"):
            assert space.local_edit("size = 4\n" + tail, "size = 8\n" + tail) == ("size = 4", "size = 8")
        assert space.local_edit("cost = 1e-9", "cost = 1e-8") == ("cost = 1e-9", "cost = 1e-8")
        assert space.local_edit("weight = .2", "weight = .3") == ("weight = .2", "weight = .3")
        assert space.local_edit("x = 1\ny = 2", "x = 2\ny = 1") is None
        assert space.local_edit("run(x, 4)", "run(x, 8)") != space.local_edit("size(x, 4)", "size(x, 8)")

    def test_legacy_or_contradicted_lessons_lose_support_without_rewriting_history(self):
        fits = [*self.pair(1), *self.pair(3)]
        record = self.analyse(view_of(*fits))
        store = self.c.store
        store.append("knowledge", dict(id="K7", status="supported", statement="Old claim", evidence=["R1", "R3"]))
        assert audit.lessons(store, view_of(*fits))[-1]["status"] == "tentative"
        assert study.build(self.c, view_of(*fits))["experiment"]["conclusions"]["findings"] == [record["statement"]]
        assert audit.lessons(store, view_of(*fits, *self.pair(5)))[0]["status"] == "supported"
        for newer in [view_of(*fits, *self.pair(5, after=.3)), view_of(*fits, *self.pair(5, after=.405)),
                      view_of(*fits, period=1)]:
            assert not audit._replications(store, newer)
            assert audit.lessons(store, newer)[0]["status"] == "tentative"
            assert not study.build(self.c, newer)["experiment"]["conclusions"]["findings"]
        assert store.read("knowledge")[0] == record
        assert store.read("knowledge")[-1]["status"] == "supported"
