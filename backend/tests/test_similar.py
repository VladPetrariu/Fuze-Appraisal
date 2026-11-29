"""Same money, other cars (#28): the premium-make rule, the price label and the safety net."""

import pandas as pd

from app.schemas import ListingDetails
from app.services import appraisal, similar


def ads(make: str, model: str, year: int, price: int, rows: int = 25, body: str = "sedan") -> list[dict]:
    return [{"make": make, "model": model, "year": year, "price_cad": price, "body_type": body}] * rows


TABLE = pd.DataFrame(
    ads("toyota", "corolla", 2014, 13_000)
    + ads("lexus", "es", 2014, 13_000)
    + ads("bmw", "5", 2013, 13_100, rows=40)  # the most listed, so it would come first
    + ads("honda", "accord", 2014, 12_940, rows=30)
)


def test_a_mainstream_car_never_gets_premium_makes():
    cars = similar.similar_cars("Toyota", "Corolla", 2014, 13_000, TABLE)
    assert cars == ["2014 Honda Accord · about $12,900"]


def test_a_premium_car_can_get_premium_makes():
    cars = similar.similar_cars("Lexus", "ES", 2014, 13_000, TABLE)
    assert cars == ["2013 BMW 5 Series · about $13,100", "2014 Honda Accord · about $12,900",
                    "2014 Toyota Corolla · about $13,000"]


def test_the_price_is_the_typical_asking_price_to_the_nearest_100():
    table = pd.DataFrame(ads("toyota", "corolla", 2014, 13_000) + ads("honda", "accord", 2014, 12_449))
    assert similar.similar_cars("Toyota", "Corolla", 2014, 13_000, table) == ["2014 Honda Accord · about $12,400"]


def test_no_year_or_price_gives_no_similar_cars():
    listing = ListingDetails(year=None, make="Toyota", model="Corolla", kilometres=150_000)
    assert appraisal.similar_for(listing, 13_000) == []
    assert appraisal.similar_for(listing.model_copy(update={"year": 2014}), 0) == []


def test_an_error_gives_no_similar_cars(monkeypatch):
    def broken(*args, **kwargs):
        raise KeyError("body_type")

    monkeypatch.setattr(similar, "similar_cars", broken)
    listing = ListingDetails(year=2014, make="Toyota", model="Corolla", kilometres=150_000)
    assert appraisal.similar_for(listing, 13_000) == []
