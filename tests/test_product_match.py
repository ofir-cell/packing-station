"""Typed words against the catalog: the product an invoice put in comes first."""
import time
from product_match import similar, suggest, words


def P(sku, name, oh=0, bc=None): return dict(sku=sku, name=name, barcode=bc, on_hand=oh)


CAT = [P("1", "GLO That Glo Serum Deluxe, 5ml (Unboxed)", 90), P("NB-1", "Glo 5ml serum", -3), P("2", "GLO That Glo Serum 30ml", 40),
       P("3", "Verona Shower Gel 50 ml", 12), P("4", "Verona Dabber 5 ml", 0, "0361234000019"), P("5", "", 7), P("6", "Night Cream", 3)]
skus = lambda q, **k: [r["sku"] for r in suggest(CAT, q, **k)]


def test_words_in_any_order_and_the_size_has_to_fit():
    assert skus("serum glo 5 ml")[:2] == ["NB-1", "1"]              # the same words first, then the one from the invoice
    assert skus("glo serum 5ml deluxe")[0] == "1"
    assert suggest(CAT, "Glo serum 5ml")[-1]["sku"] == "2"          # another size ranks last
    assert words("Crème 5 ML & Oil") == ["crème", "5ml", "oil"]


def test_ounces_and_milliliters_are_the_same_size():
    cat = [P("a", "Verona Crystal 0.17 Oz EDT"), P("b", "Verona Crystal 3.4 oz"), P("c", "Verona Crystal 15ml")]
    top = lambda q: suggest(cat, q)[0]["sku"]
    assert (top("verona crystal 5ml"), top("verona crystal 100ml"), top("verona crystal .5oz")) == ("a", "b", "c")


def test_a_typo_still_finds_it():
    assert skus("VERRONA SHOWR GEL")[0] == "3" and skus("veronna dabber")[0] == "4"


def test_a_code_finds_its_product_and_nonsense_finds_nothing():
    assert skus("0361234000019")[0] == "4" and skus("6")[0] == "6"
    assert skus("zzzz qqqq") == [] and skus("") == [] and skus("  ,, ") == []


def test_an_invoice_line_finds_the_product_named_from_a_photo():
    got = lambda n: [r["sku"] for r in similar(CAT, n)]
    assert got("GLO That Glo Serum Deluxe 5 ml, unboxed, brand new") == ["NB-1", "1"]      # the one below zero first
    assert "2" not in got("GLO Glo Serum 5ml") and got("Something else entirely") == []


def test_a_big_catalog_is_quick():
    cat = [P(str(i), "Brand%d Product%d Lip Oil %dml" % (i % 300, i, i % 50), i) for i in range(6000)]
    t = time.time(); assert suggest(cat, "brnad12 lip oyl 5ml", 8); assert time.time() - t < 2
