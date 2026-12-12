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

/// The owner's zone in the tests: London, which is UTC in December.
let developerZone = DrawingZone(ownerZone: "Europe/London")

/// 14:16 on 9 December 2026, in London and in UTC.
let developerNow = Date(timeIntervalSince1970: 1_796_825_760)
