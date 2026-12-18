// What the folder's own menu does: "Rename" turns the page's title into a
// field, saved with Return as `folder.rename`, and "Remove folder" sends
// `folder.remove`, which takes a press of the service's card. Removing a
// folder removes only the folder: its chats go back to the list, and the
// page, whose folder is gone, goes home.

import Foundation
import LinkRecords
import Observation

/// The rename and the removal of one folder.
@MainActor @Observable public final class FolderEdits {
    /// The name in the title's field while the folder is renamed. Nil when
    /// the title is the name.
    public var renaming: String?
    /// The rename. None on the reader, which takes no act.
    public let rename: ActControl<FolderRenameParams, FolderRenameReturns>?
    /// The removal. None on the reader.
    public let remove: ActControl<FolderRemoveParams, FolderRemoveReturns>?
    @ObservationIgnored private let folder: FolderId
    @ObservationIgnored private let navigation: Navigation

    /// The edits of this folder, with the source's act runner.
    public init(_ folder: FolderId, acts: ActRunner?, navigation: Navigation) {
        self.folder = folder
        self.navigation = navigation
        rename = acts?.control(for: Calls.folderRename)
        remove = acts?.control(for: Calls.folderRemove)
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

    /// "Remove folder". The service asks for a press of its card first.
    public func removeFolder() async {
        await remove?.press(FolderRemoveParams(folder: folder))
        goHomeIfRemoved()
    }

    /// The owner pressed the confirming control of the removal's card.
    public func confirmRemove() async {
        await remove?.pressConfirming()
        goHomeIfRemoved()
    }

    /// "Try again" on a removal that had no answer.
    public func tryRemoveAgain() async {
        await remove?.tryAgain()
        goHomeIfRemoved()
    }

    /// The folder is gone, so its page is too. Home is the top page the
    /// side menu's "New chat" opens, and its chats are now in the list there.
    private func goHomeIfRemoved() {
        guard remove?.result != nil else { return }
        navigation.openTop(.home)
    }
}
