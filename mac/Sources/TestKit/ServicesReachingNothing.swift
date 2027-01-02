// The services the trial app and a picture hand their screens: nothing that
// reaches the Mac, so a press there starts no program and no set-up, raises
// no notification and opens nothing. Only the trial copy's rows seen send
// receipts, to the copy, and only the trial copy knows the home folder.

import Core
import Ports

extension ShellServices {
    /// Services with no step runner, no notifications and no opener, the
    /// switches, the trial entry, the tracker of rows seen and the home
    /// folder given (none by default). A step pressed would run as the
    /// shell drawn at the route.
    @MainActor public static func reachingNothing(
        shell: ShellSource, at route: Route, trial: TrialEntry?, switches: AppSwitches,
        appVersion: String, ids: any IdSource, seen: SeenTracker? = nil,
        homeFolder: String? = nil
    ) -> ShellServices {
        ShellServices(
            steps: nil, stepSource: .of(shell, at: route), setUpDone: {}, setUp: nil,
            keepHere: nil, keySetUp: nil, update: nil, seen: seen,
            trial: trial, switches: switches, alerting: nil, opener: nil, icons: nil,
            copies: nil, documents: nil, loginItem: LoginItemInMemory(.opens),
            installed: nil, uninstalling: nil, updates: nil, appVersion: appVersion, ids: ids,
            homeFolder: homeFolder)
    }
}
