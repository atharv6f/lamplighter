// The copy of a message's file that the Mac's own preview opens, from the
// press to the preview's closing.

import Foundation
import LinkRecords
import Ports

/// Makes the copies, through the app's port.
public struct FilePreviews: Sendable {
    private let copies: any PreviewCopies

    /// Keeps the copies here.
    public init(_ copies: any PreviewCopies) {
        self.copies = copies
    }

    /// Saves these bytes of the file as a copy, and gives its path. Nil when
    /// the disk did not take it.
    public func saved(_ data: Data, of file: MessageFile) async -> String? {
        await copies.save(data, named: copyName(of: file))
    }

    /// The preview closed, so its copy goes.
    public func closed(_ path: String) async {
        await copies.remove(path)
    }
}

/// The copy's name. Its ending says how the preview draws it, so it goes by
/// what the service read and not by the name: a web page is shown as the text
/// it is, and never runs.
func copyName(of file: MessageFile) -> String {
    let ending =
        switch file.fileKind {
        case .pdf: ".pdf"
        case .workbook: ".xlsx"
        case .word: ".docx"
        default: ".txt"
        }
    let name = file.name.replacing("/", with: "-")
    return name.lowercased().hasSuffix(ending) ? name : name + ending
}
