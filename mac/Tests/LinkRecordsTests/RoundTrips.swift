// Every record, read from a made-up sample and written again, gives the same
// JSON. The samples are written by the generator, with every field a record
// has, so a field whose Swift name or type is wrong fails here.

import Foundation
import LinkRecords
import Testing

/// The made-up samples, by each record's Swift name.
private func samples() throws -> [String: Json] {
    let file = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent()
        .appendingPathComponent("samples.json")
    return try JSONDecoder().decode([String: Json].self, from: Data(contentsOf: file))
}

@Test func everyRecordHasASampleAndEverySampleARecord() throws {
    #expect(try samples().keys.sorted() == roundTrips.keys.sorted())
}

@Test func everyRecordGivesBackTheJsonItWasReadFrom() throws {
    var different: [String] = []
    for (name, sample) in try samples().sorted(by: { $0.key < $1.key }) {
        guard let roundTrip = roundTrips[name] else { continue }
        let data = try JSONEncoder().encode(sample)
        let back = try JSONDecoder().decode(Json.self, from: roundTrip(data))
        if back != sample {
            different.append(name)
        }
    }
    #expect(different == [])
}

@Test func everyOtherTypeIsNamed() {
    #expect(!otherTypes.isEmpty)
}
