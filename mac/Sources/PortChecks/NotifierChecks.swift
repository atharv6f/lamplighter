// The checks every `Notifier` passes: the Mac's, the adapter for a Mac that
// cannot show notifications, and the list alike.

import Ports
import Testing

/// Runs every check of `Notifier`.
public func checkNotifier(_ notifier: any Notifier) async {
    let permission = await notifier.askPermission()
    let showing = await notifier.show(title: "A made-up kind of thing", token: "made-up-token")
    #expect(showing == (permission == .allowed ? .shown : .notAllowed))
    await notifier.takeBack(token: "made-up-token")
    await notifier.takeBack(token: "made-up-token")
    await notifier.takeBack(token: "never-shown")
    let waiting = Task { await notifier.nextClick() }
    waiting.cancel()
    #expect(await waiting.value == nil)
}
