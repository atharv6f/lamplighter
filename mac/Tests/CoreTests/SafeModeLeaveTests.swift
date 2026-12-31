// "Leave safe mode" on the band: with nothing kept the press leaves at once,
// and with anything to choose, or to say, it opens the page.

import LinkRecords
import TestKit
import Testing

@testable import Core

private let nothingKept = MadeUp.status(with: [
    "state": .string("safe_mode"),
    "safe_mode": .object([
        "since": .string("2026-12-09T13:31:00Z"), "kept_messages": .int(0),
    ]),
])

@MainActor private func store(_ status: Status) -> Store {
    let store = Store()
    store.status = status
    return store
}

@MainActor private func onSearch() -> Navigation {
    let navigation = Navigation()
    navigation.open(.search)
    return navigation
}

@MainActor @Test(.timeLimit(.minutes(1))) func withNothingKeptThePressLeavesAndAsksNothing() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = onSearch()
    let leave = SafeModeLeave()
    async let pressed: Void = leave.press(
        acts: rig.runner, store: store(nothingKept), navigation: navigation)
    let line = await sentCall(farEnd)
    #expect(leave.leaving)
    #expect(line["method"] == .string("service.resume"))
    guard case .object(let params) = line["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params["seen"] == .array([]))
    #expect(params["set_aside"] == .array([]))
    await farEnd.write(resultLine(callNumber(line), ServiceResumeReturns(atPos: 9)))
    await pressed
    #expect(navigation.current == .search)
    #expect(!leave.leaving)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMessageThatCameInSinceOpensThePage() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = onSearch()
    let leave = SafeModeLeave()
    async let pressed: Void = leave.press(
        acts: rig.runner, store: store(nothingKept), navigation: navigation)
    let line = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("changed_since_shown", kind: .conflict)))
    await pressed
    #expect(navigation.current == .leaveSafeMode)
    #expect(!leave.leaving)
}

@MainActor @Test func withMessagesKeptOrNoCountThePageOpensAndNothingIsSent() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let kept = MadeUp.status(with: [
        "state": .string("safe_mode"),
        "safe_mode": .object([
            "since": .string("2026-12-09T13:31:00Z"), "kept_messages": .int(1),
        ]),
    ])
    for status in [kept, MadeUp.status("safe_mode")] {
        let navigation = onSearch()
        await SafeModeLeave().press(
            acts: rig.runner, store: store(status), navigation: navigation)
        #expect(navigation.current == .leaveSafeMode)
    }
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test func theReaderOnlyOpensThePage() async {
    let navigation = onSearch()
    await SafeModeLeave().press(acts: nil, store: store(nothingKept), navigation: navigation)
    #expect(navigation.current == .leaveSafeMode)
}
