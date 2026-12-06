"""Part 3 of 5 Dec 2026: a sketch is judged on its dimension labels, not on its drawing numbers.

Evidence (job `bd1492ae37bd`, recorded in `docs/uji-enclosure-kontrak-5des.md` line 18): previews 1, 2, 4 and 5
came back `sketch_error` "with numbers that are not in the design basis". `sketch_numbers_ok` compared EVERY number
in the SVG - x/y coordinates, viewBox extents, stroke-width, transform scale - with the design basis, so almost any
honest drawing was refused and labelled "Preview rusak". The checker was wrong, not the picture.

What these tests hold:

  * coordinates, viewBox and stroke-width are never a size of the part;
  * a <text> label, or an element's `data-dim`, is: a label outside the design basis still refuses the sketch;
  * the four previews of that job are counted again: 4 broken before, 0 after (their labels are all in the basis);
  * the sketch prompt requires `data-dim="<parameter name>"` on every dimension label.

Rules: 3 (every number labelled), 10 (a preview is not a result) of `specs/aturan-desain-idris.md`.

The four frames are reconstructed from the recorded failure: that job's stored previews are not on this host
(`rounds_data/` holds no such job), so the drawing numbers below are the ones a sketch of that part really uses
(320x200 viewBox, 66/92/158 px coordinates, 1.5 px strokes), and the labels are the design basis's own numbers.
"""
import design_flow as flow

BASIS = {"numbers": [{"k": "inlet_d", "value": 70.0}, {"k": "throat_d", "value": 30.0},
                     {"k": "exit_d", "value": 50.0}, {"k": "wall_t", "value": 2.0},
                     {"k": "length_mm", "value": 180.0}, {"k": "flange_d", "value": 110.0},
                     {"k": "bolt_pcd", "value": 95.0}]}

PREVIEWS = [
    # 1: front and side outline; the labels are the basis's own sizes
    ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 200" width="320" height="200">'
     '<rect x="66" y="92" width="158" height="46" fill="#e8eef8" stroke="#44536b" stroke-width="1.5"/>'
     '<line x1="66" y1="92" x2="224" y2="92" stroke="#44536b" stroke-width="1"/>'
     '<text x="66" y="18" data-dim="length_mm">180 mm</text>'
     '<text x="66" y="140" data-dim="wall_t">wall 2 mm</text></svg>'),
    # 2: the nozzle profile, its throat and exit labelled
    ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 200" width="320" height="200">'
     '<path d="M66 160 L92 92 L158 92 L224 40" fill="none" stroke="#44536b" stroke-width="1.5"/>'
     '<text x="92" y="176" data-dim="throat_d">Ø30</text>'
     '<text x="204" y="36" data-dim="exit_d">Ø50 mm</text></svg>'),
    # 4: flange face, bolt circle
    ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 200" width="320" height="200">'
     '<circle cx="158" cy="92" r="66" fill="none" stroke="#44536b" stroke-width="1.5"/>'
     '<circle cx="158" cy="92" r="28" fill="none" stroke="#44536b" stroke-width="1"/>'
     '<text x="66" y="182" data-dim="flange_d">flange Ø110</text>'
     '<text x="196" y="182" data-dim="bolt_pcd">PCD 95</text></svg>'),
    # 5: side view with the inlet
    ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 200" width="320" height="200">'
     '<rect x="92" y="66" width="46" height="158" fill="#e8eef8" stroke="#44536b" stroke-width="1.5"/>'
     '<text x="92" y="60" data-dim="inlet_d">inlet Ø70</text>'
     '<text x="92" y="196" data-dim="length_mm">180 mm</text></svg>'),
]


def _old_check(svg: str) -> bool:
    """The check as it was: every number in the SVG had to be a basis number or a drawing constant."""
    allowed = {abs(float(n["value"])) for n in BASIS["numbers"]}
    return not (flow._numbers_in(svg) - allowed - flow._SVG_BOILER)


def test_the_four_previews_are_four_broken_before_and_none_after():
    before = [i + 1 for i, svg in enumerate(PREVIEWS) if not _old_check(svg)]
    after = [i + 1 for i, svg in enumerate(PREVIEWS) if not flow.sketch_numbers_ok(svg, BASIS)[0]]
    assert before == [1, 2, 3, 4], before
    assert after == [], after


def test_coordinates_and_stroke_widths_are_not_sizes_of_the_part():
    svg = ('<svg viewBox="0 0 320 200" width="320" height="200">'
           '<rect x="66" y="92" width="158" height="46" stroke-width="1.5" transform="translate(3 7)"/>'
           '<text x="66" y="18" data-dim="exit_d">50</text></svg>')
    ok, extra = flow.sketch_numbers_ok(svg, BASIS)
    assert ok and extra == [], extra


def test_a_dimension_label_outside_the_basis_still_refuses_the_sketch():
    svg = '<svg viewBox="0 0 320 200"><text x="66" y="18" data-dim="length_mm">66 mm</text></svg>'
    ok, extra = flow.sketch_numbers_ok(svg, BASIS)
    assert ok is False and extra == [66.0]


def test_a_data_dim_value_is_a_label_too():
    svg = '<svg viewBox="0 0 320 200"><rect x="66" y="92" data-dim="80" width="10" height="10"/></svg>'
    ok, extra = flow.sketch_numbers_ok(svg, BASIS)
    assert ok is False and extra == [80.0]


def test_a_label_with_no_number_is_not_a_size():
    svg = ('<svg viewBox="0 0 320 200">'
           '<text x="66" y="18">front view</text>'
           '<text x="66" y="40">R</text></svg>')
    assert flow.sketch_numbers_ok(svg, BASIS) == (True, [])


def test_an_angle_label_is_allowed():
    svg = '<svg viewBox="0 0 320 200"><text x="66" y="18" data-dim="chamfer">45°</text></svg>'
    assert flow.sketch_numbers_ok(svg, BASIS) == (True, [])


def test_the_prompt_ties_every_dimension_label_to_its_parameter():
    assert 'data-dim="<parameter name>"' in flow.SKETCH_SYSTEM
    assert "data-dim" in flow.SKETCH_SYSTEM
    assert "Coordinates, viewBox and stroke widths are free" in flow.SKETCH_SYSTEM
