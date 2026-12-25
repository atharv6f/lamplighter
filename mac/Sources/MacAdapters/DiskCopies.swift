// The copies of a chat's files for the Mac's own preview, each in a folder of
// its own under the owner's temporary folder.

import Foundation
import Ports

/// Saves each copy to the disk, and removes it again.
public struct DiskCopies: PreviewCopies {
    private static let folderName = "lamplighter-preview-"
    private let parent: URL

    /// Keeps the copies under this folder, the owner's temporary one.
    public init(under folder: String) {
        parent = URL(fileURLWithPath: folder, isDirectory: true)
    }

    /// Writes the file into a new folder with no rights for anyone else.
    public func save(_ data: Data, named name: String) async -> String? {
        let folder = parent.appendingPathComponent(
            Self.folderName + UUID().uuidString, isDirectory: true)
        do {
            try FileManager.default.createDirectory(
                at: folder, withIntermediateDirectories: false,
                attributes: [.posixPermissions: 0o700])
            let copy = folder.appendingPathComponent(name, isDirectory: false)
            try data.write(to: copy)
            return copy.path
        } catch {
            try? FileManager.default.removeItem(at: folder)
            return nil
        }
    }

    /// Removes the copy's folder, when it is one made here.
    public func remove(_ path: String) async {
        let folder = URL(fileURLWithPath: path).deletingLastPathComponent()
        guard folder.lastPathComponent.hasPrefix(Self.folderName),
            folder.deletingLastPathComponent().path == parent.path
        else { return }
        try? FileManager.default.removeItem(at: folder)
    }
}
