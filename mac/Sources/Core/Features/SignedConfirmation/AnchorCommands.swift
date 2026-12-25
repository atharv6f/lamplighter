// The commands the owner pastes into Terminal to change the anchor, the
// folder only an administrator can write, where the service looks for the
// keys it may take a signature from. Lamplighter never runs them itself: no
// part of it runs as an administrator.
//
// A command is drawn only from values whose form is checked here, since the
// owner runs it with an administrator's rights: an id of 64 lower-case hex
// characters and a public half of 65 bytes, put in base64 by the app itself.
// Anything else gives no command.

import Foundation

/// The folder of the anchor, one file per key, named by the key's id.
private let anchorFolder = "/private/etc/lamplighter-handtest/keys"

/// The command that puts a key into the anchor: a file named by its id that
/// holds its public half in base64. Nil when the id or the public half is not
/// of a key's form.
public func anchorAddCommand(keyId: String, publicKey: [UInt8]) -> String? {
    guard isKeyId(keyId), publicKey.count == 65 else { return nil }
    let half = Data(publicKey).base64EncodedString()
    return
        "sudo /bin/sh -c 'umask 022 && /bin/mkdir -p \(anchorFolder) && /bin/echo \(half) > \(anchorFolder)/\(keyId)'"
}

/// The command that takes a key out of the anchor. Nil when the id is not of
/// a key's form, as when the service gave a malformed one.
public func anchorRemoveCommand(keyId: String) -> String? {
    guard isKeyId(keyId) else { return nil }
    return "sudo /bin/rm -f \(anchorFolder)/\(keyId)"
}

/// The command that empties the anchor, whatever files it holds, so the
/// service goes back to Touch ID alone. It names no value from the service.
public let anchorEmptyCommand = "sudo /bin/sh -c '/bin/rm -f \(anchorFolder)/*'"

/// Whether the id has a key's form: the SHA-256 of its public half in 64
/// lower-case hex characters.
private func isKeyId(_ id: String) -> Bool {
    id.utf8.count == 64
        && id.utf8.allSatisfy { (0x30...0x39).contains($0) || (0x61...0x66).contains($0) }
}
