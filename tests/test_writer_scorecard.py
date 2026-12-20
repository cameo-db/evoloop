"""Score forecasts against what the writer saw, before rounding for display."""
from evoloop import audit
from test_core import Scratch, row, view_of


def forecast(i, score, stated=1., **ref):
    result = row(i, score)
    result["history"].update(forecast={"gain": stated, "probability_better": .7},
                             forecast_reference={"candidate": "C1", "score": .5, **ref})
    return result


class WriterScorecard(Scratch):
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
