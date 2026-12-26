// The disk's facts for the app: what is at a path and who may change it, the
// owner's home and temporary folders, and the one folder and one kind of file
// the app makes or removes. Besides it only the adapter that keeps the copies
// for a file's preview changes the disk.

import Darwin
import Foundation
import Ports

/// Reads the disk with the system's own calls, which never follow a link
/// unless asked, and never read the environment.
public struct DiskFacts: FileFacts {
    /// The disk.
    public init() {}

    /// The facts of the path, then of each folder above it, up to `/`.
    public func facts(of path: String) -> [PathFacts] {
        Self.chain(of: path).map(Self.factsOfOne)
    }

    /// The system's own temporary folder for this user, as the system
    /// names it, not as the environment's `TMPDIR` might.
    public func temporaryFolder() -> String {
        var buffer = [CChar](repeating: 0, count: Int(PATH_MAX))
        let length = confstr(_CS_DARWIN_USER_TEMP_DIR, &buffer, buffer.count)
        guard length > 0, length <= buffer.count else { return NSTemporaryDirectory() }
        // The length counts the closing zero byte.
        let bytes = buffer.prefix(length - 1).map { UInt8(bitPattern: $0) }
        return Self.withoutTrailingSlash(String(decoding: bytes, as: UTF8.self))
    }

    /// The home folder in the user's record.
    public func homeFolder() -> String? {
        var record = passwd()
        var found: UnsafeMutablePointer<passwd>?
        var buffer = [CChar](repeating: 0, count: 16_384)
        guard getpwuid_r(getuid(), &record, &buffer, buffer.count, &found) == 0,
            found != nil, let home = record.pw_dir
        else { return nil }
        return String(cString: home)
    }

    /// Makes the folder for the owner only. The mode is set again after the
    /// folder is made, since the process's mask could have taken bits away.
    public func makeOwnerOnlyFolder(at path: String) -> FolderMaking {
        guard mkdir(path, 0o700) == 0 else {
            return errno == EEXIST ? .alreadyThere : .notMade
        }
        return chmod(path, 0o700) == 0 ? .made : .notMade
    }

    /// Removes a plain file or a link, never a folder.
    public func removeFile(at path: String) -> FileRemoval {
        var status = stat()
        guard lstat(path, &status) == 0 else { return .wasNotThere }
        guard status.st_mode & S_IFMT != S_IFDIR else { return .notRemoved }
        return unlink(path) == 0 ? .removed : .notRemoved
    }

    /// The user's number.
    public func userNumber() -> Int {
        Int(getuid())
    }

    /// The path, then each folder above it, ending at `/`.
    static func chain(of path: String) -> [String] {
        var paths: [String] = []
        var current = withoutTrailingSlash(path)
        while current != "/" && !current.isEmpty {
            paths.append(current)
            guard let cut = current.lastIndex(of: "/") else { break }
            current = cut == current.startIndex ? "/" : String(current[..<cut])
        }
        return paths + ["/"]
    }

    private static func withoutTrailingSlash(_ path: String) -> String {
        var trimmed = path
        while trimmed.count > 1 && trimmed.hasSuffix("/") {
            trimmed.removeLast()
        }
        return trimmed
    }

    /// The facts of one path, read without following a link.
    private static func factsOfOne(_ path: String) -> PathFacts {
        var status = stat()
        guard lstat(path, &status) == 0 else {
            return PathFacts(
                path: path, kind: .missing, ownerNumber: 0, permissions: 0,
                accessListAllowsWriting: false)
        }
        return PathFacts(
            path: path, kind: kind(of: status.st_mode), ownerNumber: Int(status.st_uid),
            permissions: Int(status.st_mode & 0o7777),
            accessListAllowsWriting: accessListAllowsWriting(path))
    }

    private static func kind(of mode: mode_t) -> PathKind {
        switch mode & S_IFMT {
        case S_IFREG: .file
        case S_IFDIR: .folder
        case S_IFLNK: .link
        default: .other
        }
    }

    /// The rights in an access list that let someone change a file or a
    /// folder: write it or add to it, append or add a folder, remove it or
    /// something in it, or change its rights or its owner.
    private static var writingRights: [acl_perm_t] {
        [
            ACL_WRITE_DATA, ACL_APPEND_DATA, ACL_DELETE, ACL_DELETE_CHILD, ACL_WRITE_SECURITY,
            ACL_CHANGE_OWNER,
        ]
    }

    /// Whether any entry of the path's access list allows one of those rights
    /// to anyone. Entries that deny are left out: macOS puts one on every
    /// home folder, and a denial gives no one a way in.
    private static func accessListAllowsWriting(_ path: String) -> Bool {
        guard let list = acl_get_link_np(path, ACL_TYPE_EXTENDED) else { return false }
        defer { acl_free(UnsafeMutableRawPointer(list)) }
        var entry: acl_entry_t?
        var which = ACL_FIRST_ENTRY.rawValue
        while acl_get_entry(list, which, &entry) == 0, let found = entry {
            which = ACL_NEXT_ENTRY.rawValue
            if allowsWriting(found) { return true }
        }
        return false
    }

    private static func allowsWriting(_ entry: acl_entry_t) -> Bool {
        var tag = acl_tag_t(0)
        var rights: acl_permset_t?
        guard acl_get_tag_type(entry, &tag) == 0, tag == ACL_EXTENDED_ALLOW,
            acl_get_permset(entry, &rights) == 0, let rights
        else { return false }
        return writingRights.contains { acl_get_perm_np(rights, $0) == 1 }
    }
}
