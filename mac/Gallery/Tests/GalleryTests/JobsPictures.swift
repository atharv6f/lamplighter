// Pictures of the jobs area's own parts, each drawn alone: a job's body on
// the card of a question that proposes it, its check cut, whole, and cut
// with its rest not read, and the body of a question that changes a job.
// Every word is made up.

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
    let zone = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
    let start = "Every plant named must be in plants.md"
    let cut = gardenDraft(check: start, cut: true)
    let whole = gardenDraft(
        check: start + " and due for water this week, by its last watered date.", cut: false)
    let reaches = JobsLine("It'll read files on this Mac and the web, and only write to you.")
    let view = whitePage {
        ExactBox {
            JobsCardBodyDrawn(
                lines: jobsCardLines(cut, zone: zone), reaches: reaches, check: cut.checkText,
                firstLook: nil,
                foot: .showAll, showAll: { _ in })
        }
        ExactBox {
            JobsCardBodyDrawn(
                lines: jobsCardLines(whole, zone: zone), reaches: reaches, check: whole.checkText,
                firstLook: nil,
                foot: .showAll, showAll: { _ in })
        }
        ExactBox {
            JobsCardBodyDrawn(
                lines: jobsCardLines(cut, zone: zone), reaches: reaches, check: cut.checkText,
                firstLook: nil,
                foot: .notRead, showAll: { _ in })
        }
    }
    expectPicture(of: view, width: 640, named: "JobCardBody", in: "jobs")
}

/// The made-up job with another brief and time.
private func gardenJob(brief: String, time: String) -> String {
    """
    {"id": "garden-water", "job_hash": "hash-garden-water",
     "brief": {"source": "you", "cut": false, "unseen": [], "text": \(String(reflecting: brief))},
     "zone": "Europe/London", "reply_place": "mac", "private": true,
     "read_outside": false, "catch_up_hours": 12, "wait_hours": 12,
     "limits": {"steps": 40, "seconds": 1200, "cost": 1000000}, "enabled": true,
     "check": "check-garden-water", "connector_tools": [], "mode": "auto",
     "telling": "always", "times": ["\(time)"], "days": ["sun"]}
    """
}

@Test @MainActor func jobsAChangeOnItsCard() throws {
    let before = gardenJob(brief: "List the plants that are due for water.", time: "18:00")
    let after = gardenJob(
        brief: "List the plants that are due for water. Leave out the cactuses.", time: "09:30")
    let json = """
        {"draft": "draft_garden", "draft_hash": "hash-draft-garden",
         "changed": ["brief", "times"], "job": \(after), "before": \(before),
         "planted": [], "level": "press", "made_at": "2026-12-09T14:10:00Z"}
        """
    let draft = try JSONDecoder().decode(JobDraft.self, from: Data(json.utf8))
    let zone = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
    let view = whitePage {
        ExactBox {
            JobsCardBodyDrawn(
                lines: jobsCardLines(draft, zone: zone), reaches: nil, check: nil, firstLook: nil,
                foot: .showAll, showAll: { _ in })
        }
    }
    expectPicture(of: view, width: 640, named: "JobChangeCard", in: "jobs")
}
