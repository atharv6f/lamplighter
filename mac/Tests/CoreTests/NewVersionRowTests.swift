// The version's row in an installed app: what it says at each point of an update,
// and which press it offers.

import Foundation
import LinkRecords
import Ports
import TestKit
import Testing
import Words

@testable import Core

private let newer = AppVersion(shown: "1.5", number: 15)

/// The updates of version 14, and the row drawn from them.
@MainActor private final class RowRig {
    let switches: AppSwitches
    let updates: AppUpdates
    var working: [Working] = []

    init(_ list: VersionList?, kept: KeptInMemory = KeptInMemory(accepted: 14)) {
        let settings = SettingsTable()
        let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
        switches = AppSwitches(settings: settings)
        updates = AppUpdates(
            number: 14, updater: list, kept: kept,
            service: InstalledService(agent: AgentInMemory(.on), settings: settings, clock: clock),
            switches: switches, clock: clock,
            moment: {
                UpdateMoment(
                    awaySeconds: nil, working: false, hasUnsent: false, nextJobSeconds: nil)
            })
    }

    var row: SetGeneralNewVersion? {
        setGeneralState(
            SetGeneralInputs(
                state: .serving, settings: .loading, facts: nil, macZone: nil, version: "1.4",
                working: working),
            switches: switches,
            presses: SetGeneralPresses(
                acts: nil, steps: nil, source: .main, switches: switches, loginItem: nil),
            updates: updates
        ).newVersion
    }
}

/// What the row said at the one moment a test can't stop at.
@MainActor private final class Seen {
    var rig: RowRig?
    var row: SetGeneralNewVersion?
}

@MainActor @Test func theRowChecksAndSaysWhatItFound() async {
    let none = RowRig(VersionList(.newest))
    #expect(none.row == SetGeneralNewVersion(says: nil, press: .look, byItself: true))
    await none.updates.look()
    #expect(none.row?.says?.text == "You have the newest version")
    let failed = RowRig(VersionList(.failed))
    await failed.updates.look()
    #expect(failed.row?.says?.text == "Couldn't check for a new version. Try again later.")
    #expect(failed.row?.press == .look)
}

@MainActor @Test func aVersionThatIsReadyIsPutInByAPress() async {
    let seen = Seen()
    let rig = RowRig(
        VersionList(.found(newer)) { await MainActor.run { seen.row = seen.rig?.row } })
    seen.rig = rig
    await rig.updates.look()
    #expect(rig.row?.says?.text == "Version 1.5 is ready")
    #expect(rig.row?.press == .install)
    await rig.updates.installNow()
    #expect(seen.row?.says?.text == "Updating. Lamplighter reopens when it's done.")
    #expect(seen.row?.press == nil)
    // The app is still here, so it was not replaced.
    #expect(rig.row?.says?.text == "Couldn't update to version 1.5. This one still works.")
    #expect(rig.row?.press == .look)
}

@MainActor @Test func aVersionThatIsReadySaysWhatItWaitsFor() async {
    let rig = RowRig(VersionList(.found(newer)))
    await rig.updates.look()
    rig.working = [
        Working(
            session: SessionId(rawValue: "a"), step: 2,
            since: Time(Date(timeIntervalSince1970: 0)), job: nil)
    ]
    #expect(rig.row?.says == SetGeneralWords.updateWaits(chats: 1, jobs: 0))
    #expect(rig.row?.press == .install)
}

@MainActor @Test func anAppThatWentBackSaysSoUntilThereIsANewerOne() async {
    let rig = RowRig(VersionList(.found(newer)), kept: KeptInMemory(accepted: 14, failed: 15))
    await rig.updates.seeWhetherThisVersionWorks()
    #expect(rig.row?.says == SetGeneralWords.wentBack)
    await rig.updates.look()
    #expect(rig.row?.says == SetGeneralWords.wentBack)
}

@MainActor @Test func anAppWithNoListOfVersionsOffersNoPress() {
    #expect(RowRig(nil).row == SetGeneralNewVersion(says: nil, press: nil, byItself: nil))
}
