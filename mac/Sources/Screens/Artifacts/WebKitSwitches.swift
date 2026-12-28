// WebKit's own switches for what a web page may do. Apple doesn't document
// them, so an update of macOS may take one away or give it another name. Each
// is looked for by name, and its state is read back after it is turned off.

import WebKit

/// WebKit's own switches.
@MainActor enum WebKitSwitches {
    /// Turns the switch off. False when WebKit has no switch of this name,
    /// or when it still reads as on.
    static func turnOff(_ name: String, in preferences: WKPreferences) -> Bool {
        guard let found = listed(name) else { return false }
        let set = NSSelectorFromString("_setEnabled:forFeature:")
        guard preferences.responds(to: set), let code = preferences.method(for: set) else {
            return false
        }
        // `perform` can't pass a true or a false, so the method is called
        // as the C function it is.
        typealias Set = @convention(c) (NSObject, Selector, Bool, NSObject) -> Void
        unsafeBitCast(code, to: Set.self)(preferences, set, false, found)
        return isOn(found, in: preferences) == false
    }

    /// Ends the program that a web view's page runs in, at once. If WebKit no longer
    /// has this, the program ends when WebKit ends it.
    static func endProgram(of view: NSObject) {
        let end = NSSelectorFromString("_killWebContentProcessAndResetState")
        guard view.responds(to: end) else { return }
        view.perform(end)
    }

    /// Whether WebKit has a switch of this name.
    static func has(_ name: String) -> Bool { listed(name) != nil }

    private static func isOn(_ found: NSObject, in preferences: WKPreferences) -> Bool? {
        let get = NSSelectorFromString("_isEnabledForFeature:")
        guard preferences.responds(to: get), let code = preferences.method(for: get) else {
            return nil
        }
        typealias Get = @convention(c) (NSObject, Selector, NSObject) -> Bool
        return unsafeBitCast(code, to: Get.self)(preferences, get, found)
    }

    private static func listed(_ name: String) -> NSObject? {
        let list = NSSelectorFromString("_features")
        guard WKPreferences.responds(to: list) else { return nil }
        let all = WKPreferences.perform(list)?.takeUnretainedValue() as? [NSObject]
        let key = NSSelectorFromString("key")
        return all?.first {
            $0.responds(to: key) && $0.value(forKey: "key") as? String == name
        }
    }
}
