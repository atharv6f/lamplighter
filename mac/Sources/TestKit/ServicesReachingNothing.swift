// The services the trial app and a picture hand their screens: nothing that
// reaches the Mac, so a press there starts no program and no set-up, raises
// no notification, opens nothing and knows no home folder. Only the trial
// copy's rows seen send receipts, to the copy.

import Core
import Ports

extension ShellServices {
    /// Services with no step runner, no notifications, no opener and no
    /// home folder, the switches, the trial entry and the tracker of rows
    /// seen given (none by default). A step pressed would run as the shell
    /// drawn at the route.
    @MainActor public static func reachingNothing(
        shell: ShellSource, at route: Route, trial: TrialEntry?, switches: AppSwitches,
        appVersion: String, ids: any IdSource, seen: SeenTracker? = nil
    ) -> ShellServices {
        ShellServices(
            steps: nil, stepSource: .of(shell, at: route), setUpDone: {}, setUp: nil,
            keepHere: nil, keySetUp: nil, seen: seen,
            trial: trial, switches: switches, alerting: nil, opener: nil,
            appVersion: appVersion, ids: ids, homeFolder: nil)
    }
}
