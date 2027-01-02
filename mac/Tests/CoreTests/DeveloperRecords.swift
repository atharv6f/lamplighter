// Made-up records for the developer's pages' tests, each decoded from JSON as
// the service writes it, so a test names only the fields its page reads.

import Core
import Foundation
import LinkRecords
import TestKit

/// A record, decoded from JSON written as the contract writes it.
func developerRecord<Record: Decodable>(_ json: String) throws -> Record {
    try JSONDecoder().decode(Record.self, from: Data(json.utf8))
}

/// A text the app did not write, as the service sends it.
func developerMarked(_ text: String, source: String = "harness") -> String {
    #"{"source": "\#(source)", "text": "\#(text)", "cut": false, "unseen": []}"#
}

/// The owner's zone in the tests: London, which is UTC in December.
let developerZone = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")

/// 2:16 PM on December 9, 2026, in London and in UTC.
let developerNow = Date(timeIntervalSince1970: 1_796_825_760)

/// A run that began at the time given, on December 9, 2026 unless another
/// day is given, of a job when one is named.
func developerRun(
    _ id: String, session: String = "s1", began: String, day: String = "2026-12-09",
    job: String? = nil, steps: Int? = nil
) -> Run {
    var fields: [String: Json] = [
        "started_at": .string("\(day)T\(began):00Z"), "state": .string("ended"),
    ]
    if let job {
        fields["job"] = .object(
            ["job": .string(job), "kept_here": .bool(false), "rehearsal": .bool(false)])
    }
    if let steps {
        fields["totals"] = .object([
            "steps": .int(steps), "tokens_in": .int(0), "tokens_out": .int(0),
            "tool_calls": .int(0), "models": .array([]), "skills": .array([]),
            "moved_up": .bool(false), "cost_at_least": .int(0),
        ])
    }
    return MadeUp.run(id, session: session, with: fields)
}

/// An operation an act started, in the state given, with a result once done.
func developerOperation(
    _ id: String, state: String, result: String? = nil, startedBy: String = "made-up",
    began: String = "14:16"
) throws -> LinkOperation {
    let resultField = result.map { #", "result": \#($0)"# } ?? ""
    return try developerRecord(
        #"{"id": "\#(id)", "state": "\#(state)", "started_by": "\#(startedBy)","#
            + #" "started_at": "2026-12-09T\#(began):00Z"\#(resultField)}"#)
}

/// A store whose operations are these, as a read of them leaves it.
@MainActor func developerStore(holding operations: [LinkOperation]) -> Store {
    let store = Store()
    store.applyRead(
        OperationListReturns(operations: operations, rev: Rev(rawValue: "r"), atPos: 4))
    return store
}
