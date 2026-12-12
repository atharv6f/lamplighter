// Made-up jobs records for the jobs area's tests, each decoded from a small
// JSON object through the link's own decoder, so a record a test makes is one
// the service could send. A test names only the fields it cares about.

import Foundation
import LinkRecords

/// Builders of made-up jobs records.
enum JobsMadeUp {
    /// A job that is on, runs every day at 14:15 in London, and is next due
    /// at the time given.
    static func job(_ id: String, _ fields: [String: Json] = [:]) -> Job {
        record(jobBase, fields.merging(["id": .string(id)]) { given, _ in given })
    }
}

private let markedText =
    #"{"source": "you", "text": "Made-up words of a job.", "cut": false, "unseen": []}"#

private let jobBase = """
    {"job_hash": "made-up-hash", "brief": \(markedText), "times": ["14:15"],
     "zone": "Europe/London", "reply_place": "mac", "private": false, "read_outside": false,
     "catch_up_hours": 12, "wait_hours": 12,
     "limits": {"steps": 40, "seconds": 1200, "cost": 1000000}, "enabled": true,
     "check": "made-up-check", "connector_tools": [], "mode": "auto", "telling": "always",
     "next_due": "2026-12-10T14:15:00Z"}
    """

/// The base object, written as JSON, with the fields given laid over it,
/// decoded as a record.
private func record<Record: Decodable>(_ base: String, _ fields: [String: Json]) -> Record {
    let object = decoded([String: Json].self, from: Data(base.utf8))
    return decoded(Record.self, from: encode(object.merging(fields) { _, given in given }))
}

private func encode(_ value: some Encodable) -> Data {
    do {
        return try JSONEncoder().encode(value)
    } catch {
        preconditionFailure("A made-up record did not encode")
    }
}

private func decoded<Value: Decodable>(_: Value.Type, from data: Data) -> Value {
    do {
        return try JSONDecoder().decode(Value.self, from: data)
    } catch {
        preconditionFailure("A made-up record did not decode")
    }
}
