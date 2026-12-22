// Starting a review from the home page: it sends the pull request's number
// with no message, and opens its chat once saved.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let repos = [madeUpRepo("made-up/tools"), madeUpRepo("made-up/notes")]

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

private let newSession = MadeUp.session("made-up-new")

@MainActor @Test(.timeLimit(.minutes(1))) func aReviewSendsThePullRequestsNumberAndOpensItsChat()
    async
{
    let rig = ActRig(capabilities: ["link", "sessions", "coding"])
    let farEnd = await rig.link.connect()
    let navigation = Navigation()
    let review = QuestionsReviewStart(acts: rig.runner, navigation: navigation)
    #expect(review.repo(in: repos)?.name == "made-up/tools")
    review.pickRepo("made-up/notes")
    #expect(review.repo(in: repos)?.name == "made-up/notes")
    // One no longer listed is let go of.
    #expect(review.repo(in: [madeUpRepo("made-up/other")])?.name == "made-up/other")
    #expect(!review.canStart(repos: repos))
    review.pullTyped = " 42 "
    review.against = "made-up-branch"
    #expect(review.canStart(repos: repos))
    async let sent: Void = review.start(repos: repos)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("code.review"))
    #expect(params(line)["repo"] == .string("made-up/notes"))
    #expect(params(line)["pull"] == .int(42))
    #expect(params(line)["base"] == .string("made-up-branch"))
    await farEnd.write(
        resultLine(callNumber(line), CodeReviewReturns(session: newSession, atPos: 4)))
    await sent
    #expect(navigation.current == .chat(newSession.id))
    #expect(review.pullTyped.isEmpty && review.against == nil)
}

@MainActor @Test func aPullRequestsNumberIsDigitsAboveZeroOnly() {
    let review = QuestionsReviewStart(acts: nil, navigation: Navigation())
    for (typed, number) in [
        ("42", 42), ("042", 42), ("", nil), ("0", nil), ("4 2", nil), ("-4", nil), ("+42", nil),
        ("#42", nil),
        ("\u{0664}\u{0662}", nil),
    ] as [(String, Int?)] {
        review.pullTyped = typed
        #expect(review.pull == number, "\(typed)")
    }
    review.pullTyped = "42"
    #expect(review.canStart(repos: repos))
    #expect(!review.canStart(repos: []))
}
