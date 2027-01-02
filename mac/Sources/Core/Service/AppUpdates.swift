// New versions of the installed app: looking for one, putting it in at a
// moment when nobody is cut off, and going back when it doesn't start.
//
// The service decides whether a new version works, and until it does, nothing
// went out. So going back from one that didn't start loses nothing and does
// nothing twice, and it is never done later.

import Foundation
import LinkRecords
import Observation
import Ports

/// Where the app is with a new version.
public enum UpdateStage: Sendable, Equatable {
    /// Nothing is known to be newer.
    case none
    /// The list of versions is being read.
    case looking
    /// This is the newest version, as the list just said.
    case newest
    /// The list could not be read.
    case didNotLook
    /// This version waits for a quiet moment, or for the owner.
    case ready(AppVersion)
    /// This version is being fetched and put in place.
    case installing(AppVersion)
    /// This version could not be put in place.
    case didNotInstall(AppVersion)
}

/// What a quiet moment is judged by.
public struct UpdateMoment: Sendable, Equatable {
    /// For how long the window has not been in front, in seconds. Nil while it
    /// is.
    let awaySeconds: Double?
    /// Whether a chat or a job is being worked on.
    let working: Bool
    /// Whether the owner has written something they have not sent.
    let hasUnsent: Bool
    /// In how many seconds the next job is due. Nil with none.
    let nextJobSeconds: Double?

    /// A moment that is never quiet.
    static let never = UpdateMoment(
        awaySeconds: nil, working: true, hasUnsent: true, nextJobSeconds: nil)

    /// Whether an update now would cut nobody off: nothing is under way, and
    /// nothing is about to be.
    var isQuiet: Bool {
        guard let awaySeconds, awaySeconds >= Limits.updateAwaySeconds else { return false }
        return !working && !hasUnsent
            && nextJobSeconds.map { $0 >= Limits.updateBeforeJobSeconds } ?? true
    }
}

/// Keeps the installed app at the newest version that works.
@MainActor @Observable public final class AppUpdates {
    /// Where it is with a new version.
    public private(set) var stage = UpdateStage.none
    /// Whether the version that runs did not start, and there was none to go
    /// back to.
    public private(set) var cannotGoBack = false
    /// Whether the app went back from a version that did not start.
    public private(set) var wentBack = false

    @ObservationIgnored private let updater: (any AppUpdater)?
    @ObservationIgnored private let kept: any KeptVersion
    @ObservationIgnored private let service: InstalledService
    @ObservationIgnored private let switches: AppSwitches
    @ObservationIgnored private let clock: any Clock
    @ObservationIgnored private let number: Int
    @ObservationIgnored private let moment: @MainActor () -> UpdateMoment

    /// The updates of the version with this `number`. An app built with no list
    /// of versions to read has no `updater`. `moment` gives what a quiet moment is
    /// judged by now.
    public init(
        number: Int, updater: (any AppUpdater)?, kept: any KeptVersion, service: InstalledService,
        switches: AppSwitches, clock: any Clock, moment: @escaping @MainActor () -> UpdateMoment
    ) {
        self.number = number
        self.updater = updater
        self.kept = kept
        self.service = service
        self.switches = switches
        self.clock = clock
        self.moment = moment
    }

    /// Whether there is a list of versions to read.
    public var canLook: Bool { updater != nil }

    /// Looks for a new version: the daily look, or the owner's "Check now".
    public func look() async {
        guard let updater else { return }
        switch stage {
        case .looking, .installing: return
        case .none, .newest, .didNotLook, .ready, .didNotInstall: break
        }
        stage = .looking
        switch await updater.look() {
        case .newest: stage = .newest
        case .failed: stage = .didNotLook
        case .found(let version):
            // One that didn't start here won't start the next day either.
            let failed = await kept.record().failed
            stage = version.number == failed ? .newest : .ready(version)
        }
    }

    /// The owner's "Update now", which waits only for work under way.
    public func installNow() async {
        await install { !$0.working }
    }

    /// Looks once a day and installs at a quiet moment, while the owner has it
    /// on, until the task is cancelled.
    public func keepUpToDate() async {
        var lastLook: Double?
        while !Task.isCancelled {
            if switches.value(of: .updatesByItself) {
                let now = clock.elapsed()
                if lastLook.map({ now - $0 >= Limits.updateLookSeconds }) ?? true {
                    lastLook = now
                    await look()
                }
                if moment().isQuiet { await install(when: \.isQuiet) }
            }
            guard await clock.wait(seconds: Limits.updateMomentSeconds) else { return }
        }
    }

    /// Waits until the service says whether this version works, then keeps a
    /// copy of it, or goes back to the one before.
    public func seeWhetherThisVersionWorks() async {
        while !Task.isCancelled {
            let record = await kept.record()
            if record.failed == number, record.accepted != number {
                return await goBack(to: record.accepted)
            }
            if record.accepted == number {
                wentBack = record.failed.map { $0 > number } ?? false
                return await kept.keepThisApp()
            }
            guard await clock.wait(seconds: Limits.versionRecordSeconds) else { return }
        }
    }

    private func install(when isRight: @escaping @Sendable (UpdateMoment) -> Bool) async {
        guard let updater, case .ready(let version) = stage else { return }
        stage = .installing(version)
        // A chat may have begun while the version was fetched.
        await updater.install(version) { [weak self] in
            await self?.letGo(of: version, when: isRight) ?? false
        }
        // It returned, so this is still the app.
        await service.holdBackIsOver()
        if stage == .installing(version) { stage = .didNotInstall(version) }
    }

    private func letGo(of version: AppVersion, when isRight: (UpdateMoment) -> Bool) async
        -> Bool
    {
        guard isRight(moment()) else {
            stage = .ready(version)
            return false
        }
        return await service.holdBack()
    }

    private func goBack(to accepted: Int?) async {
        guard let accepted, await service.holdBack() else {
            cannotGoBack = true
            return
        }
        await kept.goBack(to: accepted)
        cannotGoBack = true
    }
}
