// Starting a chat on a repository from the home page: working on one sends
// its repository, where the copy starts and the mode with the first
// message; a copy from before is carried on in, privately when it is
// private; and a review sends the pull request's number with no message.
// Each opens its chat once saved, and a refused start keeps what was typed.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private func repo(_ name: String, github: String? = nil) -> Repo {
    Repo(
        name: name, path: "/made-up/\(name)", defaultBranch: "main", github: github,
        testCommand: ["made-up-test"], testSeconds: 60)
}

private func copy(
    _ id: String, private isPrivate: Bool = false, forReview: Bool = false,
    state: CopyState = .ready, heldBy: SessionId? = nil
) -> Copy {
    Copy(
        id: WorkspaceId(rawValue: id), repo: "made-up-tools", state: state, forReview: forReview,
        readOutside: false, private: isPrivate, heldBy: heldBy, sessions: [])
}

private let repos = [repo("made-up-tools", github: "made-up/tools"), repo("made-up-notes")]

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

private let newSession = MadeUp.session("made-up-new")

@MainActor @Test(.timeLimit(.minutes(1))) func workingOnARepositorySendsItsStartAndOpensTheChat()
    async
{
    let rig = ActRig(capabilities: ["link", "sessions", "coding"])
    let farEnd = await rig.link.connect()
    let navigation = Navigation()
    let start = QuestionsCodeStart(acts: rig.runner, navigation: navigation)
    start.pickRepo("made-up-notes")
    start.base = "made-up-branch"
    start.mode = .ask
    start.draft = "Fix the made-up test"
    async let sent: Void = start.send(repos: repos)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("code.start"))
    #expect(params(line)["repo"] == .string("made-up-notes"))
    #expect(params(line)["base"] == .string("made-up-branch"))
    #expect(params(line)["mode"] == .string("ask"))
    #expect(params(line)["private"] == .bool(false))
    #expect(params(line)["text"] == .string("Fix the made-up test"))
    await farEnd.write(
        resultLine(
            callNumber(line),
            CodeStartReturns(
                session: newSession, message: ItemId(rawValue: "made-up-message"), atPos: 4)))
    await sent
    #expect(navigation.current == .chat(newSession.id))
    #expect(start.draft.isEmpty)
    #expect(start.mode == nil && start.base == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPrivateCopyFromBeforeIsCarriedOnInPrivately()
    async
{
    let rig = ActRig(capabilities: ["link", "sessions", "coding"])
    let farEnd = await rig.link.connect()
    let navigation = Navigation()
    let start = QuestionsCodeStart(acts: rig.runner, navigation: navigation)
    start.pickCopy(copy("made-up-copy", private: true))
    #expect(start.isPrivate && start.privateIsHeld)
    start.draft = "Carry on with the made-up fix"
    async let sent: Void = start.send(repos: repos)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("code.carry_on"))
    #expect(params(line)["workspace"] == .string("made-up-copy"))
    #expect(params(line)["private"] == .bool(true))
    await farEnd.write(
        resultLine(
            callNumber(line),
            CodeCarryOnReturns(
                session: newSession, message: ItemId(rawValue: "made-up-message"), atPos: 4)))
    await sent
    #expect(navigation.current == .chat(newSession.id))
    #expect(start.copy == nil && !start.isPrivate)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedStartOnARepositoryKeepsTheDraft() async {
    let rig = ActRig(capabilities: ["link", "sessions", "coding"])
    let farEnd = await rig.link.connect()
    let navigation = Navigation()
    let start = QuestionsCodeStart(acts: rig.runner, navigation: navigation)
    start.draft = "Fix the made-up test"
    async let sent: Void = start.send(repos: repos)
    let line = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("no_such_repo", kind: .invalidInput)))
    await sent
    #expect(navigation.current == .home)
    #expect(start.draft == "Fix the made-up test")
}

@MainActor @Test func theRepositoryPickedIsKeptOnlyWhileListed() {
    let start = QuestionsCodeStart(acts: nil, navigation: Navigation())
    #expect(start.repo(in: repos)?.name == "made-up-tools")
    start.pickCopy(copy("made-up-copy"))
    start.base = "made-up-branch"
    start.pickRepo("made-up-notes")
    #expect(start.repo(in: repos)?.name == "made-up-notes")
    #expect(start.base == nil && start.copy == nil)
    #expect(start.repo(in: [repo("made-up-other")])?.name == "made-up-other")
    #expect(start.repo(in: []) == nil)
}

@Test func onlyAReadyCodingCopyNoRunHoldsIsCarriedOnIn() {
    let copies = [
        copy("made-up-ready"), copy("made-up-review", forReview: true),
        copy("made-up-gone", state: .discarded), copy("made-up-unfinished", state: .unfinished),
        copy("made-up-held", heldBy: SessionId(rawValue: "made-up-session")),
        copy("made-up-odd", state: CopyState(rawValue: "made_up_state")),
    ]
    #expect(questionsCopiesToCarryOn(copies).map(\.id.rawValue) == ["made-up-ready"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReviewSendsThePullRequestsNumberAndOpensItsChat()
    async
{
    let rig = ActRig(capabilities: ["link", "sessions", "coding"])
    let farEnd = await rig.link.connect()
    let navigation = Navigation()
    let review = QuestionsReviewStart(acts: rig.runner, navigation: navigation)
    // A repository with no name on GitHub cannot be reviewed.
    #expect(review.repo(in: repos)?.name == "made-up-tools")
    review.pickRepo("made-up-notes")
    #expect(review.repo(in: repos)?.name == "made-up-tools")
    #expect(!review.canStart(repos: repos))
    review.pullTyped = " 42 "
    review.against = "made-up-branch"
    #expect(review.canStart(repos: repos))
    async let sent: Void = review.start(repos: repos)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("code.review"))
    #expect(params(line)["repo"] == .string("made-up-tools"))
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
    #expect(!review.canStart(repos: [repo("made-up-notes")]))
}
