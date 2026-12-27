// This Mac's signing keys in its security chip, the Secure Enclave, for the
// signed confirmation. The private half never leaves the chip. The app keeps
// only a handle to each key: a wrapped copy that this chip alone can use,
// saved as a file for the owner in Application Support.

import CryptoKit
import Darwin
import Foundation
import LocalAuthentication
import Ports
import Security

/// Makes, holds and uses this Mac's signing keys.
///
/// A key's id is always worked out from the handle's own public half, never
/// read from the file's name, so a handle put in place of another is seen
/// as the key it is. Each signing asks macOS anew, with Touch ID for the
/// fingers enrolled now or the Mac's password, and never an Apple Watch.
public actor EnclaveKey: KeySigner {
    private let folder: String?
    /// The context of the ask that is up, so a new ask or `stopAsking` can
    /// take its prompt back.
    private var asking: LAContext?
    /// Counts the asks, so an ask that was taken back cannot sign after it
    /// was answered.
    private var asks = 0
    /// Whether the chip refused to make a key, as it does where software
    /// cannot reach it, so signing then says it is not possible rather
    /// than that the key is not held.
    private var chipRefused = false

    /// The keys of the user running the app, in its Application Support
    /// folder. The home folder comes from the user's record, never from the
    /// environment.
    public init() {
        folder = Self.homeFolder().map { $0 + "/Library/Application Support/Lamplighter/keys" }
    }

    /// The keys whose handles are kept in `folder`, for the adapter's tests.
    init(folder: String) {
        self.folder = folder
    }

    /// The ids of the keys whose handles this chip can use.
    public func heldKeys() -> [String] {
        handles().map(\.id)
    }

    /// Makes a key in the chip and keeps its handle.
    public func makeKey() -> KeyMaking {
        guard SecureEnclave.isAvailable, let folder, let access = Self.ownerOnly() else {
            return .notPossible
        }
        guard handles().count < 2 else { return .twoHeld }
        guard let key = try? SecureEnclave.P256.Signing.PrivateKey(accessControl: access) else {
            chipRefused = true
            return .notPossible
        }
        let publicKey = Array(key.publicKey.x963Representation)
        let id = Self.id(of: publicKey)
        guard Self.keep(key.dataRepresentation, named: id, in: folder) else { return .notPossible }
        return .made(MadeKey(id: id, publicKey: publicKey))
    }

    /// Asks the owner, then signs the bytes with the key. The ask before is
    /// taken back first.
    public func sign(_ bytes: [UInt8], withKey id: String, reason: String) async -> Signing {
        stopAsking()
        guard SecureEnclave.isAvailable, let access = Self.ownerOnly() else { return .notPossible }
        guard let handle = handles().first(where: { $0.id == id }) else {
            return chipRefused ? .notPossible : .keyNotHeld
        }
        let context = LAContext()
        asking = context
        asks += 1
        let ask = asks
        let confirmed = await confirm(access, in: context, reason: reason)
        // The ask was taken back, or another started, while macOS asked.
        let stillAsked = ask == asks
        if stillAsked {
            asking = nil
        }
        guard confirmed, stillAsked else { return .cancelled }
        return Self.signature(of: bytes, with: handle, confirmedIn: context)
    }

    /// Signs the bytes on a confirmation the owner gave already. macOS may
    /// not ask again: where that confirmation is not enough, nothing is signed.
    public func sign(_ bytes: [UInt8], withKey id: String, confirmedIn asked: AskedContext)
        -> Signing
    {
        guard let handle = handles().first(where: { $0.id == id }) else { return .keyNotHeld }
        asked.context.interactionNotAllowed = true
        return Self.signature(of: bytes, with: handle, confirmedIn: asked.context)
    }

    /// The owner confirmed, so a key that still cannot sign is one macOS
    /// made unusable, as when a finger was added to Touch ID.
    private static func signature(
        of bytes: [UInt8], with handle: Handle, confirmedIn context: LAContext
    ) -> Signing {
        guard
            let key = try? SecureEnclave.P256.Signing.PrivateKey(
                dataRepresentation: handle.data, authenticationContext: context),
            let signature = try? key.signature(for: Data(bytes))
        else { return .notPossible }
        return .signed(Array(signature.derRepresentation))
    }

    /// Takes back the prompt that is up.
    public func stopAsking() {
        asks += 1
        asking?.invalidate()
        asking = nil
    }

    /// Removes every handle of the key. With its handle gone, nothing can
    /// use the key again.
    public func forget(key id: String) {
        guard SecureEnclave.isAvailable, let folder,
            let names = try? FileManager.default.contentsOfDirectory(atPath: folder)
        else { return }
        for path in names.map({ folder + "/" + $0 }) where Self.handle(at: path)?.id == id {
            try? FileManager.default.removeItem(atPath: path)
        }
    }

    /// The handles in the folder that this chip can use, one for each key. A
    /// link, a folder, or a file the chip cannot read as one of its keys is
    /// passed over.
    private func handles() -> [Handle] {
        guard SecureEnclave.isAvailable, let folder,
            let names = try? FileManager.default.contentsOfDirectory(atPath: folder)
        else { return [] }
        var found: [Handle] = []
        for handle in names.sorted().compactMap({ Self.handle(at: folder + "/" + $0) })
        where !found.contains(where: { $0.id == handle.id }) {
            found.append(handle)
        }
        return found
    }

    /// Whether macOS is asking the owner now, for the adapter's tests.
    var isAsking: Bool { asking != nil }

    private static func handle(at path: String) -> Handle? {
        // The facts of the path itself, not of what a link points to.
        guard let facts = try? FileManager.default.attributesOfItem(atPath: path),
            facts[.type] as? FileAttributeType == .typeRegular,
            let data = FileManager.default.contents(atPath: path),
            let key = try? SecureEnclave.P256.Signing.PrivateKey(dataRepresentation: data)
        else { return nil }
        return Handle(id: id(of: Array(key.publicKey.x963Representation)), data: data)
    }

    /// Asks macOS whether the owner allows a use of the key. Only an explicit
    /// success counts.
    private func confirm(_ access: SecAccessControl, in context: LAContext, reason: String)
        async -> Bool
    {
        await withCheckedContinuation { answer in
            context.evaluateAccessControl(access, operation: .useKeySign, localizedReason: reason) {
                success, error in
                answer.resume(returning: success && error == nil)
            }
        }
    }

    /// What a key may be used after: Touch ID with the fingers enrolled now,
    /// or the Mac's password. No Apple Watch flag is given, so macOS never
    /// offers one. Only this device, and only while it is unlocked.
    private static func ownerOnly() -> SecAccessControl? {
        SecAccessControlCreateWithFlags(
            kCFAllocatorDefault, kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
            [.privateKeyUsage, .biometryCurrentSet, .or, .devicePasscode], nil)
    }

    /// Saves a handle for the owner alone: the folder only the owner may
    /// enter, the file only the owner may read or write.
    private static func keep(_ data: Data, named id: String, in folder: String) -> Bool {
        let files = FileManager.default
        let path = folder + "/" + id + ".key"
        do {
            try files.createDirectory(atPath: folder, withIntermediateDirectories: true)
            try files.setAttributes([.posixPermissions: 0o700], ofItemAtPath: folder)
            // Written only where no file is, so a handle is never written
            // over, and never through a link put in its place.
            try data.write(to: URL(fileURLWithPath: path), options: .withoutOverwriting)
        } catch {
            return false
        }
        // A handle the owner alone cannot keep is not kept at all, so it
        // never counts as a key held.
        guard (try? files.setAttributes([.posixPermissions: 0o600], ofItemAtPath: path)) != nil
        else {
            try? files.removeItem(atPath: path)
            return false
        }
        return true
    }

    /// A key's id: the SHA-256 of its public half, in lower-case hex.
    static func id(of publicKey: [UInt8]) -> String {
        SHA256.hash(data: publicKey).map { String(format: "%02x", $0) }.joined()
    }

    /// The home folder in the user's record.
    private static func homeFolder() -> String? {
        var record = passwd()
        var found: UnsafeMutablePointer<passwd>?
        var buffer = [CChar](repeating: 0, count: 16_384)
        guard getpwuid_r(getuid(), &record, &buffer, buffer.count, &found) == 0,
            found != nil, let home = record.pw_dir
        else { return nil }
        return String(cString: home)
    }
}

/// A confirmation the owner gave, as macOS holds it: what a signature may be made
/// on without a second question. Apple allows its calls from any thread, but does
/// not say so in its type.
public struct AskedContext: @unchecked Sendable {
    let context: LAContext
}

/// A key's handle as it was read: the key's id and the handle's bytes.
private struct Handle {
    let id: String
    let data: Data
}
