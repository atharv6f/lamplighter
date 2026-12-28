// The developer settings page: the app's own switch, the trace viewer's row
// from the settings, a port that is sent only when it is a port, and the
// two things the page opens.

import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

@testable import Core

private let facts = LinkFacts(hello: MadeUp.hello(["link", "watch", "settings"]))

private func settings(port: Int?, up: Bool) -> ReadState<SettingsGetReturns> {
    .loaded(
        SettingsGetReturns(
            settings: OwnerSettings(
                zone: "Europe/Lisbon", defaultMode: .auto, defaultThinking: .normal,
                defaultAnswers: .normal, noticesToPhone: true,
                tracePort: port, traceViewerUp: up, dayFollowsZone: false),
            rev: Rev(rawValue: "made-up-rev"), atPos: 3))
}

@MainActor private func page(
    _ read: ReadState<SettingsGetReturns>, state: WatcherState = .serving,
    presses: SetDeveloperPresses? = nil,
    switches: AppSwitches = AppSwitches(settings: SettingsTable()), developerOpens: Bool = true,
    modelTestOpens: Bool = true
) -> SetDeveloperState {
    setDeveloperState(
        state: state, settings: read, facts: facts, developerOpens: developerOpens,
        modelTestOpens: modelTestOpens, switches: switches,
        presses: presses
            ?? SetDeveloperPresses(
                acts: nil, switches: switches, opener: OpenList(settingsFile: "/made-up")))
}

@MainActor @Test func theViewersRowFollowsTheSettings() {
    let address = TraceAddress(port: 6006, path: "/")
    #expect(page(settings(port: 6006, up: true)).viewer == .answering(address))
    #expect(page(settings(port: 6006, up: false)).viewer == .notAnswering(address))
    #expect(page(settings(port: nil, up: false)).viewer == .off)
    #expect(page(.loading).viewer == .loading)
    #expect(page(.failed(.notLinked)).viewer == .couldNotRead)
}

@MainActor @Test func theTrialCopysRowOpensTheDeveloperPlaceAtItsTrialCopy() {
    let row = page(settings(port: nil, up: false)).trialCopy
    #expect(row == .developerTrial)
    // The developer's page draws it, so its line and the gate are the page's.
    #expect(row?.name == .developer)
    #expect(page(settings(port: nil, up: false), developerOpens: false).trialCopy == nil)
}

@MainActor @Test func theRowThatMeasuresAnotherModelIsThereWhileItsPageOpens() {
    #expect(page(settings(port: nil, up: false)).modelTest == .settings(.modelTest))
    #expect(page(settings(port: nil, up: false), modelTestOpens: false).modelTest == nil)
}

@MainActor @Test func thePortsFieldIsOnlyForSettingsThatWereRead() {
    #expect(page(settings(port: 6006, up: true)).port.field == .yes)
    #expect(page(settings(port: 6006, up: true)).port.saved == 6006)
    #expect(page(.loading).port.field == .leftOut)
    #expect(
        page(settings(port: 6006, up: true), state: .catchingUp).port.field
            == .disabled(.catchingUp))
}

@MainActor @Test func aTypedPortMustBeAWholeNumberFromOneTo65535() {
    #expect(SetDeveloperPort.port("6006") == 6006)
    #expect(SetDeveloperPort.port("1") == 1)
    #expect(SetDeveloperPort.port("65535") == 65_535)
    for wrong in ["0", "65536", "-1", "60 06", "6006a", "+6006", "", "123456", "٦٠٠٦"] {
        #expect(SetDeveloperPort.port(wrong) == nil, "\(wrong)")
    }
    #expect(SetDeveloperPort.problem("") == nil)
    #expect(SetDeveloperPort.problem("70000") == SetDeveloperWords.portRange)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPortIsSentOnlyWhenItIsAPort() async {
    let rig = ActRig(capabilities: ["link", "settings"])
    let farEnd = await rig.link.connect()
    let presses = SetDeveloperPresses(
        acts: rig.runner, switches: AppSwitches(settings: SettingsTable()),
        opener: OpenList(settingsFile: "/made-up"))
    presses.typedPort = "70000"
    await presses.sendPort(shownRev: Rev(rawValue: "made-up-rev"), stillAsShown: { true })
    #expect(presses.port?.state == .ready)
    presses.typedPort = "6007"
    async let sent: Void = presses.sendPort(
        shownRev: Rev(rawValue: "made-up-rev"), stillAsShown: { true })
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("settings.set"))
    guard case .object(let params) = line["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params["trace_port"] == .int(6007))
    #expect(params["zone"] == nil)
    await farEnd.write(
        resultLine(
            callNumber(line),
            SettingsSetReturns(
                settings: OwnerSettings(
                    defaultMode: .auto, defaultThinking: .normal, defaultAnswers: .normal,
                    noticesToPhone: true, tracePort: 6007,
                    traceViewerUp: false, dayFollowsZone: false), atPos: 4)))
    await sent
    #expect(presses.typedPort.isEmpty)
}

@MainActor @Test func theSwitchChangesOnlyTheAppsOwnSetting() {
    let switches = AppSwitches(settings: SettingsTable())
    let presses = SetDeveloperPresses(
        acts: nil, switches: switches, opener: OpenList(settingsFile: "/made-up"))
    presses.showDeveloper(true)
    #expect(
        page(settings(port: 6006, up: true), presses: presses, switches: switches)
            .showsDeveloper)
    presses.showDeveloper(false)
    #expect(!switches.value(of: .showDeveloper))
}

@MainActor @Test func thePageOpensTheViewerAndTheSettingsFile() async {
    let opener = OpenList(settingsFile: "/Users/made-up/.lamplighter/lamplighter.toml")
    let presses = SetDeveloperPresses(
        acts: nil, switches: AppSwitches(settings: SettingsTable()), opener: opener)
    await presses.openViewer(TraceAddress(port: 6006, path: "/"))
    await presses.showSettingsFile()
    #expect(
        await opener.opened == [
            "http://127.0.0.1:6006/", "/Users/made-up/.lamplighter/lamplighter.toml",
        ])
    #expect(page(settings(port: 6006, up: true), presses: presses).notOpened == nil)
    #expect(page(settings(port: 6006, up: true), presses: presses).opens)
}

@MainActor @Test func withNoOpenerThePageOpensNothing() async {
    let switches = AppSwitches(settings: SettingsTable())
    let presses = SetDeveloperPresses(acts: nil, switches: switches, opener: nil)
    await presses.showSettingsFile()
    let shown = page(settings(port: 6006, up: true), presses: presses, switches: switches)
    #expect(!shown.opens)
    #expect(shown.notOpened == nil)
}
