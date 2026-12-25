// Renaming a folder from its own page: "Rename" in its menu turns the page's
// title into a field, saved with Return as `folder.rename`.

import Foundation
import LinkRecords
import Observation

/// The rename of one folder.
@MainActor @Observable public final class FolderEdits {
    /// The name in the title's field while the folder is renamed. Nil when
    /// the title is the name.
    public var renaming: String?
    /// The rename. None on the reader, which takes no act.
    public let rename: ActControl<FolderRenameParams, FolderRenameReturns>?
    @ObservationIgnored private let folder: FolderId

    /// The edits of this folder, with the source's act runner.
    public init(_ folder: FolderId, acts: ActRunner?) {
        self.folder = folder
        rename = acts?.control(for: Calls.folderRename)
    }

    /// "Rename": the title becomes a field holding the name as it is.
    public func beginRename(from name: String) {
        guard rename != nil else { return }
        renaming = name
    }

    /// Return in the title's field. A name of only spaces, or the same name,
    /// sends nothing; the field closes once the service took the new name,
    /// and a name that did not go stays in it.
    public func saveRename(over name: String) async {
        guard let rename, let typed = renaming?.trimmingCharacters(in: .whitespaces) else {
            return
        }
        guard !typed.isEmpty, typed != name else {
            renaming = nil
            return
        }
        await rename.press(FolderRenameParams(folder: folder, name: typed))
        if rename.result != nil { renaming = nil }
    }

    /// Escape in the title's field: the name stays as it was.
    public func cancelRename() {
        renaming = nil
        rename?.leave()
    }
}
