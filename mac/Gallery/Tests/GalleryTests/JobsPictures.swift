// Pictures of the jobs area's own parts, each drawn alone: a job's body on
// the card of a question that proposes it: with its links and its check
// cut, then whole, then cut with its rest not read. Every word is made up.

import Core
import Design
import Foundation
import LinkRecords
import SwiftUI
import Testing

@testable import Screens

/// A drafted job, its check given, cut or whole.
private func gardenDraft(check: String, cut: Bool) -> JobDraft {
    let whole = cut ? #", "whole": {"id": "made-up-blob", "bytes": 900}"# : ""
    let json = """
        {"draft": "draft_garden", "draft_hash": "hash-draft-garden", "changed": [],
         "job": {"id": "garden-water", "job_hash": "hash-garden-water",
           "brief": {"source": "you", "cut": false, "unseen": [],
             "text": "List the plants in work/garden/plants.md that are due for water this week."},
           "zone": "Europe/London", "reply_place": "mac", "private": true,
           "read_outside": false, "catch_up_hours": 12, "wait_hours": 12,
           "limits": {"steps": 40, "seconds": 1200, "cost": 1000000}, "enabled": true,
           "check": "check-garden-water", "connector_tools": [], "mode": "auto",
           "telling": "always", "times": ["18:00"], "days": ["sun"],
           "next_due": "2026-12-13T18:00:00Z"},
         "check_text": {"source": "model", "text": \(String(reflecting: check)),
           "cut": \(cut), "unseen": []\(whole)},
         "planted": [{"name": "A plant that is not in the file", "wrong": true, "caught": true},
           {"name": "The plants due this week", "wrong": false, "caught": true}],
         "strength": "verifies", "level": "strong", "made_at": "2026-12-09T14:10:00Z"}
        """
    do {
        return try JSONDecoder().decode(JobDraft.self, from: Data(json.utf8))
    } catch {
        preconditionFailure("The made-up draft reads: \(error)")
    }
}

@Test @MainActor func jobsTheBodyOnItsCard() {
    let zone = DrawingZone(ownerZone: "Europe/London")
    let start = "Every plant named must be in plants.md"
    let cut = gardenDraft(check: start, cut: true)
    let whole = gardenDraft(
        check: start + " and due for water this week, by its last watered date.", cut: false)
    let view = whitePage {
        ExactBox {
            JobsCardBodyDrawn(
                lines: jobsCardLines(cut, zone: zone), check: cut.checkText, firstLook: nil,
                foot: .showAll, openDraft: {}, showAll: { _ in })
        }
        ExactBox {
            JobsCardBodyDrawn(
                lines: jobsCardLines(whole, zone: zone), check: whole.checkText, firstLook: nil,
                foot: .showAll, openDraft: nil, showAll: { _ in })
        }
        ExactBox {
            JobsCardBodyDrawn(
                lines: jobsCardLines(cut, zone: zone), check: cut.checkText, firstLook: nil,
                foot: .notRead, openDraft: nil, showAll: { _ in })
        }
    }
    expectPicture(of: view, width: 640, named: "JobCardBody", in: "jobs")
}
