// The key that opens the app from any app, pressed by a test's hand.

import Ports

/// A fake `AnywhereKey`: it is pressed when a test presses it.
public actor HandPressedKey: AnywhereKey {
    private let presses = Mailbox<Bool>()
    /// Whether the app listens for the key now.
    public private(set) var isListening = false

    /// A key nobody listens for yet.
    public init() {}

    /// Starts or stops listening.
    public func listen(_ on: Bool) {
        isListening = on
    }

    /// The next press.
    public func nextPress() async -> Bool {
        await presses.take() ?? false
    }

    /// Presses the key. While the app does not listen, another app gets it.
    public func press() async {
        guard isListening else { return }
        await presses.put(true)
    }
}
