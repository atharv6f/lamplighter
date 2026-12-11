// The check an address of the trace viewer passes before the browser is
// given it. The address comes from the link, so the app's own code cuts it
// into its parts and allows exactly one shape: this Mac, plain http, the
// trace port of the source that drew the control, and a short plain path.

import Ports

/// Gives the address as a `TraceAddress` when every part passes, and nil
/// when any part fails: the screen then shows it as text and opens nothing.
///
/// The parts: the scheme is exactly `http`; the host is exactly `127.0.0.1`;
/// the port is a number from 1 to 65,535 equal to `tracePort`, the
/// `trace_port` in the settings of the source that drew the control; there
/// is no user name and no fragment; the path starts with `/` and holds only
/// ASCII letters, digits and `/ - _ . = ? &`, so a fragment's `#` fails it.
/// With no `tracePort` no address passes.
public func checkedTraceAddress(_ text: String, tracePort: Int?) -> TraceAddress? {
    guard let tracePort,
        let rest = after("http://", in: Substring(text)),
        let slash = rest.firstIndex(of: "/")
    else { return nil }
    let place = rest[..<slash]
    let path = String(rest[slash...])
    // The place must be exactly the host and a port, so a user name, which
    // would come before an "@" there, cannot pass.
    guard let port = portOf(place), port == tracePort,
        path.unicodeScalars.allSatisfy(isAllowedInPath)
    else { return nil }
    return TraceAddress(port: port, path: path)
}

/// The port of `127.0.0.1:<port>`, or nil for any other place.
private func portOf(_ place: Substring) -> Int? {
    guard let digits = after("127.0.0.1:", in: place), (1...5).contains(digits.count),
        digits.unicodeScalars.allSatisfy(isASCIIDigit), let port = Int(digits),
        (1...65_535).contains(port)
    else { return nil }
    return port
}

private func isAllowedInPath(_ scalar: Unicode.Scalar) -> Bool {
    isASCIIDigit(scalar) || ("a"..."z").contains(scalar) || ("A"..."Z").contains(scalar)
        || "/-_.=?&".unicodeScalars.contains(scalar)
}

private func isASCIIDigit(_ scalar: Unicode.Scalar) -> Bool {
    ("0"..."9").contains(scalar)
}

/// The text after `prefix`, or nil when it does not begin with it.
private func after(_ prefix: String, in text: Substring) -> Substring? {
    guard text.hasPrefix(prefix) else { return nil }
    return text.dropFirst(prefix.count)
}
