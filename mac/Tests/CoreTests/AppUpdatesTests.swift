// New versions of the installed app: when one is put in, what stays when it is
// not, which one is never offered, and going back from one that doesn't start.

import Foundation
import Ports
import TestKit
import Testing

@testable import Core

private let newer = AppVersion(shown: "1.5", number: 15)
private let quiet = UpdateMoment(
    awaySeconds: 600, working: false, hasUnsent: false, nextJobSeconds: nil)
private let busy = UpdateMoment(
    awaySeconds: 600, working: true, hasUnsent: false, nextJobSeconds: nil)

/// What is under way, for a test to change.
@MainActor private final class MadeUpMoment {
    var now = quiet
}

@MainActor private final class UpdatesRig {
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let settings = SettingsTable()
    let agent = AgentInMemory(.on)
    let moment: MadeUpMoment
    let list: VersionList
    let kept: KeptInMemory
    let service: InstalledService
    let switches: AppSwitches
    let updates: AppUpdates

    /// The updates of version 14.
    init(
        finds: UpdateLook = .found(newer), kept: KeptInMemory = KeptInMemory(accepted: 14),
        workBeginsWhileFetching: Bool = false
    ) {
        let moment = MadeUpMoment()
        self.moment = moment
        list = VersionList(finds) {
            if workBeginsWhileFetching { await MainActor.run { moment.now = busy } }
        }
        self.kept = kept
        settings.set(.serviceRuns, to: true)
        service = InstalledService(agent: agent, settings: settings, clock: clock)
        switches = AppSwitches(settings: settings)
        updates = AppUpdates(
            number: 14, updater: list, kept: kept, service: service, switches: switches,
            clock: clock, moment: { moment.now })
    }

    /// Until something waits on the clock.
    func untilWaiting() async {
        while clock.waitCount == 0, !Task.isCancelled { await Task.yield() }
    }
}

@Test func aQuietMomentCutsNobodyOff() {
    func moment(
        away: Double? = 600, working: Bool = false, unsent: Bool = false, nextJob: Double? = nil
    ) -> Bool {
        UpdateMoment(
            awaySeconds: away, working: working, hasUnsent: unsent, nextJobSeconds: nextJob
        ).isQuiet
    }
    #expect(moment())
    #expect(moment(nextJob: 600))
    #expect(!moment(away: nil))
    #expect(!moment(away: 599))
    #expect(!moment(working: true))
    #expect(!moment(unsent: true))
    #expect(!moment(nextJob: 599))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewVersionGoesInAtAQuietMoment() async {
    let rig = UpdatesRig()
    rig.moment.now = busy
    let keeping = Task { await rig.updates.keepUpToDate() }
    await rig.untilWaiting()
    #expect(rig.updates.stage == .ready(newer))
    #expect(await rig.list.installed.isEmpty)
    rig.moment.now = quiet
    rig.clock.advance(by: 60)
    await rig.untilWaiting()
    #expect(await rig.list.installed == [newer])
    #expect(await rig.list.looks == 1)
    keeping.cancel()
    await keeping.value
}

@MainActor @Test(.timeLimit(.minutes(1))) func theListIsReadOnceADay() async {
    let rig = UpdatesRig(finds: .newest)
    let keeping = Task { await rig.updates.keepUpToDate() }
    await rig.untilWaiting()
    rig.clock.advance(by: 86_399)
    await rig.untilWaiting()
    #expect(await rig.list.looks == 1)
    rig.clock.advance(by: 60)
    await rig.untilWaiting()
    #expect(await rig.list.looks == 2)
    keeping.cancel()
    await keeping.value
}

@MainActor @Test(.timeLimit(.minutes(1))) func withTheSwitchOffOnlyTheOwnerLooks() async {
    let rig = UpdatesRig()
    rig.switches.set(.updatesByItself, to: false)
    let keeping = Task { await rig.updates.keepUpToDate() }
    await rig.untilWaiting()
    #expect(await rig.list.looks == 0)
    await rig.updates.look()
    rig.clock.advance(by: 60)
    await rig.untilWaiting()
    #expect(await rig.list.installed.isEmpty)
    await rig.updates.installNow()
    #expect(await rig.list.installed == [newer])
    keeping.cancel()
    await keeping.value
}

@MainActor @Test func theServiceIsOutWhileTheAppIsReplaced() async {
    let rig = UpdatesRig()
    await rig.updates.look()
    await rig.updates.installNow()
    #expect(await rig.agent.asked == (on: 1, off: 1))
    // This app is still here, so its service is back.
    #expect(await rig.agent.state() == .on)
    #expect(rig.updates.stage == .didNotInstall(newer))
}

@MainActor @Test func workThatBeganWhileTheVersionWasFetchedIsNotCutOff() async {
    let rig = UpdatesRig(workBeginsWhileFetching: true)
    await rig.updates.look()
    await rig.updates.installNow()
    #expect(await rig.list.installed.isEmpty)
    #expect(await rig.agent.asked.off == 0)
    #expect(rig.updates.stage == .ready(newer))
}

@MainActor @Test func aListThatDoesNotReadIsSaid() async {
    let rig = UpdatesRig(finds: .failed)
    await rig.updates.look()
    #expect(rig.updates.stage == .didNotLook)
    await rig.updates.installNow()
    #expect(await rig.list.installed.isEmpty)
}

@MainActor @Test func aVersionThatDidNotStartIsNotOfferedAgain() async {
    let rig = UpdatesRig(kept: KeptInMemory(accepted: 14, failed: 15))
    await rig.updates.look()
    #expect(rig.updates.stage == .newest)
    await rig.updates.seeWhetherThisVersionWorks()
    #expect(rig.updates.wentBack)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aVersionThatWorksIsKept() async {
    let rig = UpdatesRig(kept: KeptInMemory(accepted: 13))
    let seeing = Task { await rig.updates.seeWhetherThisVersionWorks() }
    await rig.untilWaiting()
    #expect(await rig.kept.timesKept == 0)
    await rig.kept.write(accepted: 14, failed: nil)
    rig.clock.advance(by: 5)
    await seeing.value
    #expect(await rig.kept.timesKept == 1)
    #expect(!rig.updates.wentBack)
}

@MainActor @Test func aVersionThatDoesNotStartGoesBackWithTheServiceOut() async {
    let rig = UpdatesRig(kept: KeptInMemory(accepted: 13, failed: 14))
    await rig.updates.seeWhetherThisVersionWorks()
    #expect(await rig.kept.wentBackTo == [13])
    #expect(await rig.agent.state() == .off)
    // Coming to the front must not start the version that doesn't work.
    await rig.service.look()
    #expect(await rig.agent.state() == .off)
    #expect(rig.updates.cannotGoBack)
}

@MainActor @Test func aFirstVersionThatDoesNotStartSaysSo() async {
    let rig = UpdatesRig(kept: KeptInMemory(failed: 14))
    await rig.updates.seeWhetherThisVersionWorks()
    #expect(await rig.kept.wentBackTo.isEmpty)
    #expect(rig.updates.cannotGoBack)
}
