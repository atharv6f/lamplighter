// "Keep all work on this Mac": the page's line under the switch, on and off,
// each held piece of work named by its chat or its job with where it leads,
// and the switch's act, which passes back the mark of the held work only
// when switching off. The data is made up.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday, December 9, 2026, 2:15:04 PM in London.
private let now = Date(timeIntervalSince1970: 1_796_825_704)

private func keepHere(
    on: Bool, since: String? = nil, held: String = "[]", hash: String = "made-up-hash"
)
    -> PrivacyKeepHereReturns
{
    let since = since.map { #""\#($0)""# } ?? "null"
    let json = """
        {"on": \(on), "since": \(since), "held": \(held), "held_hash": "\(hash)", "at_pos": 7}
        """
    do {
        return try JSONDecoder().decode(PrivacyKeepHereReturns.self, from: Data(json.utf8))
    } catch {
        preconditionFailure("A made-up answer did not decode: \(error)")
    }
}

private func wants(_ text: String) -> String {
    #"{"source": "harness", "text": "\#(text)", "cut": false, "unseen": []}"#
}

private let heldChatAndJob = """
    [{"session": "made-up-chat", "wants": \(wants("Wants to read made-up.example.org")),
      "since": "2026-12-09T14:12:00Z"},
     {"job": {"job": "release-watch", "private": false, "rehearsal": false},
      "wants": \(wants("Its first look reads three web pages.")),
      "since": "2026-12-09T15:00:00Z", "lapses_at": "2026-12-10T02:00:00Z"}]
    """

@Test func whileOnTheLineSaysSinceWhenAndThatHeldWorkGoesOn() {
    let state = keepHere(on: true, since: "2026-12-09T14:10:00Z")
    #expect(
        keepHereState(state, sessions: [:], now: now, zone: london).line
            == "On since 2:10 PM. Turn it off and held work goes on.")
    let yesterday = keepHere(on: true, since: "2026-12-08T23:59:00Z")
    #expect(
        keepHereState(yesterday, sessions: [:], now: now, zone: london).line
            == "On since Dec 8, 11:59 PM. Turn it off and held work goes on.")
}

@Test func whileOffTheLineSaysWhatItWouldKeep() {
    let state = keepHereState(keepHere(on: false), sessions: [:], now: now, zone: london)
    #expect(!state.on)
    #expect(state.line == KeepHereWords.offLine)
    #expect(state.held.isEmpty)
}

@Test func eachHeldPieceIsNamedByItsChatOrItsJobAndLeadsThere() {
    let chat = MadeUp.session("made-up-chat", with: ["name": .string("Larkspur release")])
    let state = keepHereState(
        keepHere(on: true, since: "2026-12-09T14:10:00Z", held: heldChatAndJob),
        sessions: [chat.id: chat], now: now, zone: london)
    #expect(state.held.count == 2)
    #expect(state.held[0].name == .chat(.named(RecordText("Larkspur release"))))
    #expect(state.held[0].wants.text == "Wants to read made-up.example.org")
    #expect(state.held[0].lapses == nil)
    #expect(state.held[0].opens == .chat(SessionId(rawValue: "made-up-chat")))
    #expect(state.held[1].name == .job(RecordText("release-watch"), "3:00 PM"))
    #expect(
        state.held[1].lapses
            == "Held, not failed. It runs if you turn this off before Dec 10, 2:00 AM.")
    #expect(state.held[1].opens == .job(JobId(rawValue: "release-watch")))
}

@Test func aHeldChatTheStoreDoesNotHoldIsUnnamedNotDropped() {
    let state = keepHereState(
        keepHere(on: true, held: heldChatAndJob), sessions: [:], now: now, zone: london)
    #expect(state.held[0].name == .chat(.unnamed))
    #expect(state.line == "Turn it off and held work goes on.")
}

/// The switch, with the page's read of `privacy.keep_here` answered.
@MainActor private func switchShowing(_ answer: PrivacyKeepHereReturns, rig: ActRig) async
    -> (KeepHereSwitch, PipeFarEnd)
{
    let farEnd = await rig.link.connect()
    async let opened: Void = rig.link.loader.open(Calls.privacyKeepHere, PrivacyKeepHereParams())
    let read = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(read), answer))
    await opened
    return (KeepHereSwitch(acts: rig.runner, loader: rig.link.loader), farEnd)
}

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@MainActor @Test(.timeLimit(.minutes(1))) func switchingOnSendsNoMarkOfTheHeldWork() async {
    let rig = ActRig(capabilities: ["link", "privacy"])
    let (keepSwitch, farEnd) = await switchShowing(keepHere(on: false), rig: rig)
    async let sent: Void = keepSwitch.turnOn()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("privacy.set_keep_here"))
    #expect(params(line)["on"] == .bool(true))
    #expect(params(line)["held_hash"] == nil || params(line)["held_hash"] == .null)
    await farEnd.write(resultLine(callNumber(line), PrivacySetKeepHereReturns(atPos: 8)))
    await sent
    #expect(keepSwitch.control?.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1))) func switchingOffPassesBackTheHeldWorkAsShown() async {
    let rig = ActRig(capabilities: ["link", "privacy"])
    let shown = keepHere(on: true, held: heldChatAndJob, hash: "made-up-shown")
    let (keepSwitch, farEnd) = await switchShowing(shown, rig: rig)
    async let sent: Void = keepSwitch.turnOff()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("privacy.set_keep_here"))
    #expect(params(line)["on"] == .bool(false))
    #expect(params(line)["held_hash"] == .string("made-up-shown"))
    await farEnd.write(resultLine(callNumber(line), PrivacySetKeepHereReturns(atPos: 8)))
    await sent
}

@MainActor @Test(.timeLimit(.minutes(1))) func switchingOffBeforeTheHeldWorkIsReadSendsNothing()
    async
{
    let rig = ActRig(capabilities: ["link", "privacy"])
    _ = await rig.link.connect()
    let keepSwitch = KeepHereSwitch(acts: rig.runner, loader: rig.link.loader)
    await keepSwitch.turnOff()
    #expect(keepSwitch.control?.state == .ready)
}

@MainActor @Test(.timeLimit(.minutes(1))) func switchingOffAwayFromItsPageSendsNothingAndOpensIt()
    async
{
    let rig = ActRig(capabilities: ["link", "privacy"])
    _ = await rig.link.connect()
    let keepSwitch = KeepHereSwitch(acts: rig.runner, loader: rig.link.loader)
    var opened: [Route] = []
    await keepSwitch.switchedAway(to: false) { opened.append($0) }
    #expect(opened == [.keepHere])
    #expect(keepSwitch.control?.state == .ready)
}

@MainActor @Test(.timeLimit(.minutes(1))) func switchingOnAwayFromItsPageSendsIt() async {
    let rig = ActRig(capabilities: ["link", "privacy"])
    let farEnd = await rig.link.connect()
    let keepSwitch = KeepHereSwitch(acts: rig.runner, loader: rig.link.loader)
    var opened: [Route] = []
    async let sent: Void = keepSwitch.switchedAway(to: true) { opened.append($0) }
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("privacy.set_keep_here"))
    #expect(params(line)["on"] == .bool(true))
    await farEnd.write(resultLine(callNumber(line), PrivacySetKeepHereReturns(atPos: 8)))
    await sent
    #expect(opened.isEmpty)
}

@Test func theKeepHerePageOpensOnlyOnAServiceThatKeepsWorkHere() {
    let lines = RouteLines(routes: StatusRoutes.lines, parts: StatusRoutes.parts)
    let everyRoute = Set(RouteName.allCases)
    #expect(
        gate(.keepHere, lines: lines, offered: ["link", "watch", "privacy"], built: everyRoute)
            == .opens(parts: []))
    #expect(
        gate(.keepHere, lines: lines, offered: ["link", "watch"], built: everyRoute) == .needsNewer)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func switchingOffInThePanelSendsNothingAndOpensTheKeepHerePage() async {
    let rig = ActRig(capabilities: ["link", "privacy"])
    _ = await rig.link.connect()
    let keepSwitch = KeepHereSwitch(acts: rig.runner, loader: rig.link.loader)
    var opened: [Route] = []
    await keepSwitch.switchedInPanel(to: false) { opened.append($0) }
    #expect(opened == [.keepHere])
    #expect(keepSwitch.control?.state == .ready)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aChallengeToSwitchingOnInThePanelOpensTheKeepHerePage() async {
    let rig = ActRig(capabilities: ["link", "privacy"])
    let farEnd = await rig.link.connect()
    let keepSwitch = KeepHereSwitch(acts: rig.runner, loader: rig.link.loader)
    var opened: [Route] = []
    async let pressed: Void = keepSwitch.switchedInPanel(to: true) { opened.append($0) }
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("privacy.set_keep_here"))
    await farEnd.write(
        refusalLine(
            callNumber(line),
            madeUpRefusal(
                "confirmation_needed", kind: .needsUser, challenge: madeUpChallenge(.press))))
    await pressed
    // The card is the shared switch's, so the page draws it.
    #expect(keepSwitch.control?.card != nil)
    #expect(opened == [.keepHere])
}

@MainActor @Test(.timeLimit(.minutes(1))) func switchingOnInThePanelWithNoChallengeStaysThere()
    async
{
    let rig = ActRig(capabilities: ["link", "privacy"])
    let farEnd = await rig.link.connect()
    let keepSwitch = KeepHereSwitch(acts: rig.runner, loader: rig.link.loader)
    var opened: [Route] = []
    async let pressed: Void = keepSwitch.switchedInPanel(to: true) { opened.append($0) }
    let line = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(line), PrivacySetKeepHereReturns(atPos: 8)))
    await pressed
    #expect(opened.isEmpty)
}
