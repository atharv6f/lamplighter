// A run's trace, as a page offers it: a link that opens the trace viewer when
// the address passes its check, and otherwise the address as text that opens
// nothing.

import Ports

/// What a page shows for a trace's address.
public struct TraceLinkState: Sendable, Equatable {
    /// The checked address, when every part passed.
    public let checked: TraceAddress?
    /// The address as the link gave it, shown as text when it did not pass.
    public let shown: RecordText

    /// Checks the address against the trace port of the source that drew the
    /// control.
    public init(address: String, tracePort: Int?) {
        checked = checkedTraceAddress(address, tracePort: tracePort)
        shown = RecordText(address, look: .mono)
    }
}

extension TraceLinkState {
    /// Hands the checked address to the opener, and says whether macOS
    /// opened it. An address that did not pass its check is never handed
    /// over.
    public func opened(by opener: any Opener) async -> Bool {
        guard let checked else { return false }
        return await opener.open(checked) == .opened
    }
}
