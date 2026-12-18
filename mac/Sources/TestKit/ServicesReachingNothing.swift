// The services the trial app and a picture hand their screens: nothing that
// reaches the Mac, so a press there starts no program and no set-up, sends
// no receipt, raises no notification, opens nothing and knows no home folder.

import Core
import Ports

extension ShellServices {
    /// Services with no step runner, no rows seen, no notifications, no
    /// opener and no home folder, the switches given, and the trial entry given. A step pressed
    /// would run as the shell drawn at the route.
    @MainActor public static func reachingNothing(
        shell: ShellSource, at route: Route, trial: TrialEntry?, switches: AppSwitches,
        appVersion: String, ids: any IdSource
    ) -> ShellServices {
        ShellServices(
            steps: nil, stepSource: .of(shell, at: route), setUpDone: {}, setUp: nil,
            keepHere: nil, keySetUp: nil, seen: nil,
            trial: trial, switches: switches, alerting: nil, opener: nil,
            appVersion: appVersion, ids: ids, homeFolder: nil)
    }
}
