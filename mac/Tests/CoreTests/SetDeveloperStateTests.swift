// The developer settings page: the app's own switch, the trace viewer's row
// from the settings, the rows about one run on today's newest run, a port that is sent only when it is a port, and the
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
    switches: AppSwitches = AppSwitches(settings: SettingsTable()),
    day: ReadState<RecordDayReturns> = .notAsked
) -> SetDeveloperState {
    setDeveloperState(
        SetDeveloperInputs(state: state, settings: read, day: day, facts: facts, trial: nil),
        switches: switches,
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

@MainActor @Test func theRowsAboutOneRunOpenOnTodaysNewestRun() {
    let day = RecordDayReturns(
        models: [],
        runs: [
            developerRun("r1", began: "09:00"), developerRun("r2", began: "14:00"),
            developerRun("r3", began: "11:00"),
        ], checks: [:], noReplyCalls: 0, lines: [], atPos: 3)
    let shown = page(.loading, day: .loaded(day))
    #expect(shown.newestRun == .run(RunId(rawValue: "r2")))
    let empty = RecordDayReturns(
        models: [], runs: [], checks: [:], noReplyCalls: 0, lines: [], atPos: 3)
    #expect(
        page(.loading, day: .loaded(empty)).newestRun
            == .none)
}

@MainActor @Test func theRowsAboutOneRunSayNothingFalseWhileTodaysRunsAreRead() {
    // While the report is on its way the rows wait: no "No run today yet".
    #expect(
        page(.loading, day: .loading).newestRun == .looking)
    #expect(
        page(.loading, day: .notAsked).newestRun == .looking)
    #expect(
        page(.loading, day: .failed(.noAnswer)).newestRun
            == .notRead)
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
    presses.showInChats(true)
    #expect(
        page(settings(port: 6006, up: true), presses: presses, switches: switches)
            .showsInChats)
    presses.showInChats(false)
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
