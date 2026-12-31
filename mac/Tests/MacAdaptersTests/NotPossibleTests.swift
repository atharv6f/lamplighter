// The adapter that still answers "not possible" against its port's checks,
// and the answer it gives.

import PortChecks
import Ports
import Testing

@testable import MacAdapters

@Test(.timeLimit(.minutes(1))) func theUserNotifierPassesTheChecksAndCannotShow() async {
    await checkNotifier(UserNotifier(whenHidden: []))
    #expect(await UserNotifier(whenHidden: []).askPermission() == .notPossible)
}
