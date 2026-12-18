// The commands the owner pastes into Terminal to change the anchor: exactly
// the form the service reads, and none from a value of the wrong form, since
// the owner runs them with an administrator's rights.

import Foundation
import Testing

@testable import Core

private let keyId = "4f2a91c7" + String(repeating: "0a", count: 28)
/// A made-up public half of the real size, whose base64 holds a "+" and a
/// "/", so the command is seen to keep both as they are.
private let half: [UInt8] =
    [0x04, 0x00, 0x00, 0xfb, 0xef, 0xbe, 0xff, 0xff, 0xff] + Array(repeating: 0x11, count: 56)

@Test func theAddCommandWritesTheKeysHalfInBase64UnderItsIdAsRoot() {
    let base64 = Data(half).base64EncodedString()
    #expect(base64.contains("+") && base64.contains("/"))
    #expect(
        anchorAddCommand(keyId: keyId, publicKey: half)
            == "sudo /bin/sh -c 'umask 022 && /bin/mkdir -p /private/etc/lamplighter/keys"
            + " && /bin/echo \(base64) > /private/etc/lamplighter/keys/\(keyId)'")
}

@Test func theRemoveCommandTakesOutTheFileOfThatIdAlone() {
    #expect(
        anchorRemoveCommand(keyId: keyId)
            == "sudo /bin/rm -f /private/etc/lamplighter/keys/\(keyId)")
}

@Test func theEmptyCommandTakesOutEveryFileOfTheAnchorAndNothingElse() {
    #expect(anchorEmptyCommand == "sudo /bin/sh -c '/bin/rm -f /private/etc/lamplighter/keys/*'")
}

@Test func anIdOrHalfOfTheWrongFormGivesNoCommand() {
    let wrongIds = [
        "", String(keyId.dropLast()), keyId + "0", keyId.uppercased(),
        String(keyId.dropLast()) + "'", String(keyId.dropLast(2)) + ";x",
        String(keyId.dropLast()) + "g", "../" + String(keyId.dropFirst(3)),
    ]
    for id in wrongIds {
        #expect(anchorAddCommand(keyId: id, publicKey: half) == nil, "\(id)")
        #expect(anchorRemoveCommand(keyId: id) == nil, "\(id)")
    }
    #expect(anchorAddCommand(keyId: keyId, publicKey: Array(half.dropLast())) == nil)
    #expect(anchorAddCommand(keyId: keyId, publicKey: half + [0]) == nil)
}
