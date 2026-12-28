// A press that opens a trace in Phoenix: what the service is asked for, what
// the browser is given, and what is said when nothing opened.

import Core
import LinkRecords
import TestKit
import Testing

private let run = RunId(rawValue: "r1")
private let address = "http://127.0.0.1:6006/redirects/spans/0123456789abcdef"
private let settingsFile = "/made-up/lamplighter.toml"

/// One press, answered with this result, and what the service was asked.
@MainActor private func pressed(
    _ place: TracePlace, answer: @escaping @Sendable (Int) -> [UInt8],
    opener: OpenList = OpenList(settingsFile: settingsFile), press: TracePress = TracePress()
) async -> (asked: [String: Json], press: TracePress) {
    let rig = LoaderRig(capabilities: ["link", "sessions", "run_record", "developer"])
    let farEnd = await rig.connect()
    async let opening: Void = press.open(
        place, of: run, port: 6006, client: rig.client, opener: opener)
    let asked = await sentCall(farEnd)
    #expect(press.opening)
    // What the press before came to is not said while this one looks.
    #expect(press.problem == nil)
    await farEnd.write(answer(callNumber(asked)))
    await opening
    #expect(!press.opening)
    return (asked, press)
}

private func answered(
    _ address: String?, whyNot: MarkedText? = nil
) -> @Sendable (Int) -> [UInt8] {
    { resultLine($0, RecordTraceReturns(address: address, whyNot: whyNot, atPos: 1)) }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPressOpensThePageOfWhatWasPressed() async {
    for (place, params) in [
        (TracePlace.run, ["run": Json.string("r1")]),
        (.modelCall(2), ["run": .string("r1"), "step": .int(2)]),
        (.toolCall(ItemId(rawValue: "st1")), ["run": .string("r1"), "item": .string("st1")]),
    ] {
        let opener = OpenList(settingsFile: settingsFile)
        let (asked, press) = await pressed(place, answer: answered(address), opener: opener)
        #expect(asked["method"] == .string("record.trace"))
        #expect(asked["params"] == .object(params))
        #expect(await opener.opened == [address])
        #expect(press.problem == nil)
    }
}

/// One press that opens a whole chat, answered with this result.
@MainActor private func pressedChat(
    answer: @escaping @Sendable (Int) -> [UInt8], opener: OpenList
) async -> (asked: [String: Json], press: TracePress) {
    let rig = LoaderRig(capabilities: ["link", "sessions", "run_record", "developer"])
    let farEnd = await rig.connect()
    let press = TracePress()
    async let opening: Void = press.open(
        chat: SessionId(rawValue: "s1"), port: 6006, client: rig.client, opener: opener)
    let asked = await sentCall(farEnd)
    await farEnd.write(answer(callNumber(asked)))
    await opening
    return (asked, press)
}

private func chatAnswered(
    _ address: String?, whyNot: MarkedText? = nil
) -> @Sendable (Int) -> [UInt8] {
    { resultLine($0, SessionTraceReturns(address: address, whyNot: whyNot, atPos: 1)) }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPressOnAChatOpensItsOwnPage() async {
    // The shape of the page's address, with the "=" its ids may end in.
    let page = "http://127.0.0.1:6006/projects/UHJvamVjdDoy/sessions/UHJvamVjdFNlc3Npb246MQ=="
    let opener = OpenList(settingsFile: settingsFile)
    let (asked, press) = await pressedChat(answer: chatAnswered(page), opener: opener)
    #expect(asked["method"] == .string("session.trace"))
    #expect(asked["params"] == .object(["session": .string("s1")]))
    #expect(await opener.opened == [page])
    #expect(press.problem == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChatWithNoPageSaysTheServicesReason() async {
    let why = MarkedText(
        text: "Made up: it isn't there.", source: .harness, unseen: [], cut: false)
    let opener = OpenList(settingsFile: settingsFile)
    let (_, press) = await pressedChat(answer: chatAnswered(nil, whyNot: why), opener: opener)
    #expect(press.problem == .said(why))
    #expect(await opener.opened == [])
}

@MainActor @Test(.timeLimit(.minutes(1))) func theServicesReasonIsSaidWhenThereIsNoPage() async {
    let why = MarkedText(
        text: "Made up: Phoenix is not running.", source: .harness, unseen: [], cut: false)
    let opener = OpenList(settingsFile: settingsFile)
    let (_, press) = await pressed(.run, answer: answered(nil, whyNot: why), opener: opener)
    #expect(press.problem == .said(why))
    #expect(await opener.opened == [])
    // The next press starts afresh.
    _ = await pressed(.run, answer: answered(address), opener: opener, press: press)
    #expect(press.problem == nil)
    #expect(await opener.opened == [address])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusalIsSaidInItsOwnWords() async {
    let (_, press) = await pressed(
        .run, answer: { refusalLine($0, kind: "unknown", reason: "no_such") })
    guard case .said(let words) = press.problem else {
        Issue.record("nothing said: \(String(describing: press.problem))")
        return
    }
    #expect(words.text == "made-up")
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAddressThatIsNotPhoenixsIsNeverOpened() async {
    let opener = OpenList(settingsFile: settingsFile)
    let (_, press) = await pressed(
        .run, answer: answered("http://127.0.0.1:6007/redirects/traces/ab"), opener: opener)
    #expect(await opener.opened == [])
    #expect(press.problem == .words("Couldn't open Phoenix in your browser."))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLinkThatIsDownIsSaid() async {
    let press = TracePress()
    await press.open(
        .run, of: run, port: 6006, client: LoaderRig().client,
        opener: OpenList(settingsFile: settingsFile))
    #expect(press.problem == .words("Couldn't get the trace. Try again in a moment."))
    #expect(!press.opening)
}
