"""Part 2 of 5 Dec 2026: the contract comes from the reader's features, not only from regexes.

Evidence: the contract was built with regexes over the brief's first paragraph, and they miss sentences they were
not written for - a nozzle's "8 x M6 bolt holes on a Ø95 mm circle" and a brief in Indonesian. Stage 1 already has
Claude reading the brief (#86), so it now names the part's own features too, each with the words it copied.

What these tests hold:

  * a plain nozzle brief gives a contract with 8 M6 holes on a Ø95 mm circle and a flange Ø110 x 8 mm;
  * an Indonesian brief ("pelat 100x60, empat lubang M8 di sudut") gives the same kind of contract;
  * a feature the model made up, or wrote without a quote, is dropped - at the reading and again in the contract;
  * the regexes still run: a feature the reader missed is added, labelled "found by fallback rules";
  * the comparison with a recipe stays deterministic: `brief_contract.compare` decides, the AI never does.

Rules: 2 (Claude reads, the rules are the fallback), 3 (no number or feature nobody stated), 5 (the part is the
features the engineer asked for) of `specs/aturan-desain-idris.md`.
"""
import brief_contract
import design_flow as flow
import feature_recipe

NOZZLE = ("Nozzle from Inconel 718 made by LPBF, 8 x M6 bolt holes on a Ø95 mm circle, flange Ø110 x 8 mm, "
          "throat diameter 30 mm, exit diameter 50 mm, overall length 180 mm, wall 2 mm.")

NOZZLE_READ = {
    "object": "nozzle", "process": "lpbf", "material": "Inconel 718", "shape_class": "revolve",
    "parameters": [
        {"k": "throat_d", "value": 30, "unit": "mm", "quote": "throat diameter 30 mm"},
        {"k": "exit_d", "value": 50, "unit": "mm", "quote": "exit diameter 50 mm"},
        {"k": "length_mm", "value": 180, "unit": "mm", "quote": "overall length 180 mm"},
        {"k": "wall_t", "value": 2, "unit": "mm", "quote": "wall 2 mm"},
        {"k": "bolt_count", "value": 8, "unit": "", "quote": "8 x M6 bolt holes"},
        {"k": "bolt_pcd", "value": 95, "unit": "mm", "quote": "Ø95 mm circle"},
        {"k": "flange_d", "value": 110, "unit": "mm", "quote": "flange Ø110 x 8 mm"},
        {"k": "flange_t", "value": 8, "unit": "mm", "quote": "flange Ø110 x 8 mm"}],
    "features": [
        {"type": "bolt_pattern", "count": 8, "d": "M6", "pcd": 95, "pattern": "circle",
         "quote": "8 x M6 bolt holes on a Ø95 mm circle"},
        {"type": "flange", "d": 110, "t": 8, "quote": "flange Ø110 x 8 mm"}],
    "requested_analyses": ["dfm"],
}

PLATE = "pelat 100×60 mm, tebal 6 mm, aluminium 6061, empat lubang M8 di sudut"

PLATE_READ = {
    "object": "pelat", "process": "cnc", "material": "aluminium 6061", "shape_class": "prismatic",
    "parameters": [
        {"k": "length_mm", "value": 100, "unit": "mm", "quote": "100×60 mm"},
        {"k": "width_mm", "value": 60, "unit": "mm", "quote": "100×60 mm"},
        {"k": "thickness_mm", "value": 6, "unit": "mm", "quote": "tebal 6 mm"}],
    "features": [
        {"type": "hole", "count": 4, "d": "M8", "pattern": "corner", "quote": "empat lubang M8 di sudut"}],
    "requested_analyses": ["dfm"],
}


def test_a_plain_nozzle_brief_gives_its_bolt_circle_and_flange():
    read_out = flow.read(NOZZLE, None, reader=lambda text: NOZZLE_READ)
    assert read_out["read_by"].startswith("claude")
    contract = brief_contract.from_read(read_out)
    assert len(contract["bolt_patterns"]) == 1
    bp = contract["bolt_patterns"][0]
    assert bp["count"] == 8 and bp["d_mm"] == 6.6 and bp["pcd_mm"] == 95, bp
    # The reader named the bolt (M6); the diameter is IDRIS's reading of the hole that bolt needs, and says so.
    assert bp["source"] == "read by claude" and bp["label"] == "assumed" and bp["bolt"] == "M6"
    assert bp["quote"] in NOZZLE
    assert len(contract["flanges"]) == 1
    fl = contract["flanges"][0]
    assert fl["d_mm"] == 110 and fl["t_mm"] == 8, fl
    # a bolt circle is one feature, never eight holes invented from it
    assert all(h.get("x_mm") is None for h in contract["holes"])


def test_an_indonesian_brief_gives_the_same_kind_of_contract():
    read_out = flow.read(PLATE, None, reader=lambda text: PLATE_READ)
    contract = brief_contract.from_read(read_out)
    assert len(contract["patterns"]) == 1
    pat = contract["patterns"][0]
    assert pat["kind"] == "corner" and pat["count"] == 4 and pat["d_mm"] == 9.0, pat
    assert pat["quote"] == "empat lubang M8 di sudut"
    assert contract["pockets"] == 0, "a corner pattern is not a pocket"
    # and the deterministic comparison accepts a recipe that has those four corner holes
    steps = feature_recipe.plate_steps({"length_mm": 100, "width_mm": 60, "thickness_mm": 6},
                                       [{"d_mm": 9.0, "x_mm": -45, "y_mm": -27},
                                        {"d_mm": 9.0, "x_mm": 45, "y_mm": -27},
                                        {"d_mm": 9.0, "x_mm": -45, "y_mm": 27},
                                        {"d_mm": 9.0, "x_mm": 45, "y_mm": 27}])
    verdict = brief_contract.compare(contract, steps, material="aluminium")
    assert verdict["status"] == "ok", verdict["mismatches"]


def test_a_count_written_before_a_size_word_still_counts():
    """"four M6 mounting holes" has a size word between the count and the noun: both the reader's row and the
    fallback rule kept the count, and the contract holds one pattern with four Ø6.6 clearance holes (an M6 bolt
    hole is ISO 273 medium clearance, not Ø6)."""
    brief = "enclosure 100 x 60 x 40 mm, four M6 mounting holes at the corners"
    raw = {"object": "enclosure", "process": None, "material": None, "shape_class": "prismatic",
           "parameters": [], "features": [{"type": "hole", "count": 4, "d": "M6", "pattern": "corner",
                                            "quote": "four M6 mounting holes at the corners"}]}
    read_out = flow.read(brief, None, reader=lambda text: raw)
    assert read_out["features"], read_out["dropped_features"]
    contract = brief_contract.from_read(read_out)
    assert len(contract["patterns"]) == 1, contract["patterns"]
    assert contract["patterns"][0]["count"] == 4 and contract["patterns"][0]["d_mm"] == 6.6


def test_a_feature_the_model_made_up_is_dropped_with_its_reason():
    raw = {**NOZZLE_READ, "features": [
        {"type": "pocket", "count": 2, "quote": "dua saku di sisi dalam"},          # not in the brief
        {"type": "bolt_pattern", "count": 8, "d": 6, "pcd": 95},                    # no quote at all
        {"type": "flange", "d": 110, "t": 12, "quote": "flange Ø110 x 8 mm"}]}       # quote does not hold 12
    read_out = flow.read(NOZZLE, None, reader=lambda text: raw)
    assert read_out["features"] == [], read_out["features"]
    reasons = " ".join(str(d.get("why")) for d in read_out["dropped_features"])
    assert "not in the brief" in reasons and "no quote" in reasons and "does not contain 12" in reasons
    contract = brief_contract.from_read(read_out)
    assert contract["pockets"] == 0
    # The model's flange (d 110, t 12) was dropped because its quote does not hold 12, but the brief does state a
    # flange: the fallback rules read the brief's own "flange Ø110 x 8 mm" and add their row, so dropping an invented
    # feature never loses a real one - and the invented 12 mm thickness never reaches the contract.
    assert len(contract["flanges"]) == 1, contract["flanges"]
    assert (contract["flanges"][0]["d_mm"], contract["flanges"][0]["t_mm"]) == (110, 8)
    assert contract["flanges"][0]["source"] == "found by fallback rules"
    # The model's bolt pattern was dropped (no quote), but the brief does state that circle: the fallback rules add
    # their own row and say so.
    assert len(contract["bolt_patterns"]) == 1, contract["bolt_patterns"]
    assert contract["bolt_patterns"][0]["source"] == "found by fallback rules"


def test_a_feature_the_reader_missed_is_added_by_the_fallback_rules():
    brief = "Enclosure 120 x 80 x 60 mm, satu lubang Ø15 di (20, 25), empat lubang pengikat di sudut."
    raw = {"object": "enclosure", "process": "cnc", "material": "aluminium", "shape_class": "prismatic",
           "parameters": [{"k": "length_mm", "value": 120, "unit": "mm", "quote": "120 x 80 x 60 mm"},
                          {"k": "width_mm", "value": 80, "unit": "mm", "quote": "120 x 80 x 60 mm"},
                          {"k": "height_mm", "value": 60, "unit": "mm", "quote": "120 x 80 x 60 mm"}],
           "features": [{"type": "pocket", "count": 1, "quote": "satu lubang Ø15 di (20, 25)"}]}
    read_out = flow.read(brief, None, reader=lambda text: raw)
    contract = brief_contract.from_read(read_out)
    fallback = [h for h in contract["holes"] if h.get("source") == "found by fallback rules"]
    assert fallback, contract["holes"]
    assert fallback[0]["d_mm"] == 15 and fallback[0]["x_mm"] == 20 and fallback[0]["y_mm"] == 25
    pats = [p for p in contract["patterns"] if p.get("source") == "found by fallback rules"]
    assert pats and pats[0]["count"] == 4


def test_the_reader_features_and_the_regexes_do_not_double_count_the_same_hole():
    read_out = flow.read(PLATE, None, reader=lambda text: PLATE_READ)
    contract = brief_contract.from_read(read_out)
    fifteen = [h for h in contract["holes"]]
    assert fifteen == [], "a corner pattern was written out as holes as well"
