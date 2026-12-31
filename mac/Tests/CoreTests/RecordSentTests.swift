// "What the model was sent": each part under a heading by its role and its
// writer, the long fixed text closed until asked, and the calls before and
// after bounded by the run.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private func sent() throws -> RecordSentReturns {
    try developerRecord(
        #"{"model": "made-up-local", "config": "8873a0c4e91b", "tools": ["read_file"],"#
            + #" "removed": [\#(developerMarked("Older text was cut."))], "at_pos": 3,"#
            + #" "parts": [{"role": "system", "cached": true, "text": \#(developerMarked("rules"))},"#
            + #" {"role": "user", "cached": false, "text": \#(developerMarked("hi", source: "you"))}]}"#
    )
}

@Test func eachPartIsHeadedByItsRoleAndItsWriter() {
    #expect(recordSentHeading(role: "system", source: .harness) == "System text")
    #expect(recordSentHeading(role: "user", source: .you) == "Your message")
    #expect(
        recordSentHeading(role: "user", source: .harness)
            == "Lamplighter's own text, sent in your turn")
    #expect(
        recordSentHeading(role: "user", source: .outside) == "Outside text, sent in your turn")
    #expect(recordSentHeading(role: "assistant", source: .model) == "The model's own earlier turn")
    #expect(recordSentHeading(role: "tool", source: .outside) == "A tool's result")
    #expect(
        recordSentHeading(role: "made_up_later", source: .harness)
            == "A part of a kind this app does not know")
}

@Test func theRequestKeepsItsPartsInOrderAndClosesTheSystemText() throws {
    let request = recordSentRequest(try sent())
    #expect(request.parts.map(\.heading) == ["System text", "Your message"])
    #expect(request.parts.map(\.startsHidden) == [true, false])
    #expect(request.parts.map(\.cached) == [true, false])
    #expect(request.config == RecordText("8873a0c4e91b", look: .mono))
    #expect(request.tools == [RecordText("read_file", look: .mono)])
    #expect(request.removed.map(\.text) == ["Older text was cut."])
}

@Test func theCallsBeforeAndAfterAreBoundedByTheRun() throws {
    let run = RunGetReturns(run: developerRun("r1", began: "09:00", steps: 3), atPos: 3)
    let state = { (step: Int, read: ReadState<RunGetReturns>) in
        recordSentState(
            step: step, run: read, sent: .loading, sessions: [:], now: developerNow,
            zone: developerZone)
    }
    #expect(state(1, .loaded(run)).earlier == nil)
    #expect(state(1, .loaded(run)).later == 2)
    #expect(state(3, .loaded(run)).later == nil)
    #expect(state(3, .loaded(run)).earlier == 2)
    // Until the run is read, only the call before is offered.
    #expect(state(2, .loading).later == nil)
    #expect(state(2, .loading).earlier == 1)
    #expect(state(2, .loading).run == nil)
    #expect(state(2, .loaded(run)).run?.when == "today 9:00 AM")
}

@Test func theRunsTraceIsALinkOnceItsAddressPassesAndTheWhyNotOtherwise() throws {
    let settings: SettingsGetReturns = try developerRecord(
        #"{"settings": {"day_follows_zone": true, "default_mode": "auto", "default_thinking": "normal", "default_answers": "normal","#
            + #" "notices_to_phone": false, "trace_port": 6006, "trace_viewer_up": true},"#
            + #" "rev": "r1", "at_pos": 3}"#)
    let found = RecordTraceReturns(address: "http://127.0.0.1:6006/projects/made-up", atPos: 3)
    guard case .link(let link) = recordSentTrace(.loaded(found), settings: .loaded(settings))
    else {
        Issue.record("no link")
        return
    }
    #expect(link.checked != nil)
    // The viewer is down: the service's words say why there is no trace.
    let why = MarkedText(
        text: "The viewer does not answer.", source: .harness, unseen: [], cut: false)
    #expect(
        recordSentTrace(
            .loaded(RecordTraceReturns(whyNot: why, atPos: 3)), settings: .loaded(settings))
            == .none(why))
    // Until both reads are in, nothing is offered.
    #expect(recordSentTrace(.loading, settings: .loaded(settings)) == nil)
    #expect(recordSentTrace(.loaded(found), settings: .loading) == nil)
}
