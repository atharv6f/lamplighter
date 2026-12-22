// State an area keeps for each window, found by the window's navigation. A
// view's own state goes when its page closes; this stays while the window's
// navigation lives, so a page opened again finds it as it was left.

/// An area's state for each window, made the first time a window asks.
@MainActor final class KeptPerWindow<Value: AnyObject> {
    private var kept: [ObjectIdentifier: Kept] = [:]

    /// The window's own, made by `make` the first time the window asks.
    func of(_ navigation: Navigation, make: () -> Value) -> Value {
        // A window that closed has let go of its navigation; its entry goes,
        // so a new navigation at the same address never finds it.
        kept = kept.filter { $0.value.navigation != nil }
        if let found = kept[ObjectIdentifier(navigation)]?.value { return found }
        let made = make()
        kept[ObjectIdentifier(navigation)] = Kept(navigation: navigation, value: made)
        return made
    }

    /// A window's state, kept while its navigation lives.
    private struct Kept {
        weak var navigation: Navigation?
        let value: Value
    }
}
