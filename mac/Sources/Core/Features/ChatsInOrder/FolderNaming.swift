// Making a folder: the owner names it in place, in the side menu where it
// will sit, and Return sends `folder.create`. Nothing else is asked. A name
// of only spaces sends nothing, and a name that did not go stays in the
// field. The field closes once the folder is made, also when the answer
// came late, after the act went again by itself.

import Foundation
import LinkRecords
import Observation

/// The name of a new folder, as typed, and the act that makes it.
@MainActor @Observable public final class FolderNaming {
    /// What the owner typed.
    public var name = ""
    /// The act. None on the reader, which takes no act.
    public let control: ActControl<FolderCreateParams, FolderCreateReturns>?

    /// The field of the source whose act runner this is.
    public init(acts: ActRunner?) {
        control = acts?.control(for: Calls.folderCreate)
    }

    /// Whether there is a name to save: more than spaces.
    public var hasName: Bool {
        name.contains { !$0.isWhitespace }
    }

    /// Whether the service made the folder last named.
    public var made: Bool {
        control?.result != nil
    }

    /// Saves the folder under the name typed, without the spaces around it.
    public func save() async {
        guard let control, hasName else { return }
        await control.press(FolderCreateParams(name: name.trimmingCharacters(in: .whitespaces)))
    }

    /// The field closes, on Escape or once the folder is made: the name is
    /// dropped, and nothing more is sent for it.
    public func close() {
        name = ""
        control?.leave()
    }
}
