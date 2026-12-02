import json
import tempfile
import unittest
from pathlib import Path

from tests.support import Site


def walk(site, aux_min):
    check = unittest.TestCase()
    show_id = site.seed()["showbook_id"]
    book_id = "evening"
    agreement = {"show_id": show_id, "book_id": book_id,
                 "bounds": {"main": [1, 1], "aux": [aux_min, 2]}}
    close = {"show_id": show_id, "book_id": book_id}

    site.play(show_id, "main", "Z8", "m1")
    site.play(show_id, "aux", "A8", "a1")
    site.hold("a1")
    site.discard_press_response(show_id, "C1")
    c1 = site.get("/status", capture_id="C1")
    check.assertEqual(c1["status"], "pending")
    site.play(show_id, "aux", "A8-new", "a2")
    site.hold("a2")
    opened = site.post("/shift-cut", **agreement)
    policy = opened["policy"]
    check.assertIn(policy, ("at_open", "at_seal"))
    fixed_cut = {"main": 1, "aux": 2}
    check.assertEqual(opened["cut"], fixed_cut if policy == "at_open" else None)
    check.assertEqual(site.post("/close", **close, expected=202)["pending"], ["C1"])
    check.assertEqual(site.get("/shift-cut", book_id=book_id), opened)

    site.play(show_id, "main", "Z8", "m2")
    c2_accepted = policy == "at_seal" and aux_min == 1
    if c2_accepted:
        site.discard_press_response(show_id, "C2")
        c2 = site.get("/status", capture_id="C2")
        check.assertEqual(c2["status"], "pending")
    else:
        site.post("/request", show_id=show_id, capture_id="C2", expected=409)
        site.get("/status", capture_id="C2", expected=404)
    check.assertEqual(site.post("/close", **close, expected=202)["pending"], ["C1"])
    site.get("/book", book_id=book_id, expected=404)
    site.restart()
    check.assertEqual(site.post("/shift-cut", **agreement), opened)
    site.post("/close", show_id=show_id, book_id="other", expected=409)
    site.release_report("a1")
    check.assertEqual(site.get("/shift-cut", book_id=book_id), opened)
    site.get("/book", book_id=book_id, expected=404)
    sealed = site.post("/close", **close)
    check.assertEqual(sealed["status"], "sealed")
    book = sealed["book"]
    expected_cut = {"main": 1, "aux": 1} if c2_accepted else fixed_cut
    check.assertEqual(book["cut"], expected_cut)
    display = {screen: [entry["sequence"] for entry in entries]
               for screen, entries in book["display"].items()}
    check.assertEqual(display, {"main": [1], "aux": list(range(1, expected_cut["aux"] + 1))})
    check.assertEqual([item["capture_id"] for item in book["issued"]], ["C1"])
    check.assertEqual(book["mixed"], [])
    original = book["issued"][0]
    check.assertEqual(original["press_id"], c1["press_id"])
    check.assertEqual(original["screens"]["main"]["operation_id"], "m1")
    check.assertEqual(original["screens"]["aux"]["operation_id"], "a1")
    check.assertEqual(site.get("/download", capture_id="C1", screen="aux")["frame_id"], "A8")

    site.restart()
    agreement_now = site.get("/shift-cut", book_id=book_id)
    check.assertEqual((agreement_now["status"], agreement_now["cut"]), ("sealed", expected_cut))
    changed = {**agreement, "bounds": {"main": [1, 1], "aux": [3 - aux_min, 2]}}
    site.post("/shift-cut", **changed, expected=409)
    check.assertEqual(site.get("/book", book_id=book_id), book)
    check.assertEqual(site.post("/close", **close), sealed)
    check.assertEqual(site.post("/request", show_id=show_id, capture_id="C1"), original)

    site.play(show_id, "aux", "A8", "a3")
    if c2_accepted:
        site.release_report("a2")
    settled = site.post("/request", show_id=show_id, capture_id="C2")
    check.assertEqual(settled["status"], "issued")
    check.assertEqual(settled["screens"]["aux"]["operation_id"], "a2" if c2_accepted else "a3")
    if c2_accepted:
        check.assertEqual(settled["press_id"], c2["press_id"])
    site.post("/request", show_id=show_id, capture_id="new-press")
    check.assertEqual(site.get("/book", book_id=book_id), book)
    return {"policy": policy, "bounds": agreement["bounds"], "cut": book["cut"],
            "old_display": display, "old_capture": original["capture_id"],
            "C2_aux_operation": settled["screens"]["aux"]["operation_id"]}


def main():
    with tempfile.TemporaryDirectory(prefix="qinghe-shift-") as directory:
        for aux_min in (1, 2):
            site = Site(Path(directory) / f"shift-{aux_min}.sqlite3")
            site.start()
            try:
                print(json.dumps(walk(site, aux_min), ensure_ascii=False, sort_keys=True))
            finally:
                site.stop()


if __name__ == "__main__":
    main()
