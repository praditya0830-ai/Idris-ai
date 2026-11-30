"""Rule C (review item E): a sub-assembly is checked the moment its own parts are designed.

A big assembly is built part by part, so the parts of a sub-assembly must not wait for the whole product before
somebody looks at their fit. The check is honest: the shared sizes the plan states are compared and labelled,
a part that is not designed yet is named, and interference in space is `unavailable` because it needs the kernel.
"""
import assembly_ext as ax
import design_rules as R


def _plan(mismatch: bool = False, no_size: bool = False):
    def part(i, name, **dims):
        return {"id": f"p{i}", "name": name, "role": "carries the load", "qty": 1, "dims": dims,
                "sources": {k: "you" for k in dims}, "standard": False}

    ifaces = [{"between": ["p1", "p2"], "kind": "bolted", "params": {} if no_size else {"shaft_d_mm": 20.0},
               "param_sources": {} if no_size else {"shaft_d_mm": "you"}, "source": "you", "unsourced": []},
              {"between": ["p2", "p3"], "kind": "bolted",
               "params": {} if no_size else {"bolt_d_mm": 8.0},
               "param_sources": {} if no_size else {"bolt_d_mm": "standard: ISO 273"}, "source": "",
               "unsourced": []},
              {"between": ["p4", "p5"], "kind": "contact", "params": {"shaft_d_mm": 12.0},
               "param_sources": {"shaft_d_mm": "you"}, "source": "you", "unsourced": []}]
    parts = [part(1, "Hub", shaft_d_mm=20.0), part(2, "Shaft", shaft_d_mm=20.0 if not mismatch else 22.0),
             part(3, "Bearing", bolt_d_mm=8.0), part(4, "Wheel", shaft_d_mm=12.0), part(5, "Axle", shaft_d_mm=12.0),
             part(6, "Stand")]
    return {"parts": parts, "interfaces": ifaces, "frames": [], "sources": {}, "questions": [], "unsourced": []}


def _done(plan):
    return [{**p, "status": "done"} for p in plan["parts"]]


# ------------------------------------------------------------------ the groups
def test_the_subassemblies_are_the_connected_parts_of_the_interface_graph():
    groups = ax.subassembly_groups(_plan())
    ids = sorted(tuple(g["parts"]) for g in groups)
    assert ids == [("p1", "p2", "p3"), ("p4", "p5")], ids
    assert all(len(g["interfaces"]) >= 1 for g in groups)


def test_a_part_on_its_own_is_not_a_subassembly():
    assert all("p6" not in g["parts"] for g in ax.subassembly_groups(_plan()))


# ------------------------------------------------------------------ what the check says
def test_while_a_part_is_missing_the_subassembly_needs_input_and_names_it():
    plan = _plan()
    rows = ax.check_subassemblies(plan, [{**p, "status": "done" if p["id"] != "p3" else "designing"}
                                         for p in plan["parts"]])
    sa = [r for r in rows if "p3" in r["parts"]][0]
    assert sa["state"] == R.NEEDS_INPUT and any("p3" in m for m in sa["missing"])


def test_a_finished_subassembly_compares_the_shared_sizes_with_their_labels():
    plan = _plan()
    rows = ax.check_subassemblies(plan, _done(plan))
    sa = [r for r in rows if "p1" in r["parts"]][0]
    assert sa["state"] == R.RUNNING and sa["fit"] == "ok"
    assert R.unlabelled(sa["numbers"]) == []
    labels = {n["label"] for n in sa["numbers"]}
    assert labels == {R.GIVEN}, "the interface's own source decides the label: 'you' is given, not assumed"
    assert sa["numbers"][0]["value"] == 20.0 and sa["numbers"][0]["unit"] == "mm"


def test_a_part_that_disagrees_with_the_interface_is_a_mismatch():
    plan = _plan(mismatch=True)
    rows = ax.check_subassemblies(plan, _done(plan))
    sa = [r for r in rows if "p1" in r["parts"]][0]
    assert sa["fit"] == "mismatch" and sa["mismatches"][0]["part"] == "p2"
    assert sa["mismatches"][0]["part_value"] == 22.0


def test_interference_is_unavailable_with_its_reason_never_a_pass():
    plan = _plan()
    sa = [r for r in ax.check_subassemblies(plan, _done(plan)) if "p1" in r["parts"]][0]
    assert sa["geometry"]["state"] == R.UNAVAILABLE and "browser" in sa["geometry"]["reason"]


def test_an_interface_with_no_size_to_compare_says_so():
    plan = _plan(no_size=True)
    rows = ax.check_subassemblies(plan, _done(plan))
    sa = [r for r in rows if "p1" in r["parts"]][0]
    assert sa["state"] == R.UNAVAILABLE and "no size to compare" in sa["reason"]


def test_a_standard_sourced_size_is_labelled_computed():
    plan = _plan()
    plan["interfaces"][0]["param_sources"] = {"shaft_d_mm": "standard: ISO 286 h6"}
    sa = [r for r in ax.check_subassemblies(plan, _done(plan)) if "p1" in r["parts"]][0]
    assert sa["numbers"][0]["label"] == R.COMPUTED


def test_a_size_stated_on_the_interface_but_not_on_both_parts_is_reported_not_blocking():
    plan = _plan()
    rows = ax.check_subassemblies(plan, _done(plan))
    sa = [r for r in rows if "p1" in r["parts"]][0]
    assert sa["state"] == R.RUNNING and sa["fit"] == "ok"
    assert sa["uncompared"] and "bolt_d_mm" in sa["uncompared"][0]


# ------------------------------------------------------------------ the job checks as parts finish
def test_the_job_checks_each_subassembly_as_soon_as_its_parts_are_done():
    plan = _plan()
    job = {"id": "j1", "request": "cart", "plan": plan, "parts": [], "events": [], "status": "queued",
           "started": 0, "finished": None, "error": None, "assembly": None, "stopped": None, "provider": None,
           "designer": None, "review": None, "skipped": [], "redesigns": [], "review_gate": True,
           "review_since": None, "paused": False, "resume": None, "stored": 0}
    calls = []

    def designer(prompt, provider=None, context=None):
        calls.append(prompt)
        return {"ok": True, "fidelity": "features", "cad": {"title": "part", "feature_tree": [{"type": "sketch"}]}}

    import tempfile
    import os
    os.environ["IDRIS_ASSEMBLY_DIR"] = tempfile.mkdtemp()
    ax.run_job(job, designer=designer)
    subs = job["subassemblies"]
    assert subs and all(s["state"] in (R.RUNNING, R.NEEDS_INPUT, R.UNAVAILABLE) for s in subs)
    assert [s for s in subs if "p1" in s["parts"]][0]["fit"] == "ok"
    assert any(e["step"] == "subassembly" for e in job["events"]), "the check is logged when it happens"
    assert job["review"]["subassemblies"], "the review gate shows the sub-assembly checks"
    assert job["review"]["can_assemble"] is True


def test_a_mismatched_subassembly_blocks_the_review():
    plan = _plan(mismatch=True)
    job = {"id": "j2", "request": "cart", "plan": plan, "parts": [], "events": [], "status": "queued",
           "started": 0, "finished": None, "error": None, "assembly": None, "stopped": None, "provider": None,
           "designer": None, "review": None, "skipped": [], "redesigns": [], "review_gate": True,
           "review_since": None, "paused": False, "resume": None, "stored": 0}

    def designer(prompt, provider=None, context=None):
        return {"ok": True, "fidelity": "features", "cad": {"title": "part", "feature_tree": [{"type": "sketch"}]}}

    import tempfile
    import os
    os.environ["IDRIS_ASSEMBLY_DIR"] = tempfile.mkdtemp()
    ax.run_job(job, designer=designer)
    assert job["review"]["can_assemble"] is False
    assert job["review"]["blocked_by_subassembly"]
