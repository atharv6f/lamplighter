// The test that a long chat's rows are worked out in time that grows with
// its length, not with its length squared: each run once read every item,
// and a chat of thousands took seconds on every update of its page. On
// Linux this chat took 78 s that way, and takes 0.23 s now.
//
// It counts the processor time of its own thread, not the time on the wall:
// thousands of tests run beside it, and on a busy machine the wait for a
// turn alone once came to more than two seconds.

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

/// The processor time this thread has used so far.
private func timeUsed() -> Duration {
    var now = timespec()
    clock_gettime(CLOCK_THREAD_CPUTIME_ID, &now)
    return .seconds(now.tv_sec) + .nanoseconds(now.tv_nsec)
}

@MainActor @Test func aChatOfEightThousandItemsWorksOutItsRowsWithinTwoSeconds() throws {
    let made = runs(4_000)
    let store = try chatStore(session: sessionJSON(run: nil), items: made.items, runs: made.runs)
    let before = timeUsed()
    let rows = shownRows(store).count
    let took = timeUsed() - before
    // A message, its reply and its line for each run.
    #expect(rows == 12_000)
    #expect(took < .seconds(2), "took \(took)")
}
