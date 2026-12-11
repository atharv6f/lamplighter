// The one holder of a secret on its way from the secure field to a command's
// standard input. It keeps the bytes in no string, and overwrites them with
// zeros once the step was pressed, so they do not stay in the app's memory.

/// A secret's bytes, held from the field to the pipe.
///
/// The step runner lends the bytes to the command runner and clears the holder
/// once the run has ended, whether the step ran or not. The zeros land on the
/// very bytes the command runner was lent only when it kept no copy, which the
/// `CommandRunner` port's real adapter does not.
@MainActor public final class SecretHolder {
    /// The secret, or nothing once it was cleared.
    private(set) var bytes: [UInt8]

    /// Holds the bytes.
    public init(_ bytes: [UInt8]) {
        self.bytes = bytes
    }

    /// Whether the holder holds nothing: it was cleared, or nothing was typed.
    var isEmpty: Bool { bytes.isEmpty }

    /// Overwrites the bytes with zeros, then lets them go.
    func clear() {
        overwriteWithZeros(&bytes)
        bytes = []
    }

    /// Lends the bytes for one use, then clears the holder.
    func spend<Result>(_ use: ([UInt8]) async -> Result) async -> Result {
        let result = await use(bytes)
        clear()
        return result
    }
}

/// Writes a zero over each byte in place. The array keeps its length, so the
/// write lands on its own storage when nothing else shares it.
func overwriteWithZeros(_ bytes: inout [UInt8]) {
    bytes.withUnsafeMutableBytes { _ = $0.initializeMemory(as: UInt8.self, repeating: 0) }
}
