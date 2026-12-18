// Leaving safe mode from the page of waiting messages: each way of leaving
// sends `service.resume` with the ids of exactly the messages the page drew,
// the page goes home once the service took it, and a refusal keeps the page.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let drawn = [ItemId(rawValue: "itm_made_up_1"), ItemId(rawValue: "itm_made_up_2")]

/// A page that drew two waiting messages.
private let page = SafeModeResumeState(
    heading: "2 messages are waiting", messages: [], inSafeMode: true,
    runThem: ServiceResumeParams(setAside: [], seen: drawn),
    setThemAside: ServiceResumeParams(setAside: drawn, seen: drawn))

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

private let drawnIds: Json = .array([.string("itm_made_up_1"), .string("itm_made_up_2")])

/// Navigation that has the resume page open, so going home shows.
@MainActor private func onThePage() -> Navigation {
    let navigation = Navigation()
    navigation.open(.search)
    return navigation
}

@MainActor @Test(.timeLimit(.minutes(1))) func runningThemSendsTheDrawnIdsAndGoesHome() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = onThePage()
    let resume = SafeModeResume(acts: rig.runner, navigation: navigation)
    async let pressed: Void = resume.runThem(page)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("service.resume"))
    #expect(params(line)["set_aside"] == .array([]))
    #expect(params(line)["seen"] == drawnIds)
    await farEnd.write(resultLine(callNumber(line), ServiceResumeReturns(atPos: 9)))
    await pressed
    #expect(navigation.current == .home)
    #expect(!navigation.canGoBack)
    #expect(resume.settingAside == false)
}

@MainActor @Test(.timeLimit(.minutes(1))) func settingThemAsideSendsTheDrawnIdsAsBoth() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = onThePage()
    let resume = SafeModeResume(acts: rig.runner, navigation: navigation)
    async let pressed: Void = resume.setThemAside(page)
    let line = await sentCall(farEnd)
    #expect(params(line)["set_aside"] == drawnIds)
    #expect(params(line)["seen"] == drawnIds)
    await farEnd.write(resultLine(callNumber(line), ServiceResumeReturns(atPos: 9)))
    await pressed
    #expect(navigation.current == .home)
    #expect(resume.settingAside == true)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aMessageKeptSinceThePageWasDrawnKeepsThePage() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = onThePage()
    let resume = SafeModeResume(acts: rig.runner, navigation: navigation)
    async let pressed: Void = resume.runThem(page)
    let line = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(
            callNumber(line), madeUpRefusal("changed_since_shown", kind: .conflict)))
    await pressed
    #expect(navigation.current == .search)
    #expect(resume.control?.result == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aConfirmedLeaveGoesHome() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = onThePage()
    let resume = SafeModeResume(acts: rig.runner, navigation: navigation)
    async let pressed: Void = resume.runThem(page)
    let first = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(
            callNumber(first),
            madeUpRefusal(
                "confirmation_needed", kind: .needsUser, challenge: madeUpChallenge(.press))))
    await pressed
    #expect(navigation.current == .search)
    guard let card = resume.control?.card else {
        Issue.record("no card")
        return
    }
    await rig.arm(card)
    async let confirmed: Void = resume.confirm()
    let second = await sentCall(farEnd)
    #expect(params(second)["seen"] == drawnIds)
    await farEnd.write(resultLine(callNumber(second), ServiceResumeReturns(atPos: 9)))
    await confirmed
    #expect(navigation.current == .home)
}

@MainActor @Test func stayingGoesHomeWithNothingSentAndNoWayBack() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = onThePage()
    let resume = SafeModeResume(acts: rig.runner, navigation: navigation)
    resume.stay()
    #expect(navigation.current == .home)
    #expect(!navigation.canGoBack)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test func theReaderHasNoActToLeaveSafeMode() async {
    let navigation = onThePage()
    let resume = SafeModeResume(acts: nil, navigation: navigation)
    #expect(resume.control == nil)
    await resume.runThem(page)
    #expect(navigation.current == .search)
}
