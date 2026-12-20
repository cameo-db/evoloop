"""Score forecasts against what the writer saw, before rounding for display."""
from evoloop import audit
from test_core import Scratch, row, view_of


def forecast(i, score, stated=1., probability=.7, **ref):
    result = row(i, score)
    result["history"].update(forecast={"gain": stated, "probability_better": probability},
                             forecast_reference={"candidate": "C1", "score": .5, **ref})
    return result


class WriterScorecard(Scratch):
    def test_only_lists_can_claim_notes_in_saved_replies(self):
        for followed in (True, "S10", {"S1": True}, ["S10"]):
            self.store.append("calls", dict(role="writer", notes_shown=["S1", "S10"],
                                            output=dict(followed_notes=followed)))
        self.store.append("calls", dict(role="writer", notes_shown=["S1"], output="malformed"))
        notes = audit.scorecard(self.store, view_of())["notes"]
        self.assertEqual(notes["S1"], {"shown_to_calls": 5, "said_followed": 0})
        self.assertEqual(notes["S10"], {"shown_to_calls": 4, "said_followed": 1})

    def test_gain_cutoffs_use_full_precision(self):
        for direction, sign in (("maximize", 1), ("minimize", -1)):
            with self.subTest(direction=direction):
                rows = [forecast(i, .5 + sign * delta, stated=delta) for i, delta in
                        enumerate((-.00004, 0., .00004, .00996, .01, .01004), start=2)]
                view = view_of(row(1, .5, purpose="import"), *rows, direction=direction)
                card = audit.scorecard(self.store, view)["writer"]
                self.assertEqual(card["beat_reference_by_a_noise_floor"], "1 of 6")
                self.assertEqual(card["sign_right"], "6 of 6")
                self.assertEqual([r["gain"] for r in audit.forecasts(view)], [0., 0., 0., 1., 1., 1.])

    def test_writer_units_survive_a_later_noise_change(self):
        c = self.controller()
        parent = dict(row(1, .5, purpose="import"), charge=0.)
        view = view_of(parent)
        request = c.designer.prepare({"mode": "new", "parents": []}, view, c.settings)
        ref = request["forecast_reference"]
        self.assertEqual(ref["noise"], request["context"]["objective"]["noise_floor"])
        child = forecast(2, .515)
        child["history"]["forecast_reference"] = ref
        later = view_of(parent, child)
        later.noise = .02
        self.assertEqual(audit.forecasts(later)[0]["gain"], 1.5)
        self.assertEqual(audit.scorecard(c.store, later)["writer"]["beat_reference_by_a_noise_floor"], "1 of 1")

    def test_rounding_does_not_turn_a_strict_order_into_ties(self):
        view = view_of(*(forecast(i, .5 + .000001 * i, stated=i) for i in range(2, 7)))
        card = audit.scorecard(self.store, view)["writer"]
        self.assertEqual(card["rank_correlation"], 1.)

    def test_negative_forecasts_rank_higher_as_the_chance_of_improvement_rises(self):
        view = view_of(*(forecast(i, .4 + .01 * i, stated=-2., probability=i / 10) for i in range(1, 6)))
        card = audit.scorecard(self.store, view)["writer"]
        self.assertEqual(card["rank_correlation"], 1.)
        self.assertEqual(card["mean_stated_gain"], -2.)


class ProposalRanking(Scratch):
    def test_a_better_forecast_wins_at_equal_novelty(self):
        c = self.controller()
        c.settings["schedule"]["novelty"] = 0.
        for gain, chance, better_gain, better_chance, worth in (
            (-2., .1, -2., .4, -1.8),    # same loss, better chance
            (-4., .05, -1., .3, -3.8),   # smaller loss and better chance
            (2., .1, 2., .4, .2),         # positive forecasts retain their weight
        ):
            with self.subTest(gain=gain, chance=chance):
                proposals = [dict(name=name, blocks={"compute": code},
                                  expected_gain={"gain": g, "probability_better": p})
                             for name, code, g, p in (("first", "x=2", gain, chance),
                                                      ("second", "x=3", better_gain, better_chance))]
                request = dict(mode="new", move="new_approach", source={}, allowed={"compute": "structure"},
                               proposals=proposals)
                run, reason = c.designer.commit(request, c.view(), c.settings)
                self.assertEqual(reason, "")
                self.assertEqual(c.designer.blocks(run["candidate"]), {"compute": "x=3"})
                self.assertEqual(run["history"]["not_chosen"], [{"name": "first", "worth": worth}])
