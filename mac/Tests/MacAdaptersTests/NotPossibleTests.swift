// The two adapters that answer "not possible" against their ports' checks,
// and the answer each gives.

import PortChecks
import Ports
import Testing

@testable import MacAdapters

@Test(.timeLimit(.minutes(1))) func touchPresencePassesTheChecksAndCannotAsk() async {
    await checkPresenceCheck(TouchPresence()) {}
    #expect(await TouchPresence().ask(reason: "Made-up reason") == .notPossible)
}

@Test(.timeLimit(.minutes(1))) func theUserNotifierPassesTheChecksAndCannotShow() async {
    await checkNotifier(UserNotifier())
    #expect(await UserNotifier().askPermission() == .notPossible)
}
