// The test that a long chat's rows are worked out in time that grows with
// its length, not with its length squared: each run once read every item,
// and a chat of thousands took seconds on every update of its page. On
// Linux this chat took 78 s that way, and takes 0.23 s now.

import Core
import Foundation
import LinkRecords
import Testing

/// Made-up runs, each a message and its reply, `r0` to `r<count - 1>`.
private func runs(_ count: Int) -> (items: [String], runs: [String]) {
    let items = (0..<count).flatMap { number in
        [
            messageJSON("m\(number)", "made-up ask \(number)", run: "r\(number)"),
            replyJSON("y\(number)", run: "r\(number)"),
        ]
    }
    let runs = (0..<count).map { runJSON("r\($0)", fields: endedDone) }
    return (items, runs)
}

@MainActor @Test func aChatOfEightThousandItemsWorksOutItsRowsWithinTwoSeconds() throws {
    let made = runs(4_000)
    let store = try chatStore(session: sessionJSON(run: nil), items: made.items, runs: made.runs)
    let clock = ContinuousClock()
    var rows = 0
    let took = clock.measure { rows = shownRows(store).count }
    // A message, its reply and its line for each run.
    #expect(rows == 12_000)
    #expect(took < .seconds(2), "took \(took)")
}
