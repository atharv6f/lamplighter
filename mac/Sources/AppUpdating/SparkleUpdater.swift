// New versions of the app through Sparkle, the usual updater of Mac apps that
// come from outside the App Store. It is a target of its own, so that only the
// owner's app holds Sparkle.

import Foundation
import Ports
import Sparkle

/// Finds and puts in new versions with Sparkle. It draws nothing: the app says
/// in its own pages where an update is.
///
/// Sparkle reads the list's address and the key that signs each version from
/// the app's `Info.plist`, and looks only when it is asked to.
@MainActor public final class SparkleUpdater: NSObject, AppUpdater {
    private var updater: SPUUpdater?
    /// The version the list gave in the look under way.
    private var found: AppVersion?
    /// Ends the look or the install under way, with Sparkle's error.
    private var finish: (((any Error)?) -> Void)?
    /// Asked before a version goes in, while one is being installed.
    private var mayGoOn: (@Sendable () async -> Bool)?

    /// The updater of the app that runs, or nil for an app built with no list
    /// of versions or one Sparkle can't use.
    public static func ofThisApp() -> SparkleUpdater? {
        guard Bundle.main.object(forInfoDictionaryKey: "SUFeedURL") != nil else { return nil }
        let made = SparkleUpdater()
        let sparkle = SPUUpdater(
            hostBundle: .main, applicationBundle: .main, userDriver: made, delegate: made)
        guard (try? sparkle.start()) != nil else { return nil }
        made.updater = sparkle
        return made
    }

    /// Reads the list of versions.
    public func look() async -> UpdateLook {
        guard let updater, !updater.sessionInProgress else { return .failed }
        found = nil
        let error = await untilFinished { updater.checkForUpdateInformation() }
        if let found { return .found(found) }
        return error.map(Self.saysNoneIsNewer) ?? true ? .newest : .failed
    }

    /// Fetches the version, checks it, and puts it in once it may.
    public func install(_ version: AppVersion, mayGoOn: @escaping @Sendable () async -> Bool)
        async
    {
        guard let updater, !updater.sessionInProgress else { return }
        self.mayGoOn = mayGoOn
        _ = await untilFinished { updater.checkForUpdates() }
        self.mayGoOn = nil
    }

    /// Starts what Sparkle does, and waits for the end of it.
    private func untilFinished(_ start: () -> Void) async -> (any Error)? {
        await withCheckedContinuation { continuation in
            finish = { continuation.resume(returning: $0) }
            start()
        }
    }

    private static func saysNoneIsNewer(_ error: any Error) -> Bool {
        let error = error as NSError
        return error.domain == SUSparkleErrorDomain
            && error.code == Int(SUError.noUpdateError.rawValue)
    }

    /// Puts the fetched version in once it may, and otherwise gives `no`.
    private func answer(
        _ reply: @escaping (SPUUserUpdateChoice) -> Void, otherwise no: SPUUserUpdateChoice
    ) {
        let mayGoOn = mayGoOn
        Task { reply(await mayGoOn?() == true ? .install : no) }
    }
}

extension SparkleUpdater: SPUUpdaterDelegate {
    /// Notes what the list holds.
    public func updater(_ updater: SPUUpdater, didFindValidUpdate item: SUAppcastItem) {
        guard let number = Int(item.versionString) else { return }
        found = AppVersion(shown: item.displayVersionString, number: number)
    }

    /// The look or the install ended, and this app is still here.
    public func updater(
        _ updater: SPUUpdater, didFinishUpdateCycleFor updateCheck: SPUUpdateCheck,
        error: (any Error)?
    ) {
        finish?(error)
        finish = nil
    }
}

// What Sparkle would show. The app shows its own, so each step is answered and
// nothing is drawn.
extension SparkleUpdater: SPUUserDriver {
    /// The app asks Sparkle to look, so Sparkle needs no leave to do it itself.
    public func show(
        _ request: SPUUpdatePermissionRequest,
        reply: @escaping (SUUpdatePermissionResponse) -> Void
    ) {
        reply(SUUpdatePermissionResponse(automaticUpdateChecks: false, sendSystemProfile: false))
    }

    /// The owner or a quiet moment already said yes to fetching it. One that an
    /// earlier run fetched would go in at once, so it is asked about here.
    public func showUpdateFound(
        with appcastItem: SUAppcastItem, state: SPUUserUpdateState,
        reply: @escaping (SPUUserUpdateChoice) -> Void
    ) {
        if state.stage == .installing {
            // A skip here would be remembered, and hide the version from every
            // later look.
            answer(reply, otherwise: .dismiss)
        } else {
            reply(.install)
        }
    }

    /// The version is fetched, checked and unpacked. One that is only dismissed
    /// here would go in when the app quits. A skip drops it, and is not
    /// remembered.
    public func showReady(toInstallAndRelaunch reply: @escaping (SPUUserUpdateChoice) -> Void) {
        answer(reply, otherwise: .skip)
    }

    /// Nothing newer after all.
    public func showUpdateNotFoundWithError(
        _ error: any Error, acknowledgement: @escaping () -> Void
    ) { acknowledgement() }

    /// The end of the cycle brings the error.
    public func showUpdaterError(_ error: any Error, acknowledgement: @escaping () -> Void) {
        acknowledgement()
    }

    /// The new version runs.
    public func showUpdateInstalledAndRelaunched(
        _ relaunched: Bool, acknowledgement: @escaping () -> Void
    ) { acknowledgement() }

    /// Nothing is shown.
    public func showUserInitiatedUpdateCheck(cancellation: @escaping () -> Void) {}
    /// Nothing is shown.
    public func showUpdateReleaseNotes(with downloadData: SPUDownloadData) {}
    /// Nothing is shown.
    public func showUpdateReleaseNotesFailedToDownloadWithError(_ error: any Error) {}
    /// Nothing is shown.
    public func showDownloadInitiated(cancellation: @escaping () -> Void) {}
    /// Nothing is shown.
    public func showDownloadDidReceiveExpectedContentLength(_ expectedContentLength: UInt64) {}
    /// Nothing is shown.
    public func showDownloadDidReceiveData(ofLength length: UInt64) {}
    /// Nothing is shown.
    public func showDownloadDidStartExtractingUpdate() {}
    /// Nothing is shown.
    public func showExtractionReceivedProgress(_ progress: Double) {}
    /// Nothing is shown.
    public func showInstallingUpdate(
        withApplicationTerminated applicationTerminated: Bool,
        retryTerminatingApplication: @escaping () -> Void
    ) {}
    /// Nothing is shown.
    public func dismissUpdateInstallation() {}
}
