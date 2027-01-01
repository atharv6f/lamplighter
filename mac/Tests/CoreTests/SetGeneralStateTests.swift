// The general settings page: opening at login as macOS has it, the zone's row
// only while it is another one, and the steps only where the source may run
// them and only from their card's second press.

import Foundation
import LinkRecords
import Ports
import TestKit
import Testing
import Words

@testable import Core

private let everything = LinkFacts(hello: MadeUp.hello(["link", "watch", "settings"]))

private func settings(zone: String?, stayAwake: Bool? = nil) -> ReadState<SettingsGetReturns> {
    .loaded(
        SettingsGetReturns(
            settings: OwnerSettings(
                zone: zone, defaultMode: .auto, defaultThinking: .normal, defaultAnswers: .normal,
                noticesToPhone: true, traceViewerUp: false,
                dayFollowsZone: false, stayAwake: stayAwake),
            rev: Rev(rawValue: "made-up-rev"), atPos: 3))
}

private func inputs(
    state: WatcherState = .serving, settings read: ReadState<SettingsGetReturns>? = nil,
    macZone: String? = "Europe/Lisbon", working: [Working] = []
) -> SetGeneralInputs {
    SetGeneralInputs(
        state: state, settings: read ?? settings(zone: "Europe/Lisbon"), facts: everything,
        macZone: macZone, version: "a1b2c3d", working: working)
}

private func working(_ session: String, job: String? = nil) -> Working {
    Working(
        session: SessionId(rawValue: session), step: 2, since: Time(Date(timeIntervalSince1970: 0)),
        job: job.map { JobName(job: JobId(rawValue: $0), private: false, rehearsal: false) })
}

@MainActor private func page(
    _ inputs: SetGeneralInputs, presses: SetGeneralPresses? = nil,
    switches: AppSwitches = AppSwitches(settings: SettingsTable()), source: StepSource = .main
) -> SetGeneralState {
    let presses =
        presses
        ?? SetGeneralPresses(
            acts: nil, steps: nil, source: source, switches: switches, loginItem: nil)
    return setGeneralState(inputs, switches: switches, presses: presses)
}

@MainActor private func presses(_ item: LoginItemInMemory?) -> SetGeneralPresses {
    SetGeneralPresses(
        acts: nil, steps: nil, source: .main, switches: AppSwitches(settings: SettingsTable()),
        loginItem: item)
}

@MainActor @Test func openingAtLoginIsAsMacOSHasIt() async {
    let presses = presses(LoginItemInMemory(.opens))
    // Before macOS was asked, the row is not drawn as off.
    #expect(page(inputs(), presses: presses).opensAtLogin == nil)
    await presses.readLoginItem()
    #expect(page(inputs(), presses: presses).opensAtLogin == .on)
    await presses.openAtLogin(false)
    #expect(page(inputs(), presses: presses).opensAtLogin == .off)
}

@MainActor @Test func openingAtLoginWaitsForTheOwnerInSystemSettings() async {
    let item = LoginItemInMemory(asksInSystemSettings: true)
    let presses = presses(item)
    await presses.openAtLogin(true)
    #expect(page(inputs(), presses: presses).opensAtLogin == .waitsForSystemSettings)
    await item.allow()
    await presses.readLoginItem()
    #expect(page(inputs(), presses: presses).opensAtLogin == .on)
}

@MainActor @Test func openingAtLoginIsLeftOutWhereMacOSCannotDoIt() async {
    for item in [LoginItemInMemory(.notPossible), nil] {
        let presses = presses(item)
        await presses.openAtLogin(true)
        #expect(page(inputs(), presses: presses).opensAtLogin == nil)
    }
}

@MainActor @Test func theZoneIsARowOnlyWhileItIsNotThisMacs() {
    #expect(page(inputs()).zone == nil)
    #expect(page(inputs(settings: .loading)).zone == nil)
    #expect(
        page(inputs(settings: settings(zone: "Asia/Kolkata"))).zone?.shown
            == .named(RecordText("Asia/Kolkata")))
    #expect(page(inputs(settings: settings(zone: nil))).zone?.shown == .notSet)
    #expect(page(inputs(settings: .failed(.noAnswer))).zone?.shown == .couldNotRead)
}

@MainActor @Test func thisMacsZoneIsPickedOnlyWithANameAndTheSettingsRead() {
    let other = settings(zone: "Asia/Kolkata")
    #expect(page(inputs(settings: other)).zone?.pick == .yes)
    #expect(page(inputs(settings: other, macZone: nil)).zone?.pick == .leftOut)
    #expect(page(inputs(settings: .failed(.noAnswer))).zone?.pick == .leftOut)
    #expect(
        page(inputs(state: .reconnecting, settings: other)).zone?.pick
            == .disabled(.reconnecting))
}

@MainActor @Test func stayingAwakeIsDrawnOnlyOnceTheServiceSaysIt() {
    func row(_ on: Bool?, state: WatcherState = .serving) -> SetGeneralStayAwake? {
        page(inputs(state: state, settings: settings(zone: nil, stayAwake: on))).stayAwake
    }
    #expect(row(nil) == nil)
    #expect(page(inputs(settings: .loading)).stayAwake == nil)
    #expect(row(true) == SetGeneralStayAwake(on: true, flip: .yes))
    #expect(
        row(false, state: .reconnecting)
            == SetGeneralStayAwake(on: false, flip: .disabled(.reconnecting)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func stayingAwakeIsSentAloneWithTheMark() async {
    let rig = ActRig(capabilities: ["link", "settings"])
    let farEnd = await rig.link.connect()
    let presses = SetGeneralPresses(
        acts: rig.runner, steps: nil, source: .main,
        switches: AppSwitches(settings: SettingsTable()), loginItem: nil)
    async let flipped: Void = presses.keepAwake(
        true, shownRev: Rev(rawValue: "made-up-rev"), stillAsShown: { true })
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("settings.set"))
    guard case .object(let params) = line["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params["stay_awake"] == .bool(true))
    #expect(params["rev"] == .string("made-up-rev"))
    #expect(params["zone"] == nil)
    await farEnd.write(resultLine(callNumber(line), settingsSet))
    await flipped
    #expect(presses.stayAwake?.state == .done)
}

@MainActor @Test func theStepsAreDrawnOnlyWhereTheirSourceMayRunThem() {
    let fromMain = page(inputs(), source: .main)
    #expect(fromMain.update == .drawn(.atRest))
    #expect(fromMain.uninstall == .drawn(.atRest))
    for source in [StepSource.trial, .reader] {
        let other = page(inputs(), source: source)
        #expect(other.update == .leftOut)
        #expect(other.uninstall == .leftOut)
    }
}

@MainActor @Test func theUpdateWaitsWhileAChatOrAJobRuns() {
    #expect(page(inputs()).updateWaits == nil)
    let chat = working("s_made_up_chat")
    let job = working("s_made_up_job", job: "made_up_job")
    #expect(
        page(inputs(working: [chat])).updateWaits == "Can't update while a chat is running")
    #expect(page(inputs(working: [job])).updateWaits == "Can't update while a job is running")
    #expect(
        page(inputs(working: [chat, job])).updateWaits
            == "Can't update while chats and jobs are running")
    #expect(
        page(inputs(working: [chat, chat])).updateWaits == "Can't update while chats are running")
}

@MainActor @Test func theAppsSwitchesAreReadFromTheAppsSettings() {
    let switches = AppSwitches(settings: SettingsTable())
    #expect(page(inputs(), switches: switches).openFromAnyApp)
    let presses = SetGeneralPresses(
        acts: nil, steps: nil, source: .main, switches: switches, loginItem: nil)
    presses.showInMenuBar(false)
    presses.openFromAnyApp(false)
    let shown = page(inputs(), switches: switches)
    #expect(!shown.showInMenuBar)
    #expect(!shown.openFromAnyApp)
    #expect(shown.version == RecordText("a1b2c3d", look: .mono))
}

@MainActor @Test func theLookPickedIsKeptAndDrawn() {
    let settings = SettingsTable()
    let switches = AppSwitches(settings: settings)
    let presses = SetGeneralPresses(
        acts: nil, steps: nil, source: .main, switches: switches, loginItem: nil)
    #expect(page(inputs(), switches: switches).look == .sameAsTheMac)
    #expect(switches.drawsDark == nil)
    let shown: [ShownValue] = page(inputs(), switches: switches).looks.map {
        SetGeneralWords.looks.shown($0)
    }
    #expect(shown == [.words("Same as the Mac"), .words("Light"), .words("Dark")])
    presses.draw(in: .dark)
    #expect(page(inputs(), switches: switches).look == .dark)
    #expect(switches.drawsDark == true)
    // The next start draws as this one did.
    #expect(AppSwitches(settings: settings).drawsDark == true)
    presses.draw(in: .light)
    #expect(switches.drawsDark == false)
}

@MainActor @Test(.timeLimit(.minutes(1))) func pickingThisMacsZoneSendsItsNameWithTheMark()
    async
{
    let rig = ActRig(capabilities: ["link", "settings"])
    let farEnd = await rig.link.connect()
    let presses = SetGeneralPresses(
        acts: rig.runner, steps: nil, source: .main,
        switches: AppSwitches(settings: SettingsTable()), loginItem: nil)
    async let picked: Void = presses.pickZone(
        "Europe/Lisbon", shownRev: Rev(rawValue: "made-up-rev"), stillAsShown: { true })
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("settings.set"))
    guard case .object(let params) = line["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params["zone"] == .string("Europe/Lisbon"))
    #expect(params["rev"] == .string("made-up-rev"))
    #expect(params["default_mode"] == nil)
    await farEnd.write(resultLine(callNumber(line), settingsSet))
    await picked
    #expect(presses.zone?.state == .done)
}

private let settingsSet = SettingsSetReturns(
    settings: OwnerSettings(
        zone: "Europe/Lisbon", defaultMode: .auto, defaultThinking: .normal,
        defaultAnswers: .normal, noticesToPhone: true, traceViewerUp: false,
        dayFollowsZone: false),
    atPos: 4)

@MainActor @Test func theMenuBarSwitchIsTheAppsOwn() {
    let switches = AppSwitches(settings: SettingsTable())
    let presses = SetGeneralPresses(
        acts: nil, steps: nil, source: .main, switches: switches, loginItem: nil)
    presses.showInMenuBar(false)
    #expect(!switches.value(of: .showInMenuBar))
    presses.showInMenuBar(true)
    #expect(switches.value(of: .showInMenuBar))
}

@MainActor @Test func aFirstPressOpensACardThePageBringsIntoView() {
    let presses = SetGeneralPresses(
        acts: nil, steps: nil, source: .main, switches: AppSwitches(settings: SettingsTable()),
        loginItem: nil)
    #expect(!page(inputs(), presses: presses).update.isAsking)
    presses.update.ask()
    #expect(page(inputs(), presses: presses).update.isAsking)
    #expect(!page(inputs(), presses: presses).uninstall.isAsking)
    presses.update.cancel()
    #expect(!page(inputs(), presses: presses).update.isAsking)
    presses.uninstall.ask()
    #expect(page(inputs(), presses: presses).uninstall.isAsking)
}

@MainActor @Test func aPageOpenedAgainShowsTheUpdateThatRuns() {
    let update = SettingsStepPress(.serviceUpdate, steps: nil, from: .main)
    update.ask()
    let presses = SetGeneralPresses(
        acts: nil, steps: nil, source: .main, switches: AppSwitches(settings: SettingsTable()),
        loginItem: nil, update: update)
    #expect(presses.update === update)
    #expect(page(inputs(), presses: presses).update.isAsking)
}

@MainActor @Test func anUpdateSaysWhatItDid() async {
    let cases: [(String, AppWords, Bool)] = [
        (
            #"{"ok": true, "updated": true, "new_app": true}"#,
            "Updated. Reopen the app to use the new version.", true
        ),
        (#"{"ok": true, "updated": true, "new_app": false}"#, "Updated", false),
        (
            #"{"ok": true, "updated": false, "new_app": false}"#, "You have the newest version",
            false
        ),
    ]
    for (result, words, reopens) in cases {
        let rig = SettingsStepRig(output(result))
        let update = SettingsStepPress(.serviceUpdate, steps: rig.runner, from: .main)
        #expect(!update.control(.serving).newAppIsIn, "\(result)")
        update.ask()
        await update.confirm()
        #expect(SetGeneralWords.updated(update.stage) == words, "\(result)")
        #expect(update.control(.serving).newAppIsIn == reopens, "\(result)")
    }
}

@MainActor @Test func aFailedUpdateReopensNothing() async {
    let rig = SettingsStepRig(output(#"{"ok": false, "reason": "working", "new_app": true}"#))
    let update = SettingsStepPress(.serviceUpdate, steps: rig.runner, from: .main)
    update.ask()
    await update.confirm()
    #expect(!update.control(.serving).newAppIsIn)
}
