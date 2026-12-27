// Where a page keeps its data while it is open. It is gone with the page, and
// it has one more of WebKit's undocumented settings off: connecting to an
// address before anything is asked of it.

import WebKit

/// Makes the store of one page.
@MainActor enum QuietStore {
    /// A new store that keeps nothing on disk. It also makes no early
    /// connections, where WebKit still has that setting. This is a second
    /// wall behind the `LinkPreconnect` switch, kept in another program than
    /// the page's own, so a page is shown without it too.
    static func make() -> WKWebsiteDataStore { withoutEarlyConnections() ?? .nonPersistent() }

    /// Nil when WebKit no longer has the setting under these names.
    static func withoutEarlyConnections() -> WKWebsiteDataStore? {
        guard
            let kind = NSClassFromString("_WKWebsiteDataStoreConfiguration") as? NSObject.Type,
            let settings = made(kind, by: "initNonPersistentConfiguration"),
            settings.responds(to: NSSelectorFromString("setAllowsServerPreconnect:")),
            settings.responds(to: NSSelectorFromString("allowsServerPreconnect"))
        else { return nil }
        settings.setValue(false, forKey: "allowsServerPreconnect")
        guard settings.value(forKey: "allowsServerPreconnect") as? Bool == false,
            let store = made(WKWebsiteDataStore.self, by: "_initWithConfiguration:", with: settings)
                as? WKWebsiteDataStore,
            !store.isPersistent
        else { return nil }
        return store
    }

    /// A new object, made by an initializer that Swift can't see.
    private static func made(
        _ kind: NSObject.Type, by initializer: String, with argument: NSObject? = nil
    ) -> NSObject? {
        let start = NSSelectorFromString(initializer)
        guard kind.instancesRespond(to: start) else { return nil }
        // An initializer takes over the reference that `alloc` gives, and
        // hands back one of its own. So the first is left alone here, and
        // the second is taken.
        let empty = kind.perform(NSSelectorFromString("alloc"))?.takeUnretainedValue()
        return empty?.perform(start, with: argument)?.takeRetainedValue() as? NSObject
    }
}
