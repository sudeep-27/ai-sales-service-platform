"""Recommendation engine, Prompt 6 checks: budget boundaries (installed price), empty
catalogue, availability as a hard limit, incompatible and missing attributes, ties,
explanation consistency, roof and shade, camera count, running cost, and configurable
weights."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pytest

from app.ai.recommender import rules
from app.ai.recommender.config import (
    DEFAULT,
    Config,
    from_settings,
    settings_problems,
    to_settings,
    weight_problems,
)
from app.ai.recommender.engine import (
    Candidate,
    CctvNeeds,
    Needs,
    PurifierNeeds,
    Result,
    SolarNeeds,
    recommend,
)
from tests.unit.test_recommender import CCTV, PURIFIERS, SOLAR, cctv, product, purifier, solar

KIT_3 = product("K-3", "100000", solar(3, "On-grid"), warranty=60)


def skus(result: Result) -> list[str]:
    return [r.candidate.sku for r in result.recommendations]


def reasons(result: Result, sku: str) -> tuple[str, ...]:
    return next(e.reasons for e in result.excluded if e.candidate.sku == sku)


class TestBudgetBoundaries:
    NEEDS = SolarNeeds("single", monthly_units=300)

    def run(self, budget: str, kit: Candidate = KIT_3) -> Result:
        return recommend("solar", replace(self.NEEDS, budget=Decimal(budget)), [kit])

    def test_exactly_on_budget_is_fine(self) -> None:
        result = self.run("100000")
        assert skus(result) == ["K-3"]
        assert result.recommendations[0].warnings == ()

    def test_up_to_ten_percent_over_is_shown_with_a_warning(self) -> None:
        result = self.run("90910")  # the price is 9.999% over
        assert skus(result) == ["K-3"]
        assert any("Slightly over your budget" in w for w in result.recommendations[0].warnings)

    def test_more_than_ten_percent_over_is_excluded(self) -> None:
        result = self.run("90900")  # 10.01% over
        assert skus(result) == []
        assert "more than 10% over your budget" in reasons(result, "K-3")[0]

    def test_the_budget_covers_the_installation_too(self) -> None:
        installed = replace(KIT_3, installation_charge=Decimal("15000"))
        result = self.run("104000", installed)  # 100000 + 15000 is 10.6% over
        assert skus(result) == []
        assert "installed (₹1,00,000 + ₹15,000 installation)" in reasons(result, "K-3")[0]
        within = self.run("120000", installed)
        budget = next(f for f in within.recommendations[0].factors if f.key == "budget")
        assert "₹1,15,000 installed" in budget.sentence


class TestEmptyAndNothingFits:
    def test_empty_catalogue(self) -> None:
        result = recommend("purifier", PurifierNeeds("municipal", 3), [])
        assert result.recommendations == ()
        assert result.excluded == ()
        assert result.nearest == ()
        assert result.derived  # the requirement is still worked out and shown

    def test_nothing_fits_shows_the_closest_with_reasons(self) -> None:
        result = recommend("solar", SolarNeeds("single", monthly_units=2000), SOLAR)
        assert result.recommendations == ()
        assert result.nearest
        assert all(e.reasons for e in result.nearest)


class TestAvailability:
    def test_out_of_stock_is_a_hard_limit_by_default(self) -> None:
        gone = replace(KIT_3, sku="K-3-GONE", available=0, price=Decimal("50000"))
        result = recommend("solar", SolarNeeds("single", monthly_units=300), [KIT_3, gone])
        assert skus(result) == ["K-3"]  # the cheaper kit cannot win while out of stock
        assert reasons(result, "K-3-GONE") == ("Out of stock right now",)

    def test_an_organisation_can_show_them_with_a_warning(self) -> None:
        gone = replace(KIT_3, available=0)
        result = recommend(
            "solar",
            SolarNeeds("single", monthly_units=300),
            [gone],
            Config(exclude_out_of_stock=False),
        )
        rec = result.recommendations[0]
        assert any("Out of stock" in w for w in rec.warnings)
        availability = next(f for f in rec.factors if f.key == "availability")
        assert availability.normalised == rules.AVAILABILITY_OUT_OF_STOCK

    def test_made_to_order_is_eligible_but_scores_lower(self) -> None:
        made = replace(KIT_3, sku="K-3-MTO", is_stocked=False, available=0)
        result = recommend("solar", SolarNeeds("single", monthly_units=300), [KIT_3, made])
        assert skus(result) == ["K-3", "K-3-MTO"]
        assert made.availability == "made_to_order"


class TestIncompatibleAndMissingAttributes:
    def test_roof_types_listed_on_the_product_are_respected(self) -> None:
        sloped_only = product(
            "K-3-TILE", "100000", {**solar(3, "On-grid"), "roof_types": ["sloped_tile"]}
        )
        needs = SolarNeeds("single", monthly_units=300, roof_type="metal_sheet")
        result = recommend("solar", needs, [sloped_only, KIT_3])
        assert skus(result) == ["K-3"]  # no roof list: no claim either way
        assert "Not designed for a metal-sheet roof" in reasons(result, "K-3-TILE")

    def test_outdoor_coverage_needs_outdoor_rated_cameras(self) -> None:
        indoor = product("C-IN", "20000", cctv(4, 2, outdoor_rated=False, remote_viewing=True))
        unknown = product("C-UNK", "21000", cctv(4, 2, remote_viewing=True))
        rated = product("C-OUT", "26000", cctv(4, 2, outdoor_rated=True, remote_viewing=True))
        needs = CctvNeeds("home", 600, 1, outdoor=True)
        result = recommend("cctv", needs, [indoor, unknown, rated])
        assert "Cameras are not rated for outdoor use" in reasons(result, "C-IN")
        unk = next(r for r in result.recommendations if r.candidate.sku == "C-UNK")
        assert any("Outdoor (weatherproof) rating is not listed" in w for w in unk.warnings)
        features = {
            r.candidate.sku: next(f for f in r.factors if f.key == "features").normalised
            for r in result.recommendations
        }
        assert features["C-OUT"] > features["C-UNK"]

    def test_missing_running_cost_is_neutral_and_said_out_loud(self) -> None:
        known = product(
            "P-A", "16000", {**purifier("RO+UV", 8, 2000), "annual_maintenance_inr": 2000}
        )
        costly = product(
            "P-B", "16000", {**purifier("RO+UV", 8, 2000), "annual_maintenance_inr": 4000}
        )
        unknown = product("P-C", "16000", purifier("RO+UV", 8, 2000))
        result = recommend("purifier", PurifierNeeds("borewell", 4), [known, costly, unknown])
        cost = {
            r.candidate.sku: next(f for f in r.factors if f.key == "maintenance")
            for r in result.recommendations
        }
        assert cost["P-A"].normalised == 1.0
        assert cost["P-B"].normalised == 0.5
        assert cost["P-C"].normalised == 0.5
        assert cost["P-C"].sentence == "Yearly maintenance cost not listed"
        assert skus(result)[0] == "P-A"


class TestTies:
    def test_equal_scores_are_broken_the_same_way_every_time(self) -> None:
        twin_b = replace(KIT_3, sku="K-3-B")
        twin_a = replace(KIT_3, sku="K-3-A")
        needs = SolarNeeds("single", monthly_units=300)
        first = recommend("solar", needs, [twin_b, twin_a])
        second = recommend("solar", needs, [twin_a, twin_b])
        assert skus(first) == skus(second) == ["K-3-A", "K-3-B"]  # then by SKU
        scores = {r.total_score for r in first.recommendations}
        assert len(scores) == 1

    def test_on_equal_score_and_fit_the_cheaper_installed_price_wins(self) -> None:
        dear = replace(KIT_3, sku="K-3-A", installation_charge=Decimal("5000"))
        cheap = replace(KIT_3, sku="K-3-Z")
        needs = SolarNeeds("single", monthly_units=300, budget=Decimal("200000"))
        result = recommend("solar", needs, [dear, cheap])
        assert skus(result) == ["K-3-Z", "K-3-A"]


class TestExplanations:
    @pytest.mark.parametrize(
        ("category", "needs", "catalogue"),
        [
            ("solar", SolarNeeds("single", monthly_units=300, budget=Decimal("260000")), SOLAR),
            ("cctv", CctvNeeds("shop", 900, 2, outdoor=True), CCTV),
            ("purifier", PurifierNeeds("borewell", 4), PURIFIERS),
        ],
    )
    def test_scores_add_up_and_every_factor_is_explained(
        self, category: str, needs: Needs, catalogue: list[Candidate]
    ) -> None:
        result = recommend(category, needs, catalogue)
        assert result.weights == rules.WEIGHTS[category]
        assert result.config_source == "default"
        for rec in result.recommendations:
            assert [f.key for f in rec.factors] == list(rules.WEIGHTS[category])
            for factor in rec.factors:
                assert 0 <= factor.normalised <= 1
                assert factor.contribution == round(factor.weight * factor.normalised, 4)
                assert factor.sentence.strip()
            assert rec.total_score == round(sum(f.contribution for f in rec.factors), 3)
            assert 0 <= rec.total_score <= 1
            top = sorted(rec.factors, key=lambda f: (-f.contribution, f.key))[0]
            assert rec.headline.startswith(top.sentence)
        ranks = [r.rank for r in result.recommendations]
        assert ranks == list(range(1, len(ranks) + 1))
        totals = [r.total_score for r in result.recommendations]
        assert totals == sorted(totals, reverse=True)


class TestRoofShadeAndCameras:
    def test_shade_reduces_the_usable_roof(self) -> None:
        clear = recommend(
            "solar", SolarNeeds("single", monthly_units=600, roof_area_sqft=400), SOLAR
        )
        shaded = recommend(
            "solar",
            SolarNeeds("single", monthly_units=600, roof_area_sqft=400, shading="partial"),
            SOLAR,
        )
        target = {d.key: d.value for d in clear.derived}["target_kw"]
        shaded_target = {d.key: d.value for d in shaded.derived}["target_kw"]
        assert shaded_target == pytest.approx(target * 0.8)
        assert any("80%" in a for a in shaded.assumptions)

    def test_heavy_shade_warns_on_every_recommendation(self) -> None:
        result = recommend("solar", SolarNeeds("single", monthly_units=300, shading="heavy"), SOLAR)
        assert result.recommendations
        assert all(any("site survey" in w for w in r.warnings) for r in result.recommendations)

    def test_a_stated_camera_count_overrides_the_estimate(self) -> None:
        result = recommend("cctv", CctvNeeds("home", 600, 1, cameras=6), CCTV)
        cameras = next(d for d in result.derived if d.key == "cameras")
        assert cameras.value == 6
        assert cameras.note is not None
        assert "you asked for 6" in cameras.note
        assert all(r.candidate.specifications["channels"] >= 6 for r in result.recommendations)


class TestConfiguration:
    def test_default_weights_are_valid(self) -> None:
        for category in rules.SUPPORTED_CATEGORIES:
            assert weight_problems(category, rules.WEIGHTS[category]) == []

    @pytest.mark.parametrize(
        ("weights", "problem"),
        [
            ({"capacity": 1.0}, "missing factors"),
            ({**rules.SOLAR_WEIGHTS, "colour": 0.0}, "unknown factors"),
            ({**rules.SOLAR_WEIGHTS, "capacity": 0.5}, "add up to 1"),
            ({**rules.SOLAR_WEIGHTS, "capacity": -0.1, "budget": 0.7}, "between 0 and 1"),
            ({**rules.SOLAR_WEIGHTS, "capacity": "high"}, "must be a number"),
        ],
    )
    def test_invalid_weights_are_refused(self, weights: dict[str, object], problem: str) -> None:
        assert any(problem in p for p in weight_problems("solar", weights))

    def test_organisation_weights_change_the_ranking_and_are_recorded(self) -> None:
        price_first = {
            "capacity": 0.05,
            "budget": 0.80,
            "technology": 0.05,
            "warranty": 0.05,
            "brand": 0.0,
            "availability": 0.05,
        }
        config = from_settings({"recommender": {"weights": {"solar": price_first}}})
        assert config.source == "organisation"
        needs = SolarNeeds("single", monthly_units=330)
        default = recommend("solar", needs, SOLAR)
        custom = recommend("solar", needs, SOLAR, config)
        assert custom.weights == price_first
        assert custom.config_source == "organisation"
        assert skus(default)[0] == "S-ON-4KW"  # closest size wins by default
        assert skus(custom)[0] == "S-ON-3KW"  # cheapest per kW wins when price dominates

    def test_invalid_settings_fall_back_to_the_default(self) -> None:
        assert from_settings(None) is DEFAULT
        assert from_settings({"recommender": "yes"}) is DEFAULT
        broken = {"recommender": {"weights": {"solar": {"capacity": 2}}}}
        assert from_settings(broken) is DEFAULT
        shown = from_settings({"recommender": {"exclude_out_of_stock": False}})
        assert shown.exclude_out_of_stock is False
        assert shown.source == "organisation"


class TestStoredSettings:
    def test_only_differences_from_the_defaults_are_stored(self) -> None:
        assert to_settings(dict(rules.WEIGHTS), exclude_out_of_stock=True) is None
        custom = {**rules.SOLAR_WEIGHTS, "capacity": 0.25, "budget": 0.35}
        stored = to_settings({**rules.WEIGHTS, "solar": custom}, exclude_out_of_stock=False)
        assert stored == {"weights": {"solar": custom}, "exclude_out_of_stock": False}
        config = from_settings({"recommender": stored})
        assert config.weights_for("solar") == custom
        assert config.weights_for("cctv") == rules.CCTV_WEIGHTS

    def test_problems_are_reported_per_category(self) -> None:
        problems = settings_problems(
            {"solar": {"capacity": 1.0}, "garden": {}, "cctv": dict(rules.CCTV_WEIGHTS)}
        )
        assert set(problems) == {"solar", "garden"}
        assert problems["garden"] == ["unknown category"]
