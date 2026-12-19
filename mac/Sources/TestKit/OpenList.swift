// An opener that opens nothing and keeps a list of what it was asked to open.

import Ports

/// A fake `Opener`. Each thing it would have handed to macOS goes on a list:
/// an address as the browser would get it, the settings file by its path.
public actor OpenList: Opener {
    private let settingsFile: String
    /// What it would have opened, in order.
    public private(set) var opened: [String] = []

    /// Makes an opener for the one settings file.
    public init(settingsFile: String) {
        self.settingsFile = settingsFile
    }

    /// Puts the address on the list.
    public func open(_ address: TraceAddress) -> Opening {
        opened.append(address.text)
        return .opened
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
}
