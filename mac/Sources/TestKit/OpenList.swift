// An opener that opens nothing and keeps a list of what it was asked to open.

import Ports

/// A fake `Opener`. Each thing it would have handed to macOS goes on a list:
/// an address as the browser would get it, the settings file by its path, and
/// the app itself as "this app".
public actor OpenList: Opener {
    private let settingsFile: String
    /// What macOS says of each address, as when no browser is set.
    private let opening: Opening
    /// What it would have opened, in order.
    public private(set) var opened: [String] = []

    /// Makes an opener for the one settings file, whose addresses macOS
    /// opens, or refuses.
    public init(settingsFile: String, opening: Opening = .opened) {
        self.settingsFile = settingsFile
        self.opening = opening
    }

    /// Puts the address on the list.
    public func open(_ address: TraceAddress) -> Opening {
        opened.append(address.text)
        return opening
    }

    /// Puts the web address on the list.
    public func openWebPage(_ address: WebAddress) -> Opening {
        opened.append(address.text)
        return .opened
    }

    /// Puts the settings file on the list.
    public func showSettingsFile() -> Opening {
        opened.append(settingsFile)
        return .opened
    }

    /// Puts the app on the list. It goes on, so a test does too.
    public func openThisAppAgain() -> Opening {
        opened.append("this app")
        return .opened
    }
}
