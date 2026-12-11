// The main source's notifications, raised through the Mac's notifier while the
// owner has them on. The switch on the general settings page calls `turnOn`
// and `turnOff`; the rules of when are in `AlertRules`.

import LinkRecords
import Observation
import Ports

/// Looks at the main source's store each time it changes, shows and takes
/// back notifications by the rules, and opens the window where a click points.
@MainActor public final class Alerting {
    private let store: Store
    private let notifier: any Notifier
    private let settings: any AppSettings
    private let rules: AlertRules
    private let open: @MainActor (Route) -> Void
    /// Fired when something the rules read, but the store does not hold,
    /// changed: the place in front, or a notice the owner saw.
    private var lookAgain: OnceSignal?

    /// The place the window shows while it is the front window, or nil when
    /// it is not the front window. The shell keeps it.
    public var front: Route? {
        didSet { lookAgain?.fire() }
    }

    /// Makes the alerts of the main source's store. `open` brings the window
    /// forward at a place.
    public init(
        store: Store, notifier: any Notifier, settings: any AppSettings, ids: any IdSource,
        open: @escaping @MainActor (Route) -> Void
    ) {
        self.store = store
        self.notifier = notifier
        self.settings = settings
        self.rules = AlertRules(ids: ids)
        self.open = open
    }

    /// The owner turned the switch on. macOS asks its own permission the
    /// first time, and the switch stays off unless the owner allows them.
    public func turnOn() async -> NotificationPermission {
        let permission = await notifier.askPermission()
        settings.set(.notifyMe, to: permission == .allowed)
        return permission
    }

    /// The owner turned the switch off. Nothing is shown from now on.
    public func turnOff() {
        settings.set(.notifyMe, to: false)
    }

    /// The owner saw the notice that a key was enrolled or removed, so its
    /// notification is taken back.
    public func noticeSeen(_ id: ItemId) {
        rules.noticeSeen(id)
        lookAgain?.fire()
    }

    /// Raises notifications and opens the window from clicks, until the task
    /// is cancelled.
    public func run() async {
        if settings.value(of: .notifyMe) {
            // macOS asks only the first time; after that it says what the
            // owner chose, which the notifier needs before it shows one.
            _ = await notifier.askPermission()
        }
        await withTaskGroup(of: Void.self) { group in
            group.addTask { await self.followTheStore() }
            group.addTask { await self.openClicks() }
        }
    }

    /// Looks each time a value the rules read changes. The rules still look
    /// while the switch is off, so turning it on raises nothing that was
    /// already there.
    private func followTheStore() async {
        while !Task.isCancelled {
            let changed = OnceSignal()
            lookAgain = changed
            let steps = withObservationTracking {
                rules.look(at: store, front: front)
            } onChange: {
                Task { @MainActor in changed.fire() }
            }
            for step in steps {
                await take(step)
            }
            await changed.wait()
        }
    }

    private func take(_ step: AlertStep) async {
        switch step {
        case .show(let title, let token):
            guard settings.value(of: .notifyMe) else { return }
            _ = await notifier.show(title: title.text, token: token)
        case .takeBack(let token):
            await notifier.takeBack(token: token)
        }
    }

    private func openClicks() async {
        while let token = await notifier.nextClick() {
            open(rules.place(ofClicked: token))
        }
    }
}
