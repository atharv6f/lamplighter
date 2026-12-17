// The Secure Enclave's keys against their port's checks, in a scratch folder
// of the test's own, so no test makes a key among the owner's. A Mac with no
// security chip, such as a runner on GitHub, answers "not possible"; a Mac
// with one makes real keys, and macOS shows each ask for a moment before the
// test takes it back.

import Foundation
import PortChecks
import Ports
import Testing

@testable import MacAdapters

/// A new empty folder of the owner's, under the system's temporary folder.
private func scratchFolder() throws -> String {
    let folder = DiskFacts().temporaryFolder() + "/made-up-\(UUID().uuidString)"
    try FileManager.default.createDirectory(atPath: folder, withIntermediateDirectories: false)
    return folder
}

@Test(.timeLimit(.minutes(1))) func theEnclaveKeyPassesTheKeySignerChecks() async throws {
    let scratch = try scratchFolder()
    defer { try? FileManager.default.removeItem(atPath: scratch) }
    let keys = EnclaveKey(folder: scratch)
    await checkKeySigner(keys) {
        while !(await keys.isAsking) {
            await Task.yield()
        }
    }
}

@Test func aKeysIdIsTheSHA256OfItsPublicHalfInLowerCaseHex() {
    #expect(
        EnclaveKey.id(of: Array("abc".utf8))
            == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
}

@Test func aFileThatIsNoKeysHandleIsPassedOver() async throws {
    let scratch = try scratchFolder()
    defer { try? FileManager.default.removeItem(atPath: scratch) }
    let keys = EnclaveKey(folder: scratch)
    FileManager.default.createFile(
        atPath: scratch + "/made-up.key", contents: Data("not a handle".utf8))
    #expect(await keys.heldKeys() == [])
}

@Test func aKeysIdComesFromItsHandleAndNotFromTheFilesName() async throws {
    let scratch = try scratchFolder()
    defer { try? FileManager.default.removeItem(atPath: scratch) }
    let keys = EnclaveKey(folder: scratch)
    guard case .made(let key) = await keys.makeKey() else {
        // A Mac with no security chip holds no key, whatever is in the folder.
        #expect(await keys.heldKeys() == [])
        return
    }
    let files = FileManager.default
    try files.moveItem(atPath: scratch + "/\(key.id).key", toPath: scratch + "/made-up.key")
    #expect(await keys.heldKeys() == [key.id])
    // A second copy of the same handle is still one key, and forgetting the
    // key removes both.
    try files.copyItem(atPath: scratch + "/made-up.key", toPath: scratch + "/made-up-2.key")
    #expect(await keys.heldKeys() == [key.id])
    await keys.forget(key: key.id)
    #expect(try files.contentsOfDirectory(atPath: scratch) == [])
}
